"""EV chargers: query, parsing, helpers, coordinator and entities."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import urllib3
from conftest import make_tables
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube.api import (
    SolarCubeApi,
    SolarCubeApiRequestError,
    parse_ev_fields,
)
from custom_components.solar_cube.const import (
    CONF_AGENTS_BUCKET,
    CONF_CONFIGURE_ENERGY_DASHBOARD,
    CONF_DATA_BUCKET,
    CONF_EV_PHASE_LIMIT_A,
    CONF_IMPORT_DASHBOARDS,
    CONF_ORG,
    CONF_RUN_FRONTEND_INSTALLER,
    DOMAIN,
    EV_IDLE_UPDATE_INTERVAL,
    EV_UPDATE_INTERVAL,
)
from custom_components.solar_cube.coordinator import (
    EV_ENERGY_TOTAL_KEY,
    SolarCubeEvCoordinator,
    charge_energy_kwh,
    chargers_in_grid_meter,
    charging_threshold_w,
    estimated_end,
    ev_energy_total_wh,
    phase_limit_amps,
)
from custom_components.solar_cube.ev import (
    charge_mode,
    charger_current,
    charger_number,
    charger_problem,
    charger_status,
    phase_currents,
    smart_charging,
    vehicle_connected,
    wh_to_kwh,
)

from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

ENTRY_DATA = {
    CONF_NAME: "Solar Cube",
    CONF_URL: "http://influx:8086",
    CONF_TOKEN: "tok",
    CONF_ORG: "solarcube",
    CONF_DATA_BUCKET: "db",
    CONF_AGENTS_BUCKET: "agents",
    CONF_IMPORT_DASHBOARDS: False,
    CONF_CONFIGURE_ENERGY_DASHBOARD: False,
    CONF_RUN_FRONTEND_INSTALLER: False,
}

# Two Victron chargers as on the pilot site: evcs1 charging, evcs0 idle.
CHARGERS = {
    "evcs0": {
        "ActivePower": 0,
        "ActivePowerL1": 0,
        "ActivePowerL2": 0,
        "ActivePowerL3": 0,
        "Status": 1,
        "EnergySession": 52711,
        "ActiveProductionEnergy": 202752,
        "ChargeMode": 0,
        "SetChargePowerLimit": 4140,
        "Phases": 3,
        "ChargerFault": 0,
        "ChargingstationCommunicationFailed": 0,
        "ModbusCommunicationFailed": 0,
    },
    "evcs1": {
        "ActivePower": 10685,
        "ActivePowerL1": 3601,
        "ActivePowerL2": 3552,
        "ActivePowerL3": 3530,
        "Status": 3,
        "EnergySession": 18825,
        "ActiveProductionEnergy": 169842,
        "ChargeMode": 0,
        "SetChargePowerLimit": 10350,
        "Phases": 3,
        "ChargerFault": 0,
        "ChargingstationCommunicationFailed": 0,
        "ModbusCommunicationFailed": 0,
    },
}
CONTROLLERS = {"0": {"AdviceLevel": 1, "ChargePowerTarget": 4140}, "1": {"AdviceLevel": 3, "ChargePowerTarget": 10350}}


@pytest.fixture
def api() -> SolarCubeApi:
    with patch("custom_components.solar_cube.api.influxdb_client.InfluxDBClient"):
        return SolarCubeApi(url="http://influx:8086", token="tok", org="org")


class TestApi:
    def test_fields_are_grouped_per_component(self) -> None:
        parsed = parse_ev_fields(
            {
                "evcs0/ActivePower": 5,
                "evcs1/Status": 3,
                "evcsCluster0/ActivePower": 9,
                "ctrlSolarCubeEvCharging1/AdviceLevel": 2,
                "evcs0/SomethingElse": 1,
            }
        )
        assert parsed == {
            "chargers": {"evcs0": {"ActivePower": 5}, "evcs1": {"Status": 3}},
            "controllers": {"1": {"AdviceLevel": 2}},
        }

    async def test_one_query_finds_every_charger(self, api: SolarCubeApi) -> None:
        tables = make_tables(
            [
                ("evcs0/ActivePower", 0, None),
                ("evcs1/ActivePower", 10685, None),
                ("ctrlSolarCubeEvCharging1/ChargePowerTarget", 10350, None),
            ]
        )
        with patch.object(api, "_async_query", AsyncMock(return_value=tables)) as query:
            result = await api.async_get_ev_chargers(bucket="db")

        flux = query.call_args.args[0]
        assert 'from(bucket: "db")' in flux
        # Digits only: evcsCluster0 never matches.
        assert "evcs[0-9]+\\/(ActivePower|" in flux
        assert "ctrlSolarCubeEvCharging[0-9]+\\/(AdviceLevel|ChargePowerTarget)" in flux
        assert flux.rstrip().endswith("|> last()")
        assert result == {
            "chargers": {"evcs0": {"ActivePower": 0}, "evcs1": {"ActivePower": 10685}},
            "controllers": {"1": {"ChargePowerTarget": 10350}},
        }

    async def test_charging_sessions(self, api: SolarCubeApi) -> None:
        since = datetime(2026, 12, 11, 17, 15, tzinfo=UTC)
        starts = make_tables([("evcs1/ActivePower", 120, since)])
        energy = make_tables([("evcs1/ActivePower", 45000.0, None)])
        with patch.object(api, "_async_query", AsyncMock(side_effect=[starts, energy])) as query:
            sessions = await api.async_get_charging_sessions("db", ["evcs1"], 2500.0)
        assert sessions == {"evcs1": {"since": since, "charged_kwh": 45.0}}
        first, second = (call.args[0] for call in query.call_args_list)
        assert 'r["_field"] == "evcs1/ActivePower"' in first
        assert "fn: mean" in first
        assert "float(v: r._value) < 2500.0" in first
        assert "last()" in first
        assert 'time(v: "2026-12-11T17:15:00+00:00")' in second
        assert "integral(unit: 1h)" in second

    async def test_a_charger_charging_all_day_counts_from_the_lookback(self, api: SolarCubeApi) -> None:
        energy = make_tables([("evcs1/ActivePower", 90000.0, None)])
        with patch.object(api, "_async_query", AsyncMock(side_effect=[[], energy])) as query:
            sessions = await api.async_get_charging_sessions("db", ["evcs1"], 2500.0)
        assert sessions == {"evcs1": {"since": None, "charged_kwh": 90.0}}
        assert "range(start: -24h)" in query.call_args_list[1].args[0]

    async def test_a_timeout_is_a_failed_request(self, api: SolarCubeApi) -> None:
        timeout = urllib3.exceptions.ReadTimeoutError(None, "/api/v2/query", "Read timed out.")
        with (
            patch.object(api._query_api, "query", side_effect=timeout),
            pytest.raises(SolarCubeApiRequestError),
        ):
            await api.async_get_charging_sessions("db", ["evcs1"], 2500.0)

    async def test_a_site_without_chargers_gets_empty_dicts(self, api: SolarCubeApi) -> None:
        with patch.object(api, "_async_query", AsyncMock(return_value=[])):
            assert await api.async_get_ev_chargers(bucket="db") == {
                "chargers": {},
                "controllers": {},
            }


class TestHelpers:
    def test_charger_number(self) -> None:
        assert charger_number("evcs0") == 1
        assert charger_number("evcs2") == 3

    @pytest.mark.parametrize(
        ("status", "state", "connected"),
        [
            (1, "no_vehicle", False),
            (2, "ready", True),
            (3, "charging", True),
            (4, "error", False),
            (6, "limit_reached", True),
            (-1, None, None),
            (None, None, None),
        ],
    )
    def test_status_and_vehicle(self, status, state, connected) -> None:
        fields = {"Status": status}
        assert charger_status(fields) == state
        assert vehicle_connected(fields) is connected

    def test_problem_needs_one_known_flag(self) -> None:
        assert charger_problem({}) is None
        assert charger_problem({"ChargerFault": 0}) is False
        assert charger_problem({"ChargerFault": 0, "ModbusCommunicationFailed": 1}) is True

    def test_phase_currents_from_phase_powers(self) -> None:
        currents = phase_currents(CHARGERS["evcs1"])
        assert currents == {"L1": 15.7, "L2": 15.4, "L3": 15.3}
        assert charger_current(CHARGERS["evcs1"]) == 15.7

    def test_phase_currents_fall_back_to_the_total(self) -> None:
        assert phase_currents({"ActivePower": 6900, "Phases": 3}) == {
            "L1": 10.0,
            "L2": 10.0,
            "L3": 10.0,
        }
        assert phase_currents({"ActivePower": 2300, "Phases": 1}) == {
            "L1": 10.0,
            "L2": 0.0,
            "L3": 0.0,
        }
        assert charger_current({}) is None

    def test_smart_charging(self) -> None:
        assert smart_charging(None) == "not_managed"
        assert smart_charging({"AdviceLevel": None}) == "no_advice"
        assert smart_charging({"AdviceLevel": 3}) == "certainly_yes"

    def test_ev_energy_total(self) -> None:
        assert ev_energy_total_wh(CHARGERS) == 202752 + 169842
        assert ev_energy_total_wh({"evcs0": {"ActiveProductionEnergy": None}, "evcs1": {}}) is None
        # A charger without a value does not hide the others
        assert ev_energy_total_wh({"evcs0": {"ActiveProductionEnergy": 1000}, "evcs1": {}}) == 1000
        assert ev_energy_total_wh({}) is None

    def test_charge_mode_and_energy(self) -> None:
        assert charge_mode({"ChargeMode": 2}) == "scheduled"
        assert charge_mode({}) is None
        assert wh_to_kwh(52711) == 52.711
        assert wh_to_kwh(None) is None

    @pytest.mark.parametrize(
        ("configured", "profile_kw", "expected"),
        [(25, 16.0, 25.0), (0, 16.0, 23.2), (None, None, None), (0, 0, None), (0, "x", None)],
    )
    def test_phase_limit(self, configured, profile_kw, expected) -> None:
        assert phase_limit_amps(configured, profile_kw) == expected

    @pytest.mark.parametrize(
        ("configured", "profile_value", "expected"),
        [
            ("auto", False, False),
            ("auto", "False", False),
            ("auto", True, True),
            # Like hems_agent: without the setting the meter measures the chargers.
            ("auto", None, True),
            (None, False, False),
            ("yes", False, True),
            ("no", True, False),
        ],
    )
    def test_chargers_in_grid_meter(self, configured, profile_value, expected) -> None:
        assert chargers_in_grid_meter(configured, profile_value) is expected

    @pytest.mark.parametrize(("min_kw", "expected"), [(5.0, 2500.0), (None, 1000.0), (0, 1000.0), ("x", 1000.0)])
    def test_charging_threshold(self, min_kw, expected) -> None:
        assert charging_threshold_w(min_kw) == expected

    @pytest.mark.parametrize(
        ("configured", "hems", "profile", "expected"),
        [(40, 42.6, 35.0, 40.0), (0, 42.6, 35.0, 42.6), (0, None, 35.0, 35.0), (0, None, None, None)],
    )
    def test_charge_energy(self, configured, hems, profile, expected) -> None:
        assert charge_energy_kwh(configured, hems, profile) == expected

    def test_estimated_end(self) -> None:
        now = datetime(2026, 12, 12, 1, 0, tzinfo=UTC)
        # 35 kWh a charge, 25 kWh taken, 5 kW: two hours left
        assert estimated_end(now, 5000, 25.0, 35.0) == now + timedelta(hours=2)
        # more than a charge taken: now
        assert estimated_end(now, 5000, 40.0, 35.0) == now
        assert estimated_end(now, 0, 25.0, 35.0) is None
        assert estimated_end(now, 5000, 25.0, None) is None


class TestCoordinator:
    @pytest.fixture
    def coordinator(self, hass):
        api = MagicMock()
        api.async_get_ev_chargers = AsyncMock(
            return_value={"chargers": dict(CHARGERS), "controllers": dict(CONTROLLERS)}
        )
        api.async_query_last_batch = AsyncMock(return_value={"grid_max_power_kw": 16.0})
        api.async_get_charging_sessions = AsyncMock(return_value={})
        return SolarCubeEvCoordinator(hass, api, dict(ENTRY_DATA))

    async def test_a_charging_charger_gets_its_session(self, coordinator) -> None:
        since = datetime(2026, 12, 11, 17, 15, tzinfo=UTC)
        coordinator.api.async_query_last_batch = AsyncMock(
            return_value={
                "grid_max_power_kw": 16.0,
                "cfg.flex_advice.ev.daily_kwh": 35.0,
                "cfg.flex_advice.ev.min_power_kw": 5.0,
            }
        )
        coordinator.api.async_get_charging_sessions = AsyncMock(
            return_value={"evcs1": {"since": since, "charged_kwh": 10.0}}
        )
        data = await coordinator._async_fetch()
        kwargs = coordinator.api.async_get_charging_sessions.call_args.kwargs
        # evcs1 charges, evcs0 is idle; half of the 5 kW minimum
        assert (kwargs["chargers"], kwargs["threshold_w"]) == (["evcs1"], 2500.0)
        assert data["charge_energy_kwh"] == 35.0
        session = data["sessions"]["evcs1"]
        assert session["since"] == since
        assert session["charged_kwh"] == pytest.approx(10.0, abs=0.01)
        assert session["estimated_end"] is not None
        assert set(data["sessions"]) == {"evcs1"}

    async def test_sessions_are_read_every_few_minutes(self, coordinator) -> None:
        coordinator.api.async_get_charging_sessions = AsyncMock(
            return_value={"evcs1": {"since": None, "charged_kwh": 1.0}}
        )
        await coordinator._async_fetch()
        await coordinator._async_fetch()
        assert coordinator.api.async_get_charging_sessions.await_count == 1

    async def test_the_chargers_energy_total_never_falls(self, coordinator) -> None:
        data = await coordinator._async_fetch()
        assert data[EV_ENERGY_TOTAL_KEY] == 202752 + 169842
        # One charger missing for a while (an OpenEMS restart): the total is held
        coordinator.api.async_get_ev_chargers = AsyncMock(
            return_value={"chargers": {"evcs0": dict(CHARGERS["evcs0"])}, "controllers": {}}
        )
        data = await coordinator._async_fetch()
        assert data[EV_ENERGY_TOTAL_KEY] == 202752 + 169842
        # Back, and charged on: only the rise counts
        both = {charger: dict(fields) for charger, fields in CHARGERS.items()}
        both["evcs1"]["ActiveProductionEnergy"] += 500
        coordinator.api.async_get_ev_chargers = AsyncMock(
            return_value={"chargers": both, "controllers": {}}
        )
        data = await coordinator._async_fetch()
        assert data[EV_ENERGY_TOTAL_KEY] == 202752 + 169842 + 500

    async def test_data_and_phase_limit(self, coordinator) -> None:
        data = await coordinator._async_fetch()
        assert set(data["chargers"]) == {"evcs0", "evcs1"}
        assert data["phase_limit_a"] == 23.2
        assert coordinator.update_interval == EV_UPDATE_INTERVAL
        assert data["chargers_in_grid_meter"] is True
        kwargs = coordinator.api.async_query_last_batch.call_args_list[0].kwargs
        assert (kwargs["bucket"], kwargs["measurement"]) == ("profile", "device_profile")
        assert "cfg.flex_advice.ev.in_grid_meter" in kwargs["fields"]

    async def test_chargers_outside_the_grid_meter_from_the_profile(self, coordinator) -> None:
        coordinator.api.async_query_last_batch = AsyncMock(
            return_value={"grid_max_power_kw": 16.0, "cfg.flex_advice.ev.in_grid_meter": False}
        )
        assert (await coordinator._async_fetch())["chargers_in_grid_meter"] is False

    async def test_the_profile_is_read_rarely(self, coordinator) -> None:
        await coordinator._async_fetch()
        await coordinator._async_fetch()
        profile_reads = [
            call
            for call in coordinator.api.async_query_last_batch.call_args_list
            if call.kwargs["bucket"] == "profile"
        ]
        assert len(profile_reads) == 1

    async def test_a_missing_profile_bucket_is_tolerated(self, coordinator) -> None:
        coordinator.api.async_query_last_batch = AsyncMock(
            side_effect=SolarCubeApiRequestError("bucket not found")
        )
        data = await coordinator._async_fetch()
        assert data["phase_limit_a"] is None

    async def test_a_configured_limit_wins(self, coordinator) -> None:
        coordinator.entry_data[CONF_EV_PHASE_LIMIT_A] = 32
        assert (await coordinator._async_fetch())["phase_limit_a"] == 32.0

    async def test_no_chargers_polls_rarely(self, coordinator) -> None:
        coordinator.api.async_get_ev_chargers = AsyncMock(
            return_value={"chargers": {}, "controllers": {}}
        )
        await coordinator._async_fetch()
        assert coordinator.update_interval == EV_IDLE_UPDATE_INTERVAL
        assert timedelta(minutes=1) < EV_IDLE_UPDATE_INTERVAL


class TestEntities:
    async def _setup(self, hass, chargers_mock: AsyncMock) -> MockConfigEntry:
        with patch("custom_components.solar_cube.SolarCubeApi", autospec=True) as api_cls:
            api = api_cls.return_value
            api.async_query_last_batch = AsyncMock(return_value={"grid_max_power_kw": 16.0})
            api.async_get_forecast = AsyncMock(return_value=[])
            api.async_get_optimal_actions = AsyncMock(return_value=[])
            api.async_get_load_advice = AsyncMock(return_value={})
            api.async_get_ev_chargers = chargers_mock
            api.async_get_hvac_devices = AsyncMock(
                return_value={"devices": {}, "controllers": {}}
            )
            api.async_get_charging_sessions = AsyncMock(return_value={})
            api.close = MagicMock()
            entry = MockConfigEntry(
                domain=DOMAIN, unique_id=DOMAIN, title="Solar Cube", data=ENTRY_DATA
            )
            entry.add_to_hass(hass)
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
        return entry

    async def test_each_charger_gets_its_entities(self, hass) -> None:
        await self._setup(
            hass,
            AsyncMock(return_value={"chargers": dict(CHARGERS), "controllers": dict(CONTROLLERS)}),
        )

        power = hass.states.get("sensor.solar_cube_charger_2_power")
        assert power.state == "10685.0"
        assert power.attributes["current_l1"] == 15.7
        assert power.attributes["solar_cube_charger"] == "evcs1"
        assert power.attributes["solar_cube_charger_number"] == 2
        assert power.attributes["solar_cube_role"] == "power"
        assert hass.states.get("sensor.solar_cube_charger_2_status").state == "charging"
        assert hass.states.get("sensor.solar_cube_charger_1_status").state == "no_vehicle"
        assert hass.states.get("sensor.solar_cube_charger_1_session_energy").state == "52.711"
        assert hass.states.get("sensor.solar_cube_charger_2_smart_charging").state == "certainly_yes"
        assert hass.states.get("sensor.solar_cube_charger_1_charge_mode").state == "manual"
        assert hass.states.get("binary_sensor.solar_cube_charger_2_vehicle_connected").state == "on"
        assert hass.states.get("binary_sensor.solar_cube_charger_1_vehicle_connected").state == "off"
        assert hass.states.get("binary_sensor.solar_cube_charger_1_problem").state == "off"
        total = hass.states.get("sensor.solar_cube_ev_energy_total")
        assert total.state == "372.594"
        assert total.attributes["state_class"] == "total_increasing"
        assert total.attributes["solar_cube_key"] == "ev_energy_total"
        limit = hass.states.get("sensor.solar_cube_ev_phase_limit")
        assert limit.state == "23.2"
        assert limit.attributes["solar_cube_key"] == "ev_phase_limit"
        assert limit.attributes["chargers_in_grid_meter"] is True

        # One device per charger, not linked through via_device (deprecated in 2026.12).
        devices = dr.async_get(hass)
        charger_device = devices.async_get_device(identifiers={(DOMAIN, f"{DOMAIN}_evcs1")})
        assert charger_device.name == "Solar Cube Charger 2"
        assert charger_device.via_device_id is None

    async def test_a_site_without_chargers_gets_no_ev_entities(self, hass) -> None:
        entry = await self._setup(
            hass, AsyncMock(return_value={"chargers": {}, "controllers": {}})
        )
        ids = [e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)]
        assert not [i for i in ids if "charger" in i or "ev_phase_limit" in i or "ev_energy_total" in i]

    async def test_a_charger_added_later_gets_entities_without_a_restart(self, hass) -> None:
        chargers = AsyncMock(
            return_value={"chargers": {"evcs0": CHARGERS["evcs0"]}, "controllers": {}}
        )
        entry = await self._setup(hass, chargers)
        assert hass.states.get("sensor.solar_cube_charger_2_power") is None

        chargers.return_value = {"chargers": dict(CHARGERS), "controllers": {}}
        coordinator = hass.data[DOMAIN]["entries"][entry.entry_id]["ev_coordinator"]
        await coordinator.async_refresh()
        await hass.async_block_till_done()

        assert hass.states.get("sensor.solar_cube_charger_2_power").state == "10685.0"
        # The site sensor was added once, with the first charger.
        assert len(hass.states.async_entity_ids("sensor")) == len(
            set(hass.states.async_entity_ids("sensor"))
        )
        assert hass.states.get("sensor.solar_cube_charger_2_smart_charging").state == "not_managed"

    async def test_a_failing_charger_query_does_not_hold_up_setup(self, hass) -> None:
        entry = await self._setup(
            hass, AsyncMock(side_effect=SolarCubeApiRequestError("timeout"))
        )
        assert entry.state.name == "LOADED"

    async def test_value_sensors_carry_their_key(self, hass) -> None:
        await self._setup(hass, AsyncMock(return_value={"chargers": {}, "controllers": {}}))
        grid = hass.states.get("sensor.solar_cube_grid_active_power")
        assert grid.attributes["solar_cube_key"] == "grid_active_power"
        assert hass.states.get("sensor.solar_cube_grid_active_power_l1") is not None
