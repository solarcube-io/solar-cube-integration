"""Websocket commands of the Solar Cube Flow panel.

``solar_cube/flow_power``: the power flowing now, per group and per device; the
panel asks every 10 s while its Power view is open, so the sensors' 30-s
polling and the recorder are left alone. ``solar_cube/flow_energy``: the energy
of a period per device, from the components' counters.
``solar_cube/flow_names/set``: a name of the user's own for a device of the
panel (admins only), kept in Home Assistant's storage and sent with every
answer of the other two.

The flow commands only read InfluxDB, through the entry's SolarCubeApi; the names
are Home Assistant's own data.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

import voluptuous as vol

from .api import SolarCubeApiAuthError, SolarCubeApiRequestError
from .const import CONF_DATA_BUCKET, DATA_ENTRIES, DOMAIN
from .flow import (
    classify_meters,
    component_powers,
    component_socs,
    flow_energy,
    flow_power,
)

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

DATA_FLOW_WS_REGISTERED = f"{DOMAIN}_flow_ws_registered"
# The devices' power sensors (their history behind the panel's names)
FLOW_UPDATE_INTERVAL = timedelta(seconds=30)
# The meters' roles are fitted again after this long, or sooner after a failure
ROLES_MAX_AGE_S = 6 * 3600
ROLES_RETRY_S = 600
# The names users give the panel's devices
FLOW_NAMES_STORAGE_VERSION = 1
FLOW_NAME_MAX_LENGTH = 15
# A device's id (ess0, meter1, ...) or rest:<side>:<node>
FLOW_NAME_KEY = r"^[A-Za-z0-9_:.-]{1,64}$"


def flow_names_storage_key(entry_id: str) -> str:
    return f"{DOMAIN}.flow_names.{entry_id}"


@callback
def async_register_flow_commands(hass: HomeAssistant) -> None:
    """Register the commands once per Home Assistant run."""

    if hass.data.get(DATA_FLOW_WS_REGISTERED):
        return
    hass.data[DATA_FLOW_WS_REGISTERED] = True
    websocket_api.async_register_command(hass, ws_flow_power)
    websocket_api.async_register_command(hass, ws_flow_energy)
    websocket_api.async_register_command(hass, ws_flow_names_set)


def _entry_state(hass: HomeAssistant, entry_id: str | None) -> dict[str, Any] | None:
    entries = hass.data.get(DOMAIN, {}).get(DATA_ENTRIES, {})
    if entry_id:
        return entries.get(entry_id)
    return next(iter(entries.values()), None)


async def _roles(hass: HomeAssistant, state: dict[str, Any]) -> dict[str, str]:
    """The meters' roles, fitted from the last week's data and kept a while; one
    fit at a time (the panel and the warm-up at start may ask together)."""

    lock = state.setdefault("flow_roles_lock", asyncio.Lock())
    async with lock:
        return await _fit_roles(hass, state)


async def _fit_roles(hass: HomeAssistant, state: dict[str, Any]) -> dict[str, str]:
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


def _store(hass: HomeAssistant, state: dict[str, Any]) -> Store:
    if "flow_names_store" not in state:
        state["flow_names_store"] = Store(
            hass, FLOW_NAMES_STORAGE_VERSION, flow_names_storage_key(state.get("entry_id", "default"))
        )
    return state["flow_names_store"]


async def _names(hass: HomeAssistant, state: dict[str, Any]) -> dict[str, str]:
    """The devices' names the users gave, loaded once."""

    if "flow_names" not in state:
        stored = await _store(hass, state).async_load()
        names = stored.get("names") if isinstance(stored, dict) else None
        state["flow_names"] = {
            str(key): str(value) for key, value in (names or {}).items() if isinstance(value, str)
        }
    return state["flow_names"]


class SolarCubeFlowCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """The power of every device of the Flow panel, for its power sensors: a
    click on a device in the panel opens the history of its sensor.

    Data: ``{"powers": {component id: W}, "socs": {battery id: %}, "components": [...]}``.
    """

    def __init__(self, hass: HomeAssistant, state: dict[str, Any]) -> None:
        super().__init__(hass, _LOGGER, name=f"{DOMAIN}_flow", update_interval=FLOW_UPDATE_INTERVAL)
        self._state = state

    async def _async_update_data(self) -> dict[str, Any]:
        roles = await _roles(self.hass, self._state)
        try:
            values = await self._state["api"].async_get_flow_power(self._state[CONF_DATA_BUCKET])
        except SolarCubeApiAuthError as err:
            raise ConfigEntryAuthFailed("InfluxDB unauthorized") from err
        except SolarCubeApiRequestError as err:
            raise UpdateFailed(str(err)) from err
        result = flow_power(values, roles)
        return {
            "powers": component_powers(result),
            "socs": component_socs(result),
            "components": result["components"],
        }


async def async_prewarm_flow(hass: HomeAssistant, entry_id: str) -> None:
    """Fit the meters' roles and load the names at start, so the panel's first
    answer does not wait for them."""

    state = _entry_state(hass, entry_id)
    if state is not None:
        await _roles(hass, state)
        await _names(hass, state)
        if (coordinator := state.get("flow_coordinator")) is not None:
            await coordinator.async_refresh()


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
    result = flow_power(values, roles)
    result["names"] = await _names(hass, state)
    connection.send_result(msg["id"], result)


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
        result = flow_energy({}, {}, {})
        result["names"] = await _names(hass, state)
        connection.send_result(msg["id"], result)
        return
    roles = await _roles(hass, state)
    try:
        first, last = await state["api"].async_get_flow_counters(
            state[CONF_DATA_BUCKET], start, stop
        )
    except (SolarCubeApiAuthError, SolarCubeApiRequestError) as err:
        connection.send_error(msg["id"], "influxdb", str(err))
        return
    result = flow_energy(first, last, roles)
    result["names"] = await _names(hass, state)
    connection.send_result(msg["id"], result)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "solar_cube/flow_names/set",
        vol.Required("key"): vol.All(str, vol.Match(FLOW_NAME_KEY)),
        # Empty: back to the panel's own name
        vol.Required("name"): str,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_flow_names_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Give a device of the panel a name of the user's own (at most 15 characters)."""

    name = " ".join(msg["name"].split())
    if len(name) > FLOW_NAME_MAX_LENGTH:
        connection.send_error(
            msg["id"], "invalid_format", f"At most {FLOW_NAME_MAX_LENGTH} characters"
        )
        return
    state = _entry_state(hass, msg.get("entry_id"))
    if state is None:
        connection.send_error(msg["id"], "not_loaded", "Solar Cube is not loaded")
        return
    names = dict(await _names(hass, state))
    if name:
        names[msg["key"]] = name
    else:
        names.pop(msg["key"], None)
    await _store(hass, state).async_save({"names": names})
    state["flow_names"] = names
    connection.send_result(msg["id"], {"names": names})
