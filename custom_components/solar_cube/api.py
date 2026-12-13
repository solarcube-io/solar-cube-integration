"""API helpers for Solar Cube."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

import influxdb_client
import urllib3
from influxdb_client.rest import ApiException

from .flow import CLASSIFY_FIELD_REGEX, FLOW_ENERGY_FIELD_REGEX, FLOW_POWER_FIELD_REGEX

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
def _flux_time(value: datetime) -> str:
    """An RFC 3339 time literal for Flux, in UTC to the second."""

    return dt_util.as_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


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


# Heat pumps, air conditioners and water heaters (HVAC units), found by their
# channels rather than by their component ids or drivers. Clusters
# (heatCluster0, ...) repeat their members' values and are left out. A unit is:
# - a room unit: a room temperature together with a setpoint or an on/off switch
#   (the OpenEMS Heat nature plus the controls, as Heat.Tuya has them);
# - a central heating heat pump: a flow, hot water or brine temperature, named
#   as in HEATING_TEMPERATURE_PATTERN (for drivers to come);
# - an SG Ready heat pump: the relays of an SG Ready controller, without any
#   readings (Controller.Io.HeatPump.SgReady, Controller.SolarCube.HeatPump);
# - a water heater (water_heater_signature);
# - a fuel-fired boiler (is_boiler), for drivers to come: there is none today.
# A controller that follows the hems heating advice for room units has the
# advice level and the on/off it decided.
HVAC_DEVICE_CHANNELS: tuple[str, ...] = (
    "Temperature",
    "TargetTemperature",
    "OnOff",
    "Mode",
    "FanSpeed",
    "ActivePower",
    "CommunicationFailed",
    "ModbusCommunicationFailed",
    # SG Ready: the Solar Cube controller's state, and the time counters of the
    # OpenEMS controller (whose state is its Status channel).
    "SgReadyState",
    "AdviceLevel",
    "NoAdvice",
    "RegularStateTime",
    "RecommendationStateTime",
    "ForceOnStateTime",
    "LockStateTime",
    # Water heaters: a heating rod with its own tank thermometer (Heat.Askoma,
    # Heat.MyPv.AcThor9s: the Heat nature with ManagedHeatElement), the relay
    # heating element (Controller.Io.HeatingElement: Level, Status, the phases'
    # powers) and the Solar Cube water heater controller (HeaterOn).
    "TemperatureSetpoint",
    "TemperatureLimitReached",
    "Heater123CurrentFlow",
    "TargetActivePower",
    "TargetGridActivePower",
    "ControlNotAllowed",
    "Level",
    "Level1CumulatedTime",
    "Phase1AvgPower",
    "Phase2AvgPower",
    "Phase3AvgPower",
    "HeaterOn",
)
HVAC_CONTROLLER_CHANNELS: tuple[str, ...] = (
    "AdviceLevel",
    "TargetOnOff",
    "ComfortActive",
    "NoAdvice",
    "ComfortTemperature",
)
SG_READY_TIME_CHANNELS = frozenset(
    {"RegularStateTime", "RecommendationStateTime", "ForceOnStateTime", "LockStateTime"}
)
MANAGED_HEAT_ELEMENT_CHANNELS = frozenset(
    {"TargetActivePower", "TargetGridActivePower", "ControlNotAllowed"}
)
HEATING_ELEMENT_PHASE_POWERS: tuple[str, ...] = (
    "Phase1AvgPower",
    "Phase2AvgPower",
    "Phase3AvgPower",
)
# The temperatures of a central heating heat pump, by the words in their
# channel names: FlowTemperature, SupplyTemperature, ReturnTemperature,
# DhwTemperature, HotWaterTemperature, OutdoorTemperature, BrineInTemperature,
# SourceOutletTemperature and the like (all in tenths of a degree, as OpenEMS
# temperatures are).
HEATING_TEMPERATURE_PATTERN = (
    r"[A-Za-z]*(Flow|Supply|Forward|Return|Dhw|HotWater|Outdoor|Outside|Ambient"
    r"|Brine|Source)[A-Za-z]*Temperature"
)
_HEATING_TEMPERATURE = re.compile(rf"^{HEATING_TEMPERATURE_PATTERN}$")
# Checked in this order: "SourceFlowTemperature" is the brine, "ReturnFlow..." the return.
_TEMPERATURE_ROLES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("brine", re.compile(r"Brine|Source")),
    ("dhw", re.compile(r"Dhw|HotWater")),
    ("return", re.compile(r"Return")),
    ("outdoor", re.compile(r"Outdoor|Outside|Ambient")),
    ("flow", re.compile(r"Flow|Supply|Forward")),
)
# A fuel-fired boiler, by the words in its channel names: a burner or flame
# channel (BurnerOn, FlameDetected, BurnerModulation, ...); a boiler or flow
# temperature together with a fuel channel (FuelLevel, ...); or a relay that a
# controller marks as the boiler's (BoilerOn, BoilerEnabled, ...).
BOILER_CHANNEL_PATTERN = (
    r"[A-Za-z]*(Burner|Flame)[A-Za-z]*|Fuel[A-Za-z]*"
    r"|(Heating)?Boiler(On|Enabled|Relay|Request|Demand)|[A-Za-z]*Boiler[A-Za-z]*Temperature"
)
_BURNER = re.compile(r"Burner|Flame")
# The burner's or flame's on/off: what the boiler's state is read from.
BURNER_FLAG = re.compile(r"^(Burner|Flame)(On|Active|State|Status|Detected)?$")
BOILER_RELAY = re.compile(r"^(Heating)?Boiler(On|Enabled|Relay|Request|Demand)$")
BOILER_TEMPERATURE = re.compile(r"^[A-Za-z]*Boiler[A-Za-z]*Temperature$")
_FUEL = re.compile(r"^Fuel[A-Za-z]*$")
_HVAC_FIELD_REGEX = (
    rf"^([^\/]+\/({'|'.join(dict.fromkeys(HVAC_DEVICE_CHANNELS + HVAC_CONTROLLER_CHANNELS))}"
    rf"|{HEATING_TEMPERATURE_PATTERN}|{BOILER_CHANNEL_PATTERN})|ctrl[^\/]*\/Status)$"
)


def temperature_role(channel: str) -> str | None:
    """Return what a central heating temperature channel measures.

    One of flow, return, dhw, outdoor, brine_in, brine_out; None for any other
    channel. A brine (source) temperature is the outlet when its name says "Out".
    """

    if not _HEATING_TEMPERATURE.match(channel):
        return None
    name = channel.removesuffix("Temperature")
    for role, pattern in _TEMPERATURE_ROLES:
        if pattern.search(name):
            if role == "brine":
                return "brine_out" if "Out" in name else "brine_in"
            return role
    return None


def is_sg_ready(channels: Iterable[str]) -> bool:
    """Whether the channels are those of an SG Ready controller."""

    present = set(channels)
    return "SgReadyState" in present or (
        "Status" in present and bool(present & SG_READY_TIME_CHANNELS)
    )


def water_heater_signature(channels: Iterable[str]) -> str | None:
    """Which kind of electric water heater the channels show, None for none.

    element: a heating rod with its tank thermometer; relay_element: the relay
    heating element controller; relay: the Solar Cube water heater controller.
    """

    present = set(channels)
    if "Temperature" in present and present & MANAGED_HEAT_ELEMENT_CHANNELS:
        return "element"
    if "Level" in present and (
        "Level1CumulatedTime" in present or present & set(HEATING_ELEMENT_PHASE_POWERS)
    ):
        return "relay_element"
    if "HeaterOn" in present:
        return "relay"
    return None


def is_boiler(channels: Iterable[str]) -> bool:
    """Whether the channels are those of a fuel-fired boiler (BOILER_CHANNEL_PATTERN)."""

    present = set(channels)
    if any(_BURNER.search(channel) or BOILER_RELAY.match(channel) for channel in present):
        return True
    temperature = any(
        BOILER_TEMPERATURE.match(channel) or temperature_role(channel) == "flow"
        for channel in present
    )
    return temperature and any(_FUEL.match(channel) for channel in present)


def is_hvac_device(component: str, channels: Iterable[str]) -> bool:
    """Return whether a component's channels make it an HVAC unit."""

    present = set(channels)
    if "cluster" in component.lower():
        return False
    if is_boiler(present):
        return True
    room = "Temperature" in present and bool(present & {"TargetTemperature", "OnOff"})
    central = any(
        temperature_role(channel) in ("flow", "dhw", "brine_in", "brine_out")
        for channel in present
    )
    return (
        room
        or central
        or is_sg_ready(present)
        or water_heater_signature(present) is not None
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
            devices[component] = fields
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
    """Read-only wrapper around influxdb-client.

    Flux queries and the bucket list, nothing else: Home Assistant never writes to
    InfluxDB, and tests/test_read_only.py keeps it that way.
    """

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

    async def _async_field_values(
        self, bucket: str, regex: str, context: str, range_clause: str, selector: str
    ) -> dict[str, Any]:
        """{field: value} of the fields matching ``regex``, one per field."""

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)}) "
            f"|> {range_clause} "
            '|> filter(fn: (r) => r["_measurement"] == "data") '
            f'|> filter(fn: (r) => r["_field"] =~ /{regex}/) '
            f"|> {selector}()"
        )
        result = await self._async_query(flux, context)
        return {
            record.get_field(): record.get_value()
            for table in result
            for record in table.records
        }

    async def async_get_flow_power(
        self, bucket: str, at: datetime | None = None
    ) -> dict[str, Any]:
        """The power of every component and the site's sums (flow panel): the
        latest, or the last values before ``at``."""

        range_clause = (
            f"range(start: {_flux_time(at - timedelta(minutes=2))}, stop: {_flux_time(at)})"
            if at is not None
            else "range(start: -2m)"
        )
        return await self._async_field_values(
            bucket, FLOW_POWER_FIELD_REGEX, "flow_power", range_clause, "last"
        )

    async def async_get_flow_counters(
        self, bucket: str, start: datetime, stop: datetime
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """The components' energy counters at the start and end of a period:
        their first and last values in it (first and last are cheap in InfluxDB)."""

        range_clause = f"range(start: {_flux_time(start)}, stop: {_flux_time(stop)})"
        first, last = await asyncio.gather(
            self._async_field_values(bucket, FLOW_ENERGY_FIELD_REGEX, "flow_counters", range_clause, "first"),
            self._async_field_values(bucket, FLOW_ENERGY_FIELD_REGEX, "flow_counters", range_clause, "last"),
        )
        return first, last

    async def async_get_meter_series(
        self, bucket: str, range_start: str = "-7d", every: str = "15m"
    ) -> dict[str, list[float | None]]:
        """Aligned means of the meters' and PV inverters' power and of the sums
        they make up, for telling the meters' roles apart (flow.classify_meters)."""

        flux = (
            f"from(bucket: {self._bucket_literal(bucket)}) "
            f"|> range(start: {range_start}) "
            '|> filter(fn: (r) => r["_measurement"] == "data") '
            f'|> filter(fn: (r) => r["_field"] =~ /{CLASSIFY_FIELD_REGEX}/) '
            f"|> aggregateWindow(every: {every}, fn: mean, createEmpty: false)"
        )
        result = await self._async_query(flux, "meter_series")
        by_time: dict[Any, dict[str, float]] = {}
        for table in result:
            for record in table.records:
                value = record.get_value()
                if isinstance(value, (int, float)):
                    by_time.setdefault(record.get_time(), {})[record.get_field()] = float(value)
        times = sorted(by_time)
        fields = sorted({field for row in by_time.values() for field in row})
        return {field: [by_time[t].get(field) for t in times] for field in fields}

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
