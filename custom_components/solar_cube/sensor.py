"""Sensor platform for Solar Cube."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from .api import HEATING_ELEMENT_PHASE_POWERS, is_sg_ready
from .const import DATA_ENTRIES, DEFAULT_CURRENCY, DEFAULT_NAME, DOMAIN
from .coordinator import (
    EV_ENERGY_TOTAL_KEY,
    LAST_UPDATE_KEY,
    SolarCubeDataCoordinator,
    SolarCubeEvCoordinator,
    SolarCubeForecastCoordinator,
    SolarCubeHvacCoordinator,
    SolarCubeLoadAdviceCoordinator,
    SolarCubeOptimalActionsCoordinator,
)
from .ev import (
    ATTR_ROLE,
    CHARGE_MODES,
    PHASES,
    SMART_CHARGING_STATES,
    STATUSES,
    SolarCubeEvChargerEntity,
    async_add_ev_entities,
    charge_mode,
    charger_current,
    charger_status,
    phase_currents,
    smart_charging,
    wh_to_kwh,
)
from .flow import component_names
from .hvac import (
    FAN_SPEEDS,
    MODES,
    SG_READY_STATES,
    SMART_HEATING_STATES,
    STATES,
    SolarCubeHvacEntity,
    async_add_hvac_entities,
    boiler_temperature,
    comfort_temperature,
    deci_celsius,
    fan_speed,
    heating_level,
    hvac_mode,
    hvac_state,
    sg_ready_state,
    smart_heating,
    target_temperature,
    unit_power,
)
from .hvac_model import (
    FUELS,
    HEAT_PUMP_TYPES,
    ROLES,
    WATER_HEATER_TYPES,
    temperature_roles,
)
from .load_advice import (
    LEVELS,
    LOADS,
    SolarCubeLoadAdviceEntity,
    async_add_load_advice_entities,
    current_slot,
    decode_reasons,
    level_since,
    next_change,
    slot_level,
    upcoming,
)
from .sensor_definitions import SENSOR_DEFINITIONS, SIGNED_TOTAL_KEYS, scale_value

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity
from homeassistant.helpers.typing import DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

# Attribute with the sensor's key, which cards find it by (see the EV card).
ATTR_KEY = "solar_cube_key"

# Horizons exposed as "point" sensors, in hours.
FORECAST_HORIZONS: tuple[int, ...] = (1, 6)

OPTIMAL_ACTION_KEYS: tuple[str, ...] = ("gb", "bg", "bc", "gc", "pb", "pc", "pg")

FORECAST_POINT_SENSORS: tuple[tuple[str, str, str], ...] = (
    # (key prefix, display name, forecast payload key)
    ("forecasted_production", "Forecasted Production", "pf"),
    ("forecasted_consumption", "Forecasted Consumption", "cf"),
    ("soc_forecast", "SoC Forecast", "sf"),
)

# Wh -> kWh lifetime totals: (key, display name, coordinator source key)
KWH_TOTALS: tuple[tuple[str, str, str], ...] = (
    ("ess_discharged_energy", "ESS Discharged Energy", "ess_discharge_energy"),
    ("ess_charged_energy", "ESS Charged Energy", "ess_charge_energy"),
    (
        "grid_buy_active_energy_total",
        "Grid Buy Active Energy Total",
        "grid_buy_active_energy",
    ),
    (
        "grid_sell_active_energy_total",
        "Grid Sell Active Energy Total",
        "grid_sell_active_energy",
    ),
    ("pv_active_energy_total", "PV Active Energy Total", "pv_active_energy"),
    (
        "consumption_active_energy_total",
        "Consumption Active Energy Total",
        "consumption_active_energy",
    ),
)

# Energy period meters: (key suffix, display name, coordinator source key)
ENERGY_PERIOD_METERS: tuple[tuple[str, str, str], ...] = (
    ("grid_sell_energy", "Grid Sell Energy", "grid_sell_active_energy"),
    ("grid_buy_energy", "Grid Buy Energy", "grid_buy_active_energy"),
    ("pv_energy", "PV Energy", "pv_active_energy"),
    ("consumption_energy", "Consumption Energy", "consumption_active_energy"),
    ("ess_charge_energy", "ESS Charge Energy", "ess_charge_energy"),
    ("ess_discharge_energy", "ESS Discharge Energy", "ess_discharge_energy"),
)

SAVINGS_SOURCE_KEY = "optimised_energy_total_savings"

# Names of the sensors that carry the config entry's title in front.
FORECAST_NAME = "Energy Forecast"
OPTIMAL_ACTIONS_NAME = "Optimal Actions"


def _series_points() -> Iterator[tuple[bool, str, str, int, str]]:
    """(forecast or optimal action, key, name, hours, payload key) of each point
    sensor, selected by horizon rather than by index."""

    for hours in FORECAST_HORIZONS:
        label = f"{hours}H"
        for key_prefix, name, value_key in FORECAST_POINT_SENSORS:
            yield True, f"{key_prefix}_{hours}h", f"{name} {label}", hours, value_key
        for action_key in OPTIMAL_ACTION_KEYS:
            yield (
                False,
                f"optimal_{action_key}_{hours}h",
                f"Optimal {action_key.upper()} {label}",
                hours,
                action_key,
            )


def _period_meters() -> Iterator[tuple[str, str, str, str]]:
    """(key, name, source key, period) of each period meter: the energies, then
    the optimisation savings."""

    for period in ("hourly", "daily"):
        for key_suffix, name, source_key in ENERGY_PERIOD_METERS:
            yield f"{period}_{key_suffix}", f"{period.capitalize()} {name}", source_key, period
    for period in ("hourly", "daily", "weekly", "monthly"):
        yield (
            f"{period}_optimisation_savings",
            f"{period.capitalize()} Optimisation Savings",
            SAVINGS_SOURCE_KEY,
            period,
        )


def dashboard_entity_keys() -> dict[str, str]:
    """The key of each sensor the platform always adds, by its placeholder id.

    The shipped dashboards and the Energy dashboard template name the sensors
    by the ids Home Assistant gave them before 2026.4 under the default title
    (sensor.hourly_pv_energy, sensor.solar_cube_grid_active_power). The ids on a
    site follow Home Assistant's naming instead (device and area names in front,
    the user's renames), so the placeholders are resolved through the entity
    registry: a sensor's unique id is its key after the entry's prefix.
    """

    names = {d["key"]: f"{DEFAULT_NAME} {d['name']}" for d in SENSOR_DEFINITIONS}
    names["forecast"] = f"{DEFAULT_NAME} {FORECAST_NAME}"
    names["optimal_actions"] = f"{DEFAULT_NAME} {OPTIMAL_ACTIONS_NAME}"
    names.update((key, name) for _, key, name, _, _ in _series_points())
    names.update((key, name) for key, name, _ in KWH_TOTALS)
    names.update((key, name) for key, name, _, _ in _period_meters())
    return {f"sensor.{slugify(name)}": key for key, name in names.items()}


def _round_float(value: Any) -> Any:
    """Round floats to at most 5 decimal places to avoid float artifacts."""

    if isinstance(value, float):
        # Use string formatting to avoid representations like 0.000555800000000186.
        return float(f"{value:.5f}")
    return value


def _unique_id_prefix(entry: ConfigEntry) -> str:
    """Return a stable unique_id prefix for entities.

    Using entry.entry_id causes entity duplication after uninstall/reinstall
    because entry_id changes. entry.unique_id is stable for this integration.
    """

    return entry.unique_id or entry.entry_id


def _device_info(entry: ConfigEntry) -> DeviceInfo:
    """Return the single device all Solar Cube entities belong to."""

    return DeviceInfo(
        identifiers={(DOMAIN, _unique_id_prefix(entry))},
        name=entry.title or DEFAULT_NAME,
        manufacturer="Solar Cube",
        model="Solar Cube HEMS",
    )


def _series_point_at(
    series: list[dict[str, Any]] | None, hours: int
) -> dict[str, Any] | None:
    """Return the first series entry at or after ``now + hours``.

    The series is ordered ascending by timestamp. Selecting by timestamp rather
    than by list index keeps the horizon correct regardless of the sample
    resolution InfluxDB happens to return.
    """

    if not series:
        return None

    target = dt_util.now() + timedelta(hours=hours)
    for item in series:
        if not isinstance(item, dict):
            continue
        timestamp = dt_util.parse_datetime(str(item.get("dt", "")))
        if timestamp is None:
            continue
        if dt_util.as_local(timestamp) >= target:
            return item
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up Solar Cube sensors from a config entry."""

    # A configured Home Assistant currency wins; otherwise fall back rather
    # than publish the savings sensors with no unit and no device class, which
    # keeps them out of long-term statistics and the Energy dashboard.
    hass_currency_raw = getattr(hass.config, "currency", None)
    hass_currency = (
        hass_currency_raw.strip()
        if isinstance(hass_currency_raw, str) and hass_currency_raw.strip()
        else DEFAULT_CURRENCY
    )

    data = hass.data[DOMAIN][DATA_ENTRIES][entry.entry_id]
    data_coordinator: SolarCubeDataCoordinator = data["data_coordinator"]
    forecast_coordinator: SolarCubeForecastCoordinator = data["forecast_coordinator"]
    optimal_coordinator: SolarCubeOptimalActionsCoordinator = data["optimal_coordinator"]
    advice_coordinator: SolarCubeLoadAdviceCoordinator = data["advice_coordinator"]
    ev_coordinator: SolarCubeEvCoordinator = data["ev_coordinator"]
    hvac_coordinator: SolarCubeHvacCoordinator = data["hvac_coordinator"]

    sensors: list[SensorEntity] = []

    for definition in data_coordinator.sensor_definitions:
        unit = definition.get("unit")
        device_class = definition.get("device_class")
        if unit == "currency":
            unit = hass_currency
        elif unit == "currency/kWh":
            unit = f"{hass_currency}/kWh"
        description = SensorEntityDescription(
            key=definition["key"],
            name=definition["name"],
            native_unit_of_measurement=unit,
            device_class=device_class,
            state_class=definition.get("state_class"),
        )
        sensors.append(
            SolarCubeValueSensor(data_coordinator, description, entry, definition)
        )

    sensors.append(SolarCubeForecastSensor(forecast_coordinator, entry))
    sensors.append(SolarCubeOptimalActionsSensor(optimal_coordinator, entry))

    # Derived forecast point sensors, selected by horizon rather than by index.
    for is_forecast, key, name, hours, value_key in _series_points():
        sensors.append(
            SolarCubeSeriesPointSensor(
                forecast_coordinator if is_forecast else optimal_coordinator,
                entry,
                key=key,
                name=name,
                hours=hours,
                value_key=value_key,
            )
        )

    # Wh -> kWh lifetime totals (equivalent to the previous YAML template sensors).
    for key, name, source_key in KWH_TOTALS:
        sensors.append(
            SolarCubeKwhTotalSensor(
                data_coordinator, entry, key=key, name=name, source_key=source_key
            )
        )

    # Period meters (replacement for utility_meter + alias templates).
    for key, name, source_key, period in _period_meters():
        savings = source_key == SAVINGS_SOURCE_KEY
        sensors.append(
            SolarCubePeriodMeterSensor(
                data_coordinator,
                entry,
                key=key,
                name=name,
                source_key=source_key,
                source_unit="currency" if savings else "Wh",
                unit=hass_currency if savings else UnitOfEnergy.KILO_WATT_HOUR,
                period=period,
                signed=source_key in SIGNED_TOTAL_KEYS,
            )
        )

    async_add_entities(sensors)

    # Flexible-load advice: only for the loads the plan has advice for.
    async_add_load_advice_entities(
        entry,
        advice_coordinator,
        async_add_entities,
        lambda load: (
            SolarCubeLoadAdviceSensor(advice_coordinator, entry, load),
            SolarCubeLoadAdviceCostSensor(advice_coordinator, entry, load),
        ),
    )

    # EV chargers: only for the chargers the live data has.
    prefix = _unique_id_prefix(entry)
    async_add_ev_entities(
        entry,
        ev_coordinator,
        async_add_entities,
        lambda charger: (
            SolarCubeEvSensor(ev_coordinator, entry, prefix, charger, description)
            for description in EV_SENSORS
        ),
        lambda: (
            SolarCubeEvPhaseLimitSensor(ev_coordinator, entry),
            SolarCubeEvEnergyTotalSensor(ev_coordinator, entry),
        ),
    )

    # The Flow panel's devices: a power sensor each (the chargers have theirs)
    flow_coordinator = data.get("flow_coordinator")
    if flow_coordinator is not None:
        async_add_flow_entities(entry, flow_coordinator, async_add_entities, prefix)

    # Heat pumps and air conditioners: only for the units the live data has, and
    # per unit only the values it reports.
    async_add_hvac_entities(
        entry,
        hvac_coordinator,
        async_add_entities,
        HVAC_SENSORS,
        lambda device, description: SolarCubeHvacSensor(
            hvac_coordinator, entry, prefix, device, description
        ),
        lambda: (SolarCubeGridPhaseLimitSensor(hvac_coordinator, entry),),
    )


@callback
def async_add_flow_entities(
    entry: ConfigEntry,
    coordinator: Any,
    async_add_entities: AddEntitiesCallback,
    prefix: str,
) -> None:
    """A power sensor for each device of the Flow panel once the data has it,
    named as the panel names it; chargers are left out, they have their own."""

    added: set[str] = set()

    @callback
    def _add_new() -> None:
        components = [
            component
            for component in (coordinator.data or {}).get("components") or ()
            if component["kind"] != "evcs"
        ]
        names = component_names(components)
        new = [component for component in components if component["id"] not in added]
        if not new:
            return
        added.update(component["id"] for component in new)
        entities: list[SensorEntity] = []
        for component in new:
            name = names[component["id"]]
            entities.append(SolarCubeFlowDeviceSensor(coordinator, entry, prefix, component, name))
            if component["kind"] == "ess":
                # A battery's state of charge opens its own history in the panel
                entities.append(
                    SolarCubeFlowDeviceSensor(coordinator, entry, prefix, component, name, "soc")
                )
        async_add_entities(entities)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class SolarCubeFlowDeviceSensor(CoordinatorEntity[Any], SensorEntity):
    """The power of one device of the Flow panel [W] (a battery + discharging, a
    grid meter + buying), or with ``quantity`` "soc" a battery's state of charge
    [%]. Its history is what a click on the device, or on its SoC, shows."""

    _attr_should_poll = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset(
        {
            "solar_cube_flow_device",
            "solar_cube_flow_kind",
            "solar_cube_flow_role",
            "solar_cube_flow_quantity",
        }
    )

    def __init__(
        self,
        coordinator: Any,
        entry: ConfigEntry,
        prefix: str,
        component: dict[str, Any],
        name: str,
        quantity: str = "power",
    ) -> None:
        super().__init__(coordinator)
        self._component = component
        self._quantity = quantity
        if quantity == "soc":
            self._attr_unique_id = f"{prefix}_flow_{component['id']}_soc"
            self._attr_name = f"{entry.title} Flow {name} SoC"
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_device_class = SensorDeviceClass.BATTERY
        else:
            self._attr_unique_id = f"{prefix}_flow_{component['id']}_power"
            self._attr_name = f"{entry.title} Flow {name} Power"
            self._attr_native_unit_of_measurement = UnitOfPower.WATT
            self._attr_device_class = SensorDeviceClass.POWER
        self._attr_device_info = _device_info(entry)

    @property
    def native_value(self) -> float | None:
        values = (self.coordinator.data or {}).get("socs" if self._quantity == "soc" else "powers") or {}
        value = values.get(self._component["id"])
        return None if value is None else round(value, 1)

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes = {
            "solar_cube_flow_device": self._component["id"],
            "solar_cube_flow_kind": self._component["kind"],
            "solar_cube_flow_quantity": self._quantity,
        }
        if self._component.get("role"):
            attributes["solar_cube_flow_role"] = self._component["role"]
        return attributes


class SolarCubeEntity(CoordinatorEntity[Any], SensorEntity):
    """Common base: device grouping, stable unique_id, no polling.

    The entity ids are Home Assistant's to give (device and area names in front
    since 2026.4/2026.7) and the user's to change: the shipped dashboards and
    the Energy dashboard find the sensors by unique id (entity_ids), so the
    unique ids are what must stay stable. ``has_entity_name`` is not set, which
    keeps the names users know.
    """

    _attr_should_poll = False

    def __init__(self, coordinator: Any, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{_unique_id_prefix(entry)}_{key}"
        self._attr_device_info = _device_info(entry)


class SolarCubeValueSensor(SolarCubeEntity):
    """Representation of a scalar InfluxDB-backed sensor."""

    def __init__(
        self,
        coordinator: SolarCubeDataCoordinator,
        description: SensorEntityDescription,
        entry: ConfigEntry,
        definition: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description
        self._attr_name = f"{entry.title} {description.name}"
        self._definition = definition

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        value = scale_value(
            self.entity_description.key, data.get(self.entity_description.key)
        )
        return _round_float(value)

    # Lets cards find the sensor whatever its entity id was renamed to.
    _unrecorded_attributes = frozenset({ATTR_KEY})

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        return {
            "last_refresh": data.get(LAST_UPDATE_KEY),
            ATTR_KEY: self.entity_description.key,
        }


class SolarCubeForecastSensor(SolarCubeEntity):
    """Sensor exposing the forecast payload as an attribute."""

    _attr_icon = "mdi:weather-sunny-alert"
    # The payload is large and changes wholesale every 30 minutes; keeping it out
    # of the recorder avoids needless database growth.
    _unrecorded_attributes = frozenset({"forecast"})

    def __init__(
        self, coordinator: SolarCubeForecastCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry, "forecast")
        self._attr_name = f"{entry.title} {FORECAST_NAME}"

    @property
    def native_value(self) -> int | None:
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"forecast": self.coordinator.data}


class SolarCubeOptimalActionsSensor(SolarCubeEntity):
    """Sensor exposing optimal actions as an attribute."""

    _attr_icon = "mdi:lightning-bolt"
    _unrecorded_attributes = frozenset({"optimal_actions"})

    def __init__(
        self,
        coordinator: SolarCubeOptimalActionsCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, "optimal_actions")
        self._attr_name = f"{entry.title} {OPTIMAL_ACTIONS_NAME}"

    @property
    def native_value(self) -> int | None:
        if not self.coordinator.data:
            return None
        return len(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"optimal_actions": self.coordinator.data}


class SolarCubeSeriesPointSensor(SolarCubeEntity):
    """A single point of a time series, selected by horizon in hours."""

    def __init__(
        self,
        coordinator: SolarCubeForecastCoordinator | SolarCubeOptimalActionsCoordinator,
        entry: ConfigEntry,
        *,
        key: str,
        name: str,
        hours: int,
        value_key: str,
    ) -> None:
        super().__init__(coordinator, entry, key)
        self._attr_name = name
        self._hours = hours
        self._value_key = value_key

    @property
    def native_value(self) -> Any:
        item = _series_point_at(self.coordinator.data, self._hours)
        if item is None:
            return None
        return _round_float(item.get(self._value_key))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = _series_point_at(self.coordinator.data, self._hours)
        return {"forecast_time": item.get("dt") if item else None}


class SolarCubeLoadAdviceSensor(SolarCubeLoadAdviceEntity, SensorEntity):
    """The advice for one flexible load in the slot in progress."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_translation_key = "load_advice"
    # Rewritten every quarter hour as the window moves on.
    _unrecorded_attributes = frozenset({"upcoming", ATTR_KEY})

    def __init__(
        self,
        coordinator: SolarCubeLoadAdviceCoordinator,
        entry: ConfigEntry,
        load: str,
    ) -> None:
        super().__init__(
            coordinator,
            load=load,
            unique_id=f"{_unique_id_prefix(entry)}_{load}_advice",
            device_info=_device_info(entry),
            name=f"{entry.title} {LOADS[load][0]} Advice",
        )
        self._attr_options = list(LEVELS)

    @property
    def native_value(self) -> str | None:
        level = slot_level(self._slot)
        return None if level is None else LEVELS[level]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        now = dt_util.now()
        slot = current_slot(self._slots, now) or {}
        change = next_change(self._slots, now, slot_level)
        since = level_since(self._slots, now)
        return {
            "level": slot_level(slot),
            "reasons": decode_reasons(slot.get("reason")),
            "next_change": change["start"].isoformat() if change else None,
            "next_level": slot_level(change),
            "upcoming": upcoming(self._slots, now),
            "level_since": since.isoformat() if since else None,
            ATTR_KEY: f"{self._load}_advice",
        }


class SolarCubeLoadAdviceCostSensor(SolarCubeLoadAdviceEntity, SensorEntity):
    """The plan's cost of one flexible load's energy in the slot in progress.

    Unknown while hems_agent plans on fallback prices, which it does not cost.
    """

    # The unit of the buy and sell price sensors.
    _attr_native_unit_of_measurement = "per kWh"

    def __init__(
        self,
        coordinator: SolarCubeLoadAdviceCoordinator,
        entry: ConfigEntry,
        load: str,
    ) -> None:
        super().__init__(
            coordinator,
            load=load,
            unique_id=f"{_unique_id_prefix(entry)}_{load}_cost_per_kwh",
            device_info=_device_info(entry),
            name=f"{entry.title} {LOADS[load][0]} Cost per kWh",
        )

    @property
    def native_value(self) -> float | None:
        cost = (self._slot or {}).get("cost")
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            return None
        return _round_float(float(cost))


class SolarCubeKwhTotalSensor(SolarCubeEntity):
    """Lifetime Wh counter re-published in kWh."""

    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _unrecorded_attributes = frozenset({ATTR_KEY})

    def __init__(
        self,
        coordinator: SolarCubeDataCoordinator,
        entry: ConfigEntry,
        *,
        key: str,
        name: str,
        source_key: str,
    ) -> None:
        super().__init__(coordinator, entry, key)
        self._attr_name = name
        self._source_key = source_key
        # The energy flow card finds the totals by it, whatever their entity ids
        self._attr_extra_state_attributes = {ATTR_KEY: key}

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data or {}
        try:
            value = float(data.get(self._source_key))
        except (TypeError, ValueError):
            return None
        # A lifetime counter cannot be negative; zero is valid (e.g. at
        # commissioning) and must not be reported as unknown, which would
        # otherwise punch a gap into long-term statistics.
        if value < 0:
            return None
        return round(value / 1000.0, 5)


class SolarCubePeriodMeterSensor(
    CoordinatorEntity[SolarCubeDataCoordinator], RestoreEntity, SensorEntity
):
    """Accumulates the delta of a source counter over a period.

    A monotonic counter (energy) never makes the period go down: a fall of the
    source is a reset, banked and rebased on. A signed total (``signed``, the
    savings) counts its falls, so the period can go down and below zero.

    State is recomputed on coordinator updates rather than inside ``native_value``
    so that the entity has no side effects when Home Assistant reads properties.
    """

    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"_baseline", "_last_total", "_carried", ATTR_KEY})

    def __init__(
        self,
        coordinator: SolarCubeDataCoordinator,
        entry: ConfigEntry,
        *,
        key: str,
        name: str,
        source_key: str,
        source_unit: str,
        unit: str | None,
        period: str,
        signed: bool = False,
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{_unique_id_prefix(entry)}_{key}"
        self._attr_device_info = _device_info(entry)
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._source_key = source_key
        self._source_unit = source_unit
        self._period = period
        self._key = key
        self._signed = signed

        self._baseline: float | None = None
        self._last_total: float | None = None
        self._carried: float = 0.0
        self._period_key: str | None = None
        self._value: float | None = None
        self._attr_extra_state_attributes: dict[str, Any] = {}

        if unit in (UnitOfEnergy.KILO_WATT_HOUR, UnitOfEnergy.WATT_HOUR):
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_state_class = SensorStateClass.TOTAL
        elif source_unit == "currency" and unit:
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_state_class = SensorStateClass.TOTAL

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # The extra data is stored from the entity itself, so it survives a
        # restart while the entity is unavailable (an InfluxDB timeout): the
        # stored state then has no attributes, and the period restarted from
        # zero. The attributes are only read after an upgrade from 0.4.0 or
        # older, which stored nothing else.
        if (extra := await self.async_get_last_extra_data()) is not None:
            restored: dict[str, Any] = extra.as_dict()
        elif (last := await self.async_get_last_state()) is not None:
            restored = {
                key.removeprefix("_"): value
                for key, value in (last.attributes or {}).items()
            }
        else:
            restored = {}

        self._baseline = _as_float(restored.get("baseline"))
        self._last_total = _as_float(restored.get("last_total"))
        self._carried = _as_float(restored.get("carried")) or 0.0
        period_key = restored.get("period_key")
        self._period_key = period_key if isinstance(period_key, str) else None
        self._recalculate()

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        return _PeriodMeterStoredData(
            period_key=self._period_key,
            baseline=self._baseline,
            last_total=self._last_total,
            carried=self._carried,
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        self._recalculate()
        super()._handle_coordinator_update()

    def _period_start(self) -> datetime:
        """Return the local start of the current accumulation period."""

        local_now = dt_util.now()

        if self._period == "hourly":
            return local_now.replace(minute=0, second=0, microsecond=0)
        if self._period == "daily":
            return local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self._period == "weekly":
            # Week starts Sunday 00:00 local (matches the shipped cron: 0 0 * * 7).
            days_since_sunday = (local_now.weekday() + 1) % 7
            midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
            return midnight - timedelta(days=days_since_sunday)
        if self._period == "monthly":
            return local_now.replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
        return local_now

    def _convert(self, value: float) -> float:
        if (
            self._source_unit == "Wh"
            and self._attr_native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR
        ):
            return value / 1000.0
        return value

    def _recalculate(self) -> None:
        """Recompute the period total from the current source counter."""

        data = self.coordinator.data or {}
        try:
            total = float(data.get(self._source_key))
        except (TypeError, ValueError):
            # Source temporarily unavailable: keep the last known value.
            return

        period_start = self._period_start()
        period_key = period_start.isoformat()

        if period_key != self._period_key:
            # New period (or first run): start from zero.
            self._period_key = period_key
            self._baseline = total
            self._carried = 0.0
        elif self._baseline is None:
            self._baseline = total
        elif (
            not self._signed
            and self._last_total is not None
            and total < self._last_total
        ):
            # The source counter reset. Bank what was accumulated before the
            # reset instead of discarding it, then rebase onto the new counter.
            self._carried += max(self._last_total - self._baseline, 0.0)
            self._baseline = total

        self._last_total = total
        if self._signed:
            # Falls are real: no reset, no clamp. A carried amount banked by an
            # older version stays in.
            self._value = round(self._convert(self._carried + total - self._baseline), 5)
        else:
            delta = self._carried + max(total - self._baseline, 0.0)
            self._value = round(max(self._convert(delta), 0.0), 5)
        self._attr_last_reset = period_start
        self._attr_extra_state_attributes = {
            ATTR_KEY: self._key,
            "_period_key": self._period_key,
            "_baseline": self._baseline,
            "_last_total": self._last_total,
            "_carried": self._carried,
        }

    @property
    def native_value(self) -> float | None:
        return self._value


@dataclass
class _PeriodMeterStoredData(ExtraStoredData):
    """What a period meter needs to carry on in the same period after a restart."""

    period_key: str | None
    baseline: float | None
    last_total: float | None
    carried: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _as_float(value: Any) -> float | None:
    """Best-effort float conversion used when restoring persisted state."""

    if not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, kw_only=True)
class SolarCubeEvSensorDescription(SensorEntityDescription):
    """One sensor of each EV charger: its value from the charger's fields and
    those of its Solar Cube controller (None if it has none)."""

    value: Callable[[dict[str, Any], dict[str, Any] | None], Any]
    attributes: Callable[[dict[str, Any], dict[str, Any] | None], dict[str, Any]] | None = None


def _ev_number(fields: dict[str, Any], channel: str) -> float | None:
    value = fields.get(channel)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return _round_float(float(value))


def _ev_phase_attributes(fields: dict[str, Any], _controller: Any) -> dict[str, Any]:
    currents = phase_currents(fields)
    return {
        **{f"current_{phase.lower()}": currents[phase] for phase in PHASES},
        **{f"power_{phase.lower()}": _ev_number(fields, f"ActivePower{phase}") for phase in PHASES},
        "phases": _ev_number(fields, "Phases"),
    }


EV_SENSORS: tuple[SolarCubeEvSensorDescription, ...] = (
    SolarCubeEvSensorDescription(
        key="power",
        name="Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda fields, _: _ev_number(fields, "ActivePower"),
        attributes=_ev_phase_attributes,
    ),
    SolarCubeEvSensorDescription(
        key="current",
        name="Current",
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda fields, _: charger_current(fields),
    ),
    SolarCubeEvSensorDescription(
        key="status",
        name="Status",
        device_class=SensorDeviceClass.ENUM,
        options=list(STATUSES.values()),
        translation_key="ev_status",
        value=lambda fields, _: charger_status(fields),
    ),
    # The two energies have no state class: the session counter starts again
    # with every session and the lifetime counter is not guarded against the
    # dips of an OpenEMS restart, so neither belongs in long-term statistics.
    SolarCubeEvSensorDescription(
        key="session_energy",
        name="Session Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        value=lambda fields, _: wh_to_kwh(fields.get("EnergySession")),
    ),
    SolarCubeEvSensorDescription(
        key="total_energy",
        name="Total Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        value=lambda fields, _: wh_to_kwh(fields.get("ActiveProductionEnergy")),
    ),
    SolarCubeEvSensorDescription(
        key="charge_power_limit",
        name="Charge Power Limit",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        value=lambda fields, _: _ev_number(fields, "SetChargePowerLimit"),
    ),
    SolarCubeEvSensorDescription(
        key="charge_mode",
        name="Charge Mode",
        device_class=SensorDeviceClass.ENUM,
        options=list(CHARGE_MODES.values()),
        translation_key="ev_charge_mode",
        value=lambda fields, _: charge_mode(fields),
    ),
    SolarCubeEvSensorDescription(
        key="smart_charging",
        name="Smart Charging",
        device_class=SensorDeviceClass.ENUM,
        options=list(SMART_CHARGING_STATES),
        translation_key="ev_smart_charging",
        value=lambda _, controller: smart_charging(controller),
        attributes=lambda _, controller: {
            "charge_power_target": _ev_number(controller or {}, "ChargePowerTarget"),
        },
    ),
)


# The charging session the power sensor also describes (EV panel): when the
# charger last started charging, the energy since and when the charge should end.
SESSION_ATTRIBUTES = ("charging_since", "charged_kwh", "estimated_end")


class SolarCubeEvSensor(SolarCubeEvChargerEntity, SensorEntity):
    """One value of one EV charger."""

    entity_description: SolarCubeEvSensorDescription
    _unrecorded_attributes = SolarCubeEvChargerEntity._unrecorded_attributes | frozenset(
        SESSION_ATTRIBUTES
    )

    def __init__(
        self,
        coordinator: SolarCubeEvCoordinator,
        entry: ConfigEntry,
        unique_id_prefix: str,
        charger: str,
        description: SolarCubeEvSensorDescription,
    ) -> None:
        super().__init__(
            coordinator,
            entry=entry,
            unique_id_prefix=unique_id_prefix,
            charger=charger,
            role=description.key,
            name=description.name,
        )
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        fields = self._fields
        if fields is None:
            return None
        return self.entity_description.value(fields, self._controller)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes = self._discovery_attributes()
        fields = self._fields
        if fields is not None and self.entity_description.attributes is not None:
            attributes.update(self.entity_description.attributes(fields, self._controller))
        if self.entity_description.key == "power":
            session = ((self.coordinator.data or {}).get("sessions") or {}).get(self._charger)
            since = (session or {}).get("since")
            end = (session or {}).get("estimated_end")
            attributes.update(
                {
                    "charging_since": since.isoformat() if since else None,
                    "charged_kwh": (session or {}).get("charged_kwh"),
                    "estimated_end": end.isoformat() if end else None,
                }
            )
        return attributes


class SolarCubeEvPhaseLimitSensor(SolarCubeEntity):
    """The current per phase the EV panel scales the grid phases to.

    The configured limit, or the profile's grid connection power over three
    phases at 230 V. Added with the first charger. Its attribute
    chargers_in_grid_meter tells the panel whether the grid meter measures the
    chargers or the panel has to add their power to the grid connection.
    """

    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_device_class = SensorDeviceClass.CURRENT
    _unrecorded_attributes = frozenset({ATTR_KEY, ATTR_ROLE})

    def __init__(self, coordinator: SolarCubeEvCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "ev_phase_limit")
        self._attr_name = f"{entry.title} EV Phase Limit"

    @property
    def native_value(self) -> float | None:
        return (self.coordinator.data or {}).get("phase_limit_a")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            ATTR_KEY: "ev_phase_limit",
            ATTR_ROLE: "phase_limit",
            "chargers_in_grid_meter": (self.coordinator.data or {}).get(
                "chargers_in_grid_meter", True
            ),
            "charge_energy_kwh": (self.coordinator.data or {}).get("charge_energy_kwh"),
        }



class SolarCubeEvEnergyTotalSensor(SolarCubeEntity):
    """The energy of all EV chargers together, a lifetime counter with long-term
    statistics: the energy flow card shows the chargers' energy of any period from
    it. Without the falls of a charger missing for a while (counter guard of the EV
    coordinator). Added with the first charger; its statistics start then."""

    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _unrecorded_attributes = frozenset({ATTR_KEY})

    def __init__(self, coordinator: SolarCubeEvCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, EV_ENERGY_TOTAL_KEY)
        self._attr_name = f"{entry.title} EV Energy Total"

    @property
    def native_value(self) -> float | None:
        try:
            value = float((self.coordinator.data or {}).get(EV_ENERGY_TOTAL_KEY))
        except (TypeError, ValueError):
            return None
        return round(value / 1000.0, 5) if value >= 0 else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {ATTR_KEY: EV_ENERGY_TOTAL_KEY}


@dataclass(frozen=True, kw_only=True)
class SolarCubeHvacSensorDescription(SensorEntityDescription):
    """One sensor of each HVAC unit that has what it shows (``present``): its
    value from the unit's fields, its Solar Cube controller (None without one)
    and what the unit is (hvac_model.build_units)."""

    value: Callable[[dict[str, Any], dict[str, Any] | None, dict[str, Any]], Any]
    present: Callable[[dict[str, Any], dict[str, Any] | None, dict[str, Any]], bool]
    attributes: (
        Callable[[dict[str, Any], dict[str, Any] | None, dict[str, Any]], dict[str, Any]] | None
    ) = None


def _kind(*kinds: str) -> Callable[..., bool]:
    """Present for these kinds of unit."""

    def present(_fields: Any, _controller: Any, info: dict[str, Any]) -> bool:
        return info.get("kind") in kinds

    return present


def _has(*channels: str, kinds: tuple[str, ...] = ("heat_pump", "water_heater")) -> Callable[..., bool]:
    def present(fields: dict[str, Any], _controller: Any, info: dict[str, Any]) -> bool:
        return info.get("kind") in kinds and any(channel in fields for channel in channels)

    return present


def _has_temperature(role: str, kinds: tuple[str, ...] = ("heat_pump",)) -> Callable[..., bool]:
    def present(fields: dict[str, Any], _controller: Any, info: dict[str, Any]) -> bool:
        return info.get("kind") in kinds and role in temperature_roles(fields)

    return present


def _temperature(role: str) -> Callable[..., float | None]:
    def value(fields: dict[str, Any], _controller: Any, _info: Any) -> float | None:
        channel = temperature_roles(fields).get(role)
        return None if channel is None else deci_celsius(fields.get(channel))

    return value


def _controller_attributes(
    _fields: Any, controller: dict[str, Any] | None, _info: Any
) -> dict[str, Any]:
    controller = controller or {}
    flags = {
        key: None if controller.get(channel) is None else bool(controller[channel])
        for key, channel in (
            ("target_on", "TargetOnOff"),
            ("heater_on", "HeaterOn"),
            ("comfort_active", "ComfortActive"),
        )
    }
    return {"advice_level": _ev_number(controller, "AdviceLevel"), **flags}


def _relations(_fields: Any, _controller: Any, info: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": info.get("role"),
        "heats_water": info.get("heats_water", False),
        "heated_by_heat_pump": info.get("heated_by_heat_pump", False),
        "source": info.get("source"),
    }


def _temperature_sensor(key: str, name: str, **kwargs: Any) -> SolarCubeHvacSensorDescription:
    return SolarCubeHvacSensorDescription(
        key=key,
        name=name,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        **kwargs,
    )


HVAC_SENSORS: tuple[SolarCubeHvacSensorDescription, ...] = (
    _temperature_sensor(
        "room_temperature",
        "Room Temperature",
        present=_has("Temperature", kinds=("heat_pump",)),
        value=lambda fields, _c, _i: deci_celsius(fields.get("Temperature")),
    ),
    _temperature_sensor(
        "tank_temperature",
        "Tank Temperature",
        present=_has("Temperature", kinds=("water_heater",)),
        value=lambda fields, _c, _i: deci_celsius(fields.get("Temperature")),
    ),
    _temperature_sensor(
        "target_temperature",
        "Target Temperature",
        present=_has("TargetTemperature", "TemperatureSetpoint"),
        value=lambda fields, _c, _i: target_temperature(fields),
    ),
    *(
        _temperature_sensor(
            f"{role}_temperature",
            f"{name} Temperature",
            present=_has_temperature(role, kinds),
            value=_temperature(role),
        )
        for role, name, kinds in (
            ("flow", "Flow", ("heat_pump", "boiler")),
            ("return", "Return", ("heat_pump", "boiler")),
            ("dhw", "Hot Water", ("heat_pump",)),
            ("outdoor", "Outdoor", ("heat_pump",)),
            ("brine_in", "Brine In", ("heat_pump",)),
            ("brine_out", "Brine Out", ("heat_pump",)),
        )
    ),
    _temperature_sensor(
        "boiler_temperature",
        "Boiler Temperature",
        present=lambda fields, _c, info: info.get("kind") == "boiler"
        and boiler_temperature(fields) is not None,
        value=lambda fields, _c, _i: boiler_temperature(fields),
    ),
    _temperature_sensor(
        "comfort_temperature",
        "Comfort Temperature",
        present=lambda _f, controller, info: comfort_temperature(controller, info)[1] is not None,
        value=lambda _f, controller, info: comfort_temperature(controller, info)[0],
        attributes=lambda _f, controller, info: {
            "comfort_floor": {True: "on", False: "off"}.get(comfort_temperature(controller, info)[1]),
            "comfort_active": None
            if (controller or {}).get("ComfortActive") is None
            else bool(controller["ComfortActive"]),
        },
    ),
    SolarCubeHvacSensorDescription(
        key="state",
        name="State",
        device_class=SensorDeviceClass.ENUM,
        options=list(STATES),
        translation_key="hvac_state",
        present=_kind("heat_pump", "water_heater", "boiler"),
        value=lambda fields, _c, info: hvac_state(fields, info),
    ),
    SolarCubeHvacSensorDescription(
        key="mode",
        name="Mode",
        device_class=SensorDeviceClass.ENUM,
        options=list(MODES.values()),
        translation_key="hvac_mode",
        present=_has("Mode", kinds=("heat_pump",)),
        value=lambda fields, _c, _i: hvac_mode(fields),
    ),
    SolarCubeHvacSensorDescription(
        key="fan_speed",
        name="Fan Speed",
        device_class=SensorDeviceClass.ENUM,
        options=list(FAN_SPEEDS.values()),
        translation_key="hvac_fan_speed",
        present=_has("FanSpeed", kinds=("heat_pump",)),
        value=lambda fields, _c, _i: fan_speed(fields),
    ),
    SolarCubeHvacSensorDescription(
        key="power",
        name="Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        present=_has("ActivePower", *HEATING_ELEMENT_PHASE_POWERS),
        value=lambda fields, _c, _i: unit_power(fields),
    ),
    SolarCubeHvacSensorDescription(
        key="heating_level",
        name="Heating Level",
        state_class=SensorStateClass.MEASUREMENT,
        present=_has("Level", kinds=("water_heater",)),
        value=lambda fields, _c, _i: heating_level(fields),
    ),
    SolarCubeHvacSensorDescription(
        key="sg_ready",
        name="SG Ready",
        device_class=SensorDeviceClass.ENUM,
        options=list(SG_READY_STATES),
        translation_key="hvac_sg_ready",
        present=lambda fields, _c, _i: is_sg_ready(fields),
        value=lambda fields, _c, _i: sg_ready_state(fields),
    ),
    SolarCubeHvacSensorDescription(
        key="smart_heating",
        name="Smart Heating",
        device_class=SensorDeviceClass.ENUM,
        options=list(SMART_HEATING_STATES),
        translation_key="hvac_smart_heating",
        present=_kind("heat_pump", "water_heater"),
        value=lambda _f, controller, _i: smart_heating(controller),
        attributes=_controller_attributes,
    ),
    SolarCubeHvacSensorDescription(
        key="heat_pump_type",
        name="Type",
        device_class=SensorDeviceClass.ENUM,
        options=list(HEAT_PUMP_TYPES),
        translation_key="hvac_heat_pump_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        present=_kind("heat_pump"),
        value=lambda _f, _c, info: info.get("type"),
        attributes=_relations,
    ),
    SolarCubeHvacSensorDescription(
        key="water_heater_type",
        name="Heat Source",
        device_class=SensorDeviceClass.ENUM,
        options=list(WATER_HEATER_TYPES),
        translation_key="hvac_water_heater_type",
        present=_kind("water_heater"),
        value=lambda _f, _c, info: info.get("type"),
        attributes=_relations,
    ),
    SolarCubeHvacSensorDescription(
        key="fuel",
        name="Fuel",
        device_class=SensorDeviceClass.ENUM,
        options=list(FUELS),
        translation_key="hvac_fuel",
        present=_kind("boiler"),
        value=lambda _f, _c, info: info.get("type"),
        attributes=_relations,
    ),
    SolarCubeHvacSensorDescription(
        key="heating_role",
        name="Heating Role",
        device_class=SensorDeviceClass.ENUM,
        options=list(ROLES),
        translation_key="hvac_heating_role",
        present=lambda _f, _c, info: info.get("role") is not None,
        value=lambda _f, _c, info: info.get("role"),
    ),
)


class SolarCubeHvacSensor(SolarCubeHvacEntity, SensorEntity):
    """One value of one HVAC unit."""

    entity_description: SolarCubeHvacSensorDescription

    def __init__(
        self,
        coordinator: SolarCubeHvacCoordinator,
        entry: ConfigEntry,
        unique_id_prefix: str,
        device: str,
        description: SolarCubeHvacSensorDescription,
    ) -> None:
        super().__init__(
            coordinator,
            entry=entry,
            unique_id_prefix=unique_id_prefix,
            device=device,
            role=description.key,
            name=description.name,
        )
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        fields, info = self._fields, self._info
        if fields is None or info is None:
            return None
        return self.entity_description.value(fields, self._controller, info)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes = self._discovery_attributes()
        fields, info = self._fields, self._info
        if fields is not None and info is not None and self.entity_description.attributes:
            attributes.update(self.entity_description.attributes(fields, self._controller, info))
        return attributes


class SolarCubeGridPhaseLimitSensor(SolarCubeEntity):
    """The current per phase the HVAC panel scales the grid phases to.

    The same value as the EV panel's phase limit (the configured limit, or the
    profile's grid connection power over three phases at 230 V), for sites
    without chargers. Added with the first HVAC unit.
    """

    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_device_class = SensorDeviceClass.CURRENT
    _unrecorded_attributes = frozenset({ATTR_KEY, ATTR_ROLE})

    def __init__(self, coordinator: SolarCubeHvacCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "grid_phase_limit")
        self._attr_name = f"{entry.title} Grid Phase Limit"

    @property
    def native_value(self) -> float | None:
        return (self.coordinator.data or {}).get("phase_limit_a")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {ATTR_KEY: "grid_phase_limit", ATTR_ROLE: "phase_limit"}
