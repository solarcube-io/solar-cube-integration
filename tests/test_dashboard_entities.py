"""The shipped dashboards must point at entities that actually exist.

The dashboards and the Energy dashboard template name the Solar Cube sensors by
placeholder ids (the ids Home Assistant gave them before 2026.4), which the
integration resolves through the entity registry by unique id when it writes
them (entity_ids). The appliance imports them automatically and its users cannot
repoint a broken card, so the contract is checked against a real setup:

* every id a template names has a mapping (or is another integration's), and
* the resolved dashboards point only at entities a fresh install has, under
  every naming rule Home Assistant applies. The suite runs on the oldest core we
  support, so the rules of 2026.4 and later are emulated (``naming`` fixture).

Besides our sensors, two kinds of entities are legitimate: the cost sensors
``homeassistant.components.energy`` derives from the Energy dashboard template,
and the helpers other integrations provide (FOREIGN).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube import _site_entity_ids, _with_site_entity_ids
from custom_components.solar_cube import const as C
from custom_components.solar_cube.entity_ids import (
    ENERGY_COST_SENSORS,
    dashboard_entity_ids,
)
from custom_components.solar_cube.sensor import dashboard_entity_keys

from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.helpers import entity_platform
from homeassistant.helpers import entity_registry as er

DASHBOARDS = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "solar_cube"
    / "dashboards"
)
DASHBOARD_FILES = sorted(DASHBOARDS.glob("*_solar_cube*.yaml"))
TEMPLATE_FILES = [*sorted(DASHBOARDS.glob("*.yaml")), DASHBOARDS / "energy.json"]

# Ids of other integrations' entities, and services, the templates name: the
# Met.no weather (resolved separately), the local calendar and MeteoAlarm.
FOREIGN = {
    "weather.forecast_home",
    "calendar.solar_cube",
    "binary_sensor.meteoalarm",
    "calendar.get_events",
    "calendar.create_event",
}
ENTITY_ID = re.compile(r"(?<![\w.])(?:sensor|binary_sensor|weather|calendar)\.[a-z0-9_]+")

ENTRY_DATA = {
    CONF_NAME: "Solar Cube",
    CONF_URL: "http://influx:8086",
    CONF_TOKEN: "tok",
    C.CONF_ORG: "solarcube",
    C.CONF_DATA_BUCKET: "db",
    C.CONF_AGENTS_BUCKET: "agents",
    C.CONF_IMPORT_DASHBOARDS: False,
    C.CONF_CONFIGURE_ENERGY_DASHBOARD: False,
    C.CONF_RUN_FRONTEND_INSTALLER: False,
}


def prefixed_by(*parts: str):
    """Home Assistant 2026.4+'s object id of an entity that does not suggest
    one: the area's name (2026.7+, when the device has an area) and the device's
    name in front of the entity's name, whatever its ``has_entity_name``, a name
    already starting with the device's stripped first
    (EntityRegistry._async_generate_entity_id)."""

    def object_id(entity, device):
        name = entity.suggested_object_id
        if device is None or not name:
            return name
        device_name = device.name_by_user or device.name
        if name.casefold().startswith(device_name.casefold()):
            name = name[len(device_name) :].lstrip(" -:")
        return " ".join((*parts, device_name, name))

    return object_id


@pytest.fixture(params=["legacy", "device", "area"])
def naming(request):
    """Home Assistant's naming rule for new entities: the test core's (before
    2026.4), 2026.4's (the device's name first) and 2026.7's with the device in
    an area, the latter two emulated on the test core."""
    if request.param == "legacy":
        yield request.param
        return
    parts = ("Garage",) if request.param == "area" else ()
    with patch.object(
        entity_platform, "async_calculate_suggested_object_id", prefixed_by(*parts)
    ):
        yield request.param


@pytest.fixture
async def fresh_install(hass, naming) -> MockConfigEntry:
    """A fresh install, set up under the naming rule."""
    with patch("custom_components.solar_cube.SolarCubeApi", autospec=True) as api_cls:
        api = api_cls.return_value
        api.async_query_last_batch = AsyncMock(return_value={})
        api.async_get_forecast = AsyncMock(return_value=[])
        api.async_get_optimal_actions = AsyncMock(return_value=[])
        api.async_get_load_advice = AsyncMock(return_value={})
        api.async_get_charging_sessions = AsyncMock(return_value={})
        api.async_get_ev_chargers = AsyncMock(
            return_value={"chargers": {}, "controllers": {}}
        )
        api.async_get_hvac_devices = AsyncMock(
            return_value={"devices": {}, "controllers": {}}
        )
        api.close = MagicMock()
        entry = MockConfigEntry(
            domain=C.DOMAIN, unique_id=C.DOMAIN, title="Solar Cube", data=ENTRY_DATA
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def created(hass, entry) -> set[str]:
    """Entity ids the install has."""
    registry = er.async_get(hass)
    return {
        e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }


def referenced(config) -> set[str]:
    """Entity ids a (resolved) template names."""
    return set(ENTITY_ID.findall(json.dumps(config)))


def load(path: Path):
    text = path.read_text("utf-8")
    return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)


def energy_template() -> dict:
    return json.loads((DASHBOARDS / "energy.json").read_text("utf-8"))


def energy_cost_entity_ids() -> set[str]:
    """Cost sensors Home Assistant derives from our Energy dashboard template.

    When a grid flow carries a price, ``homeassistant.components.energy`` creates
    ``<stat>_cost`` / ``<stat>_compensation`` sensors. They belong to the energy
    integration rather than to this one, so they never show up among our config
    entry's registry entries -- but the panel legitimately uses them, and v0.1.9
    deleted this integration's own duplicates precisely because they exist.

    Derived with Home Assistant's own SOURCE_ADAPTERS so the rule cannot drift.
    """
    from homeassistant.components.energy.sensor import SOURCE_ADAPTERS

    derived: set[str] = set()
    for source in energy_template()["data"]["energy_sources"]:
        for adapter in SOURCE_ADAPTERS:
            if adapter.source_type != source["type"]:
                continue
            flows = source.get(adapter.flow_type) if adapter.flow_type else [source]
            for flow in flows or []:
                stat = flow.get(adapter.stat_energy_key)
                priced = (
                    flow.get(adapter.total_money_key)
                    or flow.get("entity_energy_price")
                    or flow.get("number_energy_price") is not None
                )
                if stat and priced:
                    derived.add(f"{stat}_{adapter.entity_id_suffix}")
    return derived


@pytest.mark.parametrize("path", TEMPLATE_FILES, ids=lambda p: p.name)
def test_every_id_a_template_names_has_a_mapping(path) -> None:
    """A placeholder without a mapping would reach the site as it is."""
    cost_sensors = {f"{source}_{suffix}" for source, suffix in ENERGY_COST_SENSORS}
    known = set(dashboard_entity_keys()) | cost_sensors | FOREIGN
    unknown = sorted(referenced(load(path)) - known)
    assert not unknown, f"{path.name} names ids without a mapping: {unknown}"


@pytest.mark.parametrize("naming", ["legacy"], indirect=True)
async def test_the_placeholders_are_the_ids_before_2026_4(hass, fresh_install) -> None:
    """Under the test core's rule the sensors get exactly the placeholder ids,
    and every placeholder belongs to a sensor the platform adds."""
    keys = dashboard_entity_keys()
    assert dashboard_entity_ids(hass, fresh_install) == {}
    assert set(keys) <= created(hass, fresh_install)
    registry = er.async_get(hass)
    for placeholder, key in keys.items():
        assert registry.async_get(placeholder).unique_id == f"{C.DOMAIN}_{key}"


@pytest.mark.parametrize("path", DASHBOARD_FILES, ids=lambda p: p.name)
async def test_the_resolved_dashboards_name_existing_entities(
    hass, fresh_install, path
) -> None:
    mapping = _site_entity_ids(hass, fresh_install)
    resolved = _with_site_entity_ids(load(path), mapping)
    # The energy integration creates the cost sensors, named after the resolved
    # sources, once the Energy dashboard names them.
    cost_sensors = {mapping.get(cost, cost) for cost in energy_cost_entity_ids()}
    available = created(hass, fresh_install) | cost_sensors | FOREIGN
    missing = sorted(referenced(resolved) - available)
    assert not missing, f"{path.name} points at entities that do not exist: {missing}"


async def test_the_resolved_energy_template_names_existing_sensors(
    hass, fresh_install
) -> None:
    """A typo here does not raise: Home Assistant stores the preference happily
    and the corresponding graph is simply blank forever."""
    mapping = _site_entity_ids(hass, fresh_install)
    resolved = _with_site_entity_ids(energy_template(), mapping)
    missing = sorted(referenced(resolved) - created(hass, fresh_install))
    assert not missing, f"energy.json points at non-existent entities: {missing}"


async def test_the_cost_sensors_resolved_on_the_site_are_the_templates() -> None:
    """The integration looks the panel's cost sensors up by the template's priced
    grid flows (entity_ids.ENERGY_COST_SENSORS); they must not drift apart."""
    assert {
        f"{source}_{suffix}" for source, suffix in ENERGY_COST_SENSORS
    } == energy_cost_entity_ids()


async def test_cost_sensors_the_panel_uses_stay_derivable() -> None:
    """The panel's import/export value rows depend on the energy template.

    If a future edit drops the price from a grid flow, Home Assistant stops
    creating these and the card silently goes unavailable.
    """
    derived = energy_cost_entity_ids()
    for entity_id in (
        "sensor.grid_buy_active_energy_total_cost",
        "sensor.grid_sell_active_energy_total_compensation",
    ):
        assert entity_id in derived, (
            f"{entity_id} is used by the panel but is no longer derivable from "
            "dashboards/energy.json"
        )


def _cards_titled(node, wanted: str, out: list) -> None:
    if isinstance(node, dict):
        if node.get("title") == wanted:
            out.extend(node["entities"])
        for value in node.values():
            _cards_titled(value, wanted, out)
    elif isinstance(node, list):
        for value in node:
            _cards_titled(value, wanted, out)


async def test_savings_card_shows_a_total() -> None:
    """The panel's savings card must end with the lifetime total."""
    for lang, title in (
        ("en", "Storage optimisation savings"),
        ("pl", "Oszczędności z pracy magazynu"),
    ):
        data = yaml.safe_load(
            (DASHBOARDS / f"panel_solar_cube_{lang}.yaml").read_text("utf-8")
        )
        found: list[dict] = []
        _cards_titled(data, title, found)
        assert found, f"{lang}: savings card not found"

        entities = [e["entity"] for e in found]
        assert entities[-1] == "sensor.solar_cube_optimised_energy_total_savings", (
            f"{lang}: total savings must be the last row, got {entities}"
        )
        assert "sensor.hourly_optimisation_savings" not in entities, (
            f"{lang}: the hourly row should have been removed"
        )
