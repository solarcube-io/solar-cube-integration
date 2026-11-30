"""Tests for the repairs fix flow."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from custom_components.solar_cube.repairs import (
    RestartRequiredRepairFlow,
    async_create_fix_flow,
)

from homeassistant.components.repairs import RepairsFlow
from homeassistant.data_entry_flow import FlowResultType


class TestRepairsFlow:
    async def test_returns_a_real_repairs_flow(self, hass) -> None:
        """It must be a RepairsFlow, not a bare FlowHandler: the repairs manager
        assigns issue_id/data onto the instance it gets back."""
        flow = await async_create_fix_flow(hass, "restart_required", None)
        assert isinstance(flow, RepairsFlow)

    async def test_unknown_issue_id_is_rejected(self, hass) -> None:
        with pytest.raises(ValueError, match="Unknown issue_id"):
            await async_create_fix_flow(hass, "something_else", None)

    async def test_shows_a_confirm_step_then_restarts(self, hass) -> None:
        flow = RestartRequiredRepairFlow()
        flow.hass = hass

        result = await flow.async_step_init()
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "confirm"

        with patch(
            "homeassistant.core.ServiceRegistry.async_call"
        ) as service:
            result = await flow.async_step_confirm({})

        assert result["type"] is FlowResultType.CREATE_ENTRY
        service.assert_called_once_with(
            "homeassistant", "restart", {}, blocking=False
        )

    def test_confirm_step_is_translated_in_every_language(self) -> None:
        import json
        from pathlib import Path

        translations = (
            Path(__file__).resolve().parent.parent
            / "custom_components"
            / "solar_cube"
            / "translations"
        )
        for path in translations.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            step = data["issues"]["restart_required"]["fix_flow"]["step"]["confirm"]
            assert step["title"], path.name
            assert step["description"], path.name
