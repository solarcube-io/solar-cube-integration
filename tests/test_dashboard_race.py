"""The storage dashboard import runs one call at a time.

Setup imports the dashboards, and so do the helpers added once Home Assistant has
started, at once when it already has (e.g. after an optional dashboard was
ticked). Side by side, both found a new dashboard missing and the second failed
to create it ('The URL "..." is already in use'), so the import was reported as
incomplete. These tests use Home Assistant's own Lovelace: its dashboards
collection reaches the disk only seconds after a create, so a collection loaded
anew right after does not list the new dashboard yet.
"""
from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.solar_cube as sc
from custom_components.solar_cube import const as C

from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import DashboardsCollection
from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.setup import async_setup_component

BASE_DATA = {
    CONF_NAME: "Solar Cube",
    CONF_URL: "http://influx:8086",
    CONF_TOKEN: "tok",
    C.CONF_ORG: "solarcube",
    C.CONF_DATA_BUCKET: "db",
    C.CONF_AGENTS_BUCKET: "agents",
    C.CONF_IMPORT_DASHBOARDS: True,
    C.CONF_CONFIGURE_ENERGY_DASHBOARD: False,
    C.CONF_RUN_FRONTEND_INSTALLER: False,
    C.CONF_LANGUAGE: "en",
    # The optional dashboard whose import showed the race.
    C.CONF_DASHBOARD_EV: True,
}
EV = "solar-cube-ev"


@pytest.fixture
async def lovelace(hass, tmp_path) -> None:
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "lovelace", {})


@pytest.fixture
def creations():
    """The url_path of every dashboard created, in order."""
    created: list[str] = []
    original = DashboardsCollection.async_create_item

    async def _spy(self, data):
        created.append(data["url_path"])
        return await original(self, data)

    with patch.object(DashboardsCollection, "async_create_item", _spy):
        yield created


def make_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=C.DOMAIN, unique_id=C.DOMAIN, title="Solar Cube", data=BASE_DATA
    )
    entry.add_to_hass(hass)
    sc._domain_data(hass)[C.DATA_ENTRIES][entry.entry_id] = {}
    return entry


async def seed(hass, entry) -> bool:
    return await sc._async_ensure_storage_dashboards(
        hass, entry, {**entry.data, **entry.options}
    )


def shipped_urls() -> list[str]:
    """The dashboards the entry imports: the defaults and the ticked optional ones."""
    return sorted(
        spec["url_path"]
        for spec in C.DASHBOARD_SPECS["en"]
        if not spec.get("option") or BASE_DATA.get(spec["option"])
    )


class TestOneImportAtATime:
    async def test_two_calls_side_by_side_create_each_dashboard_once(
        self, hass, lovelace, creations, caplog
    ) -> None:
        entry = make_entry(hass)

        await asyncio.gather(seed(hass, entry), seed(hass, entry))

        assert EV in shipped_urls()
        assert sorted(creations) == shipped_urls()
        assert "did not complete" not in caplog.text
        assert "already in use" not in caplog.text
        assert sorted(entry.options[C.OPT_SEEDED_DASHBOARDS]) == shipped_urls()
        assert sorted(
            url for url in hass.data[LOVELACE_DATA].dashboards if url
        ) == shipped_urls()

    async def test_a_call_right_after_another_sees_its_new_dashboards(
        self, hass, lovelace, creations, caplog
    ) -> None:
        """One after the other is not enough on its own: the collection the
        second call loads does not list the new dashboards yet."""
        entry = make_entry(hass)

        await seed(hass, entry)
        fresh = DashboardsCollection(hass)
        await fresh.async_load()
        assert EV not in {item["url_path"] for item in fresh.async_items()}
        await seed(hass, entry)

        assert sorted(creations) == shipped_urls()
        assert "did not complete" not in caplog.text

    async def test_a_dashboard_the_user_deleted_is_created_again(
        self, hass, lovelace, creations, caplog
    ) -> None:
        """Only a dashboard that is still registered counts as existing."""
        entry = make_entry(hass)
        await seed(hass, entry)

        # What deleting it in the UI does to the running Lovelace.
        hass.data[LOVELACE_DATA].dashboards.pop(EV)
        async_remove_panel(hass, EV)
        await seed(hass, entry)

        assert creations.count(EV) == 2
        assert EV in hass.data[LOVELACE_DATA].dashboards
        assert "did not complete" not in caplog.text
