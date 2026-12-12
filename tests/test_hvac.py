"""Heat pumps and air conditioners: query, discovery, helpers, coordinator and entities."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from conftest import make_tables
from freezegun import freeze_time
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube.api import (
    SolarCubeApi,
    SolarCubeApiRequestError,
    is_hvac_device,
    parse_hvac_fields,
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
    FRONTEND_CARDS,
    FRONTEND_DIR,
    HVAC_IDLE_UPDATE_INTERVAL,
    HVAC_UPDATE_INTERVAL,
    PACKAGED_DASHBOARDS_DIR,
)
from custom_components.solar_cube.coordinator import SolarCubeHvacCoordinator
from custom_components.solar_cube.hvac import (
    SMART_HEATING_STATES,
    STATES,
    communication_failed,
    deci_celsius,
    fan_speed,
    hvac_mode,
    hvac_number,
    hvac_state,
    smart_heating,
    switched_on,
)

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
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

# The channels the OpenEMS Heat.Tuya driver persists (FanSpeed is LOW priority
# there, so it is not in InfluxDB) plus a unit that also reports a fan speed and
# a power, as other drivers may.
HEAT0 = {"Temperature": 205, "TargetTemperature": 220, "OnOff": 1, "Mode": 1, "CommunicationFailed": 0}
HEAT1 = {"Temperature": 180, "TargetTemperature": 210, "OnOff": 0, "Mode": 1, "CommunicationFailed": 0}
HEAT2 = {"CommunicationFailed": 1, "Mode": -1}
HEAT3 = {
    "Temperature": 255,
    "TargetTemperature": 230,
    "OnOff": 1,
    "Mode": 0,
    "FanSpeed": 3,
    "ActivePower": 1450,
    "CommunicationFailed": 0,
}
CONTROLLER = {"AdviceLevel": 2, "TargetOnOff": 1, "ComfortActive": 0, "NoAdvice": 0}

RAW = {
    **{f"heat0/{k}": v for k, v in HEAT0.items()},
    **{f"heat1/{k}": v for k, v in HEAT1.items()},
    **{f"heat3/{k}": v for k, v in HEAT3.items()},
    # A cluster repeats its members: not a unit of its own.
    "heatCluster0/Temperature": 190,
    "heatCluster0/OnOff": 0,
    "heatCluster0/TargetTemperature": 210,
    # The controller that follows the heating advice.
    **{f"ctrlHeat0/{k}": v for k, v in CONTROLLER.items()},
    # Matched by the query, but none of these is a unit or a heating controller.
    "meter0/ActivePower": -65,
    "ess0/ActivePower": 99,
    "ctrlSolarCubeEvCharging0/AdviceLevel": 3,
    "thermometer0/Temperature": 215,
    "evcs0/Temperature": 300,
    "evcs0/ActivePower": 0,
}


@pytest.fixture
def api() -> SolarCubeApi:
    with patch("custom_components.solar_cube.api.influxdb_client.InfluxDBClient"):
        return SolarCubeApi(url="http://influx:8086", token="tok", org="org")


class TestDiscovery:
    def test_units_are_found_by_their_channels(self) -> None:
        parsed = parse_hvac_fields(RAW)
        assert parsed == {
            "devices": {"heat0": HEAT0, "heat1": HEAT1, "heat3": HEAT3},
            "controllers": {"ctrlHeat0": CONTROLLER},
        }

    @pytest.mark.parametrize(
        ("component", "channels", "expected"),
        [
            ("heat0", {"Temperature", "TargetTemperature"}, True),
            ("ac7", {"Temperature", "OnOff"}, True),
            ("anything", {"Temperature", "OnOff", "Mode"}, True),
            # A thermometer or a charger with a temperature: no control.
            ("thermometer0", {"Temperature"}, False),
            ("evcs0", {"Temperature", "ActivePower"}, False),
            # Controls without a room temperature.
            ("relay0", {"OnOff"}, False),
            ("heatCluster2", {"Temperature", "OnOff", "TargetTemperature"}, False),
            ("acCLUSTER1", {"Temperature", "OnOff"}, False),
        ],
    )
    def test_signature(self, component, channels, expected) -> None:
        assert is_hvac_device(component, channels) is expected

    def test_any_number_of_units(self) -> None:
        raw = {f"unit{i}/{k}": v for i in range(9) for k, v in HEAT0.items()}
        assert sorted(parse_hvac_fields(raw)["devices"]) == [f"unit{i}" for i in range(9)]

    def test_a_missing_channel_is_just_missing(self) -> None:
        raw = {"heat5/Temperature": 210, "heat5/OnOff": 1}
        assert parse_hvac_fields(raw)["devices"] == {"heat5": {"Temperature": 210, "OnOff": 1}}

    def test_a_known_unit_out_of_reach_stays_a_unit(self) -> None:
        """Without an answer the driver writes no temperatures, only the failure."""
        raw = {**RAW, **{f"heat2/{k}": v for k, v in HEAT2.items()}}
        assert "heat2" not in parse_hvac_fields(raw)["devices"]
        assert parse_hvac_fields(raw, known={"heat2"})["devices"]["heat2"] == HEAT2

    async def test_one_query_finds_every_unit(self, api: SolarCubeApi) -> None:
        tables = make_tables([(field, value, None) for field, value in RAW.items()])
        with patch.object(api, "_async_query", AsyncMock(return_value=tables)) as query:
            result = await api.async_get_hvac_devices(bucket="db", known=["heat9"])

        flux = query.call_args.args[0]
        assert 'from(bucket: "db")' in flux
        assert "range(start: -10m)" in flux
        assert "^[^\\/]+\\/(Temperature|TargetTemperature|OnOff|Mode|FanSpeed|" in flux
        assert "|AdviceLevel|TargetOnOff|ComfortActive|NoAdvice)$/" in flux
        assert flux.rstrip().endswith("|> last()")
        assert set(result["devices"]) == {"heat0", "heat1", "heat3"}

    async def test_a_site_without_units_gets_empty_dicts(self, api: SolarCubeApi) -> None:
        with patch.object(api, "_async_query", AsyncMock(return_value=[])):
            assert await api.async_get_hvac_devices(bucket="db") == {
                "devices": {},
                "controllers": {},
            }


class TestHelpers:
    def test_number_from_the_ids_digits(self) -> None:
        assert hvac_number("heat0") == 1
        assert hvac_number("ac12") == 13
        assert hvac_number("livingroom") == 0

    def test_temperatures_are_in_tenths(self) -> None:
        assert deci_celsius(205) == 20.5
        assert deci_celsius(160) == 16.0
        assert deci_celsius(None) is None

    @pytest.mark.parametrize(
        ("fields", "state"),
        [
            (HEAT0, "heating"),
            (HEAT1, "off"),
            (HEAT2, "no_connection"),
            (HEAT3, "cooling"),
            ({"OnOff": 1, "Mode": 2}, "auto"),
            ({"OnOff": 1, "Mode": 3}, "drying"),
            ({"OnOff": 1, "Mode": 4}, "fan"),
            # Switched on in an unknown mode, or without a mode channel.
            ({"OnOff": 1, "Mode": -1}, "on"),
            ({"OnOff": True}, "on"),
            ({"Temperature": 200}, None),
        ],
    )
    def test_state(self, fields, state) -> None:
        assert hvac_state(fields) == state
        assert state is None or state in STATES

    def test_mode_fan_and_switch(self) -> None:
        assert hvac_mode(HEAT0) == "heat"
        assert hvac_mode(HEAT2) is None
        assert fan_speed(HEAT3) == "high"
        assert fan_speed(HEAT0) is None
        assert switched_on(HEAT0) is True
        assert switched_on(HEAT1) is False
        assert switched_on({}) is None

    def test_communication(self) -> None:
        assert communication_failed({}) is None
        assert communication_failed(HEAT0) is False
        assert communication_failed(HEAT2) is True
        assert communication_failed({"ModbusCommunicationFailed": 1}) is True

    @pytest.mark.parametrize(
        ("controller", "expected"),
        [
            (None, "not_managed"),
            ({"AdviceLevel": None, "TargetOnOff": 0}, "no_advice"),
            ({"AdviceLevel": 0, "NoAdvice": 1}, "no_advice"),
            ({"AdviceLevel": 7}, "no_advice"),
            ({"AdviceLevel": 0}, "certainly_not"),
            ({"AdviceLevel": 1, "ComfortActive": 0}, "rather_not"),
            ({"AdviceLevel": 1, "ComfortActive": 1}, "comfort"),
            (CONTROLLER, "rather_yes"),
            ({"AdviceLevel": 3}, "certainly_yes"),
        ],
    )
    def test_smart_heating_follows_the_heating_advice(self, controller, expected) -> None:
        assert smart_heating(controller) == expected
        assert expected in SMART_HEATING_STATES


class TestCoordinator:
    @pytest.fixture
    def coordinator(self, hass):
        api = MagicMock()
        api.async_get_hvac_devices = AsyncMock(
            return_value={"devices": {"heat0": HEAT0}, "controllers": {}}
        )
        api.async_query_last_batch = AsyncMock(return_value={"grid_max_power_kw": 16.0})
        return SolarCubeHvacCoordinator(hass, api, dict(ENTRY_DATA))

    async def test_data_and_phase_limit(self, coordinator) -> None:
        data = await coordinator._async_fetch()
        assert set(data["devices"]) == {"heat0"}
        assert data["phase_limit_a"] == 23.2
        assert coordinator.update_interval == HVAC_UPDATE_INTERVAL
        kwargs = coordinator.api.async_query_last_batch.call_args.kwargs
        assert (kwargs["bucket"], kwargs["measurement"]) == ("profile", "device_profile")

    async def test_found_units_are_asked_for_again(self, coordinator) -> None:
        await coordinator._async_fetch()
        await coordinator._async_fetch()
        assert coordinator.api.async_get_hvac_devices.call_args_list[0].kwargs["known"] == []
        assert coordinator.api.async_get_hvac_devices.call_args_list[1].kwargs["known"] == ["heat0"]

    async def test_the_profile_is_read_rarely(self, coordinator) -> None:
        await coordinator._async_fetch()
        await coordinator._async_fetch()
        assert coordinator.api.async_query_last_batch.await_count == 1

    async def test_a_configured_limit_wins(self, coordinator) -> None:
        coordinator.entry_data[CONF_EV_PHASE_LIMIT_A] = 32
        assert (await coordinator._async_fetch())["phase_limit_a"] == 32.0

    async def test_a_missing_profile_is_tolerated(self, coordinator) -> None:
        coordinator.api.async_query_last_batch = AsyncMock(
            side_effect=SolarCubeApiRequestError("bucket not found")
        )
        assert (await coordinator._async_fetch())["phase_limit_a"] is None

    async def test_no_units_polls_rarely(self, coordinator) -> None:
        coordinator.api.async_get_hvac_devices = AsyncMock(
            return_value={"devices": {}, "controllers": {}}
        )
        data = await coordinator._async_fetch()
        assert data["phase_limit_a"] is None
        assert coordinator.update_interval == HVAC_IDLE_UPDATE_INTERVAL
        coordinator.api.async_query_last_batch.assert_not_awaited()


def unit_data(*units: str, controllers: dict | None = None) -> dict:
    fields = {"heat0": HEAT0, "heat1": HEAT1, "heat2": HEAT2, "heat3": HEAT3}
    return {
        "devices": {unit: dict(fields[unit]) for unit in units},
        "controllers": {"ctrlHeat0": dict(CONTROLLER)} if controllers is None else controllers,
    }


class TestEntities:
    async def _setup(self, hass, hvac_mock: AsyncMock, advice: dict | None = None) -> MockConfigEntry:
        with patch("custom_components.solar_cube.SolarCubeApi", autospec=True) as api_cls:
            api = api_cls.return_value
            api.async_query_last_batch = AsyncMock(return_value={"grid_max_power_kw": 16.0})
            api.async_get_forecast = AsyncMock(return_value=[])
            api.async_get_optimal_actions = AsyncMock(return_value=[])
            api.async_get_load_advice = AsyncMock(return_value=advice or {})
            api.async_get_ev_chargers = AsyncMock(return_value={"chargers": {}, "controllers": {}})
            api.async_get_charging_sessions = AsyncMock(return_value={})
            api.async_get_hvac_devices = hvac_mock
            api.close = MagicMock()
            entry = MockConfigEntry(
                domain=DOMAIN, unique_id=DOMAIN, title="Solar Cube", data=ENTRY_DATA
            )
            entry.add_to_hass(hass)
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
        return entry

    def _ids(self, hass, entry) -> set[str]:
        return {
            e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
            if "heat_pump" in e.entity_id or "grid_phase_limit" in e.entity_id
        }

    async def test_each_unit_gets_its_entities(self, hass) -> None:
        await self._setup(hass, AsyncMock(return_value=unit_data("heat0", "heat1", "heat3")))

        room = hass.states.get("sensor.solar_cube_heat_pump_1_room_temperature")
        assert room.state == "20.5"
        assert room.attributes["unit_of_measurement"] == "°C"
        assert room.attributes["device_class"] == SensorDeviceClass.TEMPERATURE
        assert room.attributes["state_class"] == SensorStateClass.MEASUREMENT
        assert room.attributes["solar_cube_hvac"] == "heat0"
        assert room.attributes["solar_cube_hvac_number"] == 1
        assert room.attributes["solar_cube_role"] == "room_temperature"
        target = hass.states.get("sensor.solar_cube_heat_pump_1_target_temperature")
        assert target.state == "22.0"
        assert target.attributes["state_class"] == SensorStateClass.MEASUREMENT

        state = hass.states.get("sensor.solar_cube_heat_pump_1_state")
        assert state.state == "heating"
        assert state.attributes["device_class"] == SensorDeviceClass.ENUM
        assert state.attributes["options"] == list(STATES)
        assert hass.states.get("sensor.solar_cube_heat_pump_2_state").state == "off"
        assert hass.states.get("sensor.solar_cube_heat_pump_4_state").state == "cooling"
        assert hass.states.get("sensor.solar_cube_heat_pump_1_mode").state == "heat"
        assert hass.states.get("sensor.solar_cube_heat_pump_4_fan_speed").state == "high"

        power = hass.states.get("sensor.solar_cube_heat_pump_4_power")
        assert power.state == "1450.0"
        assert power.attributes["unit_of_measurement"] == "W"
        assert power.attributes["state_class"] == SensorStateClass.MEASUREMENT

        smart = hass.states.get("sensor.solar_cube_heat_pump_1_smart_heating")
        assert smart.state == "rather_yes"
        assert smart.attributes["advice_level"] == 2
        assert smart.attributes["target_on"] is True
        assert smart.attributes["comfort_active"] is False

        assert hass.states.get("binary_sensor.solar_cube_heat_pump_1_switched_on").state == "on"
        assert hass.states.get("binary_sensor.solar_cube_heat_pump_2_switched_on").state == "off"
        assert hass.states.get("binary_sensor.solar_cube_heat_pump_1_problem").state == "off"

        limit = hass.states.get("sensor.solar_cube_grid_phase_limit")
        assert limit.state == "23.2"
        assert limit.attributes["solar_cube_key"] == "grid_phase_limit"

        # One device per unit, not linked through via_device (deprecated in 2026.12).
        device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{DOMAIN}_heat3")})
        assert device.name == "Solar Cube Heat Pump 4"
        assert device.via_device_id is None
        unique_ids = {
            e.unique_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN
        }
        assert f"{DOMAIN}_heat0_room_temperature" in unique_ids
        assert f"{DOMAIN}_heat0_on_off" in unique_ids

    async def test_a_channel_the_unit_does_not_report_gets_no_entity(self, hass) -> None:
        entry = await self._setup(hass, AsyncMock(return_value=unit_data("heat0")))
        ids = self._ids(hass, entry)
        assert "sensor.solar_cube_heat_pump_1_room_temperature" in ids
        assert "sensor.solar_cube_heat_pump_1_fan_speed" not in ids
        assert "sensor.solar_cube_heat_pump_1_power" not in ids

    async def test_a_channel_reported_later_gets_its_entity(self, hass) -> None:
        hvac = AsyncMock(return_value=unit_data("heat0"))
        entry = await self._setup(hass, hvac)
        hvac.return_value = {
            "devices": {"heat0": {**HEAT0, "FanSpeed": 0}},
            "controllers": {},
        }
        coordinator = hass.data[DOMAIN]["entries"][entry.entry_id]["hvac_coordinator"]
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get("sensor.solar_cube_heat_pump_1_fan_speed").state == "auto"
        assert hass.states.get("sensor.solar_cube_heat_pump_1_smart_heating").state == "not_managed"

    async def test_a_unit_added_later_gets_entities_without_a_restart(self, hass) -> None:
        hvac = AsyncMock(return_value=unit_data("heat0"))
        entry = await self._setup(hass, hvac)
        assert hass.states.get("sensor.solar_cube_heat_pump_2_state") is None

        hvac.return_value = unit_data("heat0", "heat1")
        coordinator = hass.data[DOMAIN]["entries"][entry.entry_id]["hvac_coordinator"]
        await coordinator.async_refresh()
        await hass.async_block_till_done()

        assert hass.states.get("sensor.solar_cube_heat_pump_2_state").state == "off"
        # The site sensor was added once, with the first unit.
        assert len([i for i in self._ids(hass, entry) if "grid_phase_limit" in i]) == 1

    async def test_a_unit_out_of_reach_shows_it(self, hass) -> None:
        hvac = AsyncMock(return_value=unit_data("heat0"))
        entry = await self._setup(hass, hvac)
        # The driver stops writing the temperatures; only the failure is left.
        hvac.return_value = {"devices": {"heat0": dict(HEAT2)}, "controllers": {}}
        coordinator = hass.data[DOMAIN]["entries"][entry.entry_id]["hvac_coordinator"]
        await coordinator.async_refresh()
        await hass.async_block_till_done()

        assert hvac.call_args.kwargs["known"] == ["heat0"]
        assert hass.states.get("sensor.solar_cube_heat_pump_1_state").state == "no_connection"
        assert hass.states.get("binary_sensor.solar_cube_heat_pump_1_problem").state == "on"
        assert hass.states.get("sensor.solar_cube_heat_pump_1_room_temperature").state == "unknown"

    async def test_a_site_without_units_gets_no_hvac_entities(self, hass) -> None:
        entry = await self._setup(hass, AsyncMock(return_value={"devices": {}, "controllers": {}}))
        assert self._ids(hass, entry) == set()

    async def test_a_failing_query_does_not_hold_up_setup(self, hass) -> None:
        entry = await self._setup(hass, AsyncMock(side_effect=SolarCubeApiRequestError("timeout")))
        assert entry.state.name == "LOADED"
        assert self._ids(hass, entry) == set()

    @freeze_time("2026-12-01 10:05:00+00:00")
    async def test_the_heating_advice_for_the_panel(self, hass, utc_timezone) -> None:
        """The EMS card reads the plan's heating advice through its key."""
        start = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
        slots = [
            {"start": start + timedelta(minutes=15 * i), "level": level, "reason": reason, "cost": None}
            for i, (level, reason) in enumerate([(1, 8), (2, 2 | 64), (2, 2), (3, 1), (0, 32 | 2048)])
        ]
        await self._setup(
            hass, AsyncMock(return_value=unit_data("heat0")), advice={"heating": slots}
        )
        advice = hass.states.get("sensor.solar_cube_heating_advice")
        assert advice.state == "rather_yes"
        assert advice.attributes["solar_cube_key"] == "heating_advice"
        assert advice.attributes["level"] == 2
        assert advice.attributes["reasons"] == ["cheap"]
        assert advice.attributes["level_since"] == (start + timedelta(minutes=15)).isoformat()
        assert [run["level"] for run in advice.attributes["upcoming"]] == [2, 3, 0]
        assert advice.attributes["next_change"] == (start + timedelta(minutes=45)).isoformat()
        assert hass.states.get("binary_sensor.solar_cube_heating_recommended").state == "on"


class TestPanelFiles:
    def test_the_card_is_served(self) -> None:
        assert "solar-cube-hvac-card.js" in FRONTEND_CARDS
        source = (FRONTEND_DIR / "solar-cube-hvac-card.js").read_text(encoding="utf-8")
        assert 'customElements.define("solar-cube-hvac-card"' in source
        # It finds the units by the attributes the entities carry.
        assert "solar_cube_hvac" in source
        assert "solar_cube_role" in source
        assert "heating_advice" in source

    def test_the_dashboard_uses_the_card(self) -> None:
        text = (PACKAGED_DASHBOARDS_DIR / "hvac_solar_cube.yaml").read_text(encoding="utf-8")
        assert "type: custom:solar-cube-hvac-card" in text
