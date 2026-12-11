"""Tests for tools/lovelace_resources.py, which registers the installed cards."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOL = (
    Path(__file__).parents[1]
    / "custom_components"
    / "solar_cube"
    / "tools"
    / "lovelace_resources.py"
)
_spec = importlib.util.spec_from_file_location("lovelace_resources", TOOL)
lovelace_resources = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lovelace_resources)

FLOW = "/local/solar_cube/energy-flow-card-plus/energy-flow-card-plus.js"
SELECTOR = "/local/solar_cube/energy-period-selector-plus/energy-period-selector-plus.js"


def item(rid, url):
    return {"id": rid, "type": "module", "url": url}


class TestMerge:
    def test_adds_new_cards_with_the_next_integer_id(self) -> None:
        items = [item(4, "/hacsfiles/other/other.js")]
        assert lovelace_resources.merge(items, [f"{FLOW}?v=0.4.1"]) == (1, 0, 0)
        assert items[-1] == item(5, f"{FLOW}?v=0.4.1")

    def test_a_new_version_updates_the_entry_in_place(self) -> None:
        items = [item(1, f"{FLOW}?v=0.2.1"), item(2, "/hacsfiles/other/other.js")]
        assert lovelace_resources.merge(items, [f"{FLOW}?v=0.4.1"]) == (0, 1, 0)
        assert items == [item(1, f"{FLOW}?v=0.4.1"), item(2, "/hacsfiles/other/other.js")]

    def test_duplicates_left_by_older_versions_are_merged(self) -> None:
        """0.1.9 and 0.2.1 each added their own entry: the browser then loaded
        every card twice."""
        items = [
            item(1, f"{FLOW}?v=0.1.9"),
            item(2, f"{SELECTOR}?v=0.1.9"),
            item(3, f"{FLOW}?v=0.2.1"),
            item(4, f"{SELECTOR}?v=0.2.1"),
        ]
        added, updated, removed = lovelace_resources.merge(
            items, [f"{FLOW}?v=0.4.1", f"{SELECTOR}?v=0.4.1"]
        )
        assert (added, updated, removed) == (0, 2, 2)
        assert items == [item(1, f"{FLOW}?v=0.4.1"), item(2, f"{SELECTOR}?v=0.4.1")]

    def test_other_resources_are_left_alone(self) -> None:
        mine = [item(1, "/hacsfiles/a/a.js?v=1"), item(2, "/hacsfiles/a/a.js?v=2")]
        items = list(mine)
        lovelace_resources.merge(items, [f"{FLOW}?v=0.4.1"])
        assert items[:2] == mine

    def test_an_entry_holding_several_urls_is_split(self) -> None:
        items = [item(1, f"{FLOW}?v=0.1.0\\n{SELECTOR}?v=0.1.0")]
        lovelace_resources.merge(items, [f"{FLOW}?v=0.4.1", f"{SELECTOR}?v=0.4.1"])
        assert [it["url"] for it in items] == [f"{FLOW}?v=0.4.1", f"{SELECTOR}?v=0.4.1"]
        assert len({it["id"] for it in items}) == 2

    def test_string_ids_stay_string_ids(self) -> None:
        items = [item("abc", "/hacsfiles/a/a.js")]
        lovelace_resources.merge(items, [f"{FLOW}?v=0.4.1"])
        assert isinstance(items[-1]["id"], str) and items[-1]["id"] != "abc"

    def test_nothing_to_do(self) -> None:
        items = [item(1, f"{FLOW}?v=0.4.1")]
        assert lovelace_resources.merge(items, [f"{FLOW}?v=0.4.1"]) == (0, 0, 0)


class TestMain:
    @pytest.fixture
    def store(self, tmp_path: Path) -> Path:
        path = tmp_path / "lovelace_resources"
        path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "minor_version": 1,
                    "key": "lovelace_resources",
                    "data": {
                        "items": [item(1, f"{FLOW}?v=0.1.9"), item(2, f"{FLOW}?v=0.2.1")]
                    },
                }
            )
        )
        return path

    def test_writes_the_store_and_a_backup(
        self, store: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RESOURCE_URLS", f"{FLOW}?v=0.4.1\n{SELECTOR}?v=0.4.1")
        lovelace_resources.main(str(store))

        data = json.loads(store.read_text())
        assert data["key"] == "lovelace_resources"
        assert [it["url"] for it in data["data"]["items"]] == [
            f"{FLOW}?v=0.4.1",
            f"{SELECTOR}?v=0.4.1",
        ]
        assert len(list(store.parent.glob("lovelace_resources.bak.*"))) == 1

    def test_an_up_to_date_store_is_not_rewritten(
        self, store: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RESOURCE_URLS", f"{FLOW}?v=0.4.1")
        lovelace_resources.main(str(store))
        before = store.read_text()

        lovelace_resources.main(str(store))
        assert store.read_text() == before
        assert len(list(store.parent.glob("lovelace_resources.bak.*"))) == 1

    def test_an_unknown_layout_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "lovelace_resources"
        path.write_text(json.dumps({"data": {"something": 1}}))
        monkeypatch.setenv("RESOURCE_URLS", f"{FLOW}?v=0.4.1")
        with pytest.raises(SystemExit):
            lovelace_resources.main(str(path))


def test_the_installer_hands_the_urls_to_this_module() -> None:
    script = (TOOL.parent / "install_frontend_deps.sh").read_text(encoding="utf-8")
    assert 'py "$TOOLS_DIR/lovelace_resources.py" "$storage_file"' in script
