"""The Solar Cube Flow panel: its dashboard, its option and its card.

The card's period functions run in Node (tests/frontend/flow_card.test.js);
skipped without Node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.solar_cube import const as C

ROOT = Path(__file__).resolve().parents[1]
CARD = ROOT / "custom_components" / "solar_cube" / "frontend" / "solar-cube-flow-card.js"
SANKEY = CARD.with_name("solar-cube-energy-sankey-card.js")
TEST = ROOT / "tests" / "frontend" / "flow_card.test.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_periods() -> None:
    result = subprocess.run(
        ["node", str(TEST), str(CARD)], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "all flow card period checks passed" in result.stdout


def test_the_card_is_served() -> None:
    assert CARD.name in C.FRONTEND_CARDS
    source = CARD.read_text(encoding="utf-8")
    assert 'customElements.define("solar-cube-flow-card"' in source
    # It embeds the flow card twice: power now (the default) and a period's energy.
    assert "solar-cube-energy-sankey-card" in source
    assert "embedded: true, mode" in source
    assert 'const MODES = ["power", "energy"];' in source
    assert ': "power";' in source


def test_the_sankey_card_can_be_embedded() -> None:
    source = SANKEY.read_text(encoding="utf-8")
    assert "set period(value)" in source
    assert "this._config.embedded === true" in source
    assert 'this._config?.mode === "power"' in source


def test_every_language_ships_the_flow_dashboard() -> None:
    for specs in C.DASHBOARD_SPECS.values():
        flow = [spec for spec in specs if spec.get("option") == C.CONF_DASHBOARD_FLOW]
        assert len(flow) == 1
        assert flow[0]["title"] == "Solar Cube Flow"
        assert flow[0]["url_path"] == "solar-cube-flow"
        assert (C.PACKAGED_DASHBOARDS_DIR / flow[0]["filename"]).is_file()


def test_the_dashboard_uses_the_card() -> None:
    text = (C.PACKAGED_DASHBOARDS_DIR / "flow_solar_cube.yaml").read_text(encoding="utf-8")
    assert "type: custom:solar-cube-flow-card" in text
    assert "type: panel" in text


def test_the_panel_is_optional() -> None:
    assert C.CONF_DASHBOARD_FLOW in C.OPTIONAL_DASHBOARD_OPTIONS


def test_the_panel_names_the_house_and_counts_down() -> None:
    card = CARD.read_text(encoding="utf-8")
    sankey = SANKEY.read_text(encoding="utf-8")
    # The house as named in Home Assistant, in the Flow panel only
    assert "home_name: true" in card
    assert "this._config?.home_name === true" in sankey
    assert "location_name" in sankey
    # The power Sankey tells the panel when it asks next; the panel's ring counts down
    assert 'const POWER_REFRESH_EVENT = "solar-cube-power-refresh";' in sankey
    assert 'const FLOW_REFRESH_EVENT = "solar-cube-power-refresh";' in card
    assert 'class="countdown"' in card


def test_the_device_table_has_a_header_for_sources_and_sinks() -> None:
    sankey = SANKEY.read_text(encoding="utf-8")
    for text in (
        'sources: "Źródła"',
        'sinks: "Odbiory"',
        'shareSink: "Część odbiorów"',
        'sources: "Sources"',
        'sinks: "Sinks"',
    ):
        assert text in sankey
    assert 'class="sinks-head"' in sankey


def test_the_power_view_loads_in_one_step() -> None:
    sankey = SANKEY.read_text(encoding="utf-8")
    # hass comes before the card is on the page: the first question goes out on it
    assert "if (this._connected && this._powerMode) this._poll();" in sankey
    # No narrow chart without the devices before the card has a width
    assert 'state.status !== "ready" || unsized' in sankey
