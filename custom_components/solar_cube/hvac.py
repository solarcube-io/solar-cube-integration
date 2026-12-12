"""Heat pumps and air conditioners of the site for the Solar Cube HVAC panel.

The units are found in the live data by their channels (see
api.is_hvac_device), so a site gets entities for however many it has, and a unit
added later gets its entities without a restart. Each unit is a device of its
own with a few read-only entities; an entity is added once the unit reports one
of the channels it shows, so a driver without a fan speed or a power reading
gets no empty entity for it. Every entity carries the unit's component id, its
number and its role as attributes: the HVAC panel's card finds the units through
those, whatever the entity ids have been renamed to.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Protocol

from .const import DOMAIN
from .coordinator import SolarCubeHvacCoordinator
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
ATTR_ROLE = "solar_cube_role"

# Operating mode as Heat.Tuya reports it; other HVAC drivers use the same values.
# UNDEFINED (-1) is unknown.
MODES: dict[int, str] = {0: "cool", 1: "heat", 2: "auto", 3: "dry", 4: "fan_only"}
FAN_SPEEDS: dict[int, str] = {0: "auto", 1: "low", 2: "mid", 3: "high"}

# What the unit does: off, running in its mode ("on" when the mode is unknown),
# or out of reach.
_RUNNING_STATES: dict[str, str] = {
    "heat": "heating",
    "cool": "cooling",
    "auto": "auto",
    "dry": "drying",
    "fan_only": "fan",
}
STATES: tuple[str, ...] = ("off", *_RUNNING_STATES.values(), "on", "no_connection")

# The Solar Cube control of the units: none, a controller without advice, the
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
    return _flag(fields.get("OnOff"))


def hvac_mode(fields: dict[str, Any]) -> str | None:
    value = _number(fields.get("Mode"))
    return None if value is None else MODES.get(int(value))


def fan_speed(fields: dict[str, Any]) -> str | None:
    value = _number(fields.get("FanSpeed"))
    return None if value is None else FAN_SPEEDS.get(int(value))


def communication_failed(fields: dict[str, Any]) -> bool | None:
    """On while the unit (or its bridge) cannot be reached; None when unknown."""

    flags = [_flag(fields.get(channel)) for channel in COMMUNICATION_CHANNELS]
    known = [flag for flag in flags if flag is not None]
    if not known:
        return None
    return any(known)


def hvac_state(fields: dict[str, Any]) -> str | None:
    if communication_failed(fields):
        return "no_connection"
    on = switched_on(fields)
    if on is None:
        return None
    if not on:
        return "off"
    return _RUNNING_STATES.get(hvac_mode(fields) or "", "on")


def smart_heating(controller: dict[str, Any] | None) -> str:
    if controller is None:
        return "not_managed"
    level = _number(controller.get("AdviceLevel"))
    if _flag(controller.get("NoAdvice")) or level is None or not 0 <= int(level) < len(LEVELS):
        return "no_advice"
    if _flag(controller.get("ComfortActive")):
        return "comfort"
    return LEVELS[int(level)]


def sort_key(component: str) -> tuple[int, str]:
    return (hvac_number(component), component)


class SolarCubeHvacEntity(CoordinatorEntity[SolarCubeHvacCoordinator]):
    """Common base of the entities of one HVAC unit.

    Unavailable while the live data has no value of that unit (the component
    was removed, or OpenEMS stopped writing).
    """

    _attr_should_poll = False
    # Constant per entity: kept out of every recorded state.
    _unrecorded_attributes = frozenset({ATTR_HVAC, ATTR_HVAC_NUMBER, ATTR_ROLE})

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
        number = hvac_number(device)
        title = entry.title
        self._attr_unique_id = f"{unique_id_prefix}_{device}_{role}"
        self._attr_name = f"{title} Heat Pump {number} {name}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{unique_id_prefix}_{device}")},
            name=f"{title} Heat Pump {number}",
            manufacturer="Solar Cube",
            model="Heat pump / air conditioner",
            # No via_device: Home Assistant 2026.12 deprecates it for via_device_id,
            # which older versions do not know, and the link is only cosmetic.
        )

    @property
    def _fields(self) -> dict[str, Any] | None:
        return ((self.coordinator.data or {}).get("devices") or {}).get(self._device)

    @property
    def _controller(self) -> dict[str, Any] | None:
        """The controller that follows the heating advice, if the site has one.

        Its target (a unit or a cluster of them) is configuration, not data, so it
        is taken to drive every unit; with several, the first one by id.
        """

        controllers = (self.coordinator.data or {}).get("controllers") or {}
        return controllers[min(controllers)] if controllers else None

    @property
    def available(self) -> bool:
        return super().available and self._fields is not None

    def _discovery_attributes(self) -> dict[str, Any]:
        return {
            ATTR_HVAC: self._device,
            ATTR_HVAC_NUMBER: hvac_number(self._device),
            ATTR_ROLE: self._role,
        }


class HvacDescription(Protocol):
    """What the entity adder needs from an entity description."""

    key: str
    # The entity is added once the unit reports one of these; none: always.
    channels: tuple[str, ...]


@callback
def async_add_hvac_entities(
    entry: ConfigEntry,
    coordinator: SolarCubeHvacCoordinator,
    async_add_entities: AddEntitiesCallback,
    descriptions: Iterable[HvacDescription],
    entity_for: Callable[[str, Any], Entity],
    site_entities: Callable[[], Iterable[Entity]] | None = None,
) -> None:
    """Add the entities of each unit once the live data has what they show.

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
        devices = (coordinator.data or {}).get("devices") or {}
        entities: list[Entity] = []
        for device in sorted(devices, key=sort_key):
            fields = devices[device]
            for description in descriptions:
                if (device, description.key) in added:
                    continue
                if description.channels and not any(
                    channel in fields for channel in description.channels
                ):
                    continue
                added.add((device, description.key))
                entities.append(entity_for(device, description))
        if not entities:
            return
        if site_entities is not None and not site_added:
            entities[:0] = site_entities()
            site_added = True
        async_add_entities(entities)

    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))
