"""What the HVAC panel shows: every heating device of the site and how they relate.

Each physical device is a unit of its own (its own card and Home Assistant
device):
- the OpenEMS units (api.is_hvac_device): heat pumps and air conditioners, and
  water heaters;
- the devices only the profile (or the integration options) declares, which
  OpenEMS neither measures nor controls: a fuel-fired boiler ("boiler") and a
  hot water cylinder ("dhw"). They have no live values; their cards say what
  they are and how they relate to the others.

The kind of heat pump is decided per unit, in this order: the integration
option unless it is "auto"; the unit's OpenEMS channels (``channel_type``);
hems_agent's profile (cfg.flex_advice.profile.heat_pump_type); otherwise
"generic", a heat pump on a heating circuit.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .api import is_sg_ready, temperature_role, water_heater_signature

KINDS: tuple[str, ...] = ("heat_pump", "water_heater", "boiler")
HEAT_PUMP_TYPES: tuple[str, ...] = ("split", "air_water", "ground_water", "generic")
WATER_HEATER_TYPES: tuple[str, ...] = ("electric", "heat_pump")
FUELS: tuple[str, ...] = ("gas", "coal", "pellet", "oil", "furnace", "other")
ROLES: tuple[str, ...] = ("main", "backup")
# The ids of the units only the profile declares.
BOILER = "boiler"
DHW = "dhw"

# The profile's heat pump types (and the spellings hems_agent may use) -> type.
_PROFILE_TYPES: dict[str, str] = {
    "split": "split",
    "air_air": "split",
    "air_to_air": "split",
    "air_water": "air_water",
    "air_to_water": "air_water",
    "ground_water": "ground_water",
    "ground_to_water": "ground_water",
    "ground_source": "ground_water",
    "brine_water": "ground_water",
    "brine_to_water": "ground_water",
}
# Profile heating_system -> boiler fuel. The onboarding offers heat_pump,
# electric, furnace (solid or liquid fuel) and other; any other value is a boiler
# of an unknown fuel ("other").
_FUELS: dict[str, str] = {
    "gas": "gas",
    "natural_gas": "gas",
    "lpg": "gas",
    "coal": "coal",
    "eco_pea_coal": "coal",
    "ekogroszek": "coal",
    "pellet": "pellet",
    "pellets": "pellet",
    "biomass": "pellet",
    "wood_pellet": "pellet",
    "oil": "oil",
    "heating_oil": "oil",
    "fuel_oil": "oil",
    "furnace": "furnace",
    "other": "other",
}
# Heating systems that are not a boiler.
_NO_BOILER = frozenset({"heat_pump", "electric", "none", "no", "unknown"})
# Profile water_heating: the hot water heated electrically or by a heat pump's
# cylinder. Any other value is taken as the boiler's (a combi boiler).
WATER_HEATING_ELECTRIC = "electric_boiler"
WATER_HEATING_HEAT_PUMP = "heat_pump_dhw"


def _key(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def temperature_roles(channels: Iterable[str]) -> dict[str, str]:
    """Return role -> channel for the central heating temperatures a unit has.

    With two channels for one role, the first by name.
    """

    roles: dict[str, str] = {}
    for channel in sorted(channels):
        role = temperature_role(channel)
        if role is not None:
            roles.setdefault(role, channel)
    return roles


def channel_type(fields: dict[str, Any]) -> str | None:
    """The heat pump type the unit's channels show, None when they do not tell.

    A brine (source) temperature: ground_water. A flow, return or hot water
    temperature: air_water. A room temperature with a setpoint and the modes
    (cool, dry, fan) or the fan speed of an air conditioner: split.
    """

    roles = set(temperature_roles(fields))
    if roles & {"brine_in", "brine_out"}:
        return "ground_water"
    if roles & {"flow", "return", "dhw"}:
        return "air_water"
    if {"Temperature", "TargetTemperature"} <= set(fields) and (
        "Mode" in fields or "FanSpeed" in fields
    ):
        return "split"
    return None


def profile_heat_pump_type(value: Any) -> str | None:
    key = _key(value)
    return None if key is None else _PROFILE_TYPES.get(key)


def heat_pump_type(option: Any, fields: dict[str, Any], profile_value: Any) -> tuple[str, str]:
    """Return (type, where it came from: option, channels, profile or default).

    An SG Ready heat pump has no room unit, so it is never a split.
    """

    sg_ready = is_sg_ready(fields)
    candidates = (
        (option if option in HEAT_PUMP_TYPES else None, "option"),
        (channel_type(fields), "channels"),
        (profile_heat_pump_type(profile_value), "profile"),
    )
    for candidate, origin in candidates:
        if candidate is not None and not (sg_ready and candidate == "split"):
            return candidate, origin
    return "generic", "default"


def boiler_fuel(option: Any, heating_system: Any) -> tuple[str | None, str]:
    """Return (fuel or None without a boiler, where it came from).

    The option wins unless it is "auto": a fuel, or "none" for no boiler.
    """

    if option not in (None, "auto"):
        return (None if option == "none" else _FUELS.get(option, "other")), "option"
    key = _key(heating_system)
    if key is None or key in _NO_BOILER:
        return None, "profile"
    return _FUELS.get(key, "other"), "profile"


def build_units(
    devices: dict[str, dict[str, Any]],
    *,
    heat_pump_option: Any = "auto",
    heating_system_option: Any = "auto",
    profile: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return {unit id: info} for the OpenEMS units and the declared devices.

    info: ``kind`` (heat_pump, water_heater, boiler), ``type`` (a heat pump
    type, a water heater type or a fuel), ``source`` (where the type came
    from), and the relations: ``role`` (main or backup source of heating, set
    on a bivalent system and on a boiler), ``heats_water`` (a heat pump or
    boiler that also heats the hot water) and ``heated_by_heat_pump`` (a
    cylinder heated through a heat pump's coil). Heat pumps first, then water
    heaters, then the boiler.
    """

    profile = profile or {}
    heating_system = _key(profile.get("heating_system"))
    water_heating = _key(profile.get("water_heating"))
    heating_main = _key(profile.get("heating_main"))
    heat_pump_dhw = water_heating == WATER_HEATING_HEAT_PUMP

    heat_pumps: dict[str, dict[str, Any]] = {}
    water_heaters: dict[str, dict[str, Any]] = {}
    for device, fields in devices.items():
        if water_heater_signature(fields) is not None:
            water_heaters[device] = {"kind": "water_heater", "type": "electric", "source": "channels"}
        elif (
            is_sg_ready(fields)
            and heat_pump_dhw
            and heating_system is not None
            and heating_system != "heat_pump"
        ):
            # The site's heat pump heats only the hot water.
            water_heaters[device] = {"kind": "water_heater", "type": "heat_pump", "source": "profile"}
        else:
            kind, source = heat_pump_type(heat_pump_option, fields, profile.get("heat_pump_type"))
            heat_pumps[device] = {"kind": "heat_pump", "type": kind, "source": source}

    for info in heat_pumps.values():
        info["profile_comfort_temperature"] = profile.get("comfort_temperature")
    hydronic = [info for info in heat_pumps.values() if info["type"] != "split"]
    for info in hydronic:
        info["heats_water"] = heat_pump_dhw

    if not water_heaters and water_heating in (WATER_HEATING_ELECTRIC, WATER_HEATING_HEAT_PUMP):
        water_heaters[DHW] = {
            "kind": "water_heater",
            "type": "heat_pump" if heat_pump_dhw else "electric",
            "source": "profile",
            "heated_by_heat_pump": heat_pump_dhw and bool(hydronic),
        }

    units: dict[str, dict[str, Any]] = {**heat_pumps, **water_heaters}
    fuel, source = boiler_fuel(heating_system_option, heating_system)
    if fuel is not None:
        boiler_main = not heat_pumps or heating_main == "boiler"
        units[BOILER] = {
            "kind": "boiler",
            "type": fuel,
            "source": source,
            "role": "main" if boiler_main else "backup",
            "heats_water": water_heating is not None
            and water_heating not in (WATER_HEATING_ELECTRIC, WATER_HEATING_HEAT_PUMP),
        }
        for info in heat_pumps.values():
            info["role"] = "backup" if boiler_main else "main"
    for info in units.values():
        info.setdefault("role", None)
        info.setdefault("heats_water", False)
        info.setdefault("heated_by_heat_pump", False)
    return units
