"""Websocket commands of the Solar Cube Flow panel.

``solar_cube/flow_power``: the power flowing now, per group and per device; the
panel asks every 10 s while its Power view is open, so the sensors' 30-s
polling and the recorder are left alone. ``solar_cube/flow_energy``: the energy
of a period per device, from the components' counters.

Both only read InfluxDB, through the entry's SolarCubeApi.
"""

from __future__ import annotations

import time
from typing import Any

import voluptuous as vol

from .api import SolarCubeApiAuthError, SolarCubeApiRequestError
from .const import CONF_DATA_BUCKET, DATA_ENTRIES, DOMAIN
from .flow import classify_meters, flow_energy, flow_power

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

DATA_FLOW_WS_REGISTERED = f"{DOMAIN}_flow_ws_registered"
# The meters' roles are fitted again after this long, or sooner after a failure
ROLES_MAX_AGE_S = 6 * 3600
ROLES_RETRY_S = 600


@callback
def async_register_flow_commands(hass: HomeAssistant) -> None:
    """Register the commands once per Home Assistant run."""

    if hass.data.get(DATA_FLOW_WS_REGISTERED):
        return
    hass.data[DATA_FLOW_WS_REGISTERED] = True
    websocket_api.async_register_command(hass, ws_flow_power)
    websocket_api.async_register_command(hass, ws_flow_energy)


def _entry_state(hass: HomeAssistant, entry_id: str | None) -> dict[str, Any] | None:
    entries = hass.data.get(DOMAIN, {}).get(DATA_ENTRIES, {})
    if entry_id:
        return entries.get(entry_id)
    return next(iter(entries.values()), None)


async def _roles(hass: HomeAssistant, state: dict[str, Any]) -> dict[str, str]:
    """The meters' roles, fitted from the last week's data and kept a while."""

    cached = state.get("flow_roles")
    now = time.monotonic()
    if cached and now < cached[0]:
        return cached[1]
    try:
        series = await state["api"].async_get_meter_series(state[CONF_DATA_BUCKET])
        roles = await hass.async_add_executor_job(classify_meters, series)
        state["flow_roles"] = (now + ROLES_MAX_AGE_S, roles)
    except (SolarCubeApiAuthError, SolarCubeApiRequestError):
        roles = cached[1] if cached else {}
        state["flow_roles"] = (now + ROLES_RETRY_S, roles)
    return roles


@websocket_api.websocket_command(
    {
        vol.Required("type"): "solar_cube/flow_power",
        # A past moment (the panel's slider over the last 24 h); now without it
        vol.Optional("time"): str,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_flow_power(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The power flowing now, or at ``time`` [W]: OpenEMS's sums and the devices
    per group."""

    at = None
    if "time" in msg:
        at = dt_util.parse_datetime(msg["time"])
        if at is None:
            connection.send_error(msg["id"], "invalid_format", "Invalid time")
            return
        if at >= dt_util.utcnow():
            at = None
    state = _entry_state(hass, msg.get("entry_id"))
    if state is None:
        connection.send_error(msg["id"], "not_loaded", "Solar Cube is not loaded")
        return
    roles = await _roles(hass, state)
    try:
        values = await state["api"].async_get_flow_power(state[CONF_DATA_BUCKET], at)
    except (SolarCubeApiAuthError, SolarCubeApiRequestError) as err:
        connection.send_error(msg["id"], "influxdb", str(err))
        return
    connection.send_result(msg["id"], flow_power(values, roles))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "solar_cube/flow_energy",
        vol.Required("start_time"): str,
        vol.Required("end_time"): str,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_flow_energy(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The energy of a period [kWh] per device, from the counters at its ends."""

    start = dt_util.parse_datetime(msg["start_time"])
    end = dt_util.parse_datetime(msg["end_time"])
    if start is None or end is None or end <= start:
        connection.send_error(msg["id"], "invalid_format", "Invalid start_time or end_time")
        return
    state = _entry_state(hass, msg.get("entry_id"))
    if state is None:
        connection.send_error(msg["id"], "not_loaded", "Solar Cube is not loaded")
        return
    stop = min(end, dt_util.utcnow())
    if stop <= start:
        connection.send_result(msg["id"], flow_energy({}, {}, {}))
        return
    roles = await _roles(hass, state)
    try:
        first, last = await state["api"].async_get_flow_counters(
            state[CONF_DATA_BUCKET], start, stop
        )
    except (SolarCubeApiAuthError, SolarCubeApiRequestError) as err:
        connection.send_error(msg["id"], "influxdb", str(err))
        return
    connection.send_result(msg["id"], flow_energy(first, last, roles))
