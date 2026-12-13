// Run: node tests/frontend/energy_sankey_card.test.js custom_components/solar_cube/frontend/solar-cube-energy-sankey-card.js

const assert = require("assert");
const m = require(require("path").resolve(process.argv[2]));
const close = (a, b, msg) => assert.ok(Math.abs(a - b) < 1e-9, `${msg}: ${a} != ${b}`);

// The example of the request: one bucket with the day's totals
let f = m.splitBucket({ pv: 0.66, batteryOut: 10.33, gridIn: 15.9, batteryIn: 0.35, gridOut: 2.1, ev: 0 }, true);
close(f.pv.grid, 0.66, "pv exported first");
close(f.battery.grid, 1.44, "rest of the export from the battery");
close(f.grid.battery, 0.35, "battery charged from the grid when PV is gone");
close(f.battery.home, 10.33 - 1.44, "battery rest to home");
close(f.grid.home, 15.9 - 0.35, "grid rest to home");
close(f.pv.home + f.pv.battery, 0, "no PV left");

// PV charges the battery before the grid does
f = m.splitBucket({ pv: 5, batteryOut: 0, gridIn: 1, batteryIn: 3, gridOut: 1, ev: 0 }, true);
close(f.pv.grid, 1, "pv export"); close(f.pv.battery, 3, "pv to battery"); close(f.pv.home, 1, "pv to home");
close(f.grid.battery, 0, "grid to battery"); close(f.grid.home, 1, "grid to home");

// EV inside the meter takes the house's mix pro rata
f = m.splitBucket({ pv: 0, batteryOut: 2, gridIn: 6, batteryIn: 0, gridOut: 0, ev: 4 }, true);
close(f.battery.ev, 1, "ev from battery"); close(f.grid.ev, 3, "ev from grid");
close(f.battery.home, 1, "home from battery"); close(f.grid.home, 3, "home from grid");
// EV outside the meter: from the grid connection, the house unchanged
f = m.splitBucket({ pv: 0, batteryOut: 2, gridIn: 6, batteryIn: 0, gridOut: 0, ev: 4 }, false);
close(f.grid.ev, 4, "ev from the connection"); close(f.grid.home, 6, "home keeps the metered grid");
close(f.battery.ev, 0, "no battery to ev outside the meter");

// Negative / missing values count as 0
f = m.splitBucket({ pv: -1, batteryOut: null, gridIn: 2, batteryIn: undefined, gridOut: NaN }, true);
close(f.grid.home, 2, "only the grid");

// Hourly split differs from the daily totals: PV at noon, battery at night
const buckets = [
  { pv: 4, batteryOut: 0, gridIn: 0, batteryIn: 3, gridOut: 1 },
  { pv: 0, batteryOut: 3, gridIn: 1, batteryIn: 0, gridOut: 0 },
];
const sum = m.sumBuckets(buckets, true);
close(sum.pv.battery, 3, "pv to battery at noon"); close(sum.pv.grid, 1, "pv export at noon");
close(sum.battery.home, 3, "battery to home at night"); close(sum.grid.battery, 0, "no grid charging");

// Statistics rows -> buckets by start
const b = m.bucketsFromStatistics(
  { "sensor.pv": [{ start: 1000, change: 1 }, { start: 2000, change: 2 }], "sensor.gi": [{ start: 2000, change: 5 }] },
  { pv: "sensor.pv", gridIn: "sensor.gi", ev: undefined });
assert.deepStrictEqual(b, [{ pv: 1 }, { pv: 2, gridIn: 5 }]);

// Layout: both columns fit the box; links stack inside their nodes
const box = { x0: 100, x1: 300, top: 0, bottom: 300, gap: 10, bar: 12, minHeight: 2 };
const lay = m.layoutSankey(m.sumBuckets([{ pv: 0.66, batteryOut: 10.33, gridIn: 15.9, batteryIn: 0.35, gridOut: 2.1, ev: 1.5 }], true), true, box);
assert.deepStrictEqual(lay.right.map((n) => n.id), ["battery", "ev", "home", "grid"]);
for (const side of [lay.left, lay.right]) {
  const last = side[side.length - 1];
  assert.ok(side[0].y >= box.top - 1e-9 && last.y + last.height <= box.bottom + 1e-9, "inside the box");
  close(side.reduce((s, n) => s + n.share, 0), 1, "shares sum to 1");
}
for (const link of lay.links) {
  const src = lay.left.find((n) => n.id === link.source), dst = lay.right.find((n) => n.id === link.sink);
  assert.ok(link.from.y >= src.y - 1e-9 && link.from.y + link.from.height <= src.y + src.height + 1e-6, "link inside its source");
  assert.ok(link.to.y >= dst.y - 1e-9 && link.to.y + link.to.height <= dst.y + dst.height + 1e-6, "link inside its sink");
}
// Without chargers the EV node is gone
assert.ok(!m.layoutSankey(m.sumBuckets(buckets, true), false, box).right.some((n) => n.id === "ev"));

// Labels: at least the height apart, inside the box
const placed = m.spreadLabels([10, 12, 14, 290], 60, 0, 300);
for (let i = 1; i < placed.length; i += 1) assert.ok(placed[i] - placed[i - 1] >= 60 - 1e-9, "apart");
assert.ok(placed[0] >= 30 && placed[placed.length - 1] <= 270, "inside");
// Colours of the design: battery and grid differ as source and sink, EV green
assert.strictEqual(m.nodeColor("left", "battery"), "#0aad9c");
assert.strictEqual(m.nodeColor("right", "battery"), "#f4a5a5");
assert.strictEqual(m.nodeColor("left", "grid"), "#5f8fc0");
assert.strictEqual(m.nodeColor("right", "grid"), "#9b82d5");
assert.strictEqual(m.nodeColor("right", "ev"), "#5cc461");
// The label text reads on its pill: white only on the dark red of the house
assert.strictEqual(m.textOn(m.PALETTE.home), "#ffffff");
for (const key of ["pv", "batteryOut", "gridIn", "batteryIn", "ev", "gridOut"]) {
  assert.strictEqual(m.textOn(m.PALETTE[key]), "#1a1a1a", key);
}
// Power mode: the sensors' signs (battery + discharging, grid + buying) and units
let pb = m.powerBucket({ pv: 4200, ess: -1500, grid: -800, ev: 900 });
close(pb.pv, 4.2, "pv kW"); close(pb.batteryIn, 1.5, "charging"); close(pb.batteryOut, 0, "not discharging");
close(pb.gridOut, 0.8, "selling"); close(pb.gridIn, 0, "not buying"); close(pb.ev, 0.9, "ev kW");
pb = m.powerBucket({ pv: Number.NaN, ess: 2000, grid: 3000, ev: Number.NaN });
close(pb.pv, 0, "no pv value"); close(pb.batteryOut, 2, "discharging"); close(pb.gridIn, 3, "buying"); close(pb.ev, 0, "no chargers");
let pf = m.sumBuckets([m.powerBucket({ pv: 4200, ess: -1500, grid: -800, ev: 900 })], true);
close(pf.pv.battery, 1.5, "pv charges the battery"); close(pf.pv.grid, 0.8, "pv exported");
close(pf.pv.ev, 0.9, "ev from pv"); close(pf.pv.home, 1.0, "the rest to the house");
close(m.toWatts({ state: "1.5", attributes: { unit_of_measurement: "kW" } }), 1500, "kW to W");
close(m.toWatts({ state: "-800", attributes: { unit_of_measurement: "W" } }), -800, "W kept, sign kept");
assert.ok(Number.isNaN(m.toWatts({ state: "unavailable", attributes: {} })), "unavailable is NaN");
assert.ok(Number.isNaN(m.toWatts(undefined)), "a missing entity is NaN");

console.log("all flow/layout checks passed");
