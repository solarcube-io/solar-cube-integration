"""The devices behind each flow of the Solar Cube Flow panel.

OpenEMS writes every component's channels to InfluxDB under its id (ess0,
charger1, pvInverter0, evcs0, meter2, ...). Which group a component belongs to
follows from its kind:

* ``ess<n>``: the battery (clusters, ``essCluster<n>``, only repeat their members);
* ``charger<n>`` (DC PV of a hybrid inverter) and ``pvInverter<n>``: PV;
* ``evcs<n>``: the EV chargers (``evcsCluster<n>`` left out like ESS clusters);
* ``meter<n>``: grid, PV or a sub-meter of the house. The meter type is only in
  the OpenEMS configuration, which Home Assistant does not read, so it is told by
  which of OpenEMS's sums the meter's power adds up to (``classify_meters``).

Home Assistant only reads: these are Flux queries like every other one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from itertools import product
from typing import Any

# Flux regex literals are /.../, so a slash in them is written \/.
# The components' power now and the site's sums
FLOW_POWER_FIELD_REGEX = (
    r"^((ess|charger|pvInverter|evcs|meter)[0-9]+\/(ActivePower|DcDischargePower|ActualPower)"
    r"|ess[0-9]+\/Soc"
    r"|_sum\/(GridActivePower|ProductionActivePower|EssDischargePower|EssActivePower|"
    r"ConsumptionActivePower|EssSoc))$"
)
# The components' energy counters
FLOW_ENERGY_FIELD_REGEX = (
    r"^(ess|charger|pvInverter|evcs|meter)[0-9]+\/(ActiveProductionEnergy|"
    r"ActiveConsumptionEnergy|ActualEnergy|ActiveChargeEnergy|ActiveDischargeEnergy)$"
)
_COMPONENT = re.compile(r"^(ess|charger|pvInverter|evcs|meter)([0-9]+)/(.+)$")

# The sums the meters are fitted to, and the powers that make them up
CLASSIFY_FIELD_REGEX = (
    r"^((meter|pvInverter)[0-9]+\/ActivePower"
    r"|_sum\/(GridActivePower|ProductionAcActivePower|ConsumptionActivePower))$"
)

GROUPS = ("pv", "batteryOut", "batteryIn", "gridIn", "gridOut", "ev", "home")
# More meters than this are fitted one at a time instead of in every combination
_MAX_EXHAUSTIVE_METERS = 7


def _components(values: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    """{component id: {channel: value}} of the numeric component values."""

    components: dict[str, dict[str, float]] = {}
    for field, value in values.items():
        match = _COMPONENT.match(field)
        if not match or not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        components.setdefault(f"{match.group(1)}{match.group(2)}", {})[match.group(3)] = float(value)
    return components


def _kind(component_id: str) -> str:
    return re.sub(r"[0-9]+$", "", component_id)


def _order(component_id: str) -> tuple[str, int]:
    match = re.match(r"^([a-zA-Z]+)([0-9]+)$", component_id)
    return (match.group(1), int(match.group(2))) if match else (component_id, 0)


def classify_meters(
    series: Mapping[str, Sequence[float | None]], min_power_w: float = 5.0
) -> dict[str, str]:
    """The role of each meter: "grid", "production", "consumption" or "other".

    ``series`` holds aligned samples (e.g. 15-minute means of a week) of
    ``meter<n>/ActivePower``, ``pvInverter<n>/ActivePower`` and the sums
    ``_sum/GridActivePower``, ``_sum/ProductionAcActivePower`` and
    ``_sum/ConsumptionActivePower``; a missing sample is None.

    The grid meters are the ones whose powers add up to GridActivePower; the PV
    meters, with the PV inverters, to ProductionAcActivePower. Every combination
    is tried and the closest kept; a meter that does not change the fit is left
    out of both. Of the rest, a meter whose power stays within the house's
    consumption and is clearly smaller is a sub-meter of the house
    ("consumption"); anything else, e.g. a meter of the whole connection that
    also measures chargers outside the grid meter, is "other".
    """

    grid = series.get("_sum/GridActivePower")
    production = series.get("_sum/ProductionAcActivePower")
    consumption = series.get("_sum/ConsumptionActivePower")
    meters = sorted(
        (name.split("/")[0] for name in series if name.startswith("meter")), key=_order
    )
    if not meters or grid is None or production is None:
        return {}
    samples = [
        index
        for index in range(len(grid))
        if grid[index] is not None and production[index] is not None
    ]
    if not samples:
        return {}

    def value(name: str, index: int) -> float:
        values = series.get(name)
        if values is None or index >= len(values) or values[index] is None:
            return 0.0
        return float(values[index])

    pv_inverters = [name for name in series if name.startswith("pvInverter")]
    target_grid = [value("_sum/GridActivePower", i) for i in samples]
    target_production = [
        value("_sum/ProductionAcActivePower", i) - sum(value(name, i) for name in pv_inverters)
        for i in samples
    ]
    power = {meter: [value(f"{meter}/ActivePower", i) for i in samples] for meter in meters}
    scale = sum(abs(v) for v in target_grid + target_production) / max(1, len(samples)) or 1.0
    # A meter assigned to a sum must improve the fit by more than this
    penalty = (0.01 * scale) ** 2 * len(samples)

    def error(roles: Mapping[str, str]) -> float:
        total = 0.0
        for index in range(len(samples)):
            grid_sum = sum(power[m][index] for m in meters if roles[m] == "grid")
            production_sum = sum(power[m][index] for m in meters if roles[m] == "production")
            total += (target_grid[index] - grid_sum) ** 2
            total += (target_production[index] - production_sum) ** 2
        return total + penalty * sum(1 for m in meters if roles[m] != "other")

    if len(meters) <= _MAX_EXHAUSTIVE_METERS:
        best = min(
            (dict(zip(meters, choice, strict=True)) for choice in product(("grid", "production", "other"), repeat=len(meters))),
            key=error,
        )
    else:
        best = dict.fromkeys(meters, "other")
        for meter in meters:
            best[meter] = min(("grid", "production", "other"), key=lambda role: error({**best, meter: role}))

    for meter, role in best.items():
        if role != "other" or consumption is None:
            continue
        pairs = [
            (power[meter][n], value("_sum/ConsumptionActivePower", i))
            for n, i in enumerate(samples)
            if consumption[i] is not None
        ]
        active = [(p, c) for p, c in pairs if abs(p) >= min_power_w]
        if not active:
            continue
        within = sum(1 for p, c in active if -min_power_w <= p <= c + max(100.0, 0.05 * c))
        ratio = sorted(p / c for p, c in active if c > 0)
        median = ratio[len(ratio) // 2] if ratio else 1.0
        if within >= 0.95 * len(active) and median < 0.9:
            best[meter] = "consumption"
    return best


def _component_list(
    components: Iterable[str], roles: Mapping[str, str]
) -> list[dict[str, Any]]:
    """Every component the panel can show, with or without a flow now: the card
    numbers devices of one kind by it, so a name does not change when another
    device of the kind starts or stops."""

    out = []
    for component_id in sorted(set(components), key=_order):
        kind = _kind(component_id)
        if kind == "meter":
            role = roles.get(component_id)
            if role in ("grid", "production", "consumption"):
                out.append({"id": component_id, "kind": kind, "role": role})
        else:
            out.append({"id": component_id, "kind": kind})
    return out


def _ess_power(channels: Mapping[str, float]) -> float | None:
    """The battery's own power, + discharging, as the site's ess_active_power."""

    if "DcDischargePower" in channels:
        return channels["DcDischargePower"]
    return channels.get("ActivePower")


def flow_power(values: Mapping[str, Any], roles: Mapping[str, str]) -> dict[str, Any]:
    """The power flowing now (or at a past moment) [W]: the sums and, per group,
    the devices, every device of the group also at 0 W (a battery and a grid
    meter in both of theirs), so the panel can show all of them.

    ``values`` are the latest values of the FLOW_POWER_FIELD_REGEX fields; ``roles``
    the meter roles from ``classify_meters``.
    """

    components = _components(values)
    devices: dict[str, list[dict[str, Any]]] = {group: [] for group in GROUPS}

    def add(group: str, component_id: str, power: float | None, soc: float | None = None) -> None:
        if power is not None:
            device = {"id": component_id, "kind": _kind(component_id), "value": max(0.0, power)}
            if soc is not None:
                device["soc"] = soc
            devices[group].append(device)

    for component_id in sorted(components, key=_order):
        channels = components[component_id]
        kind = _kind(component_id)
        if kind == "ess":
            power = _ess_power(channels)
            if power is not None:
                add("batteryOut", component_id, power, channels.get("Soc"))
                add("batteryIn", component_id, -power, channels.get("Soc"))
        elif kind == "charger":
            add("pv", component_id, channels.get("ActualPower"))
        elif kind == "pvInverter":
            add("pv", component_id, channels.get("ActivePower"))
        elif kind == "evcs":
            add("ev", component_id, channels.get("ActivePower"))
        elif kind == "meter":
            power = channels.get("ActivePower")
            role = roles.get(component_id)
            if power is None or role is None:
                continue
            if role == "grid":
                add("gridIn", component_id, power)
                add("gridOut", component_id, -power)
            elif role == "production":
                add("pv", component_id, power)
            elif role == "consumption":
                add("home", component_id, power)
    for group in GROUPS:
        for device in devices[group]:
            if device["kind"] == "meter":
                device["role"] = roles.get(device["id"])

    def total(field: str) -> float | None:
        value = values.get(field)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    ess = total("_sum/EssDischargePower")
    if ess is None:
        ess = total("_sum/EssActivePower")
    return {
        "totals": {
            "pv": total("_sum/ProductionActivePower"),
            "ess": ess,
            "grid": total("_sum/GridActivePower"),
            "consumption": total("_sum/ConsumptionActivePower"),
            "ev": sum(device["value"] for device in devices["ev"]),
            # The batteries' state of charge, weighted by capacity as OpenEMS does
            "soc": total("_sum/EssSoc"),
        },
        "devices": devices,
        "components": _component_list(components, roles),
        "roles": dict(roles),
    }


def flow_energy(
    first: Mapping[str, Any], last: Mapping[str, Any], roles: Mapping[str, str]
) -> dict[str, Any]:
    """The energy of a period [kWh] per device and group, from the counters at
    its start (``first``) and end (``last``); a counter that went back counts 0."""

    start = _components(first)
    end = _components(last)
    devices: dict[str, list[dict[str, Any]]] = {group: [] for group in GROUPS}

    def increase(component_id: str, channel: str) -> float:
        a = start.get(component_id, {}).get(channel)
        b = end.get(component_id, {}).get(channel)
        if a is None or b is None or b < a:
            return 0.0
        return (b - a) / 1000.0

    def add(group: str, component_id: str, energy: float) -> None:
        if energy > 0:
            device = {"id": component_id, "kind": _kind(component_id), "value": energy}
            if device["kind"] == "meter":
                device["role"] = roles.get(component_id)
            devices[group].append(device)

    for component_id in sorted(end, key=_order):
        kind = _kind(component_id)
        if kind == "ess":
            add("batteryOut", component_id, increase(component_id, "ActiveDischargeEnergy"))
            add("batteryIn", component_id, increase(component_id, "ActiveChargeEnergy"))
        elif kind == "charger":
            add("pv", component_id, increase(component_id, "ActualEnergy"))
        elif kind == "pvInverter":
            add("pv", component_id, increase(component_id, "ActiveProductionEnergy"))
        elif kind == "evcs":
            add("ev", component_id, increase(component_id, "ActiveProductionEnergy"))
        elif kind == "meter":
            # OpenEMS counts positive power as "production" energy: bought for a grid
            # meter, produced for a PV meter, consumed for a sub-meter.
            role = roles.get(component_id)
            if role == "grid":
                add("gridIn", component_id, increase(component_id, "ActiveProductionEnergy"))
                add("gridOut", component_id, increase(component_id, "ActiveConsumptionEnergy"))
            elif role == "production":
                add("pv", component_id, increase(component_id, "ActiveProductionEnergy"))
            elif role == "consumption":
                add("home", component_id, increase(component_id, "ActiveProductionEnergy"))
    return {
        "devices": devices,
        "components": _component_list([*start, *end], roles),
        "roles": dict(roles),
    }


# Signs of the groups for a component's own power: a battery + discharging, a
# grid meter + buying, the others as they produce or consume
_GROUP_SIGNS = (
    ("pv", 1), ("batteryOut", 1), ("batteryIn", -1), ("gridIn", 1), ("gridOut", -1),
    ("ev", 1), ("home", 1),
)
# English names of the kinds (the panel names them in the user's language)
_KIND_NAMES = {
    "ess": "Battery", "charger": "PV DC", "pvInverter": "PV inverter", "evcs": "Charger",
    "grid": "Grid meter", "production": "PV meter", "consumption": "Sub-meter",
}


def component_powers(result: Mapping[str, Any]) -> dict[str, float]:
    """Each component's own power [W] from a flow_power answer."""

    powers: dict[str, float] = {}
    devices = result.get("devices") or {}
    for group, sign in _GROUP_SIGNS:
        for device in devices.get(group) or ():
            powers[device["id"]] = powers.get(device["id"], 0.0) + sign * float(device["value"])
    return powers


def component_socs(result: Mapping[str, Any]) -> dict[str, float]:
    """Each battery's state of charge [%] from a flow_power answer."""

    socs: dict[str, float] = {}
    for group in ("batteryOut", "batteryIn"):
        for device in (result.get("devices") or {}).get(group) or ():
            if isinstance(device.get("soc"), (int, float)):
                socs[device["id"]] = float(device["soc"])
    return socs


def component_names(components: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Names of the components as the panel gives them: the kind (a meter by its
    role), numbered within it when there is more than one."""

    def key(component: Mapping[str, Any]) -> str:
        if component["kind"] == "meter":
            return component.get("role") or "consumption"
        return component["kind"]

    by_key: dict[str, list[str]] = {}
    for component in components:
        by_key.setdefault(key(component), []).append(component["id"])
    names: dict[str, str] = {}
    for kind, ids in by_key.items():
        ordered = sorted(set(ids), key=lambda component_id: _order(component_id)[1])
        base = _KIND_NAMES.get(kind, kind)
        for index, component_id in enumerate(ordered):
            names[component_id] = f"{base} {index + 1}" if len(ordered) > 1 else base
    return names

