"""Shipped dashboards must be able to reach an install that already has them.

The original import was one-shot: once a dashboard existed, a newer shipped copy
could never replace it, and there was no way to clear the marker from the UI.
Deleting the dashboard did not help either, because the marker was checked first.
These tests pin the four cases an upgrade has to tell apart.
"""
from __future__ import annotations

import pathlib
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.solar_cube as sc
from custom_components.solar_cube import const as C

from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.helpers import issue_registry as ir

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
}

SHIPPED_V1 = {"views": [{"title": "v1", "cards": []}]}
SHIPPED_V2 = {"views": [{"title": "v2", "cards": []}]}
USER_EDITED = {"views": [{"title": "mine", "cards": [{"type": "markdown"}]}]}
V0_1_0 = {"views": [{"title": "v0.1.0 leftover", "cards": []}]}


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


@pytest.fixture
def lovelace(hass, tmp_path):
    """Patch out Lovelace so the seeding logic can be exercised directly."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA

    FakeStore.documents = {}
    hass.config.config_dir = str(tmp_path)

    packaged = tmp_path / "packaged"
    packaged.mkdir()
    for spec in C.DASHBOARD_SPECS["en"]:
        (packaged / spec["filename"]).write_text(yaml.safe_dump(SHIPPED_V1))

    hass.data[LOVELACE_DATA] = MagicMock(dashboards={})

    created: list[dict] = []
    collection = MagicMock()
    collection.async_load = AsyncMock()
    collection.async_items = MagicMock(side_effect=lambda: list(created))

    async def _create(payload):
        item = {**payload, "id": payload["url_path"]}
        created.append(item)
        return item

    collection.async_create_item = AsyncMock(side_effect=_create)

    async def _delete(item_id):
        created[:] = [item for item in created if item["id"] != item_id]

    collection.async_delete_item = AsyncMock(side_effect=_delete)
    remove_panel = MagicMock()

    with (
        patch.object(sc, "PACKAGED_DASHBOARDS_DIR", packaged),
        patch("homeassistant.components.lovelace.dashboard.DashboardsCollection",
              return_value=collection),
        patch("homeassistant.components.lovelace.dashboard.LovelaceStorage", FakeStore),
        patch.object(sc, "async_register_built_in_panel", MagicMock()),
        patch.object(sc, "async_remove_panel", remove_panel),
    ):
        yield {"dir": packaged, "collection": collection, "remove_panel": remove_panel}


def ship(lovelace, config) -> None:
    for spec in C.DASHBOARD_SPECS["en"]:
        (lovelace["dir"] / spec["filename"]).write_text(yaml.safe_dump(config))


def make_entry(hass, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=C.DOMAIN, unique_id=C.DOMAIN, title="Solar Cube",
        data=BASE_DATA, options=options,
    )
    entry.add_to_hass(hass)
    sc._domain_data(hass)[C.DATA_ENTRIES][entry.entry_id] = {}
    return entry


async def seed(hass, entry, reapply: bool = False) -> bool:
    return await sc._async_ensure_storage_dashboards(
        hass, entry, {**entry.data, **entry.options}, reapply=reapply
    )


def first_url() -> str:
    return C.DASHBOARD_SPECS["en"][0]["url_path"]


class TestFirstInstall:
    async def test_absent_dashboards_are_created_and_seeded(
        self, hass, lovelace
    ) -> None:
        entry = make_entry(hass)
        assert await seed(hass, entry) is True
        assert FakeStore.documents[first_url()] == SHIPPED_V1
        assert entry.options[C.OPT_SEEDED_DASHBOARDS][first_url()]


class TestUpgrade:
    async def test_unchanged_shipped_copy_is_left_alone(self, hass, lovelace) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        before = dict(entry.options[C.OPT_SEEDED_DASHBOARDS])

        assert await seed(hass, entry) is False
        assert entry.options[C.OPT_SEEDED_DASHBOARDS] == before

    async def test_newer_shipped_copy_refreshes_an_untouched_dashboard(
        self, hass, lovelace
    ) -> None:
        """The case that was impossible before: an existing install picking up a
        corrected dashboard."""
        entry = make_entry(hass)
        await seed(hass, entry)
        assert FakeStore.documents[first_url()] == SHIPPED_V1

        ship(lovelace, SHIPPED_V2)
        assert await seed(hass, entry) is True
        assert FakeStore.documents[first_url()] == SHIPPED_V2

    async def test_an_untouched_dashboard_gets_the_sites_weather_entity(
        self, hass, lovelace
    ) -> None:
        """Seeded before Met.no was added; Met.no then named its forecast after the
        home location ("Dom"): the next run points the weather card at it."""
        from homeassistant.helpers import entity_registry as er

        weather_card = {"views": [{"cards": [{"type": "weather-forecast", "entity": "weather.forecast_home"}]}]}
        ship(lovelace, weather_card)
        entry = make_entry(hass)
        await seed(hass, entry)
        er.async_get(hass).async_get_or_create("weather", "met", "home", suggested_object_id="forecast_dom")

        assert await seed(hass, entry) is True
        assert FakeStore.documents[first_url()]["views"][0]["cards"][0]["entity"] == "weather.forecast_dom"
        # Untouched still: the next shipped version reaches it as before.
        assert await seed(hass, entry) is False

    async def test_a_user_edited_dashboard_is_not_overwritten(
        self, hass, lovelace
    ) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        FakeStore.documents[first_url()] = USER_EDITED

        ship(lovelace, SHIPPED_V2)
        await seed(hass, entry)
        assert FakeStore.documents[first_url()] == USER_EDITED

    async def test_a_user_edited_dashboard_raises_a_repairs_issue(
        self, hass, lovelace
    ) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        FakeStore.documents[first_url()] = USER_EDITED

        ship(lovelace, SHIPPED_V2)
        await seed(hass, entry)

        issue = ir.async_get(hass).async_get_issue(C.DOMAIN, C.ISSUE_DASHBOARDS_OUTDATED)
        assert issue is not None
        assert issue.translation_placeholders["dashboards"]

    async def test_reapply_overwrites_a_user_edited_dashboard(
        self, hass, lovelace
    ) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        FakeStore.documents[first_url()] = USER_EDITED

        ship(lovelace, SHIPPED_V2)
        assert await seed(hass, entry, reapply=True) is True
        assert FakeStore.documents[first_url()] == SHIPPED_V2

    async def test_the_issue_clears_once_everything_is_current(
        self, hass, lovelace
    ) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        FakeStore.documents[first_url()] = USER_EDITED
        ship(lovelace, SHIPPED_V2)
        await seed(hass, entry)
        assert ir.async_get(hass).async_get_issue(
            C.DOMAIN, C.ISSUE_DASHBOARDS_OUTDATED
        )

        await seed(hass, entry, reapply=True)
        assert (
            ir.async_get(hass).async_get_issue(C.DOMAIN, C.ISSUE_DASHBOARDS_OUTDATED)
            is None
        )


class TestDeletedByUser:
    async def test_a_deleted_dashboard_is_recreated(self, hass, lovelace) -> None:
        """What the user tried by hand: delete it and expect a re-import."""
        entry = make_entry(hass)
        await seed(hass, entry)

        from homeassistant.components.lovelace.const import LOVELACE_DATA

        FakeStore.documents.clear()
        hass.data[LOVELACE_DATA].dashboards.clear()
        lovelace["collection"].async_items.side_effect = list

        assert await seed(hass, entry) is True
        assert FakeStore.documents[first_url()] == SHIPPED_V1


class TestLegacyInstall:
    async def test_an_install_predating_fingerprints_is_adopted_not_clobbered(
        self, hass, lovelace
    ) -> None:
        """Existing installs carry the old marker and no fingerprints. Their
        dashboards must be adopted, not silently replaced."""
        entry = make_entry(hass, **{C.OPT_STORAGE_DASHBOARDS_IMPORTED: True})
        FakeStore.documents[first_url()] = USER_EDITED

        await seed(hass, entry)

        assert FakeStore.documents[first_url()] == USER_EDITED
        assert first_url() in entry.options[C.OPT_SEEDED_DASHBOARDS]

    async def test_reapply_updates_a_legacy_install(self, hass, lovelace) -> None:
        entry = make_entry(hass, **{C.OPT_STORAGE_DASHBOARDS_IMPORTED: True})
        FakeStore.documents[first_url()] = USER_EDITED

        assert await seed(hass, entry, reapply=True) is True
        assert FakeStore.documents[first_url()] == SHIPPED_V1


class TestStaleSourceDirectory:
    """v0.1.0 shipped these YAML files at the top level of the repository and had
    users copy them into /config/dashboards. Later releases ship them inside the
    integration instead, so nothing replaces those copies -- and they used to be
    preferred, which pinned dashboards at v0.1.0 forever.
    """

    @pytest.fixture
    def leftover(self, hass, lovelace):
        """A v0.1.0 copy sitting in /config/dashboards."""
        stale = pathlib.Path(hass.config.config_dir) / "dashboards"
        stale.mkdir(exist_ok=True)
        for spec in C.DASHBOARD_SPECS["en"]:
            (stale / spec["filename"]).write_text(yaml.safe_dump(V0_1_0))
        return stale

    async def test_the_packaged_copy_wins(self, hass, lovelace, leftover) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        assert FakeStore.documents[first_url()] == SHIPPED_V1

    async def test_reapply_is_not_defeated_by_a_leftover(
        self, hass, lovelace, leftover
    ) -> None:
        """Re-applying reads through the same resolver, so the leftover would have
        made the escape hatch useless too."""
        entry = make_entry(hass, **{C.OPT_STORAGE_DASHBOARDS_IMPORTED: True})
        FakeStore.documents[first_url()] = USER_EDITED

        await seed(hass, entry, reapply=True)
        assert FakeStore.documents[first_url()] == SHIPPED_V1

    async def test_an_upgrade_reaches_a_v0_1_0_install(
        self, hass, lovelace, leftover
    ) -> None:
        """End to end: dashboards seeded from the leftover, then the integration is
        upgraded and the user re-applies."""
        entry = make_entry(hass)
        FakeStore.documents[first_url()] = V0_1_0

        ship(lovelace, SHIPPED_V2)
        await seed(hass, entry, reapply=True)
        assert FakeStore.documents[first_url()] == SHIPPED_V2

    async def test_the_leftover_is_reported_so_it_can_be_removed(
        self, hass, lovelace, leftover, caplog
    ) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)

        assert "leftover from an older Solar Cube release" in caplog.text
        assert str(leftover) in caplog.text

    async def test_a_file_this_release_does_not_ship_still_resolves(
        self, hass, lovelace, leftover
    ) -> None:
        """The fallback remains, so removing a dashboard from the package does not
        strand anyone who has a copy."""
        (lovelace["dir"] / C.DASHBOARD_SPECS["en"][0]["filename"]).unlink()
        entry = make_entry(hass)
        await seed(hass, entry)

        assert FakeStore.documents[first_url()] == V0_1_0


class TestAutomations:
    @pytest.fixture
    def packaged(self, hass, tmp_path):
        hass.config.config_dir = str(tmp_path)
        pkg = tmp_path / "pkg"
        pkg.mkdir()
        with patch.object(sc, "PACKAGED_DASHBOARDS_DIR", pkg):
            yield pkg

    async def test_existing_automations_are_left_alone_by_default(
        self, hass, packaged, tmp_path
    ) -> None:
        (packaged / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "sc1", "alias": "Old", "action": []}])
        )
        await sc._async_ensure_automations(hass)

        (packaged / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "sc1", "alias": "New", "action": []}])
        )
        sc._domain_data(hass).pop(C.DATA_AUTOMATIONS_IMPORTED, None)
        await sc._async_ensure_automations(hass)

        written = yaml.safe_load((tmp_path / "automations.yaml").read_text())
        assert written[0]["alias"] == "Old"

    async def test_reapply_updates_a_shipped_automation_by_id(
        self, hass, packaged, tmp_path
    ) -> None:
        (packaged / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "sc1", "alias": "Old", "action": []}])
        )
        await sc._async_ensure_automations(hass)

        (packaged / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "sc1", "alias": "New", "action": []}])
        )
        assert await sc._async_ensure_automations(hass, update=True) is True

        written = yaml.safe_load((tmp_path / "automations.yaml").read_text())
        assert written[0]["alias"] == "New"

    async def test_reapply_does_not_touch_the_users_own_automations(
        self, hass, packaged, tmp_path
    ) -> None:
        (tmp_path / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "mine", "alias": "Mine", "action": []}])
        )
        (packaged / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "sc1", "alias": "Shipped", "action": []}])
        )
        await sc._async_ensure_automations(hass, update=True)

        written = yaml.safe_load((tmp_path / "automations.yaml").read_text())
        assert {a["id"] for a in written} == {"mine", "sc1"}
        assert next(a for a in written if a["id"] == "mine")["alias"] == "Mine"


class TestShippedAutomationUpdate:
    """The meteoalert automation added the alert again after every restart; the
    fixed version replaces the v0.1.0 one on start unless the user edited it."""

    V0_1_0: ClassVar[dict] = {
        "id": "solar_cube_meteoalert",
        "alias": "Meteoalert",
        "description": "Create a new calendar event when a new Meteoalert is issued",
        "triggers": [
            {"entity_id": ["binary_sensor.meteoalarm"], "from": None, "to": "on", "trigger": "state"}
        ],
        "conditions": [],
        "actions": [
            {
                "target": {"entity_id": "calendar.solar_cube"},
                "metadata": {},
                "data": {
                    "start_date_time": "{{ as_datetime(state_attr('binary_sensor.meteoalarm', 'effective')).strftime('%Y-%m-%d %H:%M:%S') }}",
                    "end_date_time": "{{ as_datetime(state_attr('binary_sensor.meteoalarm', 'expires')).strftime('%Y-%m-%d %H:%M:%S') }}",
                    "summary": "{{ state_attr('binary_sensor.meteoalarm', 'instruction') }}",
                    "description": "{{ state_attr('binary_sensor.meteoalarm', 'description') }}",
                    "location": "{{ state_attr('binary_sensor.meteoalarm', 'headline') }}",
                },
                "action": "calendar.create_event",
            }
        ],
        "mode": "single",
    }

    @pytest.fixture
    def config_dir(self, hass, tmp_path):
        hass.config.config_dir = str(tmp_path)
        return tmp_path

    def _installed(self, config_dir):
        return yaml.safe_load((config_dir / "automations.yaml").read_text())

    def test_v0_1_0_fingerprint_is_recognised(self) -> None:
        assert sc._automation_fingerprint(self.V0_1_0) in sc.PREVIOUS_SHIPPED_AUTOMATIONS[
            "solar_cube_meteoalert"
        ]

    async def test_the_old_shipped_version_is_replaced_on_start(self, hass, config_dir) -> None:
        (config_dir / "automations.yaml").write_text(
            yaml.safe_dump([{"id": "mine", "alias": "Mine", "action": []}, self.V0_1_0], sort_keys=False)
        )
        assert await sc._async_ensure_automations(hass) is True

        installed = self._installed(config_dir)
        meteo = next(a for a in installed if a["id"] == "solar_cube_meteoalert")
        actions = [a.get("action") for a in meteo["actions"]]
        assert "calendar.get_events" in actions
        assert actions.index("calendar.get_events") < actions.index("calendar.create_event")
        assert any(a.get("condition") == "template" for a in meteo["actions"])
        assert next(a for a in installed if a["id"] == "mine")["alias"] == "Mine"

    async def test_an_edited_version_is_left_alone(self, hass, config_dir) -> None:
        edited = {**self.V0_1_0, "alias": "Meteoalert (mine)"}
        (config_dir / "automations.yaml").write_text(yaml.safe_dump([edited], sort_keys=False))
        assert await sc._async_ensure_automations(hass) is False
        assert self._installed(config_dir) == [edited]

    async def test_the_current_version_is_not_rewritten(self, hass, config_dir) -> None:
        await sc._async_ensure_automations(hass)
        before = (config_dir / "automations.yaml").read_text()
        sc._domain_data(hass).pop(C.DATA_AUTOMATIONS_IMPORTED, None)
        assert await sc._async_ensure_automations(hass) is False
        assert (config_dir / "automations.yaml").read_text() == before


class TestOptionalDashboards:
    EV = "solar-cube-ev"

    async def test_off_on_install(self, hass, lovelace) -> None:
        entry = make_entry(hass)
        await seed(hass, entry)
        assert self.EV not in FakeStore.documents
        assert self.EV not in entry.options[C.OPT_SEEDED_DASHBOARDS]
        # The default dashboards are there.
        assert first_url() in FakeStore.documents

    async def test_added_with_the_defaults_when_ticked(self, hass, lovelace) -> None:
        entry = make_entry(hass, **{C.CONF_DASHBOARD_EV: True})
        assert await seed(hass, entry) is True
        assert FakeStore.documents[self.EV] == SHIPPED_V1
        assert first_url() in FakeStore.documents
        assert self.EV in entry.options[C.OPT_SEEDED_DASHBOARDS]

    async def test_removed_when_unticked(self, hass, lovelace) -> None:
        entry = make_entry(hass, **{C.CONF_DASHBOARD_EV: True})
        await seed(hass, entry)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, C.CONF_DASHBOARD_EV: False}
        )

        assert await seed(hass, entry) is True
        assert self.EV not in FakeStore.documents
        lovelace["collection"].async_delete_item.assert_awaited_once_with(self.EV)
        lovelace["remove_panel"].assert_called_once_with(hass, self.EV, warn_if_unknown=False)
        assert self.EV not in entry.options[C.OPT_SEEDED_DASHBOARDS]
        # The default dashboards stay.
        assert first_url() in FakeStore.documents

    async def test_a_users_own_dashboard_at_that_path_is_left_alone(
        self, hass, lovelace
    ) -> None:
        await lovelace["collection"].async_create_item({"url_path": self.EV, "title": "Mine"})
        FakeStore.documents[self.EV] = USER_EDITED
        entry = make_entry(hass)

        await seed(hass, entry)
        assert FakeStore.documents[self.EV] == USER_EDITED
        lovelace["collection"].async_delete_item.assert_not_awaited()

    def test_every_language_ships_the_ev_dashboard(self) -> None:
        for specs in C.DASHBOARD_SPECS.values():
            ev = [spec for spec in specs if spec.get("option") == C.CONF_DASHBOARD_EV]
            assert len(ev) == 1
            assert ev[0]["title"] == "Solar Cube EV"
            assert (C.PACKAGED_DASHBOARDS_DIR / ev[0]["filename"]).is_file()

    def test_every_language_ships_the_hvac_dashboard(self) -> None:
        for specs in C.DASHBOARD_SPECS.values():
            hvac = [spec for spec in specs if spec.get("option") == C.CONF_DASHBOARD_HVAC]
            assert len(hvac) == 1
            assert hvac[0]["title"] == "Solar Cube HVAC"
            assert hvac[0]["url_path"] == "solar-cube-hvac"
            assert (C.PACKAGED_DASHBOARDS_DIR / hvac[0]["filename"]).is_file()

    async def test_the_hvac_panel_comes_and_goes_on_its_own(self, hass, lovelace) -> None:
        hvac = "solar-cube-hvac"
        entry = make_entry(hass)
        await seed(hass, entry)
        assert hvac not in FakeStore.documents

        hass.config_entries.async_update_entry(
            entry, options={**entry.options, C.CONF_DASHBOARD_HVAC: True}
        )
        assert await seed(hass, entry) is True
        assert FakeStore.documents[hvac] == SHIPPED_V1
        assert hvac in entry.options[C.OPT_SEEDED_DASHBOARDS]
        # The EV panel has its own option.
        assert self.EV not in FakeStore.documents

        hass.config_entries.async_update_entry(
            entry, options={**entry.options, C.CONF_DASHBOARD_HVAC: False}
        )
        assert await seed(hass, entry) is True
        assert hvac not in FakeStore.documents
        assert hvac not in entry.options[C.OPT_SEEDED_DASHBOARDS]

