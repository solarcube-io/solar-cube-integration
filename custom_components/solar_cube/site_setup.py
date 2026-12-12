"""Home Assistant integrations the Solar Cube dashboards rely on.

- The local calendar ``solar_cube`` (calendar.solar_cube), where the shipped
  MeteoAlarm automation writes the warnings the forecast dashboard shows.
- The Met.no weather for the home location (weather.forecast_home), which the
  main dashboard's weather card shows.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant

LOGGER = logging.getLogger(__name__)

CALENDAR_DOMAIN = "local_calendar"
CALENDAR_NAME = "solar_cube"
WEATHER_DOMAIN = "met"


async def async_ensure_helper_integrations(hass: HomeAssistant) -> None:
    """Add the local calendar and the Met.no weather where they are missing."""

    entries = hass.config_entries
    if not any(
        entry.data.get("storage_key") == CALENDAR_NAME
        for entry in entries.async_entries(CALENDAR_DOMAIN)
    ):
        LOGGER.info("Adding the local calendar %s for the MeteoAlarm warnings", CALENDAR_NAME)
        await _async_start_flow(
            hass,
            CALENDAR_DOMAIN,
            {"source": SOURCE_USER},
            {"calendar_name": CALENDAR_NAME, "import": "create_empty"},
        )
    if not entries.async_entries(WEATHER_DOMAIN):
        # The flow Home Assistant's own onboarding uses: the forecast follows the
        # home location (weather.forecast_home); aborted while it is not set.
        LOGGER.info("Adding the Met.no weather for the home location")
        await _async_start_flow(hass, WEATHER_DOMAIN, {"source": "onboarding"}, None)


async def _async_start_flow(
    hass: HomeAssistant, domain: str, context: dict, data: dict | None
) -> None:
    try:
        result = await hass.config_entries.flow.async_init(domain, context=context, data=data)
    except Exception:  # noqa: BLE001 - another integration's flow must not stop Solar Cube
        LOGGER.warning("Could not add the %s integration", domain, exc_info=True)
        return
    if result.get("type") != "create_entry":
        LOGGER.warning(
            "The %s integration was not added: %s",
            domain,
            result.get("reason") or result.get("type"),
        )
