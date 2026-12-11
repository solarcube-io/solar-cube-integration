"""Flexible-load advice of the Solar Cube plan (cs/advice/<load>).

hems_agent writes, per 15-minute slot of its plan and only for the loads the
site's profile declares, a level 0..3, the reasons as bits and the slot's cost of
that load's energy per kWh (absent with fallback prices). The entities show the
slot in progress and move on every quarter hour from the cached plan, without
waiting for the next poll.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

from .coordinator import SolarCubeLoadAdviceCoordinator

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

SLOT_LENGTH = timedelta(minutes=15)
# How far ahead the "upcoming" attribute reaches.
UPCOMING_HORIZON = timedelta(hours=24)

# Level 0..3 -> state. A binary consumer switches on from RECOMMENDED_LEVEL; for
# a heat pump the levels are the SG Ready states 1..4.
LEVELS: tuple[str, ...] = (
    "certainly_not",
    "rather_not",
    "rather_yes",
    "certainly_yes",
)
RECOMMENDED_LEVEL = 2

# Bits of cs/advice/<load>_reason.
REASONS: tuple[tuple[int, str], ...] = (
    (1, "pv_surplus"),
    (2, "cheap"),
    (4, "grid_limit"),
    (8, "peak_price"),
    (16, "battery_would_cover"),
    (32, "no_heating_demand"),
    (64, "comfort"),
    (128, "fallback_prices"),
    (256, "battery_export"),
    (512, "planned"),
    (1024, "battery_grid_charge"),
    (2048, "min_off_time"),
)

# Load (api.ADVICE_LOADS) -> (display name, icon). The display name also forms
# the entity_id, e.g. sensor.solar_cube_ev_charge_advice.
LOADS: dict[str, tuple[str, str]] = {
    "ev_charge": ("EV Charge", "mdi:ev-station"),
    "heating": ("Heating", "mdi:heat-pump"),
    "water_heating": ("Water Heating", "mdi:water-boiler"),
}


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def slot_level(slot: dict[str, Any] | None) -> int | None:
    """Return the slot's level 0..3, or None when it has no valid one."""

    level = _as_int(slot.get("level")) if slot else None
    if level is None or not 0 <= level < len(LEVELS):
        return None
    return level


def is_recommended(slot: dict[str, Any] | None) -> bool | None:
    """Return whether a binary consumer should run in the slot."""

    level = slot_level(slot)
    return None if level is None else level >= RECOMMENDED_LEVEL


def decode_reasons(bits: Any) -> list[str]:
    """Return the reason keys set in ``bits``; unknown bits are left out."""

    value = _as_int(bits)
    if value is None:
        return []
    return [key for bit, key in REASONS if value & bit]


def current_slot(
    slots: list[dict[str, Any]], now: datetime
) -> dict[str, Any] | None:
    """Return the slot in progress at ``now``.

    None when the plan does not cover ``now``: before its first slot, in a gap,
    or after its last slot (hems_agent stopped writing).
    """

    found = None
    for slot in slots:
        if slot["start"] > now:
            break
        found = slot
    if found is None or now >= found["start"] + SLOT_LENGTH:
        return None
    return found


def next_change(
    slots: list[dict[str, Any]],
    now: datetime,
    value: Callable[[dict[str, Any]], Any],
) -> dict[str, Any] | None:
    """Return the first later slot whose ``value`` differs from the current one."""

    current = current_slot(slots, now)
    if current is None:
        return None
    reference = value(current)
    return next(
        (
            slot
            for slot in slots
            if slot["start"] > current["start"] and value(slot) != reference
        ),
        None,
    )


def recommended_since(slots: list[dict[str, Any]], now: datetime) -> datetime | None:
    """Return when the recommended period in progress began, or None outside one.

    Walks back from the slot in progress over consecutive recommended slots
    (level >= RECOMMENDED_LEVEL); the past slots hold what the plan advised then.
    """

    current = current_slot(slots, now)
    if current is None or not is_recommended(current):
        return None
    since = current["start"]
    for slot in reversed([s for s in slots if s["start"] < current["start"]]):
        if slot["start"] != since - SLOT_LENGTH or not is_recommended(slot):
            break
        since = slot["start"]
    return since


def upcoming(slots: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Return the levels from the slot in progress to UPCOMING_HORIZON ahead.

    One entry per run of consecutive slots with the same level, so a day is a
    handful of entries rather than 96: ``{"start", "end", "level"}``.
    """

    current = current_slot(slots, now)
    if current is None:
        return []
    horizon = now + UPCOMING_HORIZON
    runs: list[dict[str, Any]] = []
    for slot in slots:
        start = slot["start"]
        if start < current["start"]:
            continue
        if start >= horizon:
            break
        level = slot_level(slot)
        if runs and runs[-1]["level"] == level and runs[-1]["end"] == start:
            runs[-1]["end"] = start + SLOT_LENGTH
        else:
            runs.append({"start": start, "end": start + SLOT_LENGTH, "level": level})
    return [
        {
            "start": run["start"].isoformat(),
            "end": run["end"].isoformat(),
            "level": run["level"],
        }
        for run in runs
    ]


class SolarCubeLoadAdviceEntity(CoordinatorEntity[SolarCubeLoadAdviceCoordinator]):
    """Common base of the entities of one flexible load.

    Unavailable while the plan has no slot in progress, so a plan that stopped
    being written never keeps advising its last slot.
    """

    _attr_should_poll = False

    def __init__(
        self,
        coordinator: SolarCubeLoadAdviceCoordinator,
        *,
        load: str,
        unique_id: str,
        device_info: DeviceInfo,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._load = load
        self._attr_unique_id = unique_id
        self._attr_device_info = device_info
        self._attr_name = name
        self._attr_icon = LOADS[load][1]

    @property
    def _slots(self) -> list[dict[str, Any]]:
        return (self.coordinator.data or {}).get(self._load) or []

    @property
    def _slot(self) -> dict[str, Any] | None:
        return current_slot(self._slots, dt_util.now())

    @property
    def available(self) -> bool:
        return super().available and self._slot is not None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Slots start on the UTC quarter hours.
        self.async_on_remove(
            async_track_utc_time_change(
                self.hass, self._async_slot_changed, minute=(0, 15, 30, 45), second=0
            )
        )

    @callback
    def _async_slot_changed(self, _now: datetime) -> None:
        self.async_write_ha_state()


@callback
def async_add_load_advice_entities(
    entry: ConfigEntry,
    coordinator: SolarCubeLoadAdviceCoordinator,
    async_add_entities: AddEntitiesCallback,
    entities_for: Callable[[str], Iterable[Entity]],
) -> None:
    """Add the entities of each flexible load once the plan has advice for it.

    Checked again on every update, so a load that appears later (hems_agent
    updated, a load added to the site's profile) gets its entities without a
    restart.
    """

    added: set[str] = set()

    @callback
    def _add_new_loads() -> None:
        data = coordinator.data or {}
        new = [load for load in LOADS if load in data and load not in added]
        if not new:
            return
        added.update(new)
        async_add_entities([entity for load in new for entity in entities_for(load)])

    _add_new_loads()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_loads))
