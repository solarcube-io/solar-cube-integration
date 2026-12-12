"""Flexible-load advice (cs/advice/<load>): parsing, slot selection, entities."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from conftest import StubCoordinator, make_tables
from freezegun import freeze_time
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube.api import ADVICE_FIELDS, ADVICE_LOADS, SolarCubeApi
from custom_components.solar_cube.binary_sensor import (
    SolarCubeLoadRecommendedBinarySensor,
)
from custom_components.solar_cube.const import DATA_ENTRIES, DOMAIN
from custom_components.solar_cube.load_advice import (
    LEVELS,
    LOADS,
    current_slot,
    decode_reasons,
    is_recommended,
    level_since,
    next_change,
    slot_level,
    upcoming,
)
from custom_components.solar_cube.sensor import (
    SolarCubeLoadAdviceCostSensor,
    SolarCubeLoadAdviceSensor,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
TRANSLATIONS = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "solar_cube"
    / "translations"
)


def slot(minutes: int, level, reason=0, cost=None, base: datetime = T0) -> dict:
    return {
        "start": base + timedelta(minutes=minutes),
        "level": level,
        "reason": reason,
        "cost": cost,
    }


# 09:45 0 | 10:00 3 (PV, cheap) | 10:15 3 | 10:30 2 | 10:45 1 | 11:00 0 (peak)
PLAN = [
    slot(-15, 0),
    slot(0, 3, reason=1 | 2, cost=0.1234),
    slot(15, 3, reason=1, cost=0.15),
    slot(30, 2, reason=2, cost=0.4),
    slot(45, 1, reason=0, cost=0.6),
    slot(60, 0, reason=8, cost=1.2),
]


@pytest.fixture
def api() -> SolarCubeApi:
    with patch("custom_components.solar_cube.api.influxdb_client.InfluxDBClient"):
        return SolarCubeApi(url="http://influx:8086", token="tok", org="org")


class TestApi:
    async def test_slots_are_grouped_per_load_and_ordered(
        self, api: SolarCubeApi
    ) -> None:
        t1 = T0 + timedelta(minutes=15)
        tables = make_tables(
            [
                ("cs/advice/ev_charge", 3, t1),
                ("cs/advice/ev_charge", 2, T0),
                ("cs/advice/ev_charge_reason", 3, T0),
                ("cs/advice/ev_charge_cost_per_kwh", 0.1234, T0),
                ("cs/advice/water_heating", 0, T0),
            ]
        )
        with patch.object(api, "_async_query", return_value=tables):
            result = await api.async_get_load_advice(bucket="agents", hass_timezone="UTC")

        assert set(result) == {"ev_charge", "water_heating"}
        first, second = result["ev_charge"]
        assert first == {"start": T0, "level": 2, "reason": 3, "cost": 0.1234}
        # Fields without a point stay None: the cost is absent with fallback prices.
        assert second == {"start": t1, "level": 3, "reason": None, "cost": None}

    async def test_a_load_without_any_level_is_left_out(
        self, api: SolarCubeApi
    ) -> None:
        tables = make_tables([("cs/advice/heating_reason", 32, T0)])
        with patch.object(api, "_async_query", return_value=tables):
            assert await api.async_get_load_advice("agents", "UTC") == {}

    async def test_unknown_fields_are_ignored(self, api: SolarCubeApi) -> None:
        tables = make_tables(
            [("cs/advice/sauna", 3, T0), ("cs/schedule/controller", 7, T0)]
        )
        with patch.object(api, "_async_query", return_value=tables):
            assert await api.async_get_load_advice("agents", "UTC") == {}

    async def test_flux_reaches_back_to_the_slot_in_progress(
        self, api: SolarCubeApi
    ) -> None:
        with patch.object(api, "_async_query", return_value=[]) as query:
            await api.async_get_load_advice(bucket="my-agents", hass_timezone="UTC")

        flux = query.await_args.args[0]
        assert 'from(bucket: "my-agents")' in flux
        assert "range(start: -12h, stop: 32h)" in flux
        for field in ADVICE_FIELDS:
            assert f'"{field}"' in flux

    def test_every_load_has_its_three_fields(self) -> None:
        assert len(ADVICE_FIELDS) == 3 * len(ADVICE_LOADS)
        assert ADVICE_FIELDS["cs/advice/water_heating_cost_per_kwh"] == (
            "water_heating",
            "cost",
        )


class TestHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [(0, 0), (3, 3), (2.0, 2), (4, None), (-1, None), (None, None),
         (True, None), ("2", None)],
    )
    def test_slot_level_accepts_only_0_to_3(self, raw, expected) -> None:
        assert slot_level({"level": raw}) == expected

    def test_slot_level_of_no_slot(self) -> None:
        assert slot_level(None) is None
        assert slot_level({}) is None

    def test_recommended_from_rather_yes(self) -> None:
        assert [is_recommended({"level": n}) for n in range(4)] == [
            False,
            False,
            True,
            True,
        ]
        assert is_recommended(None) is None

    @pytest.mark.parametrize(
        ("bits", "expected"),
        [
            (0, []),
            (1 | 2, ["pv_surplus", "cheap"]),
            (4 | 8 | 16, ["grid_limit", "peak_price", "battery_would_cover"]),
            (32 | 64 | 128, ["no_heating_demand", "comfort", "fallback_prices"]),
            (256 | 512 | 1024 | 2048, ["battery_export", "planned", "battery_grid_charge", "min_off_time"]),
            (512 | 4096, ["planned", "fast_charging"]),
            # An unknown bit from a newer hems_agent is left out.
            (8192 | 1, ["pv_surplus"]),
            (None, []),
        ],
    )
    def test_reasons_are_decoded(self, bits, expected) -> None:
        assert decode_reasons(bits) == expected

    def test_current_slot_is_the_one_in_progress(self) -> None:
        assert current_slot(PLAN, T0)["level"] == 3
        assert current_slot(PLAN, T0 + timedelta(minutes=14, seconds=59)) is PLAN[1]
        assert current_slot(PLAN, T0 + timedelta(minutes=15)) is PLAN[2]

    def test_no_slot_before_the_plan_or_after_its_end(self) -> None:
        assert current_slot(PLAN, T0 - timedelta(minutes=16)) is None
        # The last slot (11:00) ends at 11:15: the plan has gone stale.
        assert current_slot(PLAN, T0 + timedelta(minutes=74)) is PLAN[-1]
        assert current_slot(PLAN, T0 + timedelta(minutes=75)) is None
        assert current_slot([], T0) is None

    def test_no_slot_in_a_gap(self) -> None:
        plan = [slot(0, 3), slot(60, 2)]
        assert current_slot(plan, T0 + timedelta(minutes=20)) is None

    def test_next_change_of_the_level(self) -> None:
        change = next_change(PLAN, T0 + timedelta(minutes=5), slot_level)
        assert change is PLAN[3]  # 10:30, 3 -> 2

    def test_next_change_of_the_recommendation(self) -> None:
        """3 -> 2 keeps a binary consumer on; it goes off at 10:45."""
        change = next_change(PLAN, T0 + timedelta(minutes=5), is_recommended)
        assert change is PLAN[4]

    def test_no_next_change(self) -> None:
        assert next_change(PLAN, T0 + timedelta(minutes=65), slot_level) is None
        assert next_change(PLAN, T0 + timedelta(hours=3), slot_level) is None

    @pytest.mark.parametrize(
        ("minutes", "expected"),
        [
            (5, T0),  # 10:00 level 3, the slot before (09:45) is level 0
            (20, T0),  # 10:15, level 3 since 10:00
            (35, T0 + timedelta(minutes=30)),  # 10:30 level 2 starts a new level
            (-10, T0 - timedelta(minutes=15)),  # 09:45 level 0, the first slot
            (200, None),  # no slot in progress
        ],
    )
    def test_level_since(self, minutes, expected) -> None:
        assert level_since(PLAN, T0 + timedelta(minutes=minutes)) == expected

    def test_level_since_stops_at_a_gap(self) -> None:
        plan = [slot(0, 3), slot(30, 3)]
        assert level_since(plan, T0 + timedelta(minutes=35)) == T0 + timedelta(minutes=30)

    def test_upcoming_is_run_length_encoded_from_the_slot_in_progress(self) -> None:
        runs = upcoming(PLAN, T0 + timedelta(minutes=5))
        assert runs == [
            {"start": "2026-12-01T10:00:00+00:00", "end": "2026-12-01T10:30:00+00:00", "level": 3},
            {"start": "2026-12-01T10:30:00+00:00", "end": "2026-12-01T10:45:00+00:00", "level": 2},
            {"start": "2026-12-01T10:45:00+00:00", "end": "2026-12-01T11:00:00+00:00", "level": 1},
            {"start": "2026-12-01T11:00:00+00:00", "end": "2026-12-01T11:15:00+00:00", "level": 0},
        ]

    def test_upcoming_splits_a_run_at_a_gap(self) -> None:
        runs = upcoming([slot(0, 2), slot(30, 2)], T0)
        assert [(r["start"][11:16], r["end"][11:16]) for r in runs] == [
            ("10:00", "10:15"),
            ("10:30", "10:45"),
        ]

    def test_upcoming_stops_at_24_hours(self) -> None:
        plan = [slot(15 * i, i % 2) for i in range(32 * 4)]
        runs = upcoming(plan, T0)
        assert len(runs) == 24 * 4
        assert runs[-1]["start"] == "2026-12-02T09:45:00+00:00"

    def test_upcoming_without_a_slot_in_progress(self) -> None:
        assert upcoming(PLAN, T0 + timedelta(hours=3)) == []


def make_entry():
    entry = MagicMock()
    entry.entry_id = "abc"
    entry.unique_id = "solar_cube"
    entry.title = "Solar Cube"
    return entry


@pytest.mark.usefixtures("utc_timezone")
class TestEntities:
    def _entities(self, plan, **coordinator):
        stub = StubCoordinator({"ev_charge": plan})
        for key, value in coordinator.items():
            setattr(stub, key, value)
        entry = make_entry()
        return (
            SolarCubeLoadAdviceSensor(stub, entry, "ev_charge"),
            SolarCubeLoadAdviceCostSensor(stub, entry, "ev_charge"),
            SolarCubeLoadRecommendedBinarySensor(stub, entry, "ev_charge"),
        )

    def test_ids_and_names_follow_the_load(self) -> None:
        advice, cost, recommended = self._entities(PLAN)
        assert advice.unique_id == "solar_cube_ev_charge_advice"
        assert cost.unique_id == "solar_cube_ev_charge_cost_per_kwh"
        assert recommended.unique_id == "solar_cube_ev_charge_recommended"
        assert advice.name == "Solar Cube EV Charge Advice"
        assert cost.name == "Solar Cube EV Charge Cost per kWh"
        assert recommended.name == "Solar Cube EV Charge Recommended"
        assert advice.options == list(LEVELS)
        assert advice.icon == "mdi:ev-station"

    @freeze_time("2026-12-01 10:05:00")
    def test_slot_in_progress(self) -> None:
        advice, cost, recommended = self._entities(PLAN)

        assert advice.available and cost.available and recommended.available
        assert advice.native_value == "certainly_yes"
        assert advice.extra_state_attributes == {
            "level": 3,
            "reasons": ["pv_surplus", "cheap"],
            "next_change": "2026-12-01T10:30:00+00:00",
            "next_level": 2,
            "upcoming": upcoming(PLAN, dt_util.now()),
            "level_since": "2026-12-01T10:00:00+00:00",
            "solar_cube_key": "ev_charge_advice",
        }
        assert cost.native_value == 0.1234
        assert recommended.is_on is True
        assert recommended.extra_state_attributes == {
            "next_change": "2026-12-01T10:45:00+00:00"
        }

    @freeze_time("2026-12-01 10:50:00")
    def test_rather_not_is_not_recommended(self) -> None:
        advice, _cost, recommended = self._entities(PLAN)
        assert advice.native_value == "rather_not"
        assert recommended.is_on is False
        assert recommended.extra_state_attributes == {"next_change": None}

    @freeze_time("2026-12-01 11:20:00")
    def test_stale_plan_is_unavailable(self) -> None:
        for entity in self._entities(PLAN):
            assert entity.available is False

    @freeze_time("2026-12-01 10:05:00")
    def test_failed_poll_is_unavailable(self) -> None:
        for entity in self._entities(PLAN, last_update_success=False):
            assert entity.available is False

    @freeze_time("2026-12-01 10:05:00")
    def test_cost_is_unknown_with_fallback_prices(self) -> None:
        plan = [slot(0, 1, reason=128, cost=None)]
        advice, cost, _recommended = self._entities(plan)
        assert cost.available is True
        assert cost.native_value is None
        assert advice.extra_state_attributes["reasons"] == ["fallback_prices"]

    @freeze_time("2026-12-01 10:05:00")
    def test_invalid_level_is_unknown(self) -> None:
        advice, _cost, recommended = self._entities([slot(0, 7)])
        assert advice.native_value is None
        assert recommended.is_on is None


class TestTranslations:
    @pytest.mark.parametrize("lang", ("en", "pl"))
    def test_every_level_has_a_state_label(self, lang) -> None:
        data = json.loads((TRANSLATIONS / f"{lang}.json").read_text(encoding="utf-8"))
        states = data["entity"]["sensor"]["load_advice"]["state"]
        assert set(states) == set(LEVELS)

    def test_every_load_has_a_name(self) -> None:
        assert set(LOADS) == set(ADVICE_LOADS)


ENTRY_DATA = {
    "name": "Solar Cube",
    "url": "http://influx:8086",
    "token": "tok",
    "org": "solarcube",
    "data_bucket": "db",
    "agents_bucket": "agents",
    "import_dashboards": False,
    "configure_energy_dashboard": False,
    "run_frontend_installer": False,
}


def live_plan(level: int) -> list[dict]:
    """Slots around the real now, same level in the slot in progress and the
    next one so a quarter hour passing mid-test changes nothing."""
    now = dt_util.now()
    base = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
    return [
        slot(15 * i, level, reason=1, cost=0.2, base=base) for i in range(-1, 8)
    ]


class TestSetup:
    async def _setup(self, hass, advice) -> MockConfigEntry:
        with patch(
            "custom_components.solar_cube.SolarCubeApi", autospec=True
        ) as api_cls:
            api = api_cls.return_value
            api.async_query_last_batch = AsyncMock(return_value={})
            api.async_get_forecast = AsyncMock(return_value=[])
            api.async_get_optimal_actions = AsyncMock(return_value=[])
            api.async_get_load_advice = (
                advice if isinstance(advice, AsyncMock) else AsyncMock(return_value=advice)
            )
            api.async_get_charging_sessions = AsyncMock(return_value={})
            api.async_get_ev_chargers = AsyncMock(
                return_value={"chargers": {}, "controllers": {}}
            )
            api.async_get_hvac_devices = AsyncMock(
                return_value={"devices": {}, "controllers": {}}
            )
            api.close = MagicMock()
            entry = MockConfigEntry(
                domain=DOMAIN, unique_id=DOMAIN, title="Solar Cube", data=ENTRY_DATA
            )
            entry.add_to_hass(hass)
            assert await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
        return entry

    def _advice_ids(self, hass, entry) -> set[str]:
        registry = er.async_get(hass)
        return {
            e.entity_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
            if "advice" in e.entity_id
            or "cost_per_kwh" in e.entity_id
            or "recommended" in e.entity_id
        }

    async def test_only_declared_loads_get_entities(self, hass) -> None:
        entry = await self._setup(hass, {"ev_charge": live_plan(3)})

        assert self._advice_ids(hass, entry) == {
            "sensor.solar_cube_ev_charge_advice",
            "sensor.solar_cube_ev_charge_cost_per_kwh",
            "binary_sensor.solar_cube_ev_charge_recommended",
        }
        state = hass.states.get("sensor.solar_cube_ev_charge_advice")
        assert state.state == "certainly_yes"
        assert state.attributes["level"] == 3
        assert state.attributes["reasons"] == ["pv_surplus"]
        assert state.attributes["options"] == list(LEVELS)
        assert hass.states.get("sensor.solar_cube_ev_charge_cost_per_kwh").state == "0.2"
        assert (
            hass.states.get("binary_sensor.solar_cube_ev_charge_recommended").state
            == "on"
        )

    async def test_no_flexible_load_no_entities(self, hass) -> None:
        entry = await self._setup(hass, {})
        assert self._advice_ids(hass, entry) == set()

    async def test_a_load_appearing_later_gets_its_entities(self, hass) -> None:
        entry = await self._setup(hass, {})
        coordinator = hass.data[DOMAIN][DATA_ENTRIES][entry.entry_id][
            "advice_coordinator"
        ]

        coordinator.async_set_updated_data({"heating": live_plan(1)})
        await hass.async_block_till_done()

        assert self._advice_ids(hass, entry) == {
            "sensor.solar_cube_heating_advice",
            "sensor.solar_cube_heating_cost_per_kwh",
            "binary_sensor.solar_cube_heating_recommended",
        }
        assert hass.states.get("sensor.solar_cube_heating_advice").state == "rather_not"
        assert (
            hass.states.get("binary_sensor.solar_cube_heating_recommended").state
            == "off"
        )

        # The same update again adds nothing twice.
        coordinator.async_set_updated_data({"heating": live_plan(1)})
        await hass.async_block_till_done()
        assert len(self._advice_ids(hass, entry)) == 3

    async def test_a_failed_advice_query_does_not_hold_up_the_setup(
        self, hass
    ) -> None:
        from custom_components.solar_cube.api import SolarCubeApiRequestError

        entry = await self._setup(
            hass, AsyncMock(side_effect=SolarCubeApiRequestError("flux"))
        )
        assert entry.state is ConfigEntryState.LOADED
        assert self._advice_ids(hass, entry) == set()
        assert hass.states.get("sensor.solar_cube_grid_l1_voltage") is not None
