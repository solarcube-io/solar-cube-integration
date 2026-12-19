"""The dashboards and the Energy dashboard follow the ids Home Assistant gave
the Solar Cube sensors on a site, whatever its naming rule or the user's renames,
and the energy integration's cost sensors."""
from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.solar_cube as solar_cube
from custom_components.solar_cube import const as C
from custom_components.solar_cube.entity_ids import (
    ENERGY_COST_SENSORS,
    async_remove_stale_energy_cost_entities,
    async_repair_energy_sources,
    dashboard_entity_ids,
    energy_cost_entity_ids,
    energy_cost_unique_id,
)
from custom_components.solar_cube.sensor import dashboard_entity_keys

from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

DASHBOARDS = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "solar_cube"
    / "dashboards"
)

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

BUY = "sensor.grid_buy_active_energy_total"
SELL = "sensor.grid_sell_active_energy_total"
KEYS = dashboard_entity_keys()
PANEL = "panel-solar-cube"
HISTORY = "historia-solar-cube"


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    config_entry = MockConfigEntry(
        domain=C.DOMAIN, unique_id=C.DOMAIN, title="Solar Cube", data=ENTRY_DATA
    )
    config_entry.add_to_hass(hass)
    return config_entry


def add_device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    """The integration's device, as _device_info registers it."""
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(C.DOMAIN, C.DOMAIN)},
        name="Solar Cube",
        manufacturer="Solar Cube",
        model="Solar Cube HEMS",
    )


@pytest.fixture
def device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    return add_device(hass, entry)


def register(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    device: dr.DeviceEntry,
    placeholder: str,
    entity_id: str,
) -> er.RegistryEntry:
    """The Solar Cube sensor a placeholder stands for, registered as ``entity_id``."""
    return er.async_get(hass).async_get_or_create(
        "sensor",
        C.DOMAIN,
        f"{C.DOMAIN}_{KEYS[placeholder]}",
        suggested_object_id=entity_id.removeprefix("sensor."),
        config_entry=entry,
        device_id=device.id,
    )


def device_prefixed(placeholder: str) -> str:
    """The id Home Assistant 2026.4+ gives a sensor of the "Solar Cube" device."""
    object_id = placeholder.removeprefix("sensor.")
    if not object_id.startswith("solar_cube_"):
        object_id = f"solar_cube_{object_id}"
    return f"sensor.{object_id}"


def area_prefixed(placeholder: str) -> str:
    """The id Home Assistant 2026.7+ gives it with the device in the "Garage"."""
    return device_prefixed(placeholder).replace("sensor.", "sensor.garage_")


def register_all(hass, entry, device, naming=device_prefixed) -> dict[str, str]:
    """Every sensor the dashboards name, as an install made under ``naming``
    registered it; returns the ids by placeholder."""
    for placeholder in KEYS:
        register(hass, entry, device, placeholder, naming(placeholder))
    return {placeholder: naming(placeholder) for placeholder in KEYS}


def register_cost_sensor(
    hass: HomeAssistant, prefix: str, suffix: str, object_id: str
) -> er.RegistryEntry:
    """A cost sensor of the energy integration, keyed on ``prefix``."""
    return er.async_get(hass).async_get_or_create(
        "sensor",
        "energy",
        energy_cost_unique_id(prefix, suffix),
        suggested_object_id=object_id,
    )


class TestDashboardEntityIds:
    async def test_the_placeholder_table_comes_from_the_sensor_definitions(self) -> None:
        assert KEYS["sensor.hourly_pv_energy"] == "hourly_pv_energy"
        assert KEYS["sensor.solar_cube_grid_active_power"] == "grid_active_power"
        # The name gives the placeholder, not the key.
        assert KEYS["sensor.solar_cube_grid_l1_voltage"] == "grid_voltage_l1"
        assert KEYS["sensor.optimal_gb_6h"] == "optimal_gb_6h"
        assert KEYS["sensor.solar_cube_energy_forecast"] == "forecast"

    async def test_each_naming_resolves_to_the_registered_id(
        self, hass, entry, device
    ) -> None:
        register(hass, entry, device, "sensor.hourly_pv_energy", "sensor.solar_cube_hourly_pv_energy")
        register(
            hass,
            entry,
            device,
            "sensor.solar_cube_grid_active_power",
            "sensor.garage_solar_cube_grid_active_power",
        )
        register(hass, entry, device, "sensor.daily_pv_energy", "sensor.my_pv_today")
        register(hass, entry, device, "sensor.pv_active_energy_total", "sensor.pv_active_energy_total")

        assert dashboard_entity_ids(hass, entry) == {
            "sensor.hourly_pv_energy": "sensor.solar_cube_hourly_pv_energy",
            "sensor.solar_cube_grid_active_power": "sensor.garage_solar_cube_grid_active_power",
            "sensor.daily_pv_energy": "sensor.my_pv_today",
        }

    async def test_other_integrations_sensors_do_not_count(self, hass, entry) -> None:
        er.async_get(hass).async_get_or_create(
            "sensor", "other", f"{C.DOMAIN}_hourly_pv_energy", suggested_object_id="x"
        )
        assert dashboard_entity_ids(hass, entry) == {}


def test_only_whole_entity_ids_are_replaced() -> None:
    mapping = {"sensor.x_cost": "sensor.x_cost_2", "sensor.x": "sensor.solar_cube_x"}
    card = {
        "entity": "sensor.x_cost",
        "source": "sensor.x",
        "other": "sensor.x_cost_2",
        "longer": "sensor.x_cost_today",
        "domain": "binary_sensor.x_cost",
        "template": "{{ states('sensor.x_cost') }} {{ states.sensor.x.state }}",
    }

    assert solar_cube._with_site_entity_ids(card, mapping) == {
        "entity": "sensor.x_cost_2",
        "source": "sensor.solar_cube_x",
        "other": "sensor.x_cost_2",
        "longer": "sensor.x_cost_today",
        "domain": "binary_sensor.x_cost",
        "template": "{{ states('sensor.x_cost_2') }} {{ states.sensor.solar_cube_x.state }}",
    }


class TestEnergyCostSensors:
    async def test_the_unique_ids_are_the_energy_integrations(self, hass) -> None:
        """energy_cost_unique_id must follow EnergyCostSensor.unique_id, which keys
        on the source's entity id until the source is registered."""
        from homeassistant.components.energy import sensor as energy_sensor

        adapters = [*energy_sensor.SOURCE_ADAPTERS]
        if (export := getattr(energy_sensor, "GRID_EXPORT_ADAPTER", None)) is not None:
            adapters.append(export)

        for source, suffix in ENERGY_COST_SENSORS:
            adapter = next(
                a
                for a in adapters
                if a.source_type == "grid" and a.entity_id_suffix == suffix
            )
            cost = energy_sensor.EnergyCostSensor(
                adapter, {adapter.stat_energy_key: source, "entity_energy_price": "sensor.price"}
            )
            cost.hass = hass
            assert cost.entity_id == f"{source}_{suffix}"
            assert cost.unique_id == energy_cost_unique_id(source, suffix)

            registered = er.async_get(hass).async_get_or_create(
                "sensor", C.DOMAIN, source, suggested_object_id=source.split(".")[1]
            )
            assert cost.unique_id == energy_cost_unique_id(registered.id, suffix)

    async def test_the_panel_follows_the_cost_sensors_on_the_site(
        self, hass, entry, device
    ) -> None:
        buy = register(hass, entry, device, BUY, "sensor.solar_cube_grid_buy_active_energy_total")
        register(hass, entry, device, SELL, "sensor.solar_cube_grid_sell_active_energy_total")
        register_cost_sensor(hass, buy.id, "cost", "solar_cube_grid_buy_active_energy_total_cost_2")
        entity_ids = dashboard_entity_ids(hass, entry)

        assert energy_cost_entity_ids(hass, entity_ids) == {
            f"{BUY}_cost": "sensor.solar_cube_grid_buy_active_energy_total_cost_2",
            # Not created yet: named after its source, as the energy integration will.
            f"{SELL}_compensation": "sensor.solar_cube_grid_sell_active_energy_total_compensation",
        }

    async def test_a_hand_fixed_install_follows_the_cost_2_sensors(
        self, hass, entry, device
    ) -> None:
        buy = register(hass, entry, device, BUY, BUY)
        register_cost_sensor(hass, buy.id, "cost", "grid_buy_active_energy_total_cost_2")

        assert energy_cost_entity_ids(hass, dashboard_entity_ids(hass, entry)) == {
            f"{BUY}_cost": f"{BUY}_cost_2"
        }

    async def test_legacy_ids_need_nothing(self, hass, entry, device) -> None:
        buy = register(hass, entry, device, BUY, BUY)
        register_cost_sensor(hass, buy.id, "cost", "grid_buy_active_energy_total_cost")

        assert energy_cost_entity_ids(hass, dashboard_entity_ids(hass, entry)) == {}

    async def test_one_keyed_on_a_registered_sources_entity_id_is_removed(
        self, hass, entry, device
    ) -> None:
        source = register(hass, entry, device, BUY, BUY)
        stale = register_cost_sensor(hass, BUY, "cost", "grid_buy_active_energy_total_cost")
        current = register_cost_sensor(
            hass, source.id, "cost", "grid_buy_active_energy_total_cost_2"
        )

        assert async_remove_stale_energy_cost_entities(hass, {}) is False
        ent_reg = er.async_get(hass)
        assert ent_reg.async_get(stale.entity_id) is None
        assert ent_reg.async_get(current.entity_id) is not None

    async def test_one_keyed_on_a_placeholder_that_does_not_exist_is_removed(
        self, hass, entry, device
    ) -> None:
        register(hass, entry, device, BUY, "sensor.solar_cube_grid_buy_active_energy_total")
        stale = register_cost_sensor(hass, BUY, "cost", "grid_buy_active_energy_total_cost")

        async_remove_stale_energy_cost_entities(hass, dashboard_entity_ids(hass, entry))
        assert er.async_get(hass).async_get(stale.entity_id) is None

    async def test_one_keyed_on_an_existing_unregistered_entity_stays(
        self, hass, entry, device
    ) -> None:
        """An entity of the user's without a unique id under the placeholder:
        the energy integration rightly keys on its entity id."""
        register(hass, entry, device, BUY, "sensor.solar_cube_grid_buy_active_energy_total")
        hass.states.async_set(BUY, "1")
        kept = register_cost_sensor(hass, BUY, "cost", "grid_buy_active_energy_total_cost")

        async_remove_stale_energy_cost_entities(hass, dashboard_entity_ids(hass, entry))
        assert er.async_get(hass).async_get(kept.entity_id) is not None

    async def test_one_whose_source_is_not_registered_stays(self, hass) -> None:
        kept = register_cost_sensor(hass, BUY, "cost", "grid_buy_active_energy_total_cost")

        assert async_remove_stale_energy_cost_entities(hass, {}) is False
        assert er.async_get(hass).async_get(kept.entity_id) is not None

    async def test_removing_a_running_one_asks_for_a_restart(
        self, hass, entry, device
    ) -> None:
        register(hass, entry, device, BUY, BUY)
        stale = register_cost_sensor(hass, BUY, "cost", "grid_buy_active_energy_total_cost")
        hass.states.async_set(stale.entity_id, "0.0")

        assert async_remove_stale_energy_cost_entities(hass, {}) is True


async def energy_manager(hass: HomeAssistant, sources: list):
    """Home Assistant's energy preferences, holding ``sources``."""
    from homeassistant.components.energy.data import async_get_manager

    hass.config.components.add("energy")
    manager = await async_get_manager(hass)
    manager.data = {
        "energy_sources": sources,
        "device_consumption": [],
        "device_consumption_water": [],
    }
    return manager


def energy_template_sources() -> list:
    return json.loads((DASHBOARDS / "energy.json").read_text("utf-8"))["data"][
        "energy_sources"
    ]


class TestRepairEnergySources:
    async def test_dead_placeholders_point_at_the_sensors(self, hass, entry, device) -> None:
        ids = register_all(hass, entry, device)
        manager = await energy_manager(hass, energy_template_sources())

        replaced = await async_repair_energy_sources(hass, dashboard_entity_ids(hass, entry))

        # The "Solar Cube ..." names keep their ids under the device-name rule.
        assert replaced == [
            "sensor.ess_charged_energy",
            "sensor.ess_discharged_energy",
            BUY,
            SELL,
            "sensor.pv_active_energy_total",
        ]
        sources = manager.data["energy_sources"]
        grid = next(s for s in sources if s["type"] == "grid")
        assert grid["flow_from"][0]["stat_energy_from"] == ids[BUY]
        assert grid["flow_to"][0]["stat_energy_to"] == ids[SELL]
        assert grid["flow_from"][0]["entity_energy_price"] == "sensor.solar_cube_buy_energy_price"
        solar = next(s for s in sources if s["type"] == "solar")
        assert solar["stat_energy_from"] == ids["sensor.pv_active_energy_total"]

    async def test_an_area_prefixed_install_is_repaired_too(self, hass, entry, device) -> None:
        ids = register_all(hass, entry, device, area_prefixed)
        manager = await energy_manager(hass, energy_template_sources())

        await async_repair_energy_sources(hass, dashboard_entity_ids(hass, entry))

        grid = next(s for s in manager.data["energy_sources"] if s["type"] == "grid")
        assert grid["flow_from"][0]["entity_energy_price"] == ids["sensor.solar_cube_buy_energy_price"]
        assert grid["power"][0]["stat_rate"] == ids["sensor.solar_cube_grid_active_power"]

    async def test_sources_the_user_chose_stay(self, hass, entry, device) -> None:
        register_all(hass, entry, device)
        hass.states.async_set("sensor.my_pv_meter", "1")
        er.async_get(hass).async_get_or_create(
            "sensor", "template", "batt", suggested_object_id="ess_discharged_energy"
        )
        sources = [
            {"type": "solar", "stat_energy_from": "sensor.my_pv_meter"},
            # An entity of the user's under a placeholder's id, and an id of
            # the user's that does not exist (not ours to repair).
            {
                "type": "battery",
                "stat_energy_from": "sensor.ess_discharged_energy",
                "stat_energy_to": "sensor.gone",
            },
        ]
        manager = await energy_manager(hass, sources)

        assert await async_repair_energy_sources(hass, dashboard_entity_ids(hass, entry)) == []
        assert manager.data["energy_sources"] == sources

    async def test_nothing_without_the_energy_integration(self, hass, entry, device) -> None:
        register_all(hass, entry, device)
        assert await async_repair_energy_sources(hass, dashboard_entity_ids(hass, entry)) == []


class FakeStore:
    """Stands in for LovelaceStorage: one config document per url_path."""

    documents: ClassVar[dict[str, dict]] = {}

    def __init__(self, hass, item):
        self.url_path = item["url_path"]

    async def async_load(self, force):
        from homeassistant.components.lovelace.dashboard import ConfigNotFound

        if self.url_path not in self.documents:
            raise ConfigNotFound
        return self.documents[self.url_path]

    async def async_save(self, config):
        self.documents[self.url_path] = config

    async def async_delete(self):
        self.documents.pop(self.url_path, None)


SPECS = [spec for spec in C.DASHBOARD_SPECS["en"] if not spec.get("option")]


def shipped(spec) -> dict:
    return yaml.safe_load((DASHBOARDS / spec["filename"]).read_text("utf-8"))


@pytest.fixture
async def lovelace(hass, tmp_path):
    """Lovelace's storage patched out, holding the dashboards as 0.5.1 imported
    them (the shipped ones as they are); yields their fingerprints."""
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "lovelace", {})
    FakeStore.documents = {spec["url_path"]: shipped(spec) for spec in SPECS}
    items = [{"url_path": spec["url_path"], "id": spec["url_path"]} for spec in SPECS]
    collection = MagicMock()
    collection.async_load = AsyncMock()
    collection.async_items = MagicMock(return_value=items)
    with (
        patch(
            "homeassistant.components.lovelace.dashboard.DashboardsCollection",
            return_value=collection,
        ),
        patch("homeassistant.components.lovelace.dashboard.LovelaceStorage", FakeStore),
        patch.object(solar_cube, "async_register_built_in_panel", MagicMock()),
    ):
        yield {
            spec["url_path"]: solar_cube._config_fingerprint(shipped(spec))
            for spec in SPECS
        }


@pytest.fixture
def mock_api():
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
        yield api


def installed(hass, seeded: dict[str, str]) -> MockConfigEntry:
    """The config entry of an install whose dashboards 0.5.1 imported."""
    config_entry = MockConfigEntry(
        domain=C.DOMAIN,
        unique_id=C.DOMAIN,
        title="Solar Cube",
        data={**ENTRY_DATA, C.CONF_IMPORT_DASHBOARDS: True},
        options={
            C.OPT_STORAGE_DASHBOARDS_IMPORTED: True,
            C.OPT_SEEDED_DASHBOARDS: seeded,
        },
    )
    config_entry.add_to_hass(hass)
    return config_entry


async def start(hass, entry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def document(url_path: str) -> str:
    return json.dumps(FakeStore.documents[url_path])


class TestUpdate:
    async def test_an_install_made_on_2026_4_or_later_converges(
        self, hass, lovelace, mock_api
    ) -> None:
        """Dashboards and Energy preferences 0.5.1 wrote with the placeholders,
        which do not exist there."""
        entry = installed(hass, lovelace)
        ids = register_all(hass, entry, add_device(hass, entry))
        stale = register_cost_sensor(hass, BUY, "cost", "grid_buy_active_energy_total_cost")
        manager = await energy_manager(hass, energy_template_sources())

        await start(hass, entry)

        for placeholder, entity_id in ids.items():
            for url_path in (PANEL, HISTORY):
                assert f'"{placeholder}"' not in document(url_path) or placeholder == entity_id
        assert '"sensor.solar_cube_hourly_pv_energy"' in document(PANEL)
        assert '"sensor.solar_cube_grid_buy_active_energy_total_cost"' in document(PANEL)
        assert '"sensor.solar_cube_hourly_grid_buy_energy"' in document(HISTORY)
        grid = next(s for s in manager.data["energy_sources"] if s["type"] == "grid")
        assert grid["flow_from"][0]["stat_energy_from"] == ids[BUY]
        assert er.async_get(hass).async_get(stale.entity_id) is None
        assert ir.async_get(hass).async_get_issue(C.DOMAIN, C.ISSUE_DASHBOARDS_OUTDATED) is None

    async def test_an_area_prefixed_install_converges(self, hass, lovelace, mock_api) -> None:
        entry = installed(hass, lovelace)
        register_all(hass, entry, add_device(hass, entry), area_prefixed)

        await start(hass, entry)

        assert '"sensor.garage_solar_cube_hourly_pv_energy"' in document(PANEL)
        assert '"sensor.garage_solar_cube_grid_active_power"' in document(PANEL)
        assert '"sensor.hourly_pv_energy"' not in document(PANEL)

    async def test_an_install_fixed_by_hand_to_the_legacy_ids_stays_as_it_is(
        self, hass, lovelace, mock_api
    ) -> None:
        entry = installed(hass, lovelace)
        register_all(hass, entry, add_device(hass, entry), lambda placeholder: placeholder)
        documents = {url_path: document(url_path) for url_path in FakeStore.documents}
        manager = await energy_manager(hass, energy_template_sources())

        await start(hass, entry)

        assert {url_path: document(url_path) for url_path in FakeStore.documents} == documents
        assert manager.data["energy_sources"] == energy_template_sources()
        assert entry.options[C.OPT_SEEDED_DASHBOARDS] == lovelace

    async def test_an_edited_dashboard_is_reported_not_overwritten(
        self, hass, lovelace, mock_api
    ) -> None:
        entry = installed(hass, lovelace)
        register_all(hass, entry, add_device(hass, entry))
        FakeStore.documents[PANEL]["title"] = "Mine"
        edited = document(PANEL)

        await start(hass, entry)

        assert document(PANEL) == edited
        assert ir.async_get(hass).async_get_issue(C.DOMAIN, C.ISSUE_DASHBOARDS_OUTDATED)
        # The unedited ones follow.
        assert '"sensor.solar_cube_hourly_grid_buy_energy"' in document(HISTORY)

    async def test_an_unedited_dashboard_follows_a_renamed_entity(
        self, hass, lovelace, mock_api
    ) -> None:
        entry = installed(hass, lovelace)
        await start(hass, entry)
        assert '"sensor.hourly_pv_energy"' in document(PANEL)

        er.async_get(hass).async_update_entity(
            "sensor.hourly_pv_energy", new_entity_id="sensor.pv_this_hour"
        )
        await solar_cube._async_ensure_storage_dashboards(
            hass, entry, {**entry.data, **entry.options}
        )

        assert '"sensor.pv_this_hour"' in document(PANEL)
        assert '"sensor.hourly_pv_energy"' not in document(PANEL)


@pytest.fixture
def config_dir(hass, tmp_path: Path) -> Path:
    hass.config.config_dir = str(tmp_path)
    return tmp_path


def energy_entry(hass) -> MockConfigEntry:
    config_entry = MockConfigEntry(
        domain=C.DOMAIN,
        unique_id=C.DOMAIN,
        title="Solar Cube",
        data={**ENTRY_DATA, C.CONF_CONFIGURE_ENERGY_DASHBOARD: True},
    )
    config_entry.add_to_hass(hass)
    return config_entry


class TestEnergyDashboardAtSetup:
    async def test_it_names_the_sensors_as_registered(
        self, hass, config_dir, mock_api
    ) -> None:
        entry = energy_entry(hass)
        ids = register_all(hass, entry, add_device(hass, entry))

        await start(hass, entry)

        stored = json.loads((config_dir / ".storage" / "energy").read_text())
        grid = next(s for s in stored["data"]["energy_sources"] if s["type"] == "grid")
        assert grid["flow_from"][0]["stat_energy_from"] == ids[BUY]
        assert grid["flow_to"][0]["entity_energy_price"] == ids["sensor.solar_cube_sell_energy_price"]
        assert entry.options[C.CONF_CONFIGURE_ENERGY_DASHBOARD] is False

    async def test_it_is_configured_once_its_sensors_are_registered(
        self, hass, config_dir, mock_api
    ) -> None:
        entry = energy_entry(hass)

        await start(hass, entry)

        stored = json.loads((config_dir / ".storage" / "energy").read_text())
        grid = next(s for s in stored["data"]["energy_sources"] if s["type"] == "grid")
        assert grid["flow_from"][0]["stat_energy_from"] == BUY
        assert entry.options[C.CONF_CONFIGURE_ENERGY_DASHBOARD] is False

    async def test_it_waits_for_sensors_that_are_not_registered(
        self, hass, config_dir, mock_api, tmp_path, caplog
    ) -> None:
        packaged = tmp_path / "packaged"
        packaged.mkdir()
        (packaged / "energy.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "minor_version": 2,
                    "data": {
                        "energy_sources": [
                            {"type": "solar", "stat_energy_from": "sensor.not_registered"}
                        ]
                    },
                }
            )
        )
        entry = energy_entry(hass)

        with patch.object(solar_cube, "PACKAGED_DASHBOARDS_DIR", packaged):
            await start(hass, entry)

        assert not (config_dir / ".storage" / "energy").exists()
        assert entry.options[C.CONF_CONFIGURE_ENERGY_DASHBOARD] is True
        assert "sensor.not_registered" in caplog.text
