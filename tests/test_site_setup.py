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


async def test_the_dashboards_name_the_sites_weather_entity(hass) -> None:
    """Met.no names its home forecast after the home location (e.g. "Dom")."""
    from custom_components.solar_cube import _site_entity_ids, _with_site_entity_ids

    from homeassistant.helpers import entity_registry as er

    entry = MockConfigEntry(domain="solar_cube", unique_id="solar_cube")
    assert _site_entity_ids(hass, entry) == {}
    er.async_get(hass).async_get_or_create("weather", "met", "home", suggested_object_id="forecast_dom")
    mapping = _site_entity_ids(hass, entry)
    assert mapping == {"weather.forecast_home": "weather.forecast_dom"}

    card = {"views": [{"cards": [{"type": "weather-forecast", "entity": "weather.forecast_home"}]}], "title": "x"}
    assert _with_site_entity_ids(card, mapping)["views"][0]["cards"][0]["entity"] == "weather.forecast_dom"
    assert _with_site_entity_ids(card, {}) is card


async def test_a_weather_entity_named_as_shipped_needs_nothing(hass) -> None:
    from custom_components.solar_cube import _site_entity_ids

    from homeassistant.helpers import entity_registry as er

    entry = MockConfigEntry(domain="solar_cube", unique_id="solar_cube")
    er.async_get(hass).async_get_or_create("weather", "met", "home", suggested_object_id="forecast_home")
    assert _site_entity_ids(hass, entry) == {}
