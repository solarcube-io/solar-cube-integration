"""The local calendar and the Met.no weather the dashboards rely on."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube.site_setup import async_ensure_helper_integrations


async def _run(hass) -> AsyncMock:
    flow = AsyncMock(return_value={"type": "create_entry"})
    with patch.object(hass.config_entries.flow, "async_init", flow):
        await async_ensure_helper_integrations(hass)
    return flow


async def test_missing_calendar_and_weather_are_added(hass) -> None:
    flow = await _run(hass)
    calls = {call.args[0]: call.kwargs for call in flow.await_args_list}
    assert calls["local_calendar"] == {
        "context": {"source": "user"},
        "data": {"calendar_name": "solar_cube", "import": "create_empty"},
    }
    # Home Assistant's onboarding flow: the forecast of the home location
    assert calls["met"] == {"context": {"source": "onboarding"}, "data": None}


async def test_existing_ones_are_left_alone(hass) -> None:
    MockConfigEntry(
        domain="local_calendar", title="solar_cube", data={"calendar_name": "solar_cube", "storage_key": "solar_cube"}
    ).add_to_hass(hass)
    MockConfigEntry(domain="met", title="Home", data={"track_home": True}).add_to_hass(hass)
    assert (await _run(hass)).await_count == 0


async def test_another_calendar_does_not_count(hass) -> None:
    MockConfigEntry(
        domain="local_calendar", title="Holidays", data={"calendar_name": "Holidays", "storage_key": "holidays"}
    ).add_to_hass(hass)
    MockConfigEntry(domain="met", title="Home", data={"track_home": True}).add_to_hass(hass)
    flow = await _run(hass)
    assert [call.args[0] for call in flow.await_args_list] == ["local_calendar"]


async def test_a_failing_flow_does_not_raise(hass, caplog) -> None:
    flow = AsyncMock(side_effect=RuntimeError("boom"))
    with patch.object(hass.config_entries.flow, "async_init", flow):
        await async_ensure_helper_integrations(hass)
    assert "Could not add the local_calendar integration" in caplog.text
    assert "Could not add the met integration" in caplog.text


async def test_an_aborted_flow_is_logged(hass, caplog) -> None:
    flow = AsyncMock(return_value={"type": "abort", "reason": "no_home"})
    with patch.object(hass.config_entries.flow, "async_init", flow):
        await async_ensure_helper_integrations(hass)
    assert "The met integration was not added: no_home" in caplog.text
