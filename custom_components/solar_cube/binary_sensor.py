"""Binary sensor platform for Solar Cube."""
from __future__ import annotations

from typing import Any

from .const import DATA_ENTRIES, DOMAIN
from .coordinator import SolarCubeEvCoordinator, SolarCubeLoadAdviceCoordinator
from .ev import (
    SolarCubeEvChargerEntity,
    async_add_ev_entities,
    charger_problem,
    vehicle_connected,
)
from .load_advice import (
    LOADS,
    SolarCubeLoadAdviceEntity,
    async_add_load_advice_entities,
    is_recommended,
    next_change,
)
from .sensor import _device_info, _unique_id_prefix

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Solar Cube binary sensors from a config entry."""

    data = hass.data[DOMAIN][DATA_ENTRIES][entry.entry_id]
    advice_coordinator: SolarCubeLoadAdviceCoordinator = data["advice_coordinator"]
    ev_coordinator: SolarCubeEvCoordinator = data["ev_coordinator"]

    # Flexible-load advice: only for the loads the plan has advice for.
    async_add_load_advice_entities(
        entry,
        advice_coordinator,
        async_add_entities,
        lambda load: (
            SolarCubeLoadRecommendedBinarySensor(advice_coordinator, entry, load),
        ),
    )

    # EV chargers: only for the chargers the live data has.
    prefix = _unique_id_prefix(entry)
    async_add_ev_entities(
        entry,
        ev_coordinator,
        async_add_entities,
        lambda charger: (
            SolarCubeEvVehicleConnectedBinarySensor(ev_coordinator, entry, prefix, charger),
            SolarCubeEvProblemBinarySensor(ev_coordinator, entry, prefix, charger),
        ),
    )


class SolarCubeLoadRecommendedBinarySensor(
    SolarCubeLoadAdviceEntity, BinarySensorEntity
):
    """On while the advice for one flexible load is "rather yes" or above.

    The level a binary consumer switches on at (level >= 2).
    """

    def __init__(
        self,
        coordinator: SolarCubeLoadAdviceCoordinator,
        entry: ConfigEntry,
        load: str,
    ) -> None:
        super().__init__(
            coordinator,
            load=load,
            unique_id=f"{_unique_id_prefix(entry)}_{load}_recommended",
            device_info=_device_info(entry),
            name=f"{entry.title} {LOADS[load][0]} Recommended",
        )

    @property
    def is_on(self) -> bool | None:
        return is_recommended(self._slot)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        change = next_change(self._slots, dt_util.now(), is_recommended)
        return {"next_change": change["start"].isoformat() if change else None}


class SolarCubeEvVehicleConnectedBinarySensor(SolarCubeEvChargerEntity, BinarySensorEntity):
    """On while a vehicle is plugged into the charger."""

    _attr_device_class = BinarySensorDeviceClass.PLUG

    def __init__(
        self,
        coordinator: SolarCubeEvCoordinator,
        entry: ConfigEntry,
        unique_id_prefix: str,
        charger: str,
    ) -> None:
        super().__init__(
            coordinator,
            entry=entry,
            unique_id_prefix=unique_id_prefix,
            charger=charger,
            role="vehicle_connected",
            name="Vehicle Connected",
        )

    @property
    def is_on(self) -> bool | None:
        fields = self._fields
        return None if fields is None else vehicle_connected(fields)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._discovery_attributes()


class SolarCubeEvProblemBinarySensor(SolarCubeEvChargerEntity, BinarySensorEntity):
    """On with a charger fault or while the charger cannot be reached."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self,
        coordinator: SolarCubeEvCoordinator,
        entry: ConfigEntry,
        unique_id_prefix: str,
        charger: str,
    ) -> None:
        super().__init__(
            coordinator,
            entry=entry,
            unique_id_prefix=unique_id_prefix,
            charger=charger,
            role="problem",
            name="Problem",
        )

    @property
    def is_on(self) -> bool | None:
        fields = self._fields
        return None if fields is None else charger_problem(fields)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._discovery_attributes()

