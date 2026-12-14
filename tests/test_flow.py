"""The devices behind the flows of the Solar Cube Flow panel (flow.py, flow_ws.py)."""

from __future__ import annotations

import math
from datetime import timedelta
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.solar_cube.api import SolarCubeApiRequestError
from custom_components.solar_cube.const import CONF_DATA_BUCKET, DATA_ENTRIES, DOMAIN
from custom_components.solar_cube.flow import (
    classify_meters,
    component_names,
    component_powers,
    flow_energy,
    flow_power,
)
from custom_components.solar_cube.flow_ws import async_register_flow_commands


def _day(shape, scale: float, offset: float = 0.0) -> list[float]:
    """288 five-minute samples of a day."""

    return [offset + scale * shape(i / 288) for i in range(288)]


SUN = lambda x: max(0.0, math.sin((x - 0.25) * 2 * math.pi))  # noqa: E731
LOAD = lambda x: 0.6 + 0.4 * math.sin(x * 6 * math.pi) ** 2  # noqa: E731
EV = lambda x: 1.0 if 0.8 <= x < 0.95 else 0.0  # noqa: E731


class TestClassifyMeters:
    def site(self) -> dict[str, list[float | None]]:
        pv1 = _day(SUN, 3000)
        pv2 = _day(SUN, 2000)
        inverter = _day(SUN, 1500)
        load = _day(LOAD, 2000)
        sub = [0.3 * value for value in load]
        ev = _day(EV, 11000)
        grid = [use - a - b - c for use, a, b, c in zip(load, pv1, pv2, inverter, strict=True)]
        return {
            "meter0/ActivePower": grid,
            "meter1/ActivePower": pv1,
            "meter2/ActivePower": pv2,
            "meter3/ActivePower": sub,
            # The whole connection, with chargers outside the grid meter
            "meter4/ActivePower": [g + e for g, e in zip(grid, ev, strict=True)],
            "meter5/ActivePower": [0.0] * 288,
            "pvInverter0/ActivePower": inverter,
            "_sum/GridActivePower": grid,
            "_sum/ProductionAcActivePower": [a + b + c for a, b, c in zip(pv1, pv2, inverter, strict=True)],
            "_sum/ConsumptionActivePower": load,
        }

    def test_roles(self) -> None:
        roles = classify_meters(self.site())
        assert roles == {
            "meter0": "grid",
            "meter1": "production",
            "meter2": "production",
            "meter3": "consumption",
            "meter4": "other",
            "meter5": "other",
        }

    def test_missing_samples_and_sums(self) -> None:
        site = self.site()
        site["meter1/ActivePower"][100] = None
        site["_sum/GridActivePower"][5] = None
        assert classify_meters(site)["meter1"] == "production"
        del site["_sum/GridActivePower"]
        assert classify_meters(site) == {}

    def test_many_meters_one_at_a_time(self) -> None:
        site = self.site()
        for n in range(6, 10):
            site[f"meter{n}/ActivePower"] = [0.0] * 288
        roles = classify_meters(site)
        assert roles["meter0"] == "grid"
        assert roles["meter1"] == "production"


class TestRegexes:
    def test_flux_regex_literals(self) -> None:
        """Flux regex literals are /.../: every slash inside is escaped, and the
        fields the panel reads match."""

        import re

        from custom_components.solar_cube.flow import (
            CLASSIFY_FIELD_REGEX,
            FLOW_ENERGY_FIELD_REGEX,
            FLOW_POWER_FIELD_REGEX,
        )

        for regex in (FLOW_POWER_FIELD_REGEX, FLOW_ENERGY_FIELD_REGEX, CLASSIFY_FIELD_REGEX):
            assert re.search(r"(?<!\\)/", regex) is None, regex
        power = re.compile(FLOW_POWER_FIELD_REGEX)
        assert power.match("ess0/DcDischargePower") and power.match("_sum/GridActivePower")
        assert power.match("ess1/Soc") and power.match("_sum/EssSoc")
        assert not power.match("battery0/Soc")
        assert not power.match("essCluster0/ActivePower")
        assert re.match(FLOW_ENERGY_FIELD_REGEX, "evcs1/ActiveProductionEnergy")
        assert re.match(CLASSIFY_FIELD_REGEX, "meter2/ActivePower")
        assert not re.match(CLASSIFY_FIELD_REGEX, "evcs0/ActivePower")


class TestFlowPower:
    VALUES: ClassVar[dict[str, float]] = {
        "_sum/ProductionActivePower": 4200,
        "_sum/EssDischargePower": -1500,
        "_sum/GridActivePower": -800,
        "_sum/ConsumptionActivePower": 1900,
        "ess0/DcDischargePower": -1000,
        "ess0/Soc": 64,
        "ess1/Soc": 51,
        "_sum/EssSoc": 58,
        "ess0/ActivePower": -900,
        "ess1/ActivePower": -500,
        "charger0/ActualPower": 2500,
        "charger1/ActualPower": 0,
        "meter0/ActivePower": -800,
        "meter1/ActivePower": 1700,
        "meter3/ActivePower": 300,
        "evcs0/ActivePower": 900,
        "evcs1/ActivePower": 0,
        "essCluster0/ActivePower": -1500,
        "evcsCluster0/ActivePower": 900,
    }
    ROLES: ClassVar[dict[str, str]] = {"meter0": "grid", "meter1": "production", "meter3": "consumption"}

    def test_devices_per_group(self) -> None:
        result = flow_power(self.VALUES, self.ROLES)
        values = {
            group: {d["id"]: d["value"] for d in devices}
            for group, devices in result["devices"].items()
        }
        # Every device of a group, at 0 W too; a battery and a grid meter in both
        assert values == {
            "pv": {"charger0": 2500, "charger1": 0, "meter1": 1700},
            "batteryOut": {"ess0": 0, "ess1": 0},
            # A hybrid's own power is its DC power
            "batteryIn": {"ess0": 1000, "ess1": 500},
            "gridIn": {"meter0": 0},
            "gridOut": {"meter0": 800},
            "ev": {"evcs0": 900, "evcs1": 0},
            "home": {"meter3": 300},
        }
        # Every device, also those without a flow now, so that names keep their number
        assert [c["id"] for c in result["components"]] == [
            "charger0", "charger1", "ess0", "ess1", "evcs0", "evcs1", "meter0", "meter1", "meter3",
        ]
        assert result["devices"]["gridOut"][0]["role"] == "grid"
        assert result["totals"] == {
            "pv": 4200.0,
            "ess": -1500.0,
            "grid": -800.0,
            "consumption": 1900.0,
            "ev": 900,
            "soc": 58.0,
        }
        # Each battery with its state of charge, on both sides
        assert [(d["id"], d["soc"]) for d in result["devices"]["batteryIn"]] == [("ess0", 64), ("ess1", 51)]
        assert [(d["id"], d["soc"]) for d in result["devices"]["batteryOut"]] == [("ess0", 64), ("ess1", 51)]

    def test_without_roles_the_meters_are_left_out(self) -> None:
        result = flow_power(self.VALUES, {})
        assert [d["id"] for d in result["devices"]["pv"]] == ["charger0", "charger1"]
        assert result["devices"]["gridOut"] == []

    def test_ess_active_power_without_ess_discharge_power(self) -> None:
        values = {"_sum/EssActivePower": 700, "ess0/ActivePower": 700}
        result = flow_power(values, {})
        assert result["totals"]["ess"] == 700
        assert result["devices"]["batteryOut"][0]["value"] == 700


class TestComponents:
    def test_own_powers(self) -> None:
        result = flow_power(TestFlowPower.VALUES, TestFlowPower.ROLES)
        powers = component_powers(result)
        # A battery + discharging, a grid meter + buying
        assert powers["ess0"] == -1000
        assert powers["meter0"] == -800
        assert powers["charger0"] == 2500
        assert powers["evcs1"] == 0

    def test_names_as_the_panel(self) -> None:
        names = component_names(
            [
                {"id": "ess1", "kind": "ess"},
                {"id": "ess0", "kind": "ess"},
                {"id": "charger10", "kind": "charger"},
                {"id": "charger2", "kind": "charger"},
                {"id": "pvInverter0", "kind": "pvInverter"},
                {"id": "meter0", "kind": "meter", "role": "grid"},
                {"id": "meter3", "kind": "meter", "role": "consumption"},
            ]
        )
        assert names == {
            "ess0": "Battery 1",
            "ess1": "Battery 2",
            "charger2": "PV DC 1",
            "charger10": "PV DC 2",
            "pvInverter0": "PV inverter",
            "meter0": "Grid meter",
            "meter3": "Sub-meter",
        }

    async def test_sensors(self, hass) -> None:
        from types import SimpleNamespace

        from custom_components.solar_cube.flow_ws import SolarCubeFlowCoordinator
        from custom_components.solar_cube.sensor import SolarCubeFlowDeviceSensor

        api = MagicMock()
        api.async_get_meter_series = AsyncMock(return_value=TestClassifyMeters().site())
        api.async_get_flow_power = AsyncMock(return_value=TestFlowPower.VALUES)
        coordinator = SolarCubeFlowCoordinator(hass, {"api": api, CONF_DATA_BUCKET: "db"})
        await coordinator.async_refresh()
        assert coordinator.data["powers"]["ess0"] == -1000
        entry = SimpleNamespace(title="Solar Cube", entry_id="e1", unique_id="solar_cube", data={}, options={})
        component = {"id": "meter0", "kind": "meter", "role": "grid"}
        sensor = SolarCubeFlowDeviceSensor(coordinator, entry, "solar_cube", component, "Grid meter")
        assert sensor.unique_id == "solar_cube_flow_meter0_power"
        assert sensor.name == "Solar Cube Flow Grid meter Power"
        assert sensor.native_value == -800
        assert sensor.extra_state_attributes == {
            "solar_cube_flow_device": "meter0",
            "solar_cube_flow_kind": "meter",
            "solar_cube_flow_quantity": "power",
            "solar_cube_flow_role": "grid",
        }
        # A battery's state of charge, a sensor of its own
        soc = SolarCubeFlowDeviceSensor(coordinator, entry, "solar_cube", {"id": "ess1", "kind": "ess"}, "Battery 2", "soc")
        assert soc.unique_id == "solar_cube_flow_ess1_soc"
        assert soc.name == "Solar Cube Flow Battery 2 SoC"
        assert soc.native_value == 51
        assert soc.native_unit_of_measurement == "%"
        assert soc.extra_state_attributes["solar_cube_flow_quantity"] == "soc"
        # A device the data no longer has is unavailable
        gone = SolarCubeFlowDeviceSensor(coordinator, entry, "solar_cube", {"id": "ess9", "kind": "ess"}, "Battery 9")
        assert gone.available is False


class TestFlowEnergy:
    def test_increases(self) -> None:
        first = {
            "ess0/ActiveDischargeEnergy": 1000,
            "ess0/ActiveChargeEnergy": 500,
            "charger0/ActualEnergy": 10000,
            "meter0/ActiveProductionEnergy": 2000,
            "meter0/ActiveConsumptionEnergy": 3000,
            "evcs0/ActiveProductionEnergy": 7000,
            "meter3/ActiveProductionEnergy": 100,
            # A counter that went back counts nothing
            "pvInverter0/ActiveProductionEnergy": 9000,
        }
        last = {
            "ess0/ActiveDischargeEnergy": 3500,
            "ess0/ActiveChargeEnergy": 4500,
            "charger0/ActualEnergy": 15000,
            "meter0/ActiveProductionEnergy": 2000,
            "meter0/ActiveConsumptionEnergy": 4000,
            "evcs0/ActiveProductionEnergy": 19000,
            "meter3/ActiveProductionEnergy": 900,
            "pvInverter0/ActiveProductionEnergy": 8000,
            # Only in the last values: added during the period
            "evcs1/ActiveProductionEnergy": 500,
        }
        result = flow_energy(first, last, {"meter0": "grid", "meter3": "consumption"})
        values = {
            group: {d["id"]: d["value"] for d in devices}
            for group, devices in result["devices"].items()
        }
        assert values == {
            "pv": {"charger0": 5.0},
            "batteryOut": {"ess0": 2.5},
            "batteryIn": {"ess0": 4.0},
            "gridIn": {},
            "gridOut": {"meter0": 1.0},
            "ev": {"evcs0": 12.0},
            "home": {"meter3": 0.8},
        }


class TestWebsocket:
    @pytest.fixture
    def api(self, hass):
        api = MagicMock()
        api.async_get_meter_series = AsyncMock(return_value=TestClassifyMeters().site())
        api.async_get_flow_power = AsyncMock(return_value=TestFlowPower.VALUES)
        api.async_get_flow_counters = AsyncMock(
            return_value=({"evcs0/ActiveProductionEnergy": 1000}, {"evcs0/ActiveProductionEnergy": 3000})
        )
        hass.data.setdefault(DOMAIN, {}).setdefault(DATA_ENTRIES, {})["entry"] = {
            "api": api,
            CONF_DATA_BUCKET: "db",
        }
        async_register_flow_commands(hass)
        return api

    async def test_power(self, hass, hass_ws_client, api) -> None:
        client = await hass_ws_client(hass)
        await client.send_json({"id": 1, "type": "solar_cube/flow_power"})
        response = await client.receive_json()
        assert response["success"], response
        assert response["result"]["roles"]["meter0"] == "grid"
        assert [d["id"] for d in response["result"]["devices"]["ev"]] == ["evcs0", "evcs1"]
        assert api.async_get_flow_power.await_args.args[1] is None
        # The roles are fitted once and kept
        await client.send_json({"id": 2, "type": "solar_cube/flow_power"})
        assert (await client.receive_json())["success"]
        assert api.async_get_meter_series.await_count == 1

    async def test_power_at_a_past_moment(self, hass, hass_ws_client, api) -> None:
        from homeassistant.util import dt as dt_util

        client = await hass_ws_client(hass)
        moment = dt_util.utcnow() - timedelta(hours=3)
        await client.send_json({"id": 1, "type": "solar_cube/flow_power", "time": moment.isoformat()})
        assert (await client.receive_json())["success"]
        assert api.async_get_flow_power.await_args.args[1] == moment
        # A moment not yet past is now
        future = dt_util.utcnow() + timedelta(minutes=5)
        await client.send_json({"id": 2, "type": "solar_cube/flow_power", "time": future.isoformat()})
        assert (await client.receive_json())["success"]
        assert api.async_get_flow_power.await_args.args[1] is None
        await client.send_json({"id": 3, "type": "solar_cube/flow_power", "time": "yesterday"})
        assert (await client.receive_json())["error"]["code"] == "invalid_format"

    async def test_energy(self, hass, hass_ws_client, api) -> None:
        from homeassistant.util import dt as dt_util

        client = await hass_ws_client(hass)
        end = dt_util.utcnow()
        await client.send_json(
            {
                "id": 1,
                "type": "solar_cube/flow_energy",
                "start_time": (end - timedelta(days=1)).isoformat(),
                "end_time": (end + timedelta(hours=2)).isoformat(),
            }
        )
        response = await client.receive_json()
        assert response["success"], response
        assert response["result"]["devices"]["ev"] == [{"id": "evcs0", "kind": "evcs", "value": 2.0}]
        # Not beyond now
        assert api.async_get_flow_counters.await_args.args[2] <= dt_util.utcnow()

    async def test_bad_period_and_failures(self, hass, hass_ws_client, api) -> None:
        client = await hass_ws_client(hass)
        await client.send_json(
            {"id": 1, "type": "solar_cube/flow_energy", "start_time": "x", "end_time": "y"}
        )
        assert (await client.receive_json())["error"]["code"] == "invalid_format"
        api.async_get_flow_power.side_effect = SolarCubeApiRequestError("timeout")
        await client.send_json({"id": 2, "type": "solar_cube/flow_power"})
        assert (await client.receive_json())["error"]["code"] == "influxdb"

    async def test_names(self, hass, hass_ws_client, api, hass_storage) -> None:
        client = await hass_ws_client(hass)
        await client.send_json({"id": 1, "type": "solar_cube/flow_names/set", "key": "ess0", "name": "  Garaż  "})
        response = await client.receive_json()
        assert response["success"], response
        assert response["result"]["names"] == {"ess0": "Garaż"}
        # Sent with every answer, and kept in Home Assistant's storage
        await client.send_json({"id": 2, "type": "solar_cube/flow_power"})
        assert (await client.receive_json())["result"]["names"] == {"ess0": "Garaż"}
        assert hass_storage["solar_cube.flow_names.default"]["data"] == {"names": {"ess0": "Garaż"}}
        await client.send_json({"id": 3, "type": "solar_cube/flow_names/set", "key": "rest:right:home", "name": "Dom reszta"})
        assert (await client.receive_json())["success"]
        # At most 15 characters; a key of the panel's own form only
        await client.send_json({"id": 4, "type": "solar_cube/flow_names/set", "key": "ess1", "name": "Hala produkcji"})
        assert (await client.receive_json())["success"]
        await client.send_json({"id": 5, "type": "solar_cube/flow_names/set", "key": "ess1", "name": "Za długa nazwa urządzenia"})
        assert (await client.receive_json())["error"]["code"] == "invalid_format"
        await client.send_json({"id": 6, "type": "solar_cube/flow_names/set", "key": "<b>", "name": "x"})
        assert (await client.receive_json())["error"]["code"] == "invalid_format"
        # Empty: back to the panel's own name
        await client.send_json({"id": 7, "type": "solar_cube/flow_names/set", "key": "ess0", "name": ""})
        assert (await client.receive_json())["result"]["names"] == {
            "rest:right:home": "Dom reszta",
            "ess1": "Hala produkcji",
        }

    async def test_names_only_for_admins(
        self, hass, hass_ws_client, api, hass_read_only_access_token
    ) -> None:
        client = await hass_ws_client(hass, hass_read_only_access_token)
        await client.send_json({"id": 1, "type": "solar_cube/flow_names/set", "key": "ess0", "name": "x"})
        assert (await client.receive_json())["error"]["code"] == "unauthorized"

    async def test_not_loaded(self, hass, hass_ws_client) -> None:
        async_register_flow_commands(hass)
        client = await hass_ws_client(hass)
        await client.send_json({"id": 1, "type": "solar_cube/flow_power"})
        assert (await client.receive_json())["error"]["code"] == "not_loaded"
