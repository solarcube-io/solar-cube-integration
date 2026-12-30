"""Coordinators for Solar Cube."""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from .api import SolarCubeApi, SolarCubeApiAuthError, SolarCubeApiRequestError
from .const import (
    CONF_AGENTS_BUCKET,
    CONF_DATA_BUCKET,
    CONF_EV_CHARGE_ENERGY_KWH,
    CONF_EV_CHARGERS_IN_GRID_METER,
    CONF_EV_PHASE_LIMIT_A,
    CONF_HVAC_HEAT_PUMP_TYPE,
    CONF_HVAC_HEATING_SYSTEM,
    DEFAULT_EV_CHARGE_ENERGY_KWH,
    DEFAULT_EV_CHARGERS_IN_GRID_METER,
    DEFAULT_EV_PHASE_LIMIT_A,
    DEFAULT_HVAC_HEAT_PUMP_TYPE,
    DEFAULT_HVAC_HEATING_SYSTEM,
    DOMAIN,
    EV_IDLE_UPDATE_INTERVAL,
    EV_SESSION_UPDATE_INTERVAL,
    EV_UPDATE_INTERVAL,
    FORECAST_UPDATE_INTERVAL,
    HEMS_EV_CHARGE_KWH_FIELD,
    HVAC_IDLE_UPDATE_INTERVAL,
    HVAC_UPDATE_INTERVAL,
    LOAD_ADVICE_UPDATE_INTERVAL,
    OPTIMAL_ACTIONS_UPDATE_INTERVAL,
    PROFILE_BUCKET,
    PROFILE_EV_DAILY_KWH_FIELD,
    PROFILE_EV_IN_GRID_METER_FIELD,
    PROFILE_EV_MIN_POWER_FIELD,
    PROFILE_GRID_MAX_POWER_FIELD,
    PROFILE_HVAC_FIELDS,
    PROFILE_MEASUREMENT,
    PROFILE_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)
from .counter_guard import CounterGuard
from .hvac_model import build_units

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

LAST_UPDATE_KEY = "_last_update"

# The state of the counter guard (see counter_guard.py), per config entry, saved
# at most this long after a change
COUNTER_GUARD_STORAGE_VERSION = 1
COUNTER_GUARD_SAVE_DELAY = 60  # s


def counter_guard_storage_key(entry_id: str) -> str:
    """Return the storage key of the counter guard of a config entry."""
    return f"{DOMAIN}.counter_guard.{entry_id}"


def ev_counter_guard_storage_key(entry_id: str) -> str:
    """Return the storage key of the EV chargers' counter guard of a config entry."""
    return f"{DOMAIN}.ev_counter_guard.{entry_id}"


# The chargers' energy together [Wh], published by the EV coordinator
EV_ENERGY_TOTAL_KEY = "ev_energy_total"


def ev_energy_total_wh(chargers: dict[str, dict[str, Any]]) -> float | None:
    """The lifetime energy of all chargers together [Wh] (OpenEMS
    evcsN/ActiveProductionEnergy), or None without any value. A charger missing for a
    while lowers it; the counter guard holds that fall."""
    values = []
    for fields in chargers.values():
        try:
            value = float(fields.get("ActiveProductionEnergy"))
        except (TypeError, ValueError):
            continue
        if value >= 0:
            values.append(value)
    return sum(values) if values else None


class StoredCounterGuard(CounterGuard):
    """A counter guard whose state is kept in Home Assistant's storage.

    The save is throttled, not debounced: ``Store.async_delay_save`` moves a
    pending write back on every call, and a guard with an offset in use changes
    on every poll, so its state was written only after five minutes without a
    change or at a clean stop. On a site it stayed four days old, and a hard power cut
    then brought that state back. A write is therefore scheduled only when none
    is pending; it saves the state as it is when it runs, at most
    ``COUNTER_GUARD_SAVE_DELAY`` after the change. Home Assistant still writes a
    pending one when it stops. Without a storage key nothing is loaded or saved.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        storage_key: str | None,
        keys: Iterable[str],
        signed_keys: Iterable[str] = (),
    ) -> None:
        super().__init__(keys, on_change=self._schedule_save, signed_keys=signed_keys)
        self._hass = hass
        self._store: Store | None = (
            Store(hass, COUNTER_GUARD_STORAGE_VERSION, storage_key) if storage_key else None
        )
        self._loaded = self._store is None
        # Loop time by which the pending write runs; None before the first one
        self._save_due: float | None = None

    async def async_load_once(self) -> None:
        """Restore the saved state, on the first call only."""
        if not self._loaded and self._store is not None:
            self.load(await self._store.async_load())
            self._loaded = True

    @callback
    def _schedule_save(self) -> None:
        if self._store is None:
            return
        now = self._hass.loop.time()
        if self._save_due is not None and now < self._save_due:
            return
        self._save_due = now + COUNTER_GUARD_SAVE_DELAY
        self._store.async_delay_save(self.as_dict, COUNTER_GUARD_SAVE_DELAY)


# Grouping key for batched queries: one InfluxDB round-trip per distinct group.
_QueryGroup = tuple[str, str, str]  # (bucket, measurement, range_start)


class _SolarCubeCoordinator(DataUpdateCoordinator[Any]):
    """Shared error translation for all Solar Cube coordinators."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
        name: str,
        update_interval: Any,
    ) -> None:
        self.api = api
        self.entry_data = entry_data
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{name}",
            update_interval=update_interval,
        )

    async def _async_update_data(self) -> Any:
        try:
            return await self._async_fetch()
        except SolarCubeApiAuthError as err:
            raise ConfigEntryAuthFailed("InfluxDB unauthorized") from err
        except SolarCubeApiRequestError as err:
            raise UpdateFailed(str(err)) from err

    async def _async_fetch(self) -> Any:
        raise NotImplementedError

    @property
    def _agents_bucket(self) -> str:
        return self.entry_data[CONF_AGENTS_BUCKET]


class SolarCubeDataCoordinator(_SolarCubeCoordinator):
    """Coordinator for simple scalar values."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
        sensor_definitions: list[dict[str, Any]],
        entry_id: str | None = None,
    ) -> None:
        self.sensor_definitions = sensor_definitions
        super().__init__(hass, api, entry_data, "data", UPDATE_INTERVAL)
        # Every lifetime counter (state_class total_increasing, or marked
        # lifetime_counter) is published without its falls; the kWh totals and
        # the period meters read the same values. A signed total (marked
        # signed_total) keeps its falls. Without an entry id the state is not
        # saved.
        self.counter_guard = StoredCounterGuard(
            hass,
            counter_guard_storage_key(entry_id) if entry_id else None,
            (
                definition["key"]
                for definition in sensor_definitions
                if definition.get("state_class") == "total_increasing"
                or definition.get("lifetime_counter")
            ),
            signed_keys=(
                definition["key"]
                for definition in sensor_definitions
                if definition.get("signed_total")
            ),
        )

    def _bucket_for(self, definition: dict[str, Any]) -> str:
        """Resolve a definition's logical source to the configured bucket name.

        Definitions declare ``source: "agents"`` or omit it for live data; the
        actual bucket names are user-configurable, so they must never be
        hard-coded in the definitions themselves.
        """

        if definition.get("source") == "agents":
            return self.entry_data[CONF_AGENTS_BUCKET]
        return self.entry_data[CONF_DATA_BUCKET]

    def _group_for(self, definition: dict[str, Any]) -> _QueryGroup:
        return (
            self._bucket_for(definition),
            definition["measurement"],
            definition.get("range_start", "-5m"),
        )

    def _query_groups(self) -> dict[_QueryGroup, dict[str, str]]:
        """Group sensor definitions into one batch per bucket/measurement/range.

        Returns a mapping of group -> {influx field name: sensor key}.
        """

        groups: dict[_QueryGroup, dict[str, str]] = defaultdict(dict)
        for definition in self.sensor_definitions:
            group = self._group_for(definition)
            groups[group][definition["field"]] = definition["key"]
        return groups

    def _fallback_groups(self) -> dict[_QueryGroup, dict[str, str]]:
        """Return group -> {sensor key: fallback influx field}.

        Kept apart from ``_query_groups`` so that a fallback field which is also
        another definition's primary field can never take over that
        definition's entry in the field -> key mapping.
        """

        groups: dict[_QueryGroup, dict[str, str]] = defaultdict(dict)
        for definition in self.sensor_definitions:
            if fallback := definition.get("fallback_field"):
                groups[self._group_for(definition)][definition["key"]] = fallback
        return groups

    async def _async_fetch(self) -> dict[str, Any]:
        await self.counter_guard.async_load_once()
        groups = self._query_groups()
        fallback_groups = self._fallback_groups()

        async def _fetch_group(
            group: _QueryGroup, fields: dict[str, str]
        ) -> dict[str, Any]:
            bucket, measurement, range_start = group
            fallbacks = fallback_groups.get(group, {})
            raw = await self.api.async_query_last_batch(
                bucket=bucket,
                measurement=measurement,
                # Fallback fields ride along in the same query; dict.fromkeys
                # drops one that is also some definition's primary field.
                fields=list(dict.fromkeys([*fields, *fallbacks.values()])),
                range_start=range_start,
            )
            # Fields with no point in the window are reported as None.
            values = {key: raw.get(field) for field, key in fields.items()}
            # Decided on every poll: only a missing point falls back, a 0 stays.
            for key, fallback in fallbacks.items():
                if values.get(key) is None:
                    values[key] = raw.get(fallback)
            return values

        results = await asyncio.gather(
            *(_fetch_group(group, fields) for group, fields in groups.items())
        )

        values: dict[str, Any] = {}
        for chunk in results:
            values.update(chunk)
        self.counter_guard.apply(values)
        values[LAST_UPDATE_KEY] = dt_util.utcnow().isoformat()
        return values


class SolarCubeForecastCoordinator(_SolarCubeCoordinator):
    """Coordinator for forecast data."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
    ) -> None:
        super().__init__(hass, api, entry_data, "forecast", FORECAST_UPDATE_INTERVAL)

    async def _async_fetch(self) -> list[dict[str, Any]]:
        return await self.api.async_get_forecast(
            bucket=self._agents_bucket,
            hass_timezone=self.hass.config.time_zone,
        )


class SolarCubeOptimalActionsCoordinator(_SolarCubeCoordinator):
    """Coordinator for optimal actions data."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
    ) -> None:
        super().__init__(
            hass, api, entry_data, "optimal_actions", OPTIMAL_ACTIONS_UPDATE_INTERVAL
        )

    async def _async_fetch(self) -> list[dict[str, Any]]:
        return await self.api.async_get_optimal_actions(
            bucket=self._agents_bucket,
            hass_timezone=self.hass.config.time_zone,
        )


class SolarCubeLoadAdviceCoordinator(_SolarCubeCoordinator):
    """Coordinator for the flexible-load advice: {load: [slot, ...]}."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
    ) -> None:
        super().__init__(
            hass, api, entry_data, "load_advice", LOAD_ADVICE_UPDATE_INTERVAL
        )

    async def _async_fetch(self) -> dict[str, list[dict[str, Any]]]:
        return await self.api.async_get_load_advice(
            bucket=self._agents_bucket,
            hass_timezone=self.hass.config.time_zone,
        )


# Nominal phase voltage used to turn powers into currents (the meters' own
# voltage would differ by a few percent, which does not matter for a display).
NOMINAL_PHASE_VOLTAGE = 230.0


def phase_limit_amps(configured: Any, grid_max_power_kw: Any) -> float | None:
    """Return the current per phase the EV panel scales the grid phases to.

    A configured value above 0 wins; otherwise the grid connection power of the
    profile split over three phases at the nominal voltage; None when neither
    is known.
    """

    try:
        if configured is not None and float(configured) > 0:
            return float(configured)
    except (TypeError, ValueError):
        pass
    try:
        power_kw = float(grid_max_power_kw)
    except (TypeError, ValueError):
        return None
    if power_kw <= 0:
        return None
    return round(power_kw * 1000 / 3 / NOMINAL_PHASE_VOLTAGE, 1)


def chargers_in_grid_meter(configured: Any, profile_value: Any) -> bool:
    """Return whether the grid meter measures the EV chargers.

    "yes" and "no" as configured; "auto" follows hems_agent's profile
    (flex_advice.ev.in_grid_meter) and, like hems_agent, assumes yes without it.
    """

    if configured == "yes":
        return True
    if configured == "no":
        return False
    if isinstance(profile_value, bool):
        return profile_value
    if isinstance(profile_value, str):
        return profile_value.strip().lower() not in ("false", "0", "no")
    if isinstance(profile_value, (int, float)):
        return bool(profile_value)
    return True


# A charger counts as charging from half of the EV's minimum power in the profile.
CHARGING_THRESHOLD_SHARE = 0.5
DEFAULT_CHARGING_THRESHOLD_W = 1000.0


def _positive(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def charging_threshold_w(min_power_kw: Any) -> float:
    """Return the power [W] above which a charger counts as charging."""

    minimum = _positive(min_power_kw)
    if minimum is None:
        return DEFAULT_CHARGING_THRESHOLD_W
    return minimum * 1000.0 * CHARGING_THRESHOLD_SHARE


def charge_energy_kwh(configured: Any, hems_value: Any, profile_daily: Any) -> float | None:
    """Return the energy of one charge of the car [kWh].

    The configured value wins; else what hems_agent's plan works with (learned
    from the chargers' sessions); else the profile's energy per day.
    """

    for value in (configured, hems_value, profile_daily):
        if (energy := _positive(value)) is not None:
            return energy
    return None


def estimated_end(
    now: datetime, power_w: Any, charged_kwh: float, charge_kwh: float | None
) -> datetime | None:
    """Return when the charge ends at the current power, or None without a basis."""

    power = _positive(power_w)
    if power is None or charge_kwh is None:
        return None
    remaining_kwh = max(0.0, charge_kwh - charged_kwh)
    return now + timedelta(hours=remaining_kwh / (power / 1000.0))


class SolarCubeEvCoordinator(_SolarCubeCoordinator):
    """Coordinator for the EV chargers: their latest values and the phase limit.

    Data: ``{"chargers": {"evcs0": {...}}, "controllers": {"0": {...}},
    "phase_limit_a": float | None, "chargers_in_grid_meter": bool,
    "charge_energy_kwh": float | None, "sessions": {"evcs0": {"since",
    "charged_kwh", "estimated_end"}}}`` (sessions only for chargers charging
    now). Polls as often as the live data while the
    site has chargers and every few minutes otherwise, so a site without any
    costs next to nothing.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
        entry_id: str | None = None,
    ) -> None:
        super().__init__(hass, api, entry_data, "ev_chargers", EV_UPDATE_INTERVAL)
        # The chargers' energy together is a lifetime counter with long-term
        # statistics (the energy flow card reads it per period): published without
        # its falls, as the main coordinator does with its totals.
        self.counter_guard = StoredCounterGuard(
            hass,
            ev_counter_guard_storage_key(entry_id) if entry_id else None,
            (EV_ENERGY_TOTAL_KEY,),
        )
        self._profile: dict[str, Any] = {}
        self._profile_checked: Any = None
        self._sessions: dict[str, dict[str, Any]] = {}
        self._sessions_checked: Any = None
        self._sessions_for: set[str] = set()
        self._hems_charge_kwh: Any = None

    async def _async_profile(self) -> dict[str, Any]:
        """The profile fields the EV panel uses, read at most every half hour."""
        now = dt_util.utcnow()
        if (
            self._profile_checked is not None
            and now - self._profile_checked < PROFILE_UPDATE_INTERVAL
        ):
            return self._profile
        self._profile_checked = now
        try:
            self._profile = await self.api.async_query_last_batch(
                bucket=PROFILE_BUCKET,
                measurement=PROFILE_MEASUREMENT,
                fields=[
                    PROFILE_GRID_MAX_POWER_FIELD,
                    PROFILE_EV_IN_GRID_METER_FIELD,
                    PROFILE_EV_DAILY_KWH_FIELD,
                    PROFILE_EV_MIN_POWER_FIELD,
                ],
                range_start="-30d",
            )
        except SolarCubeApiRequestError as err:
            # Older hems_agent versions write no profile snapshot.
            _LOGGER.debug("No profile snapshot for the EV panel: %s", err)
        return self._profile

    async def _async_fetch(self) -> dict[str, Any]:
        data: dict[str, Any] = await self.api.async_get_ev_chargers(
            bucket=self.entry_data[CONF_DATA_BUCKET]
        )
        await self.counter_guard.async_load_once()
        total = ev_energy_total_wh(data["chargers"])
        if total is not None:
            data[EV_ENERGY_TOTAL_KEY] = total
            self.counter_guard.apply(data)
        self.update_interval = (
            EV_UPDATE_INTERVAL if data["chargers"] else EV_IDLE_UPDATE_INTERVAL
        )
        profile = await self._async_profile()
        data["phase_limit_a"] = phase_limit_amps(
            self.entry_data.get(CONF_EV_PHASE_LIMIT_A, DEFAULT_EV_PHASE_LIMIT_A),
            profile.get(PROFILE_GRID_MAX_POWER_FIELD),
        )
        data["chargers_in_grid_meter"] = chargers_in_grid_meter(
            self.entry_data.get(
                CONF_EV_CHARGERS_IN_GRID_METER, DEFAULT_EV_CHARGERS_IN_GRID_METER
            ),
            profile.get(PROFILE_EV_IN_GRID_METER_FIELD),
        )
        threshold = charging_threshold_w(profile.get(PROFILE_EV_MIN_POWER_FIELD))
        charging = sorted(
            charger
            for charger, fields in data["chargers"].items()
            if (_positive(fields.get("ActivePower")) or 0.0) >= threshold
        )
        await self._async_refresh_sessions(charging, threshold)
        data["charge_energy_kwh"] = charge_energy_kwh(
            self.entry_data.get(CONF_EV_CHARGE_ENERGY_KWH, DEFAULT_EV_CHARGE_ENERGY_KWH),
            self._hems_charge_kwh,
            profile.get(PROFILE_EV_DAILY_KWH_FIELD),
        )
        data["sessions"] = self._session_values(
            data["chargers"], charging, data["charge_energy_kwh"]
        )
        return data

    async def _async_refresh_sessions(self, charging: list[str], threshold: float) -> None:
        """Read the charging starts and energies again every few minutes, and at
        once when a charger starts charging."""
        if not charging:
            self._sessions = {}
            self._sessions_for = set()
            return
        now = dt_util.utcnow()
        if (
            self._sessions_checked is not None
            and now - self._sessions_checked < EV_SESSION_UPDATE_INTERVAL
            and set(charging) <= self._sessions_for
        ):
            return
        self._sessions_checked = now
        self._sessions_for = set(charging)
        try:
            hems = await self.api.async_query_last_batch(
                bucket=self.entry_data[CONF_AGENTS_BUCKET],
                measurement="cs",
                fields=[HEMS_EV_CHARGE_KWH_FIELD],
                range_start="-3h",
            )
        except SolarCubeApiRequestError as err:
            # Older hems_agent versions do not write it: the profile's value applies.
            _LOGGER.debug("No EV charge energy from hems_agent: %s", err)
        else:
            self._hems_charge_kwh = hems.get(HEMS_EV_CHARGE_KWH_FIELD)
        try:
            sessions = await self.api.async_get_charging_sessions(
                bucket=self.entry_data[CONF_DATA_BUCKET],
                chargers=charging,
                threshold_w=threshold,
            )
        except SolarCubeApiRequestError as err:
            # The panel then shows no start and end; tried again next time.
            _LOGGER.debug("Charging sessions not read: %s", err)
            return
        self._sessions = {
            charger: {**session, "read_at": now} for charger, session in sessions.items()
        }

    def _session_values(
        self,
        chargers: dict[str, dict[str, Any]],
        charging: list[str],
        charge_kwh: float | None,
    ) -> dict[str, dict[str, Any]]:
        """Start, energy and estimated end of the chargers charging now. Between
        two reads the energy grows with the current power."""
        now = dt_util.utcnow()
        values: dict[str, dict[str, Any]] = {}
        for charger in charging:
            session = self._sessions.get(charger)
            if session is None:
                continue
            power = _positive(chargers[charger].get("ActivePower"))
            hours = (now - session["read_at"]).total_seconds() / 3600.0
            charged = session["charged_kwh"] + (power or 0.0) / 1000.0 * hours
            values[charger] = {
                "since": session["since"],
                "charged_kwh": round(charged, 2),
                "estimated_end": estimated_end(now, power, charged, charge_kwh),
            }
        return values



class SolarCubeHvacCoordinator(_SolarCubeCoordinator):
    """Coordinator for the heat pumps and air conditioners (HVAC units).

    Data: ``{"devices": {"heat0": {...}}, "controllers": {"ctrlHeat0":
    {...}}, "units": {"heat0": {...}, "boiler": {...}}, "phase_limit_a":
    float | None}``; ``units`` (see hvac_model.build_units) also lists the
    devices only the profile declares. A unit found once stays known for the
    rest of the run, so it keeps its entities (and shows its lost connection)
    while it cannot be reached. Polls as often as the live data while the site
    has units and every few minutes otherwise.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        api: SolarCubeApi,
        entry_data: dict[str, Any],
    ) -> None:
        super().__init__(hass, api, entry_data, "hvac", HVAC_UPDATE_INTERVAL)
        self._known: set[str] = set()
        self._profile: dict[str, Any] = {}
        self._profile_checked: Any = None

    async def _async_profile(self) -> dict[str, Any]:
        """The profile fields the HVAC panel uses, read at most every half hour."""
        now = dt_util.utcnow()
        if (
            self._profile_checked is not None
            and now - self._profile_checked < PROFILE_UPDATE_INTERVAL
        ):
            return self._profile
        self._profile_checked = now
        try:
            self._profile = await self.api.async_query_last_batch(
                bucket=PROFILE_BUCKET,
                measurement=PROFILE_MEASUREMENT,
                fields=[PROFILE_GRID_MAX_POWER_FIELD, *PROFILE_HVAC_FIELDS.values()],
                range_start="-30d",
            )
        except SolarCubeApiRequestError as err:
            # Older hems_agent versions write no profile snapshot.
            _LOGGER.debug("No profile snapshot for the HVAC panel: %s", err)
        return self._profile

    async def _async_fetch(self) -> dict[str, Any]:
        data: dict[str, Any] = await self.api.async_get_hvac_devices(
            bucket=self.entry_data[CONF_DATA_BUCKET], known=sorted(self._known)
        )
        self._known.update(data["devices"])
        profile = await self._async_profile()
        option = self.entry_data.get(CONF_HVAC_HEAT_PUMP_TYPE, DEFAULT_HVAC_HEAT_PUMP_TYPE)
        data["units"] = build_units(
            data["devices"],
            heat_pump_option=option,
            heating_system_option=self.entry_data.get(
                CONF_HVAC_HEATING_SYSTEM, DEFAULT_HVAC_HEATING_SYSTEM
            ),
            profile={key: profile.get(field) for key, field in PROFILE_HVAC_FIELDS.items()},
        )
        data["phase_limit_a"] = (
            phase_limit_amps(
                self.entry_data.get(CONF_EV_PHASE_LIMIT_A, DEFAULT_EV_PHASE_LIMIT_A),
                profile.get(PROFILE_GRID_MAX_POWER_FIELD),
            )
            if data["units"]
            else None
        )
        # The declared devices have no live values to poll for.
        self.update_interval = (
            HVAC_UPDATE_INTERVAL if data["devices"] else HVAC_IDLE_UPDATE_INTERVAL
        )
        return data
