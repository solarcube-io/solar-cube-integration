"""The battery tile must name the direction the battery is actually going.

`ess_active_power` is positive while discharging and negative while charging --
the convention the panel dashboard uses (power-flow-card-plus battery with
`invert_state: false`).
"""
from __future__ import annotations

LANGUAGES = ("en", "pl")


def test_the_dashboard_uses_the_same_convention() -> None:
    """The battery sign convention: positive discharging, negative charging."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    for lang in LANGUAGES:
        path = (
            root / "custom_components" / "solar_cube" / "dashboards"
            / f"panel_solar_cube_{lang}.yaml"
        )
        text = path.read_text("utf-8")
        assert "invert_state: false" in text, path.name
