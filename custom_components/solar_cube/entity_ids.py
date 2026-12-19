"""The entity ids the shipped dashboards and the Energy dashboard use on a site.

The dashboards this integration ships, and the Energy dashboard template, name
its sensors by placeholder ids: the ids Home Assistant gave them before 2026.4
(sensor.hourly_pv_energy, sensor.solar_cube_grid_active_power). On a site the
ids follow Home Assistant's naming instead: since 2026.4 the device's name comes
first for every entity of a device (EntityRegistry._async_generate_entity_id),
since 2026.7 the area's too, and users may rename entities. So every placeholder
is resolved through the entity registry by the sensor's unique id when a
dashboard or the Energy dashboard is written.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from .const import DOMAIN
from .sensor import _unique_id_prefix, dashboard_entity_keys

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

LOGGER = logging.getLogger(__name__)

# The energy sensors of the Energy dashboard template's priced grid flows, with
# the suffix of the sensor Home Assistant's energy integration derives from each
# (homeassistant.components.energy.sensor.EnergyCostSensor): the cost of the
# energy bought and the compensation for the energy sold. The panel shows them.
ENERGY_COST_SENSORS: tuple[tuple[str, str], ...] = (
    ("sensor.grid_buy_active_energy_total", "cost"),
    ("sensor.grid_sell_active_energy_total", "compensation"),
)
ENERGY_PLATFORM = "energy"


def energy_cost_unique_id(prefix: str, suffix: str) -> str:
    """Unique id of the energy integration's cost sensor of a grid flow.

    ``prefix`` is the registry id of the energy sensor it prices, or that
    sensor's entity id while the sensor is not registered
    (EnergyCostSensor.unique_id).
    """
    return f"{prefix}_grid_{suffix}"


@callback
def dashboard_entity_ids(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str]:
    """The site's id of each sensor the dashboards name, by placeholder, where
    the two differ. A sensor that is not registered keeps its placeholder."""

    ent_reg = er.async_get(hass)
    prefix = _unique_id_prefix(entry)
    mapping: dict[str, str] = {}
    for placeholder, key in dashboard_entity_keys().items():
        entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{prefix}_{key}")
        if entity_id is not None and entity_id != placeholder:
            mapping[placeholder] = entity_id
    return mapping


@callback
def energy_cost_entity_ids(
    hass: HomeAssistant, entity_ids: Mapping[str, str]
) -> dict[str, str]:
    """The site's id of each cost sensor the panel shows, by placeholder, where
    the two differ.

    ``entity_ids`` is dashboard_entity_ids. The energy integration keys a cost
    sensor on the registry id of its source and names it after the source's
    entity id when it creates it; one not created yet gets that name, as long as
    it is free (otherwise ``…_2``, which the next start picks up).
    """

    ent_reg = er.async_get(hass)
    mapping: dict[str, str] = {}
    for placeholder, suffix in ENERGY_COST_SENSORS:
        source_id = entity_ids.get(placeholder, placeholder)
        if (source := ent_reg.async_get(source_id)) is None:
            continue
        current = ent_reg.async_get_entity_id(
            "sensor", ENERGY_PLATFORM, energy_cost_unique_id(source.id, suffix)
        )
        site = current or f"{source_id}_{suffix}"
        if site != f"{placeholder}_{suffix}":
            mapping[f"{placeholder}_{suffix}"] = site
    return mapping


def _strings(value: Any) -> Iterator[str]:
    """Every string in a nested value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _replace_values(value: Any, mapping: Mapping[str, str]) -> Any:
    """``value`` with every string equal to a key of ``mapping`` replaced."""
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, list):
        return [_replace_values(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: _replace_values(item, mapping) for key, item in value.items()}
    return value


async def async_repair_energy_sources(
    hass: HomeAssistant, entity_ids: Mapping[str, str]
) -> list[str]:
    """Point the Energy dashboard's references to placeholders that do not exist
    at the sensors they stand for; returns the placeholders replaced.

    Releases up to 0.5.1 wrote the template's placeholders, which do not exist on
    installs made on Home Assistant 2026.4 or later. Only such a reference is
    changed: a placeholder that is neither registered nor has a state, and whose
    sensor is registered under another id (``entity_ids``). A source pointing at
    an entity that exists is left as it is, whoever configured it.
    """

    if "energy" not in hass.config.components:
        return []
    # Imported only once the energy integration is loaded.
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    if not manager.data:
        return []

    ent_reg = er.async_get(hass)
    sources = manager.data["energy_sources"]
    named = set(_strings(sources))
    dead = {
        placeholder: entity_id
        for placeholder, entity_id in entity_ids.items()
        if placeholder in named
        and ent_reg.async_get(placeholder) is None
        and hass.states.get(placeholder) is None
    }
    if not dead:
        return []

    await manager.async_update({"energy_sources": _replace_values(sources, dead)})
    LOGGER.info(
        "Pointed the Energy dashboard at the Solar Cube sensors it named by ids "
        "that do not exist: %s",
        ", ".join(f"{placeholder} -> {site}" for placeholder, site in dead.items()),
    )
    return sorted(dead)


@callback
def async_remove_stale_energy_cost_entities(
    hass: HomeAssistant,
    entity_ids: Mapping[str, str],
    cost_sensors: Iterable[tuple[str, str]] = ENERGY_COST_SENSORS,
) -> bool:
    """Remove the energy integration's cost sensors that can no longer be
    provided; returns whether one of them was running.

    The energy integration keys a cost sensor on its source's entity id while
    the source is not registered, and on the source's registry id once it is.
    Keyed on the entity id of a source that is registered now, or of a
    placeholder that does not exist (async_repair_energy_sources points the
    Energy dashboard at its sensor instead), a cost sensor is never provided
    again, but keeps ``<source>_cost``: the one that works would get
    ``<source>_cost_2``.
    """

    ent_reg = er.async_get(hass)
    removed: list[str] = []
    running = False
    for placeholder, suffix in cost_sensors:
        source_id = entity_ids.get(placeholder, placeholder)
        for keyed_on in {placeholder, source_id}:
            registered = ent_reg.async_get(keyed_on) is not None
            gone = keyed_on != source_id and hass.states.get(keyed_on) is None
            if not (registered or gone):
                continue
            stale = ent_reg.async_get_entity_id(
                "sensor", ENERGY_PLATFORM, energy_cost_unique_id(keyed_on, suffix)
            )
            if stale is None:
                continue
            state = hass.states.get(stale)
            running |= state is not None and not state.attributes.get(ATTR_RESTORED)
            ent_reg.async_remove(stale)
            removed.append(stale)

    if removed:
        LOGGER.info(
            "Removed energy cost sensors no longer provided by Home Assistant: %s",
            ", ".join(removed),
        )
    return running
