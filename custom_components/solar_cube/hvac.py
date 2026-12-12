"""Heat pumps, air conditioners, water heaters and boilers for the Solar Cube HVAC panel.

The OpenEMS units are found in the live data by their channels (see
api.is_hvac_device), so a site gets entities for however many it has, and a unit
added later gets its entities without a restart. Each unit is a device of its
own with a few read-only entities; an entity is added once the unit reports
what it shows, so a driver without a fan speed or a power reading gets no empty
entity for it. Every entity carries the unit's id, number,
kind and its role as attributes: the HVAC panel's card finds the units through
those, whatever the entity ids have been renamed to.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Protocol

from .api import (
    BOILER_RELAY,
    BOILER_TEMPERATURE,
    BURNER_FLAG,
    HEATING_ELEMENT_PHASE_POWERS,
    is_sg_ready,
    water_heater_signature,
)
from .const import DOMAIN
from .coordinator import SolarCubeHvacCoordinator
from .hvac_model import KINDS
from .load_advice import LEVELS

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

# Attributes the HVAC panel's card discovers the entities by. The role attribute
# is the one the EV chargers use.
ATTR_HVAC = "solar_cube_hvac"
ATTR_HVAC_NUMBER = "solar_cube_hvac_number"
ATTR_HVAC_KIND = "solar_cube_hvac_kind"
ATTR_ROLE = "solar_cube_role"

# Operating mode as Heat.Tuya reports it; other HVAC drivers use the same values.
# UNDEFINED (-1) is unknown.
MODES: dict[int, str] = {0: "cool", 1: "heat", 2: "auto", 3: "dry", 4: "fan_only"}
FAN_SPEEDS: dict[int, str] = {0: "auto", 1: "low", 2: "mid", 3: "high"}

# SG Ready states: the Solar Cube controller's SgReadyState (1..4) and the
# OpenEMS controller's Status (0..3) name the same four.
SG_READY_STATES: tuple[str, ...] = ("lock", "normal", "recommended", "forced")

# What the unit does: off, running in its mode ("on" when the mode is unknown),
# a water heater waiting or at its temperature, or out of reach.
_RUNNING_STATES: dict[str, str] = {
    "heat": "heating",
    "cool": "cooling",
    "auto": "auto",
    "dry": "drying",
    "fan_only": "fan",
}
STATES: tuple[str, ...] = (
    "off",
    *_RUNNING_STATES.values(),
    "on",
    "standby",
    "target_reached",
    "no_connection",
)
# A heating rod counts as heating from this power.
HEATING_THRESHOLD_W = 50.0
# Controller.Io.HeatingElement Status: 1..3 active, 4 done, 5 unreachable.
_ELEMENT_ACTIVE = frozenset({1, 2, 3})
_ELEMENT_DONE = 4
_ELEMENT_UNREACHABLE = 5

# The Solar Cube control of a unit: none, a controller without advice, the
# advice level it follows, or "comfort" while it runs a unit below that level
# because a room is too cold.
SMART_HEATING_STATES: tuple[str, ...] = ("not_managed", "no_advice", *LEVELS, "comfort")

COMMUNICATION_CHANNELS: tuple[str, ...] = ("CommunicationFailed", "ModbusCommunicationFailed")


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return float(value)
    if not isinstance(value, (int, float)):
        return None
    return float(value)


def hvac_number(component: str) -> int:
    """Return the unit's display number from its id's digits: heat0 -> 1."""

    digits = ""
    for char in reversed(component):
        if not char.isdigit():
            break
        digits = char + digits
    return int(digits) + 1 if digits else 0


def deci_celsius(value: Any) -> float | None:
    """OpenEMS temperatures are in tenths of a degree."""

    number = _number(value)
    return None if number is None else round(number / 10.0, 1)


def _flag(value: Any) -> bool | None:
    number = _number(value)
    return None if number is None else number != 0


def switched_on(fields: dict[str, Any]) -> bool | None:
    """The unit's on/off switch, the water heater controller's heater or the
    relay that enables a boiler."""

    if "OnOff" in fields or "HeaterOn" in fields:
        return _flag(fields.get("OnOff", fields.get("HeaterOn")))
    relay = _flags(fields, BOILER_RELAY)
    return any(relay) if relay else None


def burner_on(fields: dict[str, Any]) -> bool | None:
    burner = _flags(fields, BURNER_FLAG)
    return any(burner) if burner else None


def hvac_mode(fields: dict[str, Any]) -> str | None:
    value = _number(fields.get("Mode"))
    return None if value is None else MODES.get(int(value))


def fan_speed(fields: dict[str, Any]) -> str | None:
    value = _number(fields.get("FanSpeed"))
    return None if value is None else FAN_SPEEDS.get(int(value))


def sg_ready_state(fields: dict[str, Any]) -> str | None:
    if "SgReadyState" in fields:
        value = _number(fields.get("SgReadyState"))
        index = None if value is None else int(value) - 1
    elif is_sg_ready(fields):
        value = _number(fields.get("Status"))
        index = None if value is None else int(value)
    else:
        return None
    return SG_READY_STATES[index] if index is not None and 0 <= index < 4 else None


def heating_level(fields: dict[str, Any]) -> int | None:
    """The relay heating element's level: the number of phases switched on."""

    value = _number(fields.get("Level"))
    return int(value) if value is not None and 0 <= value <= 3 else None


def target_temperature(fields: dict[str, Any]) -> float | None:
    return deci_celsius(fields.get("TargetTemperature", fields.get("TemperatureSetpoint")))


def unit_power(fields: dict[str, Any]) -> float | None:
    """The unit's power: its meter, or the relay heating element's phases."""

    power = _number(fields.get("ActivePower"))
    if power is not None:
        return round(power, 1)
    phases = [_number(fields.get(channel)) for channel in HEATING_ELEMENT_PHASE_POWERS]
    known = [value for value in phases if value is not None]
    return round(sum(known), 1) if known else None


def communication_failed(fields: dict[str, Any]) -> bool | None:
    """On while the unit (or its bridge) cannot be reached; None when unknown."""

    flags = [_flag(fields.get(channel)) for channel in COMMUNICATION_CHANNELS]
    status = _number(fields.get("Status")) if "Level" in fields else None
    if status is not None:
        flags.append(int(status) == _ELEMENT_UNREACHABLE)
    known = [flag for flag in flags if flag is not None]
    if not known:
        return None
    return any(known)


def _water_heater_state(fields: dict[str, Any]) -> str | None:
    kind = water_heater_signature(fields)
    if kind == "relay_element":
        status = _number(fields.get("Status"))
        level = heating_level(fields)
        if (level or 0) > 0 or (status is not None and int(status) in _ELEMENT_ACTIVE):
            return "heating"
        if status is not None and int(status) == _ELEMENT_DONE:
            return "target_reached"
        return None if level is None and status is None else "off"
    if kind == "element":
        if _flag(fields.get("TemperatureLimitReached")):
            return "target_reached"
        power = unit_power(fields)
        if _flag(fields.get("Heater123CurrentFlow")) or (power or 0) >= HEATING_THRESHOLD_W:
            return "heating"
        return "standby"
    on = switched_on(fields)
    if on is not None:
        return "heating" if on else "off"
    return _sg_ready_unit_state(fields)


def _sg_ready_unit_state(fields: dict[str, Any]) -> str | None:
    """A heat pump behind SG Ready relays: locked is off, normal runs by itself."""

    state = sg_ready_state(fields)
    if state is None:
        return None
    return {"lock": "off", "normal": "on"}.get(state, "heating")


def _flags(fields: dict[str, Any], pattern: Any) -> list[bool]:
    flags = [_flag(value) for channel, value in fields.items() if pattern.match(channel)]
    return [flag for flag in flags if flag is not None]


def _boiler_state(fields: dict[str, Any]) -> str | None:
    """A boiler heats while its burner (flame) is on; its relay says on or off."""

    burner = _flags(fields, BURNER_FLAG)
    if any(burner):
        return "heating"
    relay = _flags(fields, BOILER_RELAY)
    if relay:
        return "on" if any(relay) else "off"
    return "off" if burner else None


def boiler_temperature(fields: dict[str, Any]) -> float | None:
    """The boiler's water temperature: its first Boiler...Temperature channel."""

    channel = next((c for c in sorted(fields) if BOILER_TEMPERATURE.match(c)), None)
    return None if channel is None else deci_celsius(fields.get(channel))


def hvac_state(fields: dict[str, Any], info: dict[str, Any]) -> str | None:
    if communication_failed(fields):
        return "no_connection"
    if info.get("kind") == "water_heater":
        return _water_heater_state(fields)
    if info.get("kind") == "boiler":
        return _boiler_state(fields)
    on = switched_on(fields)
    if on is None:
        return _sg_ready_unit_state(fields)
    if not on:
        return "off"
    running = _RUNNING_STATES.get(hvac_mode(fields) or "")
    if running is not None:
        return running
    # Switched on in an unknown mode: a central heating heat pump heats.
    return "on" if info.get("type") == "split" else "heating"


def smart_heating(controller: dict[str, Any] | None) -> str:
    if controller is None:
        return "not_managed"
    level = _number(controller.get("AdviceLevel"))
    if _flag(controller.get("NoAdvice")) or level is None or not 0 <= int(level) < len(LEVELS):
        return "no_advice"
    if _flag(controller.get("ComfortActive")):
        return "comfort"
    return LEVELS[int(level)]


def comfort_temperature(
    controller: dict[str, Any] | None, info: dict[str, Any]
) -> tuple[float | None, bool | None]:
    """The comfort temperature [°C] the controller runs a room unit below, and
    whether that comfort floor is on.

    The controller's ComfortTemperature (deci-°C; 0 switches the floor off); with
    an older OpenEMS without that channel, the profile's heating comfort
    temperature (°C). (None, None) when neither is known, or for a unit no
    heating controller drives.
    """

    if controller is None or "TargetOnOff" not in controller:
        return None, None
    if "ComfortTemperature" in controller:
        value = deci_celsius(controller.get("ComfortTemperature"))
    else:
        value = _number(info.get("profile_comfort_temperature"))
    if value is None:
        return None, None
    return (value, True) if value > 0 else (None, False)


def controller_for(
    fields: dict[str, Any], info: dict[str, Any], controllers: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    """The Solar Cube controller that drives the unit, if any.

    An SG Ready or water heater controller of Solar Cube is the unit itself (it
    has the advice level it follows). A room unit is driven by the heating
    controller of the site; its target (a unit or a cluster of them) is
    configuration, not data, so it is taken to drive every room unit, and with
    several, the first one by id. Other units are not driven by Solar Cube.
    """

    if "AdviceLevel" in fields:
        return fields
    if info.get("kind") != "heat_pump" or is_sg_ready(fields) or not controllers:
        return None
    return controllers[min(controllers)]


def unit_name(unit: str, info: dict[str, Any]) -> str:
    """The device name: by what the unit is, numbered after its OpenEMS id."""

    kind = info.get("kind")
    if kind == "boiler":
        base = "Boiler"
    elif kind == "water_heater":
        base = "Water Heater"
    elif info.get("type") == "split":
        base = "Air Conditioner"
    else:
        base = "Heat Pump"
    number = hvac_number(unit)
    return f"{base} {number}" if number else base


def sort_key(unit: str, info: dict[str, Any]) -> tuple[int, int, str]:
    """Heat pumps and air conditioners first, then water heaters, then a boiler."""

    kind = info.get("kind")
    return (KINDS.index(kind) if kind in KINDS else len(KINDS), hvac_number(unit), unit)


class SolarCubeHvacEntity(CoordinatorEntity[SolarCubeHvacCoordinator]):
    """Common base of the entities of one HVAC unit.

    Unavailable while the live data has no value of the unit (the component was
    removed, or OpenEMS stopped writing).
    """

    _attr_should_poll = False
    # Constant per entity: kept out of every recorded state.
    _unrecorded_attributes = frozenset({ATTR_HVAC, ATTR_HVAC_NUMBER, ATTR_HVAC_KIND, ATTR_ROLE})

    def __init__(
        self,
        coordinator: SolarCubeHvacCoordinator,
        *,
        entry: ConfigEntry,
        unique_id_prefix: str,
        device: str,
        role: str,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._device = device
        self._role = role
        info = self._info or {}
        self._kind = info.get("kind")
        device_name = f"{entry.title} {unit_name(device, info)}"
        self._attr_unique_id = f"{unique_id_prefix}_{device}_{role}"
        self._attr_name = f"{device_name} {name}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{unique_id_prefix}_{device}")},
            name=device_name,
            manufacturer="Solar Cube",
            model={
                "boiler": "Boiler",
                "water_heater": "Water heater",
            }.get(self._kind or "", "Heat pump / air conditioner"),
            # No via_device: Home Assistant 2026.12 deprecates it for via_device_id,
            # which older versions do not know, and the link is only cosmetic.
        )

    @property
    def _info(self) -> dict[str, Any] | None:
        return ((self.coordinator.data or {}).get("units") or {}).get(self._device)

    @property
    def _fields(self) -> dict[str, Any] | None:
        return ((self.coordinator.data or {}).get("devices") or {}).get(self._device)

    @property
    def _controller(self) -> dict[str, Any] | None:
        controllers = (self.coordinator.data or {}).get("controllers") or {}
        return controller_for(self._fields or {}, self._info or {}, controllers)

    @property
    def available(self) -> bool:
        return super().available and self._info is not None and self._fields is not None

    def _discovery_attributes(self) -> dict[str, Any]:
        return {
            ATTR_HVAC: self._device,
            ATTR_HVAC_NUMBER: hvac_number(self._device),
            ATTR_HVAC_KIND: self._kind,
            ATTR_ROLE: self._role,
        }


class HvacDescription(Protocol):
    """What the entity adder needs from an entity description."""

    key: str
    # Whether the unit has what the entity shows: its fields, its controller, its info.
    present: Callable[[dict[str, Any], dict[str, Any] | None, dict[str, Any]], bool]


@callback
def async_add_hvac_entities(
    entry: ConfigEntry,
    coordinator: SolarCubeHvacCoordinator,
    async_add_entities: AddEntitiesCallback,
    descriptions: Iterable[HvacDescription],
    entity_for: Callable[[str, Any], Entity],
    site_entities: Callable[[], Iterable[Entity]] | None = None,
) -> None:
    """Add the entities of each unit once the data has what they show.

    Checked again on every update, so a unit added later, or a channel a unit
    starts to report, gets its entities without a restart. ``site_entities`` are
    added once, with the first unit, so a site without units gets none of them.
    """

    descriptions = tuple(descriptions)
    added: set[tuple[str, str]] = set()
    site_added = False

    @callback
    def _add_new_entities() -> None:
        nonlocal site_added
        data = coordinator.data or {}
        units = data.get("units") or {}
        devices = data.get("devices") or {}
        controllers = data.get("controllers") or {}
        entities: list[Entity] = []
        for unit in sorted(units, key=lambda unit: sort_key(unit, units[unit])):
            info = units[unit]
            fields = devices.get(unit)
            if fields is None:
                continue
            controller = controller_for(fields, info, controllers)
            for description in descriptions:
                if (unit, description.key) in added:
                    continue
                if not description.present(fields, controller, info):
                    continue
                added.add((unit, description.key))
                entities.append(entity_for(unit, description))
        if not entities:
            return
        if site_entities is not None and not site_added:
            entities[:0] = site_entities()
            site_added = True
        async_add_entities(entities)

    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))
