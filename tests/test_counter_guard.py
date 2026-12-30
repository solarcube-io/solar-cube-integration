"""Tests for the guard that keeps the lifetime counters from going backwards."""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from conftest import StubCoordinator
from freezegun import freeze_time
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.solar_cube.const import CONF_AGENTS_BUCKET, CONF_DATA_BUCKET
from custom_components.solar_cube.coordinator import (
    COUNTER_GUARD_SAVE_DELAY,
    EV_ENERGY_TOTAL_KEY,
    SolarCubeDataCoordinator,
    SolarCubeEvCoordinator,
    StoredCounterGuard,
    counter_guard_storage_key,
    ev_counter_guard_storage_key,
)
from custom_components.solar_cube.counter_guard import CounterGuard
from custom_components.solar_cube.sensor import SolarCubePeriodMeterSensor
from custom_components.solar_cube.sensor_definitions import SENSOR_DEFINITIONS

from homeassistant.const import UnitOfEnergy
from homeassistant.util import dt as dt_util

T0 = datetime(2026, 11, 15, 12, 45, tzinfo=UTC)


def publish(guard: CounterGuard, value, minutes: float = 0.0, key: str = "pv"):
    values = {key: value}
    guard.apply(values, T0 + timedelta(minutes=minutes))
    return values[key]


class TestCounterGuard:
    def test_rises_pass_through(self) -> None:
        guard = CounterGuard(["pv"])
        assert [publish(guard, v) for v in (1000.0, 1005.0, 1010.0)] == [1000.0, 1005.0, 1010.0]

    def test_a_dip_is_held_until_the_source_is_back(self) -> None:
        """2026-11-15: an OpenEMS restart left the Fronius out of _sum for about
        70 s; the PV counter fell from 1108.7 to 384.9 MWh and came back."""
        guard = CounterGuard(["pv"])
        published = [
            publish(guard, 1108661.92, 0.0),
            publish(guard, 384932.51, 1.0),
            publish(guard, 384935.0, 1.5),
            publish(guard, 1108668.0, 2.0),
            publish(guard, 1108670.0, 2.5),
        ]
        assert published == [1108661.92, 1108661.92, 1108661.92, 1108668.0, 1108670.0]

    def test_a_restart_that_comes_back_lower_is_not_counted_twice(self) -> None:
        guard = CounterGuard(["consumption"])
        values = [22736.018, 22735.263, 22735.9, 22736.5]
        published = [publish(guard, v, i, key="consumption") for i, v in enumerate(values)]
        assert published == [22736.018, 22736.018, 22736.018, 22736.5]

    def test_missing_values_pass_through_and_change_nothing(self) -> None:
        guard = CounterGuard(["pv"])
        assert publish(guard, 1000.0) == 1000.0
        assert publish(guard, None, 1) is None
        assert publish(guard, "unavailable", 2) == "unavailable"
        assert publish(guard, 1001.0, 3) == 1001.0

    def test_unguarded_keys_are_left_alone(self) -> None:
        guard = CounterGuard(["pv"])
        values = {"pv": 1000.0, "soc": 50.0}
        guard.apply(values, T0)
        values = {"pv": 900.0, "soc": 40.0}
        guard.apply(values, T0 + timedelta(minutes=1))
        assert values == {"pv": 1000.0, "soc": 40.0}

    def test_a_lasting_fall_is_rebased_without_a_spike(self) -> None:
        """A replaced or reset meter: after a day below, the counter goes on from
        where it was with what the source adds."""
        guard = CounterGuard(["pv"], rebase_after=timedelta(hours=24))
        assert publish(guard, 1000.0) == 1000.0
        assert publish(guard, 10.0, 1) == 1000.0
        assert publish(guard, 11.0, 60 * 23) == 1000.0
        assert publish(guard, 12.0, 60 * 25) == 1000.0
        assert publish(guard, 20.0, 60 * 26) == 1008.0

    def test_the_part_that_fell_away_coming_back_after_a_rebase_is_not_counted(self) -> None:
        guard = CounterGuard(["pv"], rebase_after=timedelta(hours=24))
        publish(guard, 1000.0)
        publish(guard, 10.0, 1)
        assert publish(guard, 12.0, 60 * 25) == 1000.0
        # The missing component is back: one step of 988
        assert publish(guard, 1000.0, 60 * 26) == 1000.0
        assert publish(guard, 1003.0, 60 * 27) == 1003.0

    def test_state_survives_a_restart_in_the_middle_of_a_dip(self) -> None:
        guard = CounterGuard(["pv"])
        publish(guard, 1000.0)
        publish(guard, 300.0, 1)
        restarted = CounterGuard(["pv"])
        restarted.load(guard.as_dict())
        assert publish(restarted, 305.0, 2) == 1000.0
        assert publish(restarted, 1002.0, 3) == 1002.0

    def test_load_ignores_unknown_keys_and_broken_entries(self) -> None:
        guard = CounterGuard(["pv"])
        guard.load({"other": {"raw": 5.0}, "pv": {"offset": 1.0}})
        assert guard.as_dict() == {}

    def test_saves_only_on_a_fall_a_recovery_or_a_rebase(self) -> None:
        on_change = MagicMock()
        guard = CounterGuard(["pv"], on_change=on_change)
        publish(guard, 1000.0)
        assert on_change.call_count == 1  # first state
        publish(guard, 1001.0, 1)
        publish(guard, 1002.0, 2)
        assert on_change.call_count == 1
        publish(guard, 500.0, 3)
        assert on_change.call_count == 2
        publish(guard, 1003.0, 4)
        assert on_change.call_count == 3


class TestSignedTotal:
    """The agent's savings total is a signed running total: a 15-min slot's
    savings is negative when the buy price is below the battery's weighted
    average cost."""

    @staticmethod
    def guard(on_change=None) -> CounterGuard:
        return CounterGuard(["pv"], on_change=on_change, signed_keys=["savings"])

    def test_signed_keys_are_guarded(self) -> None:
        guard = self.guard()
        assert guard.keys == {"pv", "savings"}
        assert guard.signed_keys == {"savings"}

    def test_falls_pass_through_without_a_rebase(self) -> None:
        """A site: the total went 0 -> -3.98, was rebased after a day, and the
        next real +2.08 was not counted."""
        guard = self.guard()
        published = [
            publish(guard, 0.0, 0, key="savings"),
            publish(guard, -3.98, 15, key="savings"),
            publish(guard, -3.98, 60 * 25, key="savings"),
            publish(guard, -1.90, 60 * 26, key="savings"),
            publish(guard, -2.5, 60 * 27, key="savings"),
        ]
        assert published == pytest.approx([0.0, -3.98, -3.98, -1.90, -2.5])
        assert guard.as_dict()["savings"]["low_since"] is None
        assert guard.as_dict()["savings"]["rebased_gap"] is None

    def test_a_monotonic_key_beside_it_is_still_held(self) -> None:
        guard = self.guard()
        guard.apply({"pv": 1000.0, "savings": 10.0}, T0)
        values = {"pv": 900.0, "savings": 9.0}
        guard.apply(values, T0 + timedelta(minutes=1))
        assert values == {"pv": 1000.0, "savings": 9.0}

    def test_new_values_alone_are_not_saved(self) -> None:
        on_change = MagicMock()
        guard = CounterGuard([], on_change=on_change, signed_keys=["savings"])
        guard.load({"savings": {"raw": 10.0, "offset": 2.0}})
        for minutes, value in enumerate((11.0, 9.5, 12.0, -1.0)):
            publish(guard, value, minutes, key="savings")
        on_change.assert_not_called()

    def test_the_offset_survives_a_restart(self) -> None:
        guard = self.guard()
        guard.load({"savings": {"raw": 10.0, "offset": 5.0}})
        assert publish(guard, 12.0, key="savings") == 17.0
        restarted = self.guard()
        restarted.load(guard.as_dict())
        assert restarted.as_dict()["savings"]["offset"] == 5.0
        assert publish(restarted, 8.0, 1, key="savings") == 13.0

    def test_a_fall_held_by_an_older_version_stays_published_at_the_upgrade(
        self,
    ) -> None:
        on_change = MagicMock()
        guard = self.guard(on_change)
        guard.load(
            {
                "savings": {
                    "raw": 96.79,
                    "offset": 1.0,
                    "low_since": "2026-12-27T10:00:00+00:00",
                    "rebased_gap": 4.0,
                }
            }
        )
        # 0.5.2 published raw + offset while the source was below raw
        assert publish(guard, 95.0, key="savings") == pytest.approx(97.79)
        assert guard.as_dict()["savings"]["low_since"] is None
        assert guard.as_dict()["savings"]["rebased_gap"] is None
        on_change.assert_called_once()
        # From then on its falls and rises count
        assert publish(guard, 94.0, 1, key="savings") == pytest.approx(96.79)
        assert publish(guard, 96.0, 2, key="savings") == pytest.approx(98.79)

    def test_a_rise_after_an_older_rebase_is_counted(self) -> None:
        """0.5.2 rebased the fall to -3.98 after a day and ate the next +2.08
        (at least half of the gap) as a 'comeback'."""
        guard = self.guard()
        guard.load(
            {"savings": {"raw": -3.98, "offset": 3.98, "low_since": None, "rebased_gap": 3.98}}
        )
        assert publish(guard, -1.90, key="savings") == pytest.approx(2.08)
        assert guard.as_dict()["savings"]["rebased_gap"] is None

    def test_a_stale_state_after_a_power_cut_does_not_eat_the_increase(self) -> None:
        """A site: the saved state was four days old when a hard power cut
        brought it back, and 0.5.2 took the whole increase since as a comeback."""
        guard = self.guard()
        guard.load(
            {
                "savings": {
                    "raw": 1.93,
                    "offset": 0.0,
                    "low_since": "2026-12-24T08:00:00+00:00",
                    "rebased_gap": 1.9,
                }
            }
        )
        assert publish(guard, 94.88, key="savings") == pytest.approx(94.88)

    def test_a_restart_of_the_total_from_zero_goes_on_from_where_it_was(
        self, caplog
    ) -> None:
        on_change = MagicMock()
        guard = self.guard(on_change)
        publish(guard, 120.0, key="savings")
        on_change.reset_mock()
        with caplog.at_level(logging.WARNING):
            assert publish(guard, 0.3, 1, key="savings") == pytest.approx(120.0)
        assert "restart of the total" in caplog.text
        on_change.assert_called_once()
        assert publish(guard, 1.3, 2, key="savings") == pytest.approx(121.0)
        assert publish(guard, -0.7, 3, key="savings") == pytest.approx(119.0)

    def test_a_negative_total_restarting_from_zero_goes_on_too(self) -> None:
        guard = self.guard()
        publish(guard, -80.0, key="savings")
        assert publish(guard, 0.2, 1, key="savings") == pytest.approx(-80.0)

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            (120.0, 75.0),  # 45 down: below the minimum step
            (120.0, 60.0),  # 60 down, but far from 0
            (30.0, 0.5),  # close to 0, but a small total
            (-20.0, 25.0),  # through 0
        ],
    )
    def test_other_steps_are_not_taken_as_a_restart(self, before, after) -> None:
        guard = self.guard()
        publish(guard, before, key="savings")
        assert publish(guard, after, 1, key="savings") == pytest.approx(after)


DEFINITIONS = [
    {
        "key": "pv_active_energy",
        "measurement": "data",
        "field": "_sum/ProductionActiveEnergy",
        "state_class": "total_increasing",
    },
    {"key": "ess_soc", "measurement": "data", "field": "_sum/EssSoc", "state_class": "measurement"},
]
ENTRY_DATA = {CONF_DATA_BUCKET: "db", CONF_AGENTS_BUCKET: "agents"}
SAVINGS = next(d for d in SENSOR_DEFINITIONS if d["key"] == "optimised_energy_total_savings")


def batches(*readings: dict[str, float]):
    async def fake_batch(*, bucket, measurement, fields, range_start):
        return readings_iter.pop(0)

    readings_iter = list(readings)
    return AsyncMock(side_effect=fake_batch)


class TestCoordinatorGuard:
    async def test_total_increasing_values_are_guarded(self, hass) -> None:
        coordinator = SolarCubeDataCoordinator(hass, MagicMock(), ENTRY_DATA, DEFINITIONS)
        assert coordinator.counter_guard.keys == {"pv_active_energy"}
        coordinator.api.async_query_last_batch = batches(
            {"_sum/ProductionActiveEnergy": 1108661920.0, "_sum/EssSoc": 93},
            {"_sum/ProductionActiveEnergy": 384932512.0, "_sum/EssSoc": 92},
        )
        await coordinator._async_fetch()
        result = await coordinator._async_fetch()
        assert result["pv_active_energy"] == 1108661920.0
        assert result["ess_soc"] == 92

    async def test_the_savings_total_is_guarded_with_the_total_state_class(self, hass) -> None:
        """Home Assistant 2026.12 rejects total_increasing for a monetary sensor."""
        savings = next(d for d in SENSOR_DEFINITIONS if d["key"] == "optimised_energy_total_savings")
        assert savings["device_class"] == "monetary"
        assert savings["state_class"] == "total"
        coordinator = SolarCubeDataCoordinator(hass, MagicMock(), ENTRY_DATA, SENSOR_DEFINITIONS)
        assert "optimised_energy_total_savings" in coordinator.counter_guard.keys

    async def test_the_savings_total_is_the_only_signed_total(self, hass) -> None:
        coordinator = SolarCubeDataCoordinator(hass, MagicMock(), ENTRY_DATA, SENSOR_DEFINITIONS)
        assert coordinator.counter_guard.signed_keys == {"optimised_energy_total_savings"}

    async def test_a_fall_of_the_savings_total_is_published(self, hass) -> None:
        coordinator = SolarCubeDataCoordinator(hass, MagicMock(), ENTRY_DATA, [SAVINGS])
        coordinator.api.async_query_last_batch = batches(
            {"cs/prices/total_savings": 0.0},
            {"cs/prices/total_savings": -3.98},
        )
        await coordinator._async_fetch()
        result = await coordinator._async_fetch()
        assert result["optimised_energy_total_savings"] == pytest.approx(-3.98)

    async def test_an_older_rebase_does_not_eat_a_rise_of_the_savings(
        self, hass, hass_storage
    ) -> None:
        key = counter_guard_storage_key("entry1")
        hass_storage[key] = {
            "version": 1,
            "minor_version": 1,
            "key": key,
            "data": {
                "optimised_energy_total_savings": {
                    "raw": -3.98,
                    "offset": 3.98,
                    "low_since": None,
                    "rebased_gap": 3.98,
                }
            },
        }
        coordinator = SolarCubeDataCoordinator(
            hass, MagicMock(), ENTRY_DATA, [SAVINGS], entry_id="entry1"
        )
        coordinator.api.async_query_last_batch = batches(
            {"cs/prices/total_savings": -1.90}
        )
        result = await coordinator._async_fetch()
        assert result["optimised_energy_total_savings"] == pytest.approx(2.08)

    async def test_a_dip_in_progress_at_startup_is_held(self, hass, hass_storage) -> None:
        key = counter_guard_storage_key("entry1")
        hass_storage[key] = {
            "version": 1,
            "minor_version": 1,
            "key": key,
            "data": {
                "pv_active_energy": {
                    "raw": 1108661920.0,
                    "offset": 0.0,
                    "low_since": "2026-11-15T12:46:07+00:00",
                    "rebased_gap": None,
                }
            },
        }
        coordinator = SolarCubeDataCoordinator(
            hass, MagicMock(), ENTRY_DATA, DEFINITIONS, entry_id="entry1"
        )
        coordinator.api.async_query_last_batch = batches(
            {"_sum/ProductionActiveEnergy": 384932512.0, "_sum/EssSoc": 93}
        )
        result = await coordinator._async_fetch()
        assert result["pv_active_energy"] == 1108661920.0


class TestCounterGuardSave:
    """Store.async_delay_save moves a pending write back on every call: a guard
    that changed on every poll was only written after a quiet spell, and a hard
    power cut brought back a state four days old."""

    @staticmethod
    def stored_guard(clock: list[float]):
        hass = MagicMock()
        hass.loop.time = lambda: clock[0]
        with patch("custom_components.solar_cube.coordinator.Store") as store_class:
            guard = StoredCounterGuard(hass, "solar_cube.counter_guard.e1", ["pv"])
        # The offset is in use, so every rise is a change worth saving
        guard.load({"pv": {"raw": 1000.0, "offset": 5.0}})
        return guard, store_class.return_value

    def test_changes_while_a_write_is_pending_do_not_move_it_back(self) -> None:
        clock = [100.0]
        guard, store = self.stored_guard(clock)
        for second in range(0, COUNTER_GUARD_SAVE_DELAY, 10):
            clock[0] = 100.0 + second
            guard.apply({"pv": 1001.0 + second})
        store.async_delay_save.assert_called_once_with(guard.as_dict, COUNTER_GUARD_SAVE_DELAY)

    def test_a_change_after_the_write_schedules_the_next(self) -> None:
        clock = [100.0]
        guard, store = self.stored_guard(clock)
        guard.apply({"pv": 1001.0})
        clock[0] = 100.0 + COUNTER_GUARD_SAVE_DELAY
        guard.apply({"pv": 1002.0})
        assert store.async_delay_save.call_count == 2

    def test_rises_without_an_offset_schedule_no_write(self) -> None:
        clock = [100.0]
        guard, store = self.stored_guard(clock)
        guard.load({"pv": {"raw": 1000.0}})
        guard.apply({"pv": 1001.0})
        guard.apply({"pv": None})
        store.async_delay_save.assert_not_called()

    def test_without_a_storage_key_nothing_is_saved(self) -> None:
        with patch("custom_components.solar_cube.coordinator.Store") as store_class:
            guard = StoredCounterGuard(MagicMock(), None, ["pv"])
            guard.apply({"pv": 1000.0})
        store_class.assert_not_called()

    async def test_the_state_is_written_while_the_counters_keep_changing(
        self, hass, hass_storage
    ) -> None:
        key = counter_guard_storage_key("entry1")
        hass_storage[key] = {
            "version": 1,
            "minor_version": 1,
            "key": key,
            "data": {"pv_active_energy": {"raw": 1000.0, "offset": 5.0}},
        }
        coordinator = SolarCubeDataCoordinator(
            hass, MagicMock(), ENTRY_DATA, DEFINITIONS, entry_id="entry1"
        )
        coordinator.api.async_query_last_batch = batches(
            *({"_sum/ProductionActiveEnergy": 1001.0 + i, "_sum/EssSoc": 50} for i in range(4))
        )
        for _ in range(4):
            await coordinator._async_fetch()
        async_fire_time_changed(
            hass, dt_util.utcnow() + timedelta(seconds=COUNTER_GUARD_SAVE_DELAY + 1)
        )
        await hass.async_block_till_done()
        assert hass_storage[key]["data"]["pv_active_energy"]["raw"] == 1004.0

    async def test_the_ev_chargers_state_is_written_the_same_way(
        self, hass, hass_storage
    ) -> None:
        key = ev_counter_guard_storage_key("entry1")
        hass_storage[key] = {
            "version": 1,
            "minor_version": 1,
            "key": key,
            "data": {EV_ENERGY_TOTAL_KEY: {"raw": 1000.0, "offset": 5.0}},
        }
        api = MagicMock()
        api.async_get_ev_chargers = AsyncMock(
            side_effect=[
                {
                    "chargers": {"evcs0": {"ActiveProductionEnergy": 1001.0 + i, "ActivePower": 0}},
                    "controllers": {},
                }
                for i in range(4)
            ]
        )
        api.async_query_last_batch = AsyncMock(return_value={})
        coordinator = SolarCubeEvCoordinator(hass, api, ENTRY_DATA, entry_id="entry1")
        for _ in range(4):
            await coordinator._async_fetch()
        async_fire_time_changed(
            hass, dt_util.utcnow() + timedelta(seconds=COUNTER_GUARD_SAVE_DELAY + 1)
        )
        await hass.async_block_till_done()
        assert hass_storage[key]["data"][EV_ENERGY_TOTAL_KEY]["raw"] == 1004.0


class TestPeriodMeterBehindTheGuard:
    @freeze_time("2026-11-15 12:45:00")
    def test_the_daily_meter_does_not_count_a_dip(self) -> None:
        """2026-11-15: the daily PV meter rebased on the dip and counted the
        comeback as 723.7 MWh of production."""
        guard = CounterGuard(["pv_active_energy"])
        coordinator = StubCoordinator({})
        meter = SolarCubePeriodMeterSensor(
            coordinator,
            MagicMock(entry_id="abc", unique_id="solar_cube", title="Solar Cube"),
            key="daily_pv_energy",
            name="Daily PV Energy",
            source_key="pv_active_energy",
            source_unit="Wh",
            unit=UnitOfEnergy.KILO_WATT_HOUR,
            period="daily",
        )
        for minutes, raw in ((0, 1108000000.0), (1, 1108661920.0), (2, 384932512.0), (3, 1108668000.0)):
            values = {"pv_active_energy": raw}
            guard.apply(values, T0 + timedelta(minutes=minutes))
            coordinator.data = values
            meter._recalculate()
        assert meter.native_value == pytest.approx(668.0)

    @freeze_time("2026-11-15 12:45:00")
    def test_the_daily_savings_count_the_falls_of_the_total(self) -> None:
        guard = CounterGuard([], signed_keys=["optimised_energy_total_savings"])
        coordinator = StubCoordinator({})
        meter = SolarCubePeriodMeterSensor(
            coordinator,
            MagicMock(entry_id="abc", unique_id="solar_cube", title="Solar Cube"),
            key="daily_optimisation_savings",
            name="Daily Optimisation Savings",
            source_key="optimised_energy_total_savings",
            source_unit="currency",
            unit="PLN",
            period="daily",
            signed=True,
        )
        for minutes, raw in ((0, 50.0), (15, 51.5), (30, 49.0), (45, 48.25)):
            values = {"optimised_energy_total_savings": raw}
            guard.apply(values, T0 + timedelta(minutes=minutes))
            coordinator.data = values
            meter._recalculate()
        assert meter.native_value == pytest.approx(-1.75)
