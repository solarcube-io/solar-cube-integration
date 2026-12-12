"""What the HVAC panel shows: heat pump types, water heaters, boilers and relations."""
from __future__ import annotations

import pytest

from custom_components.solar_cube.api import is_boiler
from custom_components.solar_cube.hvac import sort_key
from custom_components.solar_cube.hvac_model import (
    boiler_fuel,
    build_units,
    channel_type,
    heat_pump_type,
    profile_heat_pump_type,
    temperature_roles,
)

SPLIT = {"Temperature": 205, "TargetTemperature": 220, "OnOff": 1, "Mode": 1}
AIR_WATER = {"FlowTemperature": 385, "ReturnTemperature": 320, "OutdoorTemperature": 25}
GROUND = {"FlowTemperature": 350, "BrineInTemperature": 80, "BrineOutTemperature": 50}
ROOM_ONLY = {"Temperature": 205, "OnOff": 1}
SG_READY = {"SgReadyState": 3, "AdviceLevel": 2}
WATER = {"Temperature": 520, "TargetGridActivePower": 0, "ActivePower": 2000}


class TestHeatPumpType:
    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            (SPLIT, "split"),
            ({"Temperature": 1, "TargetTemperature": 1, "FanSpeed": 0}, "split"),
            (AIR_WATER, "air_water"),
            ({"DhwTemperature": 1}, "air_water"),
            (GROUND, "ground_water"),
            ({"SourceOutletTemperature": 1}, "ground_water"),
            # A room temperature with a switch tells nothing about the kind.
            (ROOM_ONLY, None),
            (SG_READY, None),
        ],
    )
    def test_from_the_channels(self, fields, expected) -> None:
        assert channel_type(fields) == expected

    def test_temperature_roles_take_the_first_channel_by_name(self) -> None:
        roles = temperature_roles({"SupplyTemperature": 1, "FlowTemperature": 2, "Temperature": 3})
        assert roles == {"flow": "FlowTemperature"}

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("split", "split"),
            ("air_water", "air_water"),
            ("ground_water", "ground_water"),
            ("Air-To-Water", "air_water"),
            ("brine_water", "ground_water"),
            ("", None),
            (None, None),
            ("geothermal", None),
        ],
    )
    def test_profile_values(self, value, expected) -> None:
        assert profile_heat_pump_type(value) == expected

    @pytest.mark.parametrize(
        ("option", "fields", "profile", "expected"),
        [
            # The option wins unless it is auto.
            ("ground_water", SPLIT, "air_water", ("ground_water", "option")),
            # Then the channels.
            ("auto", SPLIT, "air_water", ("split", "channels")),
            ("auto", GROUND, "split", ("ground_water", "channels")),
            # Then the profile.
            ("auto", ROOM_ONLY, "air_water", ("air_water", "profile")),
            (None, ROOM_ONLY, "ground_water", ("ground_water", "profile")),
            # Otherwise generic.
            ("auto", ROOM_ONLY, None, ("generic", "default")),
            # An SG Ready heat pump is never a split.
            ("auto", SG_READY, "split", ("generic", "default")),
            ("split", SG_READY, "air_water", ("air_water", "profile")),
        ],
    )
    def test_order(self, option, fields, profile, expected) -> None:
        assert heat_pump_type(option, fields, profile) == expected


class TestBoilerFuel:
    @pytest.mark.parametrize(
        ("option", "heating_system", "expected"),
        [
            # The onboarding's values: heat pump and electric heating are no boiler.
            ("auto", "heat_pump", (None, "profile")),
            ("auto", "electric", (None, "profile")),
            ("auto", "furnace", ("furnace", "profile")),
            ("auto", "other", ("other", "profile")),
            ("auto", None, (None, "profile")),
            # Fuels hems_agent or the CRM may name, and unknown ones.
            ("auto", "gas", ("gas", "profile")),
            ("auto", "Natural Gas", ("gas", "profile")),
            ("auto", "ekogroszek", ("coal", "profile")),
            ("auto", "pellets", ("pellet", "profile")),
            ("auto", "heating_oil", ("oil", "profile")),
            ("auto", "district_heating", ("other", "profile")),
            # The option overrides the profile.
            ("coal", "heat_pump", ("coal", "option")),
            ("none", "gas", (None, "option")),
        ],
    )
    def test_fuel(self, option, heating_system, expected) -> None:
        assert boiler_fuel(option, heating_system) == expected


class TestBoilerSignature:
    @pytest.mark.parametrize(
        ("channels", "expected"),
        [
            # A burner or flame channel.
            ({"BurnerOn"}, True),
            ({"FlameDetected"}, True),
            ({"BurnerModulation", "FlowTemperature"}, True),
            # A relay a controller marks as the boiler's.
            ({"BoilerOn"}, True),
            ({"HeatingBoilerEnabled"}, True),
            # A boiler or flow temperature with a fuel channel.
            ({"BoilerTemperature", "FuelLevel"}, True),
            ({"FlowTemperature", "FuelType"}, True),
            # Not enough on their own.
            ({"BoilerTemperature"}, False),
            ({"FuelLevel"}, False),
            ({"FlowTemperature", "ReturnTemperature"}, False),
            ({"BoilerSize"}, False),
            ({"Temperature", "OnOff"}, False),
        ],
    )
    def test_signature(self, channels, expected) -> None:
        assert is_boiler(channels) is expected


BOILER = {"BurnerOn": 1, "BoilerTemperature": 650, "FlowTemperature": 600}


class TestUnits:
    def test_a_split_house(self) -> None:
        units = build_units({f"heat{i}": dict(SPLIT) for i in range(4)})
        assert {info["type"] for info in units.values()} == {"split"}
        assert all(info["role"] is None and not info["heats_water"] for info in units.values())

    def test_bivalent_heat_pump_main_boiler_backup(self) -> None:
        units = build_units(
            {"heat0": AIR_WATER, "water0": WATER, "boiler0": BOILER},
            profile={"heating_system": "gas", "water_heating": "electric_boiler"},
        )
        assert units["heat0"]["role"] == "main"
        assert units["boiler0"] == {
            "kind": "boiler",
            "type": "gas",
            "source": "profile",
            "role": "backup",
            "heats_water": False,
            "heated_by_heat_pump": False,
        }
        assert units["water0"]["kind"] == "water_heater"
        assert units["water0"]["heated_by_heat_pump"] is False
        # Heat pumps first, then water heaters, then the boiler.
        assert sorted(units, key=lambda unit: sort_key(unit, units[unit])) == [
            "heat0",
            "water0",
            "boiler0",
        ]

    def test_the_profile_never_adds_a_device(self) -> None:
        """A cylinder and a gas boiler in the profile, none of them in OpenEMS."""
        units = build_units(
            {"heat0": AIR_WATER},
            profile={"heating_system": "gas", "water_heating": "heat_pump_dhw"},
        )
        assert list(units) == ["heat0"]
        # It only labels the devices OpenEMS has.
        assert units["heat0"]["heats_water"] is True
        assert units["heat0"]["role"] is None
        assert build_units({}, heating_system_option="coal", profile={"water_heating": "electric_boiler"}) == {}

    def test_a_boiler_alone_is_the_main_source(self) -> None:
        units = build_units({"boiler0": BOILER}, heating_system_option="coal")
        assert units["boiler0"]["type"] == "coal"
        assert units["boiler0"]["source"] == "option"
        assert units["boiler0"]["role"] == "main"

    def test_a_boiler_without_a_named_fuel(self) -> None:
        units = build_units({"boiler0": BOILER}, profile={"heating_system": "heat_pump"})
        assert units["boiler0"]["type"] is None
        units = build_units({"boiler0": BOILER}, heating_system_option="none", profile={"heating_system": "gas"})
        assert units["boiler0"]["type"] is None

    def test_a_combi_boiler_also_heats_the_water(self) -> None:
        units = build_units({"boiler0": BOILER}, profile={"heating_system": "gas", "water_heating": "gas"})
        assert units["boiler0"]["heats_water"] is True

    def test_a_cylinder_the_heat_pump_heats(self) -> None:
        units = build_units({"heat0": AIR_WATER, "water0": WATER}, profile={"water_heating": "heat_pump_dhw"})
        assert units["heat0"]["heats_water"] is True
        assert units["water0"]["heated_by_heat_pump"] is True

    def test_a_split_does_not_heat_the_cylinder(self) -> None:
        units = build_units({"heat0": SPLIT, "water0": WATER}, profile={"water_heating": "heat_pump_dhw"})
        assert units["heat0"]["heats_water"] is False
        assert units["water0"]["heated_by_heat_pump"] is False

    def test_an_sg_ready_heat_pump_for_hot_water_only(self) -> None:
        units = build_units(
            {"ctrlSg0": SG_READY},
            profile={"heating_system": "gas", "water_heating": "heat_pump_dhw"},
        )
        assert units["ctrlSg0"]["kind"] == "water_heater"
        assert units["ctrlSg0"]["type"] == "heat_pump"
        assert list(units) == ["ctrlSg0"]

    def test_an_sg_ready_heat_pump_heats_the_house(self) -> None:
        units = build_units(
            {"ctrlSg0": SG_READY},
            profile={"heating_system": "heat_pump", "water_heating": "heat_pump_dhw"},
        )
        assert units["ctrlSg0"]["kind"] == "heat_pump"
        assert units["ctrlSg0"]["heats_water"] is True

    def test_the_profile_comfort_temperature_goes_to_the_heat_pumps(self) -> None:
        units = build_units({"heat0": SPLIT}, profile={"comfort_temperature": 17})
        assert units["heat0"]["profile_comfort_temperature"] == 17
