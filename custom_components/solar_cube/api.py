"""API helpers for Solar Cube."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

import influxdb_client
import urllib3
from influxdb_client.rest import ApiException

from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

# Fields pulled by the forecast query, mapped to their short payload keys.
FORECAST_FIELDS: dict[str, str] = {
    "cs/schedule/controller": "ctr",
    "cs/schedule/target_soc": "ts",
    "cs/forecasts/consumption_forecast_kwh": "cf",
    "cs/forecasts/production_forecast_kwh": "pf",
    "cs/forecasts/soc_forecast": "sf",
    "cs/prices/buy_total_price_per_kwh": "bp",
    "cs/prices/sell_price_per_kwh": "sp",
}

# Fields pulled by the optimal-actions query; the short key is the field suffix.
OPTIMAL_ACTION_FIELDS: tuple[str, ...] = (
    "cs/opt_actions/bc",
    "cs/opt_actions/bg",
    "cs/opt_actions/gb",
    "cs/opt_actions/gc",
    "cs/opt_actions/pb",
    "cs/opt_actions/pc",
    "cs/opt_actions/pg",
)

# Flexible loads of the plan's advice (cs/advice/<load>). hems_agent writes them
# only for the loads the site's profile declares.
ADVICE_LOADS: tuple[str, ...] = ("ev_charge", "heating", "water_heating")

# Fields pulled by the load-advice query, mapped to (load, slot key).
ADVICE_FIELDS: dict[str, tuple[str, str]] = {
    f"cs/advice/{load}{suffix}": (load, slot_key)
    for load in ADVICE_LOADS
    for suffix, slot_key in (
        ("", "level"),
        ("_reason", "reason"),
        ("_cost_per_kwh", "cost"),
    )
}


# EV chargers: OpenEMS Evcs components (evcs0, evcs1, ...) and the Solar Cube EV
# charging controller of each (ctrlSolarCubeEvCharging0, ...). The query matches
# the component ids, so it finds however many chargers the site has; evcsCluster0
# and the like are left out by the digits-only id.
EV_CHARGER_CHANNELS: tuple[str, ...] = (
    "ActivePower",
    "ActivePowerL1",
    "ActivePowerL2",
    "ActivePowerL3",
    "Status",
    "EnergySession",
    "ActiveProductionEnergy",
    "ChargeMode",
    "SetChargePowerLimit",
    "Phases",
    "ChargerFault",
    "ChargingstationCommunicationFailed",
    "ModbusCommunicationFailed",
)
EV_CONTROLLER_CHANNELS: tuple[str, ...] = ("AdviceLevel", "ChargePowerTarget")
EV_CHARGER_PREFIX = "evcs"
EV_CONTROLLER_PREFIX = "ctrlSolarCubeEvCharging"
_EV_FIELD_REGEX = (
    rf"^({EV_CHARGER_PREFIX}[0-9]+\/({'|'.join(EV_CHARGER_CHANNELS)})"
    rf"|{EV_CONTROLLER_PREFIX}[0-9]+\/({'|'.join(EV_CONTROLLER_CHANNELS)}))$"
)


def parse_ev_fields(values: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Group ``{"evcs0/ActivePower": v, ...}`` by component.

    Returns ``{"chargers": {"evcs0": {"ActivePower": v}}, "controllers": {"0":
    {...}}}``; a controller is keyed by its index, which pairs it with the
    charger of the same index.
    """

    chargers: dict[str, dict[str, Any]] = {}
    controllers: dict[str, dict[str, Any]] = {}
    for field, value in values.items():
        component, _, channel = field.partition("/")
        if component.startswith(EV_CONTROLLER_PREFIX):
            index = component.removeprefix(EV_CONTROLLER_PREFIX)
            if index.isdigit() and channel in EV_CONTROLLER_CHANNELS:
                controllers.setdefault(index, {})[channel] = value
        elif component.startswith(EV_CHARGER_PREFIX):
            if component.removeprefix(EV_CHARGER_PREFIX).isdigit() and channel in EV_CHARGER_CHANNELS:
                chargers.setdefault(component, {})[channel] = value
    return {"chargers": chargers, "controllers": controllers}


# Heat pumps and air conditioners (HVAC units), found by their channels rather
# than by their component ids or drivers: a unit has a room temperature together
# with a setpoint or an on/off switch (OpenEMS Heat nature plus the controls, as
# Heat.Tuya has them). Clusters (heatCluster0, ...) repeat their members'
# values and are left out. A controller that follows the hems heating advice
# has the advice level and the on/off it decided.
HVAC_DEVICE_CHANNELS: tuple[str, ...] = (
    "Temperature",
    "TargetTemperature",
    "OnOff",
    "Mode",
    "FanSpeed",
    "ActivePower",
    "CommunicationFailed",
    "ModbusCommunicationFailed",
)
HVAC_CONTROLLER_CHANNELS: tuple[str, ...] = (
    "AdviceLevel",
    "TargetOnOff",
    "ComfortActive",
    "NoAdvice",
)
_HVAC_FIELD_REGEX = (
    rf"^[^\/]+\/({'|'.join(HVAC_DEVICE_CHANNELS + HVAC_CONTROLLER_CHANNELS)})$"
)


def is_hvac_device(component: str, channels: Iterable[str]) -> bool:
    """Return whether a component's channels make it an HVAC unit."""

    present = set(channels)
    return (
        "cluster" not in component.lower()
        and "Temperature" in present
        and bool(present & {"TargetTemperature", "OnOff"})
    )


def parse_hvac_fields(
    values: dict[str, Any], known: Iterable[str] = ()
) -> dict[str, dict[str, dict[str, Any]]]:
    """Group ``{"heat0/Temperature": v, ...}`` by component.

    Returns ``{"devices": {"heat0": {"Temperature": v}}, "controllers":
    {"ctrlHeat0": {...}}}``. A component in ``known`` stays a device whatever
    channels it has now: a unit that cannot be reached loses its temperatures but
    keeps reporting that its communication failed.
    """

    components: dict[str, dict[str, Any]] = {}
    for field, value in values.items():
        component, _, channel = field.partition("/")
        if component and channel:
            components.setdefault(component, {})[channel] = value
    known = set(known)
    devices: dict[str, dict[str, Any]] = {}
    controllers: dict[str, dict[str, Any]] = {}
    for component, fields in components.items():
        if component in known or is_hvac_device(component, fields):
            devices[component] = {
                channel: value
                for channel, value in fields.items()
                if channel in HVAC_DEVICE_CHANNELS
            }
        elif {"AdviceLevel", "TargetOnOff"} <= set(fields):
            controllers[component] = {
                channel: value
                for channel, value in fields.items()
                if channel in HVAC_CONTROLLER_CHANNELS
            }
    return {"devices": devices, "controllers": controllers}


class SolarCubeApiAuthError(Exception):
    """Raised when InfluxDB returns an authentication error (401)."""


class SolarCubeApiRequestError(Exception):
    """Raised when an InfluxDB request fails for non-auth reasons."""


class SolarCubeApi:
    """Lightweight wrapper around influxdb-client."""

    def __init__(self, url: str, token: str, org: str) -> None:
        self._client = influxdb_client.InfluxDBClient(
            url=url,
            token=self._normalize_token(token),
            org=org,
            connection_pool_maxsize=64,
        )
        self._query_api = self._client.query_api()

    @staticmethod
    def _normalize_token(token: str) -> str:
        token = (token or "").strip()
        for prefix in ("Token ", "Bearer "):
            if token.startswith(prefix):
                return token[len(prefix) :].strip()
        return token

    @staticmethod
    def _flux_str_literal(value: str) -> str:
        """Return a Flux string literal (double-quoted) for a Python string.

        ``json.dumps`` handles quotes, backslashes and control characters. Flux
        additionally performs ``${...}`` interpolation inside string literals, so
        the dollar sign is escaped separately to keep the value inert.
        """

        return json.dumps(value).replace("${", "\\${")

    def _bucket_literal(self, bucket: str) -> str:
        return self._flux_str_literal((bucket or "").strip())

    def _field_set_literal(self, fields: Iterable[str]) -> str:
        """Return a Flux array literal of quoted field names."""

        return "[" + ", ".join(self._flux_str_literal(f) for f in fields) + "]"

    @staticmethod
    def _raise_for_api_exception(err: ApiException, context: str, flux: str) -> None:
        """Translate an InfluxDB ApiException into a Solar Cube error."""

        status = getattr(err, "status", None)
        if status == 401:
            raise SolarCubeApiAuthError("Unauthorized") from err
        if status == 400:
            _LOGGER.error(
                "InfluxDB rejected Flux (%s). details=%s flux=%s",
                context,
                SolarCubeApi._api_exception_details(err),
                flux,
            )
        raise SolarCubeApiRequestError(str(err)) from err

    async def _async_query(self, flux: str, context: str) -> Any:
        """Run a Flux query in a worker thread with uniform error handling."""

        _LOGGER.debug("Influx %s flux=%s", context, flux)
        try:
            return await asyncio.to_thread(self._query_api.query, flux)
        except ApiException as err:
            self._raise_for_api_exception(err, context, flux)
            raise  # pragma: no cover - _raise_for_api_exception always raises
        except (urllib3.exceptions.HTTPError, OSError) as err:
            # A timeout or a lost connection: a failed request like any other.
            raise SolarCubeApiRequestError(f"{context}: {err}") from err

    async def async_validate(self, bucket: str | None = None) -> None:
        """Validate credentials by performing an authenticated call.

        Prefer validating via a lightweight query when a bucket is known,
        because some tokens might not have permission to list buckets.
        """
        if bucket:
            flux = (
                f"from(bucket: {self._bucket_literal(bucket)}) "
                "|> range(start: -1m) "
                "|> limit(n: 1)"
            )
            await self._async_query(flux, "validate")
            return

        try:
            buckets_api = self._client.buckets_api()
            await asyncio.to_thread(buckets_api.find_buckets)
        except ApiException as err:
            self._raise_for_api_exception(err, "validate", "<find_buckets>")

    def close(self) -> None:
        self._client.close()

    @staticmethod
    def _api_exception_details(err: ApiException) -> str:
        status = getattr(err, "status", None)
        reason = getattr(err, "reason", None)
        body = getattr(err, "body", None)
        # Keep log lines bounded.
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8", errors="replace")
        if isinstance(body, str) and len(body) > 800:
            body = body[:800] + "…"
        return f"status={status} reason={reason} body={body!r}"

    async def async_query_last_batch(
        self,
        bucket: str,
        measurement: str,
        fields: Sequence[str],
        range_start: str = "-5m",
    ) -> dict[str, Any]:
        """Return the latest value for each requested field in one query.

        Replaces the previous one-query-per-sensor approach: ``last()`` runs per
        table and the group key includes ``_field``, so a single round-trip
        yields one record per field.
        """

        if not fields:
            return {}

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)}) "
            f"|> range(start: {range_start}) "
            f'|> filter(fn: (r) => r["_measurement"] == {self._flux_str_literal(measurement)}) '
            f'|> filter(fn: (r) => contains(value: r["_field"], set: {self._field_set_literal(fields)})) '
            "|> last()"
        )
        result = await self._async_query(flux, "query_last_batch")

        values: dict[str, Any] = {}
        for table in result:
            for record in table.records:
                values[record.get_field()] = record.get_value()
        return values

    @staticmethod
    def _record_local_time(record: Any, tz: Any) -> datetime:
        record_time = record.get_time()
        if isinstance(record_time, str):
            record_time = datetime.fromisoformat(record_time)
        return record_time.astimezone(tz)

    @staticmethod
    def _rounded(value: Any) -> Any:
        return round(value, 3) if isinstance(value, (float, int)) else value

    async def async_get_forecast(
        self, bucket: str, hass_timezone: str
    ) -> list[dict[str, Any]]:
        """Return the hourly forecast series ordered by timestamp."""

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)})\n"
            "  |> range(start: now(), stop: 32h)\n"
            '  |> filter(fn: (r) => r["_measurement"] == "cs")\n'
            "  |> filter(fn: (r) => contains(value: r[\"_field\"], set: "
            f"{self._field_set_literal(FORECAST_FIELDS)}))"
        )
        result = await self._async_query(flux, "forecast")

        tz = dt_util.get_time_zone(hass_timezone) or dt_util.DEFAULT_TIME_ZONE
        empty: dict[str, Any] = dict.fromkeys(FORECAST_FIELDS.values())
        forecast_data: dict[str, dict[str, Any]] = {}

        for table in result:
            for record in table.records:
                hour_key = self._record_local_time(record, tz).isoformat()
                bucket_row = forecast_data.setdefault(hour_key, dict(empty))
                short_key = FORECAST_FIELDS.get(record.get_field())
                if short_key is not None:
                    bucket_row[short_key] = self._rounded(record.get_value())

        return [
            {"dt": hour_key, **data}
            for hour_key, data in sorted(forecast_data.items())
        ]

    async def async_get_optimal_actions(
        self, bucket: str, hass_timezone: str
    ) -> list[dict[str, Any]]:
        """Return the optimal-action series ordered by timestamp."""

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)})\n"
            "  |> range(start: now(), stop: 32h)\n"
            '  |> filter(fn: (r) => r["_measurement"] == "cs")\n'
            "  |> filter(fn: (r) => contains(value: r[\"_field\"], set: "
            f"{self._field_set_literal(OPTIMAL_ACTION_FIELDS)}))"
        )
        result = await self._async_query(flux, "optimal_actions")

        tz = dt_util.get_time_zone(hass_timezone) or dt_util.DEFAULT_TIME_ZONE
        empty: dict[str, Any] = {
            field.rsplit("/", 1)[-1]: None for field in OPTIMAL_ACTION_FIELDS
        }
        actions: dict[str, dict[str, Any]] = {}

        for table in result:
            for record in table.records:
                hour_key = self._record_local_time(record, tz).isoformat()
                action_row = actions.setdefault(hour_key, dict(empty))
                short_key = record.get_field().rsplit("/", 1)[-1]
                if short_key in action_row:
                    action_row[short_key] = self._rounded(record.get_value())

        return [
            {"dt": hour_key, **data} for hour_key, data in sorted(actions.items())
        ]

    async def async_get_ev_chargers(
        self, bucket: str, measurement: str = "data", range_start: str = "-10m"
    ) -> dict[str, dict[str, dict[str, Any]]]:
        """Return the latest values of every EV charger and its controller.

        One query for any number of chargers; see ``parse_ev_fields`` for the
        shape. A site without chargers gets two empty dicts.
        """

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)}) "
            f"|> range(start: {range_start}) "
            f'|> filter(fn: (r) => r["_measurement"] == {self._flux_str_literal(measurement)}) '
            f'|> filter(fn: (r) => r["_field"] =~ /{_EV_FIELD_REGEX}/) '
            "|> last()"
        )
        result = await self._async_query(flux, "ev_chargers")
        values = {
            record.get_field(): record.get_value()
            for table in result
            for record in table.records
        }
        return parse_ev_fields(values)

    async def async_get_hvac_devices(
        self,
        bucket: str,
        known: Iterable[str] = (),
        measurement: str = "data",
        range_start: str = "-10m",
    ) -> dict[str, dict[str, dict[str, Any]]]:
        """Return the latest values of every HVAC unit and heating controller.

        One query for any number of units; see ``parse_hvac_fields`` for the
        shape and ``known``. A site without any gets two empty dicts.
        """

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)}) "
            f"|> range(start: {range_start}) "
            f'|> filter(fn: (r) => r["_measurement"] == {self._flux_str_literal(measurement)}) '
            f'|> filter(fn: (r) => r["_field"] =~ /{_HVAC_FIELD_REGEX}/) '
            "|> last()"
        )
        result = await self._async_query(flux, "hvac_devices")
        values = {
            record.get_field(): record.get_value()
            for table in result
            for record in table.records
        }
        return parse_hvac_fields(values, known)

    async def async_get_charging_sessions(
        self,
        bucket: str,
        chargers: Iterable[str],
        threshold_w: float,
        measurement: str = "data",
        lookback: str = "-24h",
    ) -> dict[str, dict[str, Any]]:
        """Return when each charger last started charging and its energy since.

        ``since`` is the end of the charger's last minute whose mean power was
        below ``threshold_w`` within ``lookback`` (UTC), None for a charger above
        it throughout; a dip of a few seconds (e.g. while the charger changes its
        current) does not count. ``charged_kwh`` is its energy from ``since`` (or
        the lookback's start) to now. One query for the starts, one per charger
        for the energy. The fields are compared with ``==`` so that InfluxDB
        reads only their series.
        """

        wanted = list(chargers)
        if not wanted:
            return {}
        bucket_literal = self._bucket_literal(bucket)
        measurement_literal = self._flux_str_literal(measurement)
        flux = (
            f"from(bucket: {bucket_literal}) "
            f"|> range(start: {lookback}) "
            f'|> filter(fn: (r) => r["_measurement"] == {measurement_literal}) '
            "|> filter(fn: (r) => "
            + " or ".join(
                f'r["_field"] == {self._flux_str_literal(f"{charger}/ActivePower")}'
                for charger in wanted
            )
            + ") "
            "|> aggregateWindow(every: 1m, fn: mean, createEmpty: false) "
            f"|> filter(fn: (r) => float(v: r._value) < {float(threshold_w)}) "
            "|> last()"
        )
        result = await self._async_query(flux, "charging_starts")
        starts = {
            record.get_field().split("/", 1)[0]: record.get_time()
            for table in result
            for record in table.records
        }
        sessions: dict[str, dict[str, Any]] = {}
        for charger in wanted:
            since = starts.get(charger)
            start = (
                f"time(v: {self._flux_str_literal(since.isoformat())})" if since else lookback
            )
            flux = (
                f"from(bucket: {bucket_literal}) "
                f"|> range(start: {start}) "
                f'|> filter(fn: (r) => r["_measurement"] == {measurement_literal}) '
                f'|> filter(fn: (r) => r["_field"] == '
                f"{self._flux_str_literal(f'{charger}/ActivePower')}) "
                "|> aggregateWindow(every: 1m, fn: mean, createEmpty: false) "
                "|> toFloat() |> integral(unit: 1h)"
            )
            result = await self._async_query(flux, "charging_energy")
            watt_hours = next(
                (record.get_value() for table in result for record in table.records), None
            )
            sessions[charger] = {
                "since": since,
                "charged_kwh": max(0.0, float(watt_hours or 0.0)) / 1000.0,
            }
        return sessions

    async def async_get_load_advice(
        self, bucket: str, hass_timezone: str
    ) -> dict[str, list[dict[str, Any]]]:
        """Return the advice slots per flexible load, ordered by start time.

        Each slot is ``{"start", "level", "reason", "cost"}`` with ``start`` a
        local datetime; a field without a point stays None. The range starts
        12 hours back: the slot in progress is included, and so is the start of a
        level already under way (``level_since``). A load is listed only
        when it has at least one level, so a site without flexible loads gets an
        empty dict.
        """

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)})\n"
            "  |> range(start: -12h, stop: 32h)\n"
            '  |> filter(fn: (r) => r["_measurement"] == "cs")\n'
            "  |> filter(fn: (r) => contains(value: r[\"_field\"], set: "
            f"{self._field_set_literal(ADVICE_FIELDS)}))"
        )
        result = await self._async_query(flux, "load_advice")

        tz = dt_util.get_time_zone(hass_timezone) or dt_util.DEFAULT_TIME_ZONE
        slots: dict[str, dict[datetime, dict[str, Any]]] = {}

        for table in result:
            for record in table.records:
                mapped = ADVICE_FIELDS.get(record.get_field())
                if mapped is None:
                    continue
                load, slot_key = mapped
                start = self._record_local_time(record, tz)
                slot = slots.setdefault(load, {}).setdefault(
                    start, {"start": start, "level": None, "reason": None, "cost": None}
                )
                slot[slot_key] = record.get_value()

        return {
            load: [by_start[start] for start in sorted(by_start)]
            for load, by_start in slots.items()
            if any(slot["level"] is not None for slot in by_start.values())
        }
