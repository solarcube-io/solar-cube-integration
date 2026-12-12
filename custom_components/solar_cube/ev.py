"""EV chargers of the site (OpenEMS Evcs components) for the Solar Cube EV panel.

The chargers are found in the live data by their component ids (evcs0, evcs1,
...), so a site gets entities for however many it has, and a charger added later
gets its entities without a restart. Each charger is a device of its own with a
few read-only entities. Every one of them carries the charger id, its number and
its role as attributes: the EV panel's card finds the chargers through those,
whatever the entity ids have been renamed to.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from .const import DOMAIN
from .coordinator import NOMINAL_PHASE_VOLTAGE, SolarCubeEvCoordinator
from .load_advice import LEVELS

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

# Attributes the EV panel's card discovers the entities by.
ATTR_CHARGER = "solar_cube_charger"
ATTR_CHARGER_NUMBER = "solar_cube_charger_number"
ATTR_ROLE = "solar_cube_role"

# OpenEMS io.openems.edge.evcs.api.Status -> state. UNDEFINED (-1) is unknown.
STATUSES: dict[int, str] = {
    0: "starting",
    1: "no_vehicle",
    2: "ready",
    3: "charging",
    4: "error",
    5: "rejected",
    6: "limit_reached",
}
# A vehicle is plugged in in these; NOT_READY_FOR_CHARGING (1) means none is.
CONNECTED_STATUSES = frozenset({2, 3, 5, 6})

# Charger mode where the driver reports one (Victron GX: Mode register).
CHARGE_MODES: dict[int, str] = {0: "manual", 1: "auto", 2: "scheduled"}

# The Solar Cube control of a charger: none, a controller without advice, or the
# advice level the controller follows.
SMART_CHARGING_STATES: tuple[str, ...] = ("not_managed", "no_advice", *LEVELS)

PHASES: tuple[str, ...] = ("L1", "L2", "L3")


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def charger_number(charger: str) -> int:
    """Return the charger's display number: evcs0 -> 1."""

    digits = charger.removeprefix("evcs")
    return int(digits) + 1 if digits.isdigit() else 0


def charger_status(fields: dict[str, Any]) -> str | None:
    value = _number(fields.get("Status"))
    return None if value is None else STATUSES.get(int(value))


def vehicle_connected(fields: dict[str, Any]) -> bool | None:
    value = _number(fields.get("Status"))
    if value is None or int(value) not in STATUSES:
        return None
    return int(value) in CONNECTED_STATUSES


def charger_problem(fields: dict[str, Any]) -> bool | None:
    """On with a charger fault or lost communication; None when none is known."""

    flags = [
        _number(fields.get(channel))
        for channel in (
            "ChargerFault",
            "ChargingstationCommunicationFailed",
            "ModbusCommunicationFailed",
        )
    ]
    known = [flag for flag in flags if flag is not None]
    if not known:
        return None
    return any(flag != 0 for flag in known)


def charge_mode(fields: dict[str, Any]) -> str | None:
    value = _number(fields.get("ChargeMode"))
    return None if value is None else CHARGE_MODES.get(int(value))


def phase_currents(fields: dict[str, Any]) -> dict[str, float | None]:
    """Return the current per phase (A) from the charger's phase powers.

    Falls back to the total power spread over the phases in use when the driver
    reports no phase powers. Nominal voltage: a display value, not a meter.
    """

    powers = {phase: _number(fields.get(f"ActivePower{phase}")) for phase in PHASES}
    if all(power is None for power in powers.values()):
        total = _number(fields.get("ActivePower"))
        phases = _number(fields.get("Phases"))
        if total is None:
            return dict.fromkeys(PHASES)
        used = int(phases) if phases and 1 <= int(phases) <= 3 else 3
        per_phase = total / used
        powers = {
            phase: (per_phase if index < used else 0.0)
            for index, phase in enumerate(PHASES)
        }
    return {
        phase: None if power is None else round(abs(power) / NOMINAL_PHASE_VOLTAGE, 1)
        for phase, power in powers.items()
    }


def charger_current(fields: dict[str, Any]) -> float | None:
    """Return the highest phase current (A), as a charger display shows it."""

    currents = [current for current in phase_currents(fields).values() if current is not None]
    return max(currents) if currents else None


def smart_charging(controller: dict[str, Any] | None) -> str:
    if controller is None:
        return "not_managed"
    level = _number(controller.get("AdviceLevel"))
    if level is None or not 0 <= int(level) < len(LEVELS):
        return "no_advice"
    return LEVELS[int(level)]


def wh_to_kwh(value: Any) -> float | None:
    number = _number(value)
    return None if number is None else round(number / 1000.0, 3)


class SolarCubeEvChargerEntity(CoordinatorEntity[SolarCubeEvCoordinator]):
    """Common base of the entities of one EV charger.

    Unavailable while the live data has no value of that charger (the component
    was removed, or OpenEMS stopped writing).
    """

    _attr_should_poll = False
    # Constant per entity: kept out of every recorded state.
    _unrecorded_attributes = frozenset({ATTR_CHARGER, ATTR_CHARGER_NUMBER, ATTR_ROLE})

    def __init__(
        self,
        coordinator: SolarCubeEvCoordinator,
        *,
        entry: ConfigEntry,
        unique_id_prefix: str,
        charger: str,
        role: str,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._charger = charger
        self._role = role
        number = charger_number(charger)
        title = entry.title
        self._attr_unique_id = f"{unique_id_prefix}_{charger}_{role}"
        self._attr_name = f"{title} Charger {number} {name}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{unique_id_prefix}_{charger}")},
            name=f"{title} Charger {number}",
            manufacturer="Solar Cube",
            model="EV charger",
            # No via_device: Home Assistant 2026.12 deprecates it for via_device_id,
            # which older versions do not know, and the link is only cosmetic.
        )

    @property
    def _fields(self) -> dict[str, Any] | None:
        return ((self.coordinator.data or {}).get("chargers") or {}).get(self._charger)

    @property
    def _controller(self) -> dict[str, Any] | None:
        """The Solar Cube EV controller of the same index, if there is one."""

        index = self._charger.removeprefix("evcs")
        return ((self.coordinator.data or {}).get("controllers") or {}).get(index)

    @property
    def available(self) -> bool:
        return super().available and self._fields is not None

    def _discovery_attributes(self) -> dict[str, Any]:
        return {
            ATTR_CHARGER: self._charger,
            ATTR_CHARGER_NUMBER: charger_number(self._charger),
            ATTR_ROLE: self._role,
        }


@callback
def async_add_ev_entities(
    entry: ConfigEntry,
    coordinator: SolarCubeEvCoordinator,
    async_add_entities: AddEntitiesCallback,
    entities_for: Callable[[str], Iterable[Entity]],
    site_entities: Callable[[], Iterable[Entity]] | None = None,
) -> None:
    """Add the entities of each charger once the live data has it.

    Checked again on every update, so a charger added later gets its entities
    without a restart. ``site_entities`` are added once, with the first charger,
    so a site without chargers gets none of them.
    """

    added: set[str] = set()
    site_added = False

    @callback
    def _add_new_chargers() -> None:
        nonlocal site_added
        chargers = (coordinator.data or {}).get("chargers") or {}
        new = sorted(
            (charger for charger in chargers if charger not in added),
            key=charger_number,
        )
        if not new:
            return
        entities: list[Entity] = []
        if site_entities is not None and not site_added:
            entities.extend(site_entities())
            site_added = True
        added.update(new)
        entities.extend(entity for charger in new for entity in entities_for(charger))
        async_add_entities(entities)

    _add_new_chargers()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_chargers))
