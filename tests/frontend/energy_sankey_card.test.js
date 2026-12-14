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

// Devices: scaled to their node, the rest a device of its own
let cd = m.composeDevices(10, [{ id: "a", value: 4 }, { id: "b", value: 2 }]);
assert.deepStrictEqual(cd.map((d) => [d.id, d.value]), [["a", 4], ["b", 2], ["rest", 4]]);
cd = m.composeDevices(3, [{ id: "a", value: 4 }, { id: "b", value: 2 }]);
close(cd[0].value + cd[1].value, 3, "devices never add up to more than their node"); assert.strictEqual(cd.length, 2);
assert.deepStrictEqual(m.composeDevices(0, [{ id: "a", value: 4 }]), [], "an empty node has no devices");
assert.deepStrictEqual(m.composeDevices(5, []), [], "no devices: no breakdown, not a rest of everything");
assert.strictEqual(m.composeDevices(10, [{ id: "a", value: 9.9 }]).length, 1, "a rest under 2 % is left out");

// Names: numbered within a kind (a meter by its role), from the full component list
const kinds = { ess: "Battery", evcs: "Charger", grid: "Grid meter", production: "PV meter", consumption: "Sub-meter", rest: "Other", charger: "PV DC" };
let dn = m.deviceNames([{ id: "evcs0", kind: "evcs" }, { id: "evcs1", kind: "evcs" }, { id: "meter0", kind: "meter", role: "grid" },
  { id: "meter1", kind: "meter", role: "production" }, { id: "meter2", kind: "meter", role: "production" }, { id: "rest", kind: "rest" }], kinds);
assert.strictEqual(dn({ id: "evcs1", kind: "evcs" }), "Charger 2");
assert.strictEqual(dn({ id: "meter0", kind: "meter", role: "grid" }), "Grid meter", "the only one of its kind has no number");
assert.strictEqual(dn({ id: "meter2", kind: "meter", role: "production" }), "PV meter 2");
assert.strictEqual(dn({ id: "rest", kind: "rest" }), "Other");
dn = m.deviceNames([{ id: "charger10", kind: "charger" }, { id: "charger2", kind: "charger" }], kinds);
assert.strictEqual(dn({ id: "charger10", kind: "charger" }), "PV DC 2", "numbered by the id's number, not its text");

// Device columns: the links of a node's devices cover it exactly, devices stay in the box
const groupLayout = m.layoutSankey(m.sumBuckets([m.powerBucket({ pv: 5900, ess: -1500, grid: -1200, ev: 2200 })], true), true,
  { x0: 100, x1: 300, top: 30, bottom: 430, gap: 40, bar: 12, minHeight: 2 });
const sets = { left: { pv: [{ id: "charger0", kind: "charger", value: 2.5 }, { id: "charger1", kind: "charger", value: 1.2 }, { id: "pvInverter0", kind: "pvInverter", value: 2.2 }] },
  right: { battery: [{ id: "ess0", kind: "ess", value: 1 }, { id: "ess1", kind: "ess", value: 0.5 }], home: [{ id: "meter3", kind: "meter", role: "consumption", value: 0.6 }] } };
const dl = m.layoutDevices(groupLayout, sets, { top: 6, bottom: 454, minHeight: 2 });
assert.deepStrictEqual(dl.left.map((d) => d.id), ["charger0", "charger1", "pvInverter0"]);
assert.deepStrictEqual(dl.right.map((d) => d.id), ["ess0", "ess1", "meter3", "rest"], "home: the sub-meter and the rest");
const pvNode = groupLayout.left.find((n) => n.id === "pv");
const pvLinks = dl.links.filter((l) => l.side === "left");
close(pvLinks.reduce((sum, l) => sum + l.to.height, 0), pvNode.height, "the device links fill the PV node");
close(pvLinks[0].to.y, pvNode.y, "stacked from the node's top");
for (const d of [...dl.left, ...dl.right]) assert.ok(d.y >= 6 && d.y + d.height <= 454 + 1e-9, `${d.id} inside the box`);
const home = dl.right.filter((d) => d.group === "home");
close(home.reduce((sum, d) => sum + d.share, 0), 1, "the house's devices share it all");
// Each device in a row of its own: rows at least 44 px apart, the bar centred in it
for (const column of [dl.left, dl.right]) {
  for (let i = 1; i < column.length; i += 1) assert.ok(column[i].center - column[i - 1].center >= 44 - 1e-9, "rows apart");
  for (const d of column) close(d.y + d.height / 2, d.center, `${d.id} bar centred on its label`);
}
// Power view: every device, also at 0 W (idle marks), also of a node at 0
const idleSets = { left: { battery: [{ id: "ess0", kind: "ess", value: 0 }, { id: "ess1", kind: "ess", value: 0 }] }, right: {} };
const idle = m.layoutDevices(groupLayout, idleSets, { top: 6, bottom: 454, minHeight: 2 }, true);
assert.deepStrictEqual(idle.left.map((d) => [d.id, d.idle, d.height]), [["ess0", true, 6], ["ess1", true, 6]]);
assert.strictEqual(m.layoutDevices(groupLayout, idleSets, { top: 6, bottom: 454, minHeight: 2 }).left.length, 0, "without keepZero no idle devices");
assert.ok(idle.height >= 88, "the column's height");

console.log("all flow/layout checks passed");
