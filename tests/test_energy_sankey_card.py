"""The energy flow card's pure functions (flow split, layout), run in Node.

The card is a plain browser script; its functions are exported to Node, and the
checks live in tests/frontend/energy_sankey_card.test.js. Skipped without Node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CARD = ROOT / "custom_components" / "solar_cube" / "frontend" / "solar-cube-energy-sankey-card.js"
TEST = ROOT / "tests" / "frontend" / "energy_sankey_card.test.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_flow_split_and_layout() -> None:
    result = subprocess.run(
        ["node", str(TEST), str(CARD)], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "all flow/layout checks passed" in result.stdout


def test_the_card_is_served() -> None:
    from custom_components.solar_cube.const import FRONTEND_CARDS

    assert CARD.name in FRONTEND_CARDS
    assert 'customElements.define("solar-cube-energy-sankey-card"' in CARD.read_text(encoding="utf-8")
