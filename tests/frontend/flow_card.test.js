// Run: node tests/frontend/flow_card.test.js custom_components/solar_cube/frontend/solar-cube-flow-card.js

const assert = require("assert");
const m = require(require("path").resolve(process.argv[2]));
const date = (year, month, day) => ({ year, month, day });
const iso = (d) => d.toISOString();

// Calendar periods; weeks from Monday (1) or Sunday (0)
assert.deepStrictEqual(m.periodStart("day", date(2026, 11, 13)), date(2026, 11, 13));
assert.deepStrictEqual(m.periodStart("week", date(2026, 11, 13), 1), date(2026, 11, 7), "Sunday 13 Dec: the week began on Monday 7 Dec");
assert.deepStrictEqual(m.periodStart("week", date(2026, 11, 7), 1), date(2026, 11, 7), "a Monday starts its own week");
assert.deepStrictEqual(m.periodStart("week", date(2026, 11, 13), 0), date(2026, 11, 13), "a Sunday starts a Sunday week");
assert.deepStrictEqual(m.periodStart("week", date(2027, 0, 2), 1), date(2026, 11, 28), "across the turn of the year");
assert.deepStrictEqual(m.periodStart("month", date(2026, 11, 13)), date(2026, 11, 1));
assert.deepStrictEqual(m.periodStart("year", date(2026, 11, 13)), date(2026, 0, 1));

assert.deepStrictEqual(m.shiftPeriod("day", date(2026, 11, 31), 1), date(2027, 0, 1));
assert.deepStrictEqual(m.shiftPeriod("week", date(2026, 11, 28), 1), date(2027, 0, 4));
assert.deepStrictEqual(m.shiftPeriod("month", date(2026, 0, 1), -1), date(2025, 11, 1));
assert.deepStrictEqual(m.shiftPeriod("year", date(2026, 0, 1), 1), date(2027, 0, 1));

// Midnight in a time zone, winter and summer time, and in UTC
assert.strictEqual(iso(m.zonedMidnight(date(2026, 11, 13), "Europe/Warsaw")), "2026-12-12T23:00:00.000Z");
assert.strictEqual(iso(m.zonedMidnight(date(2026, 6, 1), "Europe/Warsaw")), "2026-06-30T22:00:00.000Z");
assert.strictEqual(iso(m.zonedMidnight(date(2026, 6, 1), "UTC")), "2026-07-01T00:00:00.000Z");
assert.strictEqual(iso(m.zonedMidnight(date(2026, 11, 13), "America/New_York")), "2026-12-13T05:00:00.000Z");

// The days the clocks change are 23 and 25 hours long
let r = m.periodRange("day", date(2026, 2, 29), "Europe/Warsaw");
assert.strictEqual((r.end - r.start) / 3600000, 23, "spring forward");
r = m.periodRange("day", date(2026, 9, 25), "Europe/Warsaw");
assert.strictEqual((r.end - r.start) / 3600000, 25, "fall back");

// A month and a year end where the next begins
r = m.periodRange("month", date(2026, 11, 1), "Europe/Warsaw");
assert.strictEqual(iso(r.start), "2026-11-30T23:00:00.000Z");
assert.strictEqual(iso(r.end), "2026-12-31T23:00:00.000Z");
r = m.periodRange("year", date(2026, 0, 1), "Europe/Warsaw");
assert.strictEqual(iso(r.start), "2025-12-31T23:00:00.000Z");
assert.strictEqual(iso(r.end), "2026-12-31T23:00:00.000Z");

// The calendar date an instant shows in a time zone
const wall = m.wallClock(new Date("2026-12-12T23:30:00Z"), "Europe/Warsaw");
assert.deepStrictEqual([wall.year, wall.month, wall.day, wall.hour, wall.minute], [2026, 11, 13, 0, 30]);

// The power slider: evenly spaced ticks -24, -12, -6, -3, -1 h and now, linear between
const max = m.SLIDER_STEPS * (m.SLIDER_TICKS.length - 1);
assert.strictEqual(m.sliderMinutes(max), 0, "the right end is now");
assert.strictEqual(m.sliderMinutes(0), 24 * 60, "the left end is 24 h ago");
assert.deepStrictEqual(m.SLIDER_TICKS.map((_, i) => m.sliderMinutes(i * m.SLIDER_STEPS)), [1440, 720, 360, 180, 60, 0]);
assert.strictEqual(m.sliderMinutes(1.5 * m.SLIDER_STEPS), 9 * 60, "halfway between -12 h and -6 h");
assert.strictEqual(m.sliderMinutes(4.5 * m.SLIDER_STEPS), 30, "halfway between -1 h and now");
assert.strictEqual(m.sliderMinutes(max + 50), 0, "never in the future");
assert.strictEqual(m.snapSlider(397), 400, "let go near a tick, it lands on it");
assert.strictEqual(m.snapSlider(380), 380, "away from a tick it stays");
assert.strictEqual(m.snapSlider(max - 3), max, "near now is now");

console.log("all flow card period checks passed");
