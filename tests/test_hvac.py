"""HVAC units: query, discovery, helpers, coordinator and entities.

Fixtures use generic ids only (heat0, water0, ctrlHeat0, ...).
"""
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
    is_sg_ready,
    parse_hvac_fields,
    temperature_role,
    water_heater_signature,
)
from custom_components.solar_cube.const import (
    CONF_AGENTS_BUCKET,
    CONF_CONFIGURE_ENERGY_DASHBOARD,
    CONF_DATA_BUCKET,
    CONF_EV_PHASE_LIMIT_A,
    CONF_HVAC_HEAT_PUMP_TYPE,
    CONF_HVAC_HEATING_SYSTEM,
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
    comfort_temperature,
    communication_failed,
    controller_for,
    deci_celsius,
    fan_speed,
    heating_level,
    hvac_mode,
    hvac_number,
    hvac_state,
    sg_ready_state,
    smart_heating,
    switched_on,
    target_temperature,
    unit_power,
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

# Split units as the OpenEMS Heat.Tuya driver persists them.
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
# The heating controller of the split units (Controller.Heat.Tuya).
CONTROLLER = {
    "AdviceLevel": 2,
    "TargetOnOff": 1,
    "ComfortActive": 0,
    "NoAdvice": 0,
    "ComfortTemperature": 150,
}
# A central heating heat pump of a driver to come.
HEAT4 = {
    "FlowTemperature": 385,
    "ReturnTemperature": 320,
    "DhwTemperature": 480,
    "OutdoorTemperature": 25,
    "OnOff": 1,
    "ActivePower": 1820,
}
# A heating rod with its tank thermometer (Heat.Askoma, Heat.MyPv).
WATER0 = {
    "Temperature": 520,
    "TemperatureSetpoint": 600,
    "ActivePower": 2000,
    "TargetGridActivePower": 0,
    "TemperatureLimitReached": 0,
    "ModbusCommunicationFailed": 0,
}
# Controller.Io.HeatingElement and Controller.SolarCube.WaterHeater.
ELEMENT0 = {"Level": 2, "Status": 1, "Phase1AvgPower": 2000, "Phase2AvgPower": 2000, "Level1CumulatedTime": 3600}
RELAY0 = {"AdviceLevel": 3, "HeaterOn": 1, "NoAdvice": 0}
# Controller.Io.HeatPump.SgReady and Controller.SolarCube.HeatPump.
SG0 = {"Status": 2, "RegularStateTime": 100, "RecommendationStateTime": 50}
SG1 = {"SgReadyState": 3, "AdviceLevel": 2, "NoAdvice": 0}
# A fuel-fired boiler of a driver to come (none exists today).
BOILER0 = {"BurnerOn": 1, "BoilerTemperature": 650, "FlowTemperature": 600, "ReturnTemperature": 450}

RAW = {
    **{f"heat0/{k}": v for k, v in HEAT0.items()},
    **{f"heat1/{k}": v for k, v in HEAT1.items()},
    **{f"heat3/{k}": v for k, v in HEAT3.items()},
    # A cluster repeats its members: not a unit of its own.
    "heatCluster0/Temperature": 190,
    "heatCluster0/OnOff": 0,
    "heatCluster0/TargetTemperature": 210,
    **{f"ctrlHeat0/{k}": v for k, v in CONTROLLER.items()},
    # Matched by the query, but none of these is a unit or a heating controller.
    "meter0/ActivePower": -65,
    "meter1/AmbientTemperature": 120,
    "ess0/ActivePower": 99,
    "ctrlSolarCubeEvCharging0/AdviceLevel": 3,
    "thermometer0/Temperature": 215,
    "evcs0/Temperature": 300,
    "evcs0/ActivePower": 0,
    "ctrlLimiter0/Status": 1,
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
        ("component", "fields", "expected"),
        [
            ("heat0", HEAT0, True),
            ("ac7", {"Temperature": 1, "OnOff": 1}, True),
            ("hp0", HEAT4, True),
            ("hp1", {"SupplyTemperature": 1}, True),
            ("hp2", {"BrineInTemperature": 1}, True),
            ("hp3", {"HotWaterTemperature": 1}, True),
            ("water0", WATER0, True),
            ("ctrlElement0", ELEMENT0, True),
            ("ctrlWater0", RELAY0, True),
            ("ctrlSg0", SG0, True),
            ("ctrlSg1", SG1, True),
            ("boiler0", BOILER0, True),
            ("ctrlBoiler0", {"BoilerOn": 0}, True),
            # A thermometer, a charger or a PV meter with a temperature: no unit.
            ("thermometer0", {"Temperature": 1}, False),
            ("evcs0", {"Temperature": 1, "ActivePower": 1}, False),
            ("meter1", {"AmbientTemperature": 1}, False),
            ("other0", {"ReturnTemperature": 1}, False),
            # Controls without a room temperature, a controller with a plain Status.
            ("relay0", {"OnOff": 1}, False),
            ("ctrlLimiter0", {"Status": 1}, False),
            ("heatCluster2", HEAT0, False),
            ("acCLUSTER1", {"Temperature": 1, "OnOff": 1}, False),
        ],
    )
    def test_signature(self, component, fields, expected) -> None:
        assert is_hvac_device(component, fields) is expected

    @pytest.mark.parametrize(
        ("channel", "role"),
        [
            ("FlowTemperature", "flow"),
            ("SupplyTemperature", "flow"),
            ("HeatingForwardTemperature", "flow"),
            ("ReturnTemperature", "return"),
            ("ReturnFlowTemperature", "return"),
            ("DhwTemperature", "dhw"),
            ("DomesticHotWaterTemperature", "dhw"),
            ("OutdoorTemperature", "outdoor"),
            ("OutsideTemperature", "outdoor"),
            ("BrineInTemperature", "brine_in"),
            ("SourceInletTemperature", "brine_in"),
            ("BrineOutTemperature", "brine_out"),
            ("SourceOutletTemperature", "brine_out"),
            ("Temperature", None),
            ("TargetTemperature", None),
            ("ComfortTemperature", None),
            ("FlowRate", None),
        ],
    )
    def test_temperature_roles(self, channel, role) -> None:
        assert temperature_role(channel) == role

    def test_water_heater_signatures(self) -> None:
        assert water_heater_signature(WATER0) == "element"
        assert water_heater_signature(ELEMENT0) == "relay_element"
        assert water_heater_signature(RELAY0) == "relay"
        assert water_heater_signature(HEAT0) is None
        assert is_sg_ready(SG0) and is_sg_ready(SG1)
        assert not is_sg_ready(ELEMENT0)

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
        assert "^([^\\/]+\\/(Temperature|TargetTemperature|OnOff|Mode|FanSpeed|" in flux
        assert "|HeaterOn|TargetOnOff|ComfortActive|ComfortTemperature" in flux
        assert "|[A-Za-z]*(Flow|Supply|Forward|Return|Dhw|HotWater|" in flux
        assert "|ctrl[^\\/]*\\/Status)$/" in flux
        assert flux.rstrip().endswith("|> last()")
        assert set(result["devices"]) == {"heat0", "heat1", "heat3"}

    async def test_a_site_without_units_gets_empty_dicts(self, api: SolarCubeApi) -> None:
        with patch.object(api, "_async_query", AsyncMock(return_value=[])):
            assert await api.async_get_hvac_devices(bucket="db") == {
                "devices": {},
                "controllers": {},
            }


SPLIT = {"kind": "heat_pump", "type": "split"}
CENTRAL = {"kind": "heat_pump", "type": "air_water"}
WATER = {"kind": "water_heater", "type": "electric"}


class TestHelpers:
    def test_number_from_the_ids_digits(self) -> None:
        assert hvac_number("heat0") == 1
        assert hvac_number("ac12") == 13
        assert hvac_number("boiler") == 0

    def test_temperatures_are_in_tenths(self) -> None:
        assert deci_celsius(205) == 20.5
        assert deci_celsius(None) is None
        assert target_temperature(WATER0) == 60.0
        assert target_temperature(HEAT0) == 22.0

    @pytest.mark.parametrize(
        ("fields", "info", "state"),
        [
            (HEAT0, SPLIT, "heating"),
            (HEAT1, SPLIT, "off"),
            (HEAT2, SPLIT, "no_connection"),
            (HEAT3, SPLIT, "cooling"),
            ({"OnOff": 1, "Mode": 2}, SPLIT, "auto"),
            ({"OnOff": 1, "Mode": 3}, SPLIT, "drying"),
            ({"OnOff": 1, "Mode": 4}, SPLIT, "fan"),
            ({"OnOff": 1, "Mode": -1}, SPLIT, "on"),
            ({"Temperature": 200}, SPLIT, None),
            # A central heating heat pump switched on heats.
            (HEAT4, CENTRAL, "heating"),
            # SG Ready: lock is off, normal runs by itself, the others heat.
            ({**SG0, "Status": 0}, CENTRAL, "off"),
            ({**SG0, "Status": 1}, CENTRAL, "on"),
            (SG0, CENTRAL, "heating"),
            (SG1, CENTRAL, "heating"),
            # Water heaters.
            (WATER0, WATER, "heating"),
            ({**WATER0, "ActivePower": 0}, WATER, "standby"),
            ({**WATER0, "ActivePower": 0, "TemperatureLimitReached": 1}, WATER, "target_reached"),
            ({**WATER0, "ModbusCommunicationFailed": 1}, WATER, "no_connection"),
            (ELEMENT0, WATER, "heating"),
            ({**ELEMENT0, "Level": 0, "Status": 4}, WATER, "target_reached"),
            ({**ELEMENT0, "Level": 0, "Status": 0}, WATER, "off"),
            ({**ELEMENT0, "Status": 5}, WATER, "no_connection"),
            (RELAY0, WATER, "heating"),
            ({**RELAY0, "HeaterOn": 0}, WATER, "off"),
        ],
    )
    def test_state(self, fields, info, state) -> None:
        assert hvac_state(fields, info) == state
        assert state is None or state in STATES

    def test_mode_fan_switch_level_and_power(self) -> None:
        assert hvac_mode(HEAT0) == "heat"
        assert hvac_mode(HEAT2) is None
        assert fan_speed(HEAT3) == "high"
        assert fan_speed(HEAT0) is None
        assert switched_on(HEAT0) is True
        assert switched_on(RELAY0) is True
        assert switched_on({}) is None
        assert heating_level(ELEMENT0) == 2
        assert unit_power(ELEMENT0) == 4000.0
        assert unit_power(WATER0) == 2000.0
        assert unit_power({}) is None

    @pytest.mark.parametrize(
        ("fields", "state"),
        [
            (SG1, "recommended"),
            ({"SgReadyState": 1}, "lock"),
            ({"SgReadyState": 4}, "forced"),
            ({"SgReadyState": -1}, None),
            (SG0, "recommended"),
            ({**SG0, "Status": 0}, "lock"),
            ({**SG0, "Status": 3}, "forced"),
            (HEAT0, None),
        ],
    )
    def test_sg_ready(self, fields, state) -> None:
        assert sg_ready_state(fields) == state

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

    def test_the_controller_of_a_unit(self) -> None:
        controllers = {"ctrlHeat1": {"TargetOnOff": 0}, "ctrlHeat0": CONTROLLER}
        assert controller_for(HEAT0, SPLIT, controllers) is CONTROLLER
        # A Solar Cube SG Ready or water heater controller drives itself.
        assert controller_for(SG1, CENTRAL, controllers) is SG1
        assert controller_for(RELAY0, WATER, controllers) is RELAY0
        # The OpenEMS SG Ready controller and a heating rod: not Solar Cube's.
        assert controller_for(SG0, CENTRAL, controllers) is None
        assert controller_for(WATER0, WATER, controllers) is None
        assert controller_for(HEAT0, SPLIT, {}) is None

    @pytest.mark.parametrize(
        ("controller", "info", "expected"),
        [
            (CONTROLLER, {}, (15.0, True)),
            ({**CONTROLLER, "ComfortTemperature": 185}, {}, (18.5, True)),
            # 0 switches the comfort floor off.
            ({**CONTROLLER, "ComfortTemperature": 0}, {}, (None, False)),
            # An older OpenEMS without the channel: the profile's value in °C.
            ({"TargetOnOff": 1}, {"profile_comfort_temperature": 17}, (17.0, True)),
            ({"TargetOnOff": 1}, {"profile_comfort_temperature": 0}, (None, False)),
            ({"TargetOnOff": 1}, {}, (None, None)),
            # Not a heating controller of room units.
            (SG1, {"profile_comfort_temperature": 17}, (None, None)),
            (None, {"profile_comfort_temperature": 17}, (None, None)),
        ],
    )
    def test_comfort_temperature(self, controller, info, expected) -> None:
        assert comfort_temperature(controller, info) == expected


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
        assert data["units"]["heat0"]["type"] == "split"
        assert data["phase_limit_a"] == 23.2
        assert coordinator.update_interval == HVAC_UPDATE_INTERVAL
        kwargs = coordinator.api.async_query_last_batch.call_args.kwargs
        assert (kwargs["bucket"], kwargs["measurement"]) == ("profile", "device_profile")
        for field in (
            "cfg.flex_advice.profile.heat_pump_type",
            "cfg.flex_advice.profile.heating_system",
            "cfg.flex_advice.profile.water_heating",
            "cfg.flex_advice.heating.comfort_temperature",
        ):
            assert field in kwargs["fields"]

    async def test_the_profile_and_the_options_label_but_add_nothing(self, coordinator) -> None:
        coordinator.api.async_query_last_batch = AsyncMock(
            return_value={
                "cfg.flex_advice.profile.heating_system": "furnace",
                "cfg.flex_advice.profile.water_heating": "electric_boiler",
                "cfg.flex_advice.profile.heat_pump_type": "ground_water",
                "cfg.flex_advice.heating.comfort_temperature": 17,
            }
        )
        data = await coordinator._async_fetch()
        # A boiler and a cylinder in the profile, none in OpenEMS: no unit for them.
        assert list(data["units"]) == ["heat0"]
        # The split's channels win over the profile's type.
        assert data["units"]["heat0"]["type"] == "split"
        assert data["units"]["heat0"]["profile_comfort_temperature"] == 17

        coordinator.entry_data[CONF_HVAC_HEAT_PUMP_TYPE] = "air_water"
        data = await coordinator._async_fetch()
        assert data["units"]["heat0"]["type"] == "air_water"
        assert data["units"]["heat0"]["source"] == "option"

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
        data = await coordinator._async_fetch()
        assert data["phase_limit_a"] is None
        assert data["units"]["heat0"]["source"] == "channels"

    async def test_no_units_polls_rarely(self, coordinator) -> None:
        coordinator.api.async_get_hvac_devices = AsyncMock(
            return_value={"devices": {}, "controllers": {}}
        )
        data = await coordinator._async_fetch()
        assert data["units"] == {}
        assert data["phase_limit_a"] is None
        assert coordinator.update_interval == HVAC_IDLE_UPDATE_INTERVAL

    async def test_a_boiler_alone_is_the_main_source(self, coordinator) -> None:
        coordinator.api.async_get_hvac_devices = AsyncMock(
            return_value={"devices": {"boiler0": BOILER0}, "controllers": {}}
        )
        coordinator.api.async_query_last_batch = AsyncMock(
            return_value={"cfg.flex_advice.profile.heating_system": "coal"}
        )
        data = await coordinator._async_fetch()
        assert data["units"]["boiler0"] == {
            "kind": "boiler",
            "type": "coal",
            "source": "profile",
            "role": "main",
            "heats_water": False,
            "heated_by_heat_pump": False,
        }
        assert coordinator.update_interval == HVAC_UPDATE_INTERVAL


def unit_data(*units: str, controllers: dict | None = None) -> dict:
    fields = {
        "heat0": HEAT0,
        "heat1": HEAT1,
        "heat2": HEAT2,
        "heat3": HEAT3,
        "heat4": HEAT4,
        "water0": WATER0,
        "ctrlElement0": ELEMENT0,
        "ctrlSg1": SG1,
        "boiler0": BOILER0,
    }
    return {
        "devices": {unit: dict(fields[unit]) for unit in units},
        "controllers": {"ctrlHeat0": dict(CONTROLLER)} if controllers is None else controllers,
    }


class TestEntities:
    async def _setup(
        self,
        hass,
        hvac_mock: AsyncMock,
        advice: dict | None = None,
        profile: dict | None = None,
        options: dict | None = None,
    ) -> MockConfigEntry:
        with patch("custom_components.solar_cube.SolarCubeApi", autospec=True) as api_cls:
            api = api_cls.return_value
            api.async_query_last_batch = AsyncMock(
                return_value={"grid_max_power_kw": 16.0, **(profile or {})}
            )
            api.async_get_forecast = AsyncMock(return_value=[])
            api.async_get_optimal_actions = AsyncMock(return_value=[])
            api.async_get_load_advice = AsyncMock(return_value=advice or {})
            api.async_get_ev_chargers = AsyncMock(return_value={"chargers": {}, "controllers": {}})
            api.async_get_charging_sessions = AsyncMock(return_value={})
            api.async_get_hvac_devices = hvac_mock
            api.close = MagicMock()
            entry = MockConfigEntry(
                domain=DOMAIN,
                unique_id=DOMAIN,
                title="Solar Cube",
                data=ENTRY_DATA,
                options=options or {},
            )
            entry.add_to_hass(hass)
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
        return entry

    def _ids(self, hass, entry) -> set[str]:
        words = ("air_conditioner", "heat_pump", "water_heater", "boiler", "grid_phase_limit")
        return {
            e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
            if any(word in e.entity_id for word in words)
        }

    def _coordinator(self, hass, entry):
        return hass.data[DOMAIN]["entries"][entry.entry_id]["hvac_coordinator"]

    async def test_each_split_unit_gets_its_entities(self, hass) -> None:
        await self._setup(hass, AsyncMock(return_value=unit_data("heat0", "heat1", "heat3")))

        room = hass.states.get("sensor.solar_cube_air_conditioner_1_room_temperature")
        assert room.state == "20.5"
        assert room.attributes["unit_of_measurement"] == "°C"
        assert room.attributes["device_class"] == SensorDeviceClass.TEMPERATURE
        assert room.attributes["state_class"] == SensorStateClass.MEASUREMENT
        assert room.attributes["solar_cube_hvac"] == "heat0"
        assert room.attributes["solar_cube_hvac_number"] == 1
        assert room.attributes["solar_cube_hvac_kind"] == "heat_pump"
        assert room.attributes["solar_cube_role"] == "room_temperature"
        target = hass.states.get("sensor.solar_cube_air_conditioner_1_target_temperature")
        assert target.state == "22.0"
        assert target.attributes["state_class"] == SensorStateClass.MEASUREMENT

        state = hass.states.get("sensor.solar_cube_air_conditioner_1_state")
        assert state.state == "heating"
        assert state.attributes["device_class"] == SensorDeviceClass.ENUM
        assert state.attributes["options"] == list(STATES)
        assert hass.states.get("sensor.solar_cube_air_conditioner_2_state").state == "off"
        assert hass.states.get("sensor.solar_cube_air_conditioner_4_state").state == "cooling"
        assert hass.states.get("sensor.solar_cube_air_conditioner_1_mode").state == "heat"
        assert hass.states.get("sensor.solar_cube_air_conditioner_4_fan_speed").state == "high"
        assert hass.states.get("sensor.solar_cube_air_conditioner_1_type").state == "split"

        power = hass.states.get("sensor.solar_cube_air_conditioner_4_power")
        assert power.state == "1450.0"
        assert power.attributes["state_class"] == SensorStateClass.MEASUREMENT

        smart = hass.states.get("sensor.solar_cube_air_conditioner_1_smart_heating")
        assert smart.state == "rather_yes"
        assert smart.attributes["advice_level"] == 2
        assert smart.attributes["target_on"] is True
        assert smart.attributes["comfort_active"] is False

        comfort = hass.states.get("sensor.solar_cube_air_conditioner_1_comfort_temperature")
        assert comfort.state == "15.0"
        assert comfort.attributes["comfort_floor"] == "on"
        assert comfort.attributes["device_class"] == SensorDeviceClass.TEMPERATURE

        assert hass.states.get("binary_sensor.solar_cube_air_conditioner_1_switched_on").state == "on"
        assert hass.states.get("binary_sensor.solar_cube_air_conditioner_2_switched_on").state == "off"
        assert hass.states.get("binary_sensor.solar_cube_air_conditioner_1_problem").state == "off"

        limit = hass.states.get("sensor.solar_cube_grid_phase_limit")
        assert limit.state == "23.2"
        assert limit.attributes["solar_cube_key"] == "grid_phase_limit"

        # One device per unit, not linked through via_device (deprecated in 2026.12).
        device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{DOMAIN}_heat3")})
        assert device.name == "Solar Cube Air Conditioner 4"
        assert device.via_device_id is None
        unique_ids = {
            e.unique_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN
        }
        assert f"{DOMAIN}_heat0_room_temperature" in unique_ids
        assert f"{DOMAIN}_heat0_on_off" in unique_ids

    async def test_the_comfort_floor_switched_off(self, hass) -> None:
        controllers = {"ctrlHeat0": {**CONTROLLER, "ComfortTemperature": 0}}
        await self._setup(hass, AsyncMock(return_value=unit_data("heat0", controllers=controllers)))
        comfort = hass.states.get("sensor.solar_cube_air_conditioner_1_comfort_temperature")
        assert comfort.state == "unknown"
        assert comfort.attributes["comfort_floor"] == "off"

    async def test_the_comfort_temperature_from_the_profile(self, hass) -> None:
        controllers = {"ctrlHeat0": {"AdviceLevel": 1, "TargetOnOff": 0}}
        await self._setup(
            hass,
            AsyncMock(return_value=unit_data("heat0", controllers=controllers)),
            profile={"cfg.flex_advice.heating.comfort_temperature": 17},
        )
        comfort = hass.states.get("sensor.solar_cube_air_conditioner_1_comfort_temperature")
        assert comfort.state == "17.0"

    async def test_a_bivalent_house_has_three_devices(self, hass) -> None:
        """Air-to-water heat pump, a cylinder with a heating rod, a gas boiler as backup."""
        await self._setup(
            hass,
            AsyncMock(return_value=unit_data("heat4", "water0", "boiler0", controllers={})),
            profile={
                "cfg.flex_advice.profile.heating_system": "gas",
                "cfg.flex_advice.profile.water_heating": "electric_boiler",
            },
        )
        heat_pump = hass.states.get("sensor.solar_cube_heat_pump_5_type")
        assert heat_pump.state == "air_water"
        assert heat_pump.attributes["role"] == "main"
        assert hass.states.get("sensor.solar_cube_heat_pump_5_flow_temperature").state == "38.5"
        assert hass.states.get("sensor.solar_cube_heat_pump_5_hot_water_temperature").state == "48.0"
        assert hass.states.get("sensor.solar_cube_heat_pump_5_outdoor_temperature").state == "2.5"
        assert hass.states.get("sensor.solar_cube_heat_pump_5_return_temperature").state == "32.0"
        assert hass.states.get("sensor.solar_cube_heat_pump_5_state").state == "heating"
        assert hass.states.get("sensor.solar_cube_heat_pump_5_heating_role").state == "main"

        assert hass.states.get("sensor.solar_cube_water_heater_1_tank_temperature").state == "52.0"
        assert hass.states.get("sensor.solar_cube_water_heater_1_target_temperature").state == "60.0"
        assert hass.states.get("sensor.solar_cube_water_heater_1_state").state == "heating"
        assert hass.states.get("sensor.solar_cube_water_heater_1_power").state == "2000.0"
        assert hass.states.get("sensor.solar_cube_water_heater_1_heat_source").state == "electric"

        fuel = hass.states.get("sensor.solar_cube_boiler_1_fuel")
        assert fuel.state == "gas"
        assert fuel.attributes["solar_cube_hvac_kind"] == "boiler"
        assert hass.states.get("sensor.solar_cube_boiler_1_heating_role").state == "backup"
        assert hass.states.get("sensor.solar_cube_boiler_1_boiler_temperature").state == "65.0"
        assert hass.states.get("sensor.solar_cube_boiler_1_flow_temperature").state == "60.0"
        assert hass.states.get("sensor.solar_cube_boiler_1_state").state == "heating"
        assert hass.states.get("binary_sensor.solar_cube_boiler_1_burner").state == "on"

        devices = dr.async_get(hass)
        boiler = devices.async_get_device(identifiers={(DOMAIN, f"{DOMAIN}_boiler0")})
        assert boiler.name == "Solar Cube Boiler 1"
        assert boiler.via_device_id is None
        water = devices.async_get_device(identifiers={(DOMAIN, f"{DOMAIN}_water0")})
        assert water.name == "Solar Cube Water Heater 1"

    async def test_the_profile_alone_adds_no_device(self, hass) -> None:
        """A cylinder and a gas boiler in the profile, only the heat pump in OpenEMS."""
        entry = await self._setup(
            hass,
            AsyncMock(return_value=unit_data("heat4", controllers={})),
            profile={
                "cfg.flex_advice.profile.heating_system": "gas",
                "cfg.flex_advice.profile.water_heating": "heat_pump_dhw",
            },
        )
        assert not [i for i in self._ids(hass, entry) if "water_heater" in i or "boiler" in i]
        heat_pump = hass.states.get("sensor.solar_cube_heat_pump_5_type")
        # Labels only: it heats the profile's cylinder; no boiler, so no role.
        assert heat_pump.attributes["heats_water"] is True
        assert heat_pump.attributes["role"] is None

    async def test_relay_heating_element_and_sg_ready(self, hass) -> None:
        await self._setup(hass, AsyncMock(return_value=unit_data("ctrlElement0", "ctrlSg1", controllers={})))
        assert hass.states.get("sensor.solar_cube_water_heater_1_heating_level").state == "2"
        assert hass.states.get("sensor.solar_cube_water_heater_1_power").state == "4000.0"
        assert hass.states.get("sensor.solar_cube_water_heater_1_state").state == "heating"
        assert hass.states.get("binary_sensor.solar_cube_water_heater_1_problem").state == "off"
        assert hass.states.get("sensor.solar_cube_heat_pump_2_sg_ready").state == "recommended"
        assert hass.states.get("sensor.solar_cube_heat_pump_2_type").state == "generic"
        assert hass.states.get("sensor.solar_cube_heat_pump_2_smart_heating").state == "rather_yes"

    async def test_the_options_override(self, hass) -> None:
        await self._setup(
            hass,
            AsyncMock(return_value=unit_data("heat0", "boiler0")),
            profile={"cfg.flex_advice.profile.heating_system": "furnace"},
            options={CONF_HVAC_HEAT_PUMP_TYPE: "ground_water", CONF_HVAC_HEATING_SYSTEM: "oil"},
        )
        assert hass.states.get("sensor.solar_cube_heat_pump_1_type").state == "ground_water"
        assert hass.states.get("sensor.solar_cube_boiler_1_fuel").state == "oil"

    async def test_a_channel_the_unit_does_not_report_gets_no_entity(self, hass) -> None:
        entry = await self._setup(hass, AsyncMock(return_value=unit_data("heat0")))
        ids = self._ids(hass, entry)
        assert "sensor.solar_cube_air_conditioner_1_room_temperature" in ids
        assert "sensor.solar_cube_air_conditioner_1_fan_speed" not in ids
        assert "sensor.solar_cube_air_conditioner_1_power" not in ids
        assert "sensor.solar_cube_air_conditioner_1_flow_temperature" not in ids
        assert "sensor.solar_cube_air_conditioner_1_sg_ready" not in ids

    async def test_a_channel_reported_later_gets_its_entity(self, hass) -> None:
        hvac = AsyncMock(return_value=unit_data("heat0"))
        entry = await self._setup(hass, hvac)
        hvac.return_value = {
            "devices": {"heat0": {**HEAT0, "FanSpeed": 0}},
            "controllers": {},
        }
        await self._coordinator(hass, entry).async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get("sensor.solar_cube_air_conditioner_1_fan_speed").state == "auto"
        assert hass.states.get("sensor.solar_cube_air_conditioner_1_smart_heating").state == "not_managed"

    async def test_a_unit_added_later_gets_entities_without_a_restart(self, hass) -> None:
        hvac = AsyncMock(return_value=unit_data("heat0"))
        entry = await self._setup(hass, hvac)
        assert hass.states.get("sensor.solar_cube_air_conditioner_2_state") is None

        hvac.return_value = unit_data("heat0", "heat1")
        await self._coordinator(hass, entry).async_refresh()
        await hass.async_block_till_done()

        assert hass.states.get("sensor.solar_cube_air_conditioner_2_state").state == "off"
        # The site sensor was added once, with the first unit.
        assert len([i for i in self._ids(hass, entry) if "grid_phase_limit" in i]) == 1

    async def test_a_unit_out_of_reach_shows_it(self, hass) -> None:
        hvac = AsyncMock(return_value=unit_data("heat0"))
        entry = await self._setup(hass, hvac)
        # The driver stops writing the temperatures; only the failure is left.
        hvac.return_value = {"devices": {"heat0": dict(HEAT2)}, "controllers": {}}
        await self._coordinator(hass, entry).async_refresh()
        await hass.async_block_till_done()

        assert hvac.call_args.kwargs["known"] == ["heat0"]
        assert hass.states.get("sensor.solar_cube_air_conditioner_1_state").state == "no_connection"
        assert hass.states.get("binary_sensor.solar_cube_air_conditioner_1_problem").state == "on"
        assert hass.states.get("sensor.solar_cube_air_conditioner_1_room_temperature").state == "unknown"

    async def test_a_site_without_units_gets_no_hvac_entities(self, hass) -> None:
        entry = await self._setup(hass, AsyncMock(return_value={"devices": {}, "controllers": {}}))
        assert self._ids(hass, entry) == set()

    async def test_a_failing_query_does_not_hold_up_setup(self, hass) -> None:
        entry = await self._setup(hass, AsyncMock(side_effect=SolarCubeApiRequestError("timeout")))
        assert entry.state.name == "LOADED"
        assert self._ids(hass, entry) == set()

    @freeze_time("2026-12-01 10:05:00+00:00")
    async def test_the_advice_for_the_panel(self, hass, utc_timezone) -> None:
        """The EMS card reads the plan's heating and hot water advice by their keys."""
        start = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)

        def plan(levels):
            return [
                {"start": start + timedelta(minutes=15 * i), "level": level, "reason": reason, "cost": None}
                for i, (level, reason) in enumerate(levels)
            ]

        await self._setup(
            hass,
            AsyncMock(return_value=unit_data("heat0")),
            advice={
                "heating": plan([(1, 8), (2, 2 | 64), (2, 2), (3, 1), (0, 32 | 2048)]),
                "water_heating": plan([(0, 8), (0, 8), (3, 1), (3, 1), (1, 0)]),
            },
        )
        advice = hass.states.get("sensor.solar_cube_heating_advice")
        assert advice.state == "rather_yes"
        assert advice.attributes["solar_cube_key"] == "heating_advice"
        assert advice.attributes["level"] == 2
        assert advice.attributes["reasons"] == ["cheap"]
        assert advice.attributes["level_since"] == (start + timedelta(minutes=15)).isoformat()
        assert [run["level"] for run in advice.attributes["upcoming"]] == [2, 3, 0]
        assert advice.attributes["next_change"] == (start + timedelta(minutes=45)).isoformat()
        water = hass.states.get("sensor.solar_cube_water_heating_advice")
        assert water.attributes["solar_cube_key"] == "water_heating_advice"
        assert water.state == "certainly_yes"
        assert water.attributes["reasons"] == ["pv_surplus"]


class TestPanelFiles:
    def test_the_card_is_served(self) -> None:
        assert "solar-cube-hvac-card.js" in FRONTEND_CARDS
        source = (FRONTEND_DIR / "solar-cube-hvac-card.js").read_text(encoding="utf-8")
        assert 'customElements.define("solar-cube-hvac-card"' in source
        # It finds the devices by the attributes the entities carry.
        for attribute in ("solar_cube_hvac", "solar_cube_hvac_kind", "solar_cube_role"):
            assert attribute in source
        assert "heating_advice" in source
        assert "water_heating_advice" in source

    def test_the_dashboard_uses_the_card(self) -> None:
        text = (PACKAGED_DASHBOARDS_DIR / "hvac_solar_cube.yaml").read_text(encoding="utf-8")
        assert "type: custom:solar-cube-hvac-card" in text
