/*
 * Solar Cube energy flow card (Sankey).
 *
 * Where the energy of the selected period came from (PV, battery, grid, on the
 * left) and where it went (battery, EV chargers, house, grid, on the right). The
 * period is the one the energy date selector of the dashboard
 * (custom:energy-period-selector-plus, or Home Assistant's own) sets on the energy
 * collection; without one the card shows today.
 *
 * The flows are split per hour of long-term statistics, as Home Assistant's
 * energy dashboard does: the export comes from PV first, then from the battery;
 * the battery charges from PV first, then from the grid; the rest of each source
 * goes to the house. The chargers, where the site has them, are a sink of their
 * own: inside the grid meter they take their share of the house's mix, outside
 * it they are supplied by the grid connection directly. Energy the meters do not
 * balance (losses, rounding) is not drawn.
 *
 * The entities are found through the solar_cube_key attribute the integration
 * puts on them, so renamed entity ids do not matter.
 *
 * Embedded in another card (the Solar Cube Flow panel): config `embedded: true`
 * draws it without a card of its own, and a `period` ({start, end}) set by the
 * embedding card replaces the energy collection.
 *
 * Config `mode: power`: the power flowing now instead of a period's energy, read
 * from the integration every 10 s while the card is shown and active (the
 * sensors' states without it), split the same way.
 *
 * Config `devices: true`: one level more on both sides, the devices that make up
 * each source and sink (inverters, DC PV inputs, PV and grid meters, batteries,
 * chargers, sub-meters of the house), from the integration's flow commands.
 *
 * Plain custom element, no build step and no third-party code.
 */

const TEXTS = {
  en: {
    title: "Energy flow",
    pv: "PV",
    battery: "Battery",
    grid: "Grid",
    home: "Home",
    ev: "EV",
    loading: "Loading…",
    empty: "No energy in the selected period.",
    emptyPower: "No power is flowing right now.",
    noData: "No readings from that moment.",
    missing: "The Solar Cube energy totals were not found.",
    missingPower: "The Solar Cube power sensors were not found.",
    error: "The statistics could not be read.",
    table: "Table",
    chart: "Chart",
    from: "From",
    to: "To",
    energy: "Energy",
    power: "Power",
    share: "Of the source",
    ofSource: "of the source",
    history: "Show the history",
    devices: "Devices",
    rename: "Your own name (up to 15 characters)",
    renameSave: "Save",
    renameCancel: "Cancel",
    renameAdmin: "Only an administrator can rename devices.",
    sources: "Sources",
    sinks: "Sinks",
    shareSink: "Of the sink",
    device: "Device",
    ofGroup: "of",
    kinds: {
      ess: "Battery", charger: "PV DC", pvInverter: "PV inverter", evcs: "Charger",
      grid: "Grid meter", production: "PV meter", consumption: "Sub-meter", rest: "Other",
    },
    summary: (sources, sinks) => `Energy flow. Sources: ${sources}. Sinks: ${sinks}.`,
  },
  pl: {
    title: "Przepływ energii",
    pv: "PV",
    battery: "Magazyn",
    grid: "Sieć",
    home: "Dom",
    ev: "EV",
    loading: "Ładowanie…",
    empty: "Brak energii w wybranym okresie.",
    emptyPower: "W tej chwili nie płynie żadna moc.",
    noData: "Brak odczytów z tej chwili.",
    missing: "Nie znaleziono liczników energii Solar Cube.",
    missingPower: "Nie znaleziono czujników mocy Solar Cube.",
    error: "Nie udało się odczytać statystyk.",
    table: "Tabela",
    chart: "Wykres",
    from: "Skąd",
    to: "Dokąd",
    energy: "Energia",
    power: "Moc",
    share: "Część źródła",
    ofSource: "źródła",
    history: "Pokaż historię",
    devices: "Urządzenia",
    rename: "Własna nazwa (do 15 znaków)",
    renameSave: "Zapisz",
    renameCancel: "Anuluj",
    renameAdmin: "Tylko administrator może zmieniać nazwy urządzeń.",
    sources: "Źródła",
    sinks: "Odbiory",
    shareSink: "Część odbiorów",
    device: "Urządzenie",
    ofGroup: "z",
    kinds: {
      ess: "Magazyn", charger: "PV DC", pvInverter: "Falownik PV", evcs: "Ładowarka",
      grid: "Licznik sieci", production: "Licznik PV", consumption: "Podlicznik", rest: "Pozostałe",
    },
    summary: (sources, sinks) => `Przepływ energii. Źródła: ${sources}. Odbiorcy: ${sinks}.`,
  },
};

/* The colours of the Solar Cube energy flow design (2026-12-12): the battery and
 * the grid have one colour as a source and another as a sink; the EV chargers green.
 * Each node is labelled, so a colour is never the only way to tell two apart. */
const PALETTE = {
  pv: "#ffa920",
  batteryOut: "#0aad9c",
  gridIn: "#5f8fc0",
  batteryIn: "#f4a5a5",
  home: "#c03a2e",
  ev: "#5cc461",
  gridOut: "#9b82d5",
};

/* The colour of a node: a source (left) or a sink (right). */
function nodeColor(side, id) {
  if (id === "battery") return side === "left" ? PALETTE.batteryOut : PALETTE.batteryIn;
  if (id === "grid") return side === "left" ? PALETTE.gridIn : PALETTE.gridOut;
  return PALETTE[id];
}

/* Dark or white text, whichever reads better on `hex` (WCAG contrast). */
function textOn(hex) {
  const channel = (value) => {
    const c = value / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const [r, g, b] = [1, 3, 5].map((i) => channel(parseInt(hex.slice(i, i + 2), 16)));
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const dark = (luminance + 0.05) / (0.0137 + 0.05);
  const white = 1.05 / (luminance + 0.05);
  return white > dark ? "#ffffff" : "#1a1a1a";
}

/* solar_cube_key of the statistics the card reads. */
const KEYS = {
  pv: "pv_active_energy_total",
  batteryOut: "ess_discharged_energy",
  batteryIn: "ess_charged_energy",
  gridIn: "grid_buy_active_energy_total",
  gridOut: "grid_sell_active_energy_total",
  home: "consumption_active_energy_total",
  ev: "ev_energy_total",
  evLimit: "ev_phase_limit",
};

/* solar_cube_key of the power sensors (W) the power mode reads: the battery
 * positive while discharging, the grid positive while buying. */
const POWER_KEYS = {
  pv: "pv_active_power",
  ess: "ess_active_power",
  grid: "grid_active_power",
  home: "consumption_active_power",
};

/* The device lists (flow commands) behind each node. */
const DEVICE_GROUPS = {
  left: { pv: "pv", battery: "batteryOut", grid: "gridIn" },
  right: { battery: "batteryIn", ev: "ev", home: "home", grid: "gridOut" },
};
// The power view asks the integration this often while it is shown
const POWER_POLL_MS = 10 * 1000;
// The widest a group name may be in its label (a long house name is cut) [px]
const PILL_NAME_MAX_PX = 150;
// The event the power view sends after each answer: when it asks next
const POWER_REFRESH_EVENT = "solar-cube-power-refresh";
// Narrower than this, the devices are only in the table
const DEVICES_MIN_WIDTH = 640;
// The last power answer and the devices' names, kept for the next time the
// panel opens (in this page and in the browser), so it shows every device at once
const POWER_CACHE_KEY = "solar-cube-flow-power";
const POWER_CACHE_MAX_AGE_MS = 15 * 60 * 1000;
// Without an answer from the integration by then, the sensors' states
const POWER_FIRST_ANSWER_MS = 4000;
const SHARED = { power: null, names: null };
// The longest own name of a device (as the integration's flow_names/set)
const NAME_MAX_LENGTH = 15;

function readPowerCache() {
  if (SHARED.power) return SHARED.power;
  try {
    const stored = JSON.parse(window.localStorage?.getItem(POWER_CACHE_KEY) || "null");
    if (stored && typeof stored.time === "number" && stored.result) {
      SHARED.power = stored;
      SHARED.names = SHARED.names || stored.result.names || null;
    }
  } catch (err) {
    // Storage blocked or spoiled: no cache
  }
  return SHARED.power;
}

function writePowerCache(result) {
  SHARED.power = { time: Date.now(), result };
  if (result?.names) SHARED.names = result.names;
  try {
    window.localStorage?.setItem(POWER_CACHE_KEY, JSON.stringify(SHARED.power));
  } catch (err) {
    // Storage blocked or full: the page's cache only
  }
}

const SOURCES = ["pv", "battery", "grid"];
const SINKS = ["battery", "ev", "home", "grid"];
// Hourly statistics up to this many days, daily beyond
const HOURLY_MAX_DAYS = 35;
// While the period includes now, the values are read again this often
const LIVE_REFRESH_MS = 5 * 60 * 1000;
// The energy collection is looked for (it may come later than the card) and its
// period compared this often
const WATCH_MS = 1000;
// Without a collection after this long, the card shows today and keeps looking
const COLLECTION_GRACE_MS = 3000;

const num = (value) => (Number.isFinite(value) && value > 0 ? value : 0);

/* The flows of one bucket [kWh]: {pv: {battery, ev, home, grid}, battery: {...},
 * grid: {...}}. `values` holds the bucket's pv, batteryOut, batteryIn, gridIn,
 * gridOut and ev; evInHome whether the house consumption (and so the grid meter)
 * includes the chargers. */
function splitBucket(values, evInHome) {
  const pv = num(values.pv);
  const batteryOut = num(values.batteryOut);
  const gridIn = num(values.gridIn);
  const batteryIn = num(values.batteryIn);
  const gridOut = num(values.gridOut);
  const ev = num(values.ev);

  const pvToGrid = Math.min(pv, gridOut);
  const batteryToGrid = Math.min(batteryOut, gridOut - pvToGrid);
  const pvLeft = pv - pvToGrid;
  const pvToBattery = Math.min(pvLeft, batteryIn);
  const gridToBattery = Math.min(gridIn, batteryIn - pvToBattery);
  const home = { pv: pvLeft - pvToBattery, battery: batteryOut - batteryToGrid, grid: gridIn - gridToBattery };
  const toEv = { pv: 0, battery: 0, grid: 0 };
  if (ev > 0) {
    if (evInHome) {
      const total = home.pv + home.battery + home.grid;
      const share = total > 0 ? Math.min(1, ev / total) : 0;
      for (const source of SOURCES) {
        toEv[source] = home[source] * share;
        home[source] -= toEv[source];
      }
    } else {
      toEv.grid = ev;
    }
  }
  return {
    pv: { battery: pvToBattery, ev: toEv.pv, home: home.pv, grid: pvToGrid },
    battery: { battery: 0, ev: toEv.battery, home: home.battery, grid: batteryToGrid },
    grid: { battery: gridToBattery, ev: toEv.grid, home: home.grid, grid: 0 },
  };
}

/* A power sensor's value in W; NaN while it has none. */
function toWatts(stateObj) {
  const value = Number.parseFloat(stateObj?.state);
  if (!Number.isFinite(value)) return Number.NaN;
  const unit = stateObj.attributes?.unit_of_measurement;
  return value * (unit === "kW" ? 1000 : unit === "MW" ? 1000000 : 1);
}

/* The power flowing now as a bucket [kW] for splitBucket, from the site's power
 * [W]: pv, ess (+ discharging), grid (+ buying) and the EV chargers together. */
function powerBucket(watts) {
  const kw = (value) => (Number.isFinite(value) ? value / 1000 : 0);
  const ess = kw(watts.ess);
  const grid = kw(watts.grid);
  return {
    pv: Math.max(0, kw(watts.pv)),
    batteryOut: Math.max(0, ess),
    batteryIn: Math.max(0, -ess),
    gridIn: Math.max(0, grid),
    gridOut: Math.max(0, -grid),
    ev: Math.max(0, kw(watts.ev)),
  };
}

/* The flows of a period: the sum of splitBucket over its buckets. */
function sumBuckets(buckets, evInHome) {
  const flows = {};
  for (const source of SOURCES) {
    flows[source] = Object.fromEntries(SINKS.map((sink) => [sink, 0]));
  }
  for (const bucket of buckets) {
    const split = splitBucket(bucket, evInHome);
    for (const source of SOURCES) {
      for (const sink of SINKS) flows[source][sink] += split[source][sink];
    }
  }
  return flows;
}

/* Buckets from recorder/statistics_during_period (types ["change"]), one per
 * start time; `ids` maps the bucket fields to statistic ids. */
function bucketsFromStatistics(statistics, ids) {
  const byStart = new Map();
  for (const [field, statisticId] of Object.entries(ids)) {
    if (!statisticId) continue;
    for (const row of statistics?.[statisticId] || []) {
      const start = typeof row.start === "number" ? row.start : Date.parse(row.start);
      if (!byStart.has(start)) byStart.set(start, {});
      byStart.get(start)[field] = Number(row.change);
    }
  }
  return [...byStart.keys()].sort((a, b) => a - b).map((start) => byStart.get(start));
}

/* Node totals and geometry. `flows` from sumBuckets; `withEv` keeps the EV node
 * even at 0. Returns {left, right, links, scale} in the box `box` ({x0, x1, top,
 * bottom, gap, bar, minHeight}): nodes {id, side, value, share, y, height},
 * links {source, sink, value, sy, ty, height}. */
function layoutSankey(flows, withEv, box) {
  const sinks = SINKS.filter((sink) => sink !== "ev" || withEv);
  const nodeValue = (side, id) =>
    side === "left"
      ? sinks.reduce((sum, sink) => sum + flows[id][sink], 0)
      : SOURCES.reduce((sum, source) => sum + flows[source][id], 0);
  const column = (side, ids) => {
    const nodes = ids.map((id) => ({ id, side, value: nodeValue(side, id) }));
    const total = nodes.reduce((sum, node) => sum + node.value, 0);
    for (const node of nodes) node.share = total > 0 ? node.value / total : 0;
    return { nodes, total };
  };
  const left = column("left", SOURCES);
  const right = column("right", sinks);
  const space = (count) => box.bottom - box.top - (count - 1) * box.gap;
  const scale = Math.min(
    left.total > 0 ? space(left.nodes.length) / left.total : Infinity,
    right.total > 0 ? space(right.nodes.length) / right.total : Infinity,
  );
  const k = Number.isFinite(scale) ? scale : 0;
  const place = (column) => {
    const heights = column.nodes.map((node) => (node.value > 0 ? Math.max(node.value * k, box.minHeight) : 0));
    const used = heights.reduce((sum, h) => sum + h, 0) + (column.nodes.length - 1) * box.gap;
    let y = box.top + Math.max(0, (box.bottom - box.top - used) / 2);
    column.nodes.forEach((node, index) => {
      node.y = y;
      node.height = heights[index];
      y += heights[index] + box.gap;
    });
  };
  place(left);
  place(right);

  // Links: stacked in each source in the order of the sinks, in each sink in the
  // order of the sources; a node at its minimum height shares it out pro rata.
  const offsets = new Map();
  const links = [];
  const at = (node, value) => {
    const used = offsets.get(node) || 0;
    const height = node.value > 0 ? (value / node.value) * node.height : 0;
    offsets.set(node, used + height);
    return { y: node.y + used, height };
  };
  const byId = (column, id) => column.nodes.find((node) => node.id === id);
  for (const source of SOURCES) {
    for (const sink of sinks) {
      const value = flows[source][sink];
      if (!(value > 0)) continue;
      links.push({ source, sink, value, from: at(byId(left, source), value) });
    }
  }
  for (const sink of sinks) {
    for (const source of SOURCES) {
      const link = links.find((item) => item.source === source && item.sink === sink);
      if (link) link.to = at(byId(right, sink), link.value);
    }
  }
  return { left: left.nodes, right: right.nodes, leftTotal: left.total, rightTotal: right.total, links, scale: k };
}

/* The devices of a node scaled to its value (they never add up to more); the part
 * they do not cover, beyond `restShare`, is a device "rest" of its own. With
 * `keepZero` (the power view) devices at 0 stay, also those of a node at 0. */
function composeDevices(value, devices, restShare = 0.02, keepZero = false) {
  const list = (devices || []).filter((device) => device.value > 0 || (keepZero && device.value === 0));
  const total = list.reduce((sum, device) => sum + device.value, 0);
  if (!keepZero && (!(value > 0) || !(total > 0))) return [];
  if (!list.length) return [];
  const node = value > 0 ? value : 0;
  const factor = total > node ? node / total : 1;
  const out = list.map((device) => ({ ...device, value: device.value * factor }));
  const rest = node - total * factor;
  if (node > 0 && rest > restShare * node) out.push({ id: "rest", kind: "rest", value: rest });
  return out;
}

/* Names of devices: the kind (a meter by its role), numbered when there is more
 * than one of the kind; `kinds` from TEXTS. */
function deviceNames(devices, kinds) {
  const key = (device) => (device.kind === "meter" ? device.role || "consumption" : device.kind);
  const ids = new Map();
  for (const device of devices) {
    if (!ids.has(key(device))) ids.set(key(device), new Set());
    ids.get(key(device)).add(device.id);
  }
  const number = (id) => Number(/([0-9]+)$/.exec(id)?.[1] ?? 0);
  const names = new Map();
  for (const [kind, set] of ids) {
    const sorted = [...set].sort((a, b) => number(a) - number(b) || a.localeCompare(b));
    sorted.forEach((id, index) => {
      const base = kinds[kind] || id;
      names.set(`${kind}:${id}`, sorted.length > 1 && id !== "rest" ? `${base} ${index + 1}` : base);
    });
  }
  return (device) => names.get(`${key(device)}:${device.id}`) || device.id;
}

/* The device columns beside a group layout (layoutSankey in the inner box): per
 * group node its devices (composeDevices), each in a row of its own of at least
 * `slot` px (its label beside its bar), the rows of a node together and the
 * nodes `groupGap` apart, the column centred in `box` (top, bottom, minHeight);
 * and the links between devices and nodes. `deviceSets` maps
 * {left|right: {node id: devices}}. A device without a flow (`keepZero`) is a
 * small idle mark. `height` is the taller column's height. */
function layoutDevices(groups, deviceSets, box, keepZero = false, slot = 44, groupGap = 10) {
  const slotOf = typeof slot === "function" ? slot : () => slot;
  const k = groups.scale;
  const out = { left: [], right: [], links: [], height: 0 };
  for (const side of ["left", "right"]) {
    const rows = [];
    let cursor = 0;
    for (const node of groups[side]) {
      const devices = composeDevices(node.value, deviceSets[side]?.[node.id], 0.02, keepZero);
      if (!devices.length) continue;
      if (rows.length) cursor += groupGap;
      let offset = 0;
      for (const device of devices) {
        const idle = !(device.value > 0);
        const height = idle ? 6 : Math.max(device.value * k, box.minHeight);
        const size = Math.max(slotOf(device), height + 8);
        const span = node.value > 0 ? (device.value / node.value) * node.height : 0;
        rows.push({
          device: { ...device, side, group: node.id, idle, height, center: cursor + size / 2,
            share: node.value > 0 ? device.value / node.value : 0 },
          nodeEnd: { y: node.y + offset, height: span },
        });
        offset += span;
        cursor += size;
      }
    }
    const shift = box.top + Math.max(0, (box.bottom - box.top - cursor) / 2);
    for (const { device, nodeEnd } of rows) {
      device.center += shift;
      device.y = device.center - device.height / 2;
      out[side].push(device);
      const deviceEnd = { y: device.y, height: device.height };
      out.links.push({ side, device, group: device.group, value: device.value,
        from: side === "left" ? deviceEnd : nodeEnd, to: side === "left" ? nodeEnd : deviceEnd });
    }
    out.height = Math.max(out.height, cursor);
  }
  return out;
}

/* Label centres at least `height` apart and inside [top, bottom], as close to the
 * wanted ones as the space allows. */
function spreadLabels(wanted, height, top, bottom) {
  const placed = wanted.map((y) => Math.min(Math.max(y, top + height / 2), bottom - height / 2));
  for (let i = 1; i < placed.length; i += 1) {
    placed[i] = Math.max(placed[i], placed[i - 1] + height);
  }
  const overflow = placed.length ? placed[placed.length - 1] - (bottom - height / 2) : 0;
  if (overflow > 0) {
    placed[placed.length - 1] -= overflow;
    for (let i = placed.length - 2; i >= 0; i -= 1) {
      placed[i] = Math.min(placed[i], placed[i + 1] - height);
    }
  }
  return placed;
}

/* The path of a flow from x0 (span a) to x1 (span b). */
function ribbon(x0, x1, a, b) {
  const xm = (x0 + x1) / 2;
  return `M${x0},${a.y} C${xm},${a.y} ${xm},${b.y} ${x1},${b.y} L${x1},${b.y + b.height} C${xm},${b.y + b.height} ${xm},${a.y + a.height} ${x0},${a.y + a.height} Z`;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

const STYLE = `
  :host { display: block; }
  ha-card { padding: 0 16px 16px; position: relative; overflow: hidden; }
  .frame.embedded { position: relative; }
  .embedded .head { justify-content: flex-end; padding: 0 0 4px; }
  .embedded .toggle { color: var(--sc-line, var(--secondary-text-color)); border-color: var(--sc-border, var(--divider-color, #e0e0e0)); background: var(--sc-face, none); }
  .head { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 16px 0 8px; }
  .title { font-size: var(--ha-card-header-font-size, 24px); color: var(--ha-card-header-color, var(--primary-text-color)); line-height: 1.2; }
  .toggle { font: inherit; font-size: 13px; color: var(--secondary-text-color); background: none; border: 1px solid var(--divider-color, #e0e0e0); border-radius: 14px; padding: 3px 12px; cursor: pointer; }
  .toggle:hover { color: var(--primary-text-color); }
  .message { color: var(--secondary-text-color); padding: 24px 0; text-align: center; }
  svg { display: block; width: 100%; overflow: visible; }
  .link { cursor: default; transition: fill-opacity 120ms; }
  /* What has an entity opens its history */
  [data-entity] { cursor: pointer; }
  .label-name { font-size: 13px; font-weight: 600; letter-spacing: 0.03em; text-transform: uppercase; }
  .label-value { font-size: 20px; font-weight: 600; fill: var(--primary-text-color); }
  .label-unit { font-size: 13px; font-weight: 400; fill: var(--primary-text-color); }
  .label-share { font-size: 12px; fill: var(--secondary-text-color); }
  .pill-name { font-size: 12px; font-weight: 600; letter-spacing: 0.03em; }
  .pill-value { font-size: 12px; font-weight: 500; }
  .device-name { font-size: 13px; font-weight: 600; fill: var(--primary-text-color); }
  .device-value { font-size: 15px; font-weight: 600; fill: var(--primary-text-color); }
  .device-soc { font-size: 12px; font-weight: 600; fill: var(--secondary-text-color); }
  .pill-soc { font-size: 12px; font-weight: 600; }
  .device-soc[data-entity]:hover, .pill-soc[data-entity]:hover, .label-soc[data-entity]:hover { text-decoration: underline; }
  td .muted { color: var(--secondary-text-color); }
  table.devices { margin-top: 16px; }
  tbody.sinks-head th { padding-top: 18px; }
  .tag { cursor: pointer; }
  .tag-hit { fill: transparent; }
  .tag:hover .tag-hit, .tag:focus-visible .tag-hit { fill: var(--sc-face-3, rgba(127, 127, 127, 0.15)); }
  .tag:focus { outline: none; }
  .tag-sign { font-size: 17px; font-weight: 700; fill: var(--secondary-text-color); }
  .tag:hover .tag-sign, .tag:focus-visible .tag-sign { fill: var(--sc-line, var(--primary-text-color)); }
  .tag-editor { position: absolute; z-index: 3; display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 6px; max-width: 260px;
    background: var(--card-background-color, #fff); border: 1px solid var(--sc-line, var(--divider-color)); border-radius: 10px; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.18); }
  .tag-editor input { font: inherit; font-size: 14px; width: 16ch; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color, #ccc);
    background: var(--card-background-color, #fff); color: var(--primary-text-color); }
  .tag-editor button { font: inherit; font-size: 14px; width: 28px; height: 28px; border-radius: 14px; border: 1px solid var(--divider-color, #ccc);
    background: none; color: var(--primary-text-color); cursor: pointer; }
  .tag-editor button.ok { color: var(--sc-line, var(--primary-color)); border-color: var(--sc-line, var(--primary-color)); }
  .tag-error { flex-basis: 100%; font-size: 12px; color: var(--error-color, #c62828); }
  .tip { position: absolute; pointer-events: none; z-index: 2; background: var(--card-background-color, #fff); color: var(--primary-text-color); border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; padding: 6px 10px; font-size: 13px; line-height: 1.35; box-shadow: 0 2px 8px rgba(0,0,0,0.15); white-space: nowrap; }
  .tip b { font-weight: 600; }
  .tip .muted { color: var(--secondary-text-color); }
  table { width: 100%; border-collapse: collapse; font-size: 14px; color: var(--primary-text-color); }
  th, td { padding: 6px 4px; border-bottom: 1px solid var(--divider-color, #e0e0e0); text-align: left; }
  th { font-weight: 500; color: var(--secondary-text-color); }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .swatch { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: baseline; }
`;

// Outside a browser (the unit tests in Node) only the functions above are used.
const CardBase = typeof HTMLElement !== "undefined" ? HTMLElement : class {};

class SolarCubeEnergySankeyCard extends CardBase {
  setConfig(config) {
    this._config = { height: 340, ...(config || {}) };
    this._view = "chart";
  }

  /* The period an embedding card chose: the energy collection is no longer
   * followed. */
  set period(value) {
    this._external = true;
    this._stopWatching();
    if (value?.start) this._setPeriod(value.start, value.end);
  }

  /* Whether the card is the one shown (the Flow panel's Power view): only then
   * the power is asked for every 10 s. */
  set active(value) {
    this._active = value !== false;
    if (this._active) this._poll();
  }

  /* The power view's moment: a past Date (the Flow panel's slider), or null for
   * now, asked again every 10 s. */
  set at(value) {
    const next = value instanceof Date ? value : null;
    if ((next?.getTime() ?? null) === (this._at?.getTime() ?? null)) return;
    this._at = next;
    this._poll();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._connect();
    if (this._powerMode) {
      if (this._live || !(this._liveUnsupported || this._liveFailed)) {
        // The values come from the flow command (or will, without a flash of the
        // sensors' states first); redraw for the theme or language
        const signature = `${this._dark}|${hass.locale?.language || hass.language}`;
        if (signature !== this._themeSignature) {
          this._themeSignature = signature;
          this._scheduleRender();
        }
      } else {
        this._updatePower();
      }
      return;
    }
    // Home Assistant sets hass on every state change anywhere; the card only
    // changes with its data, the theme, the language or the entities it finds,
    // and redrawing on every update would drop a tooltip being read.
    const signature = `${this._dark}|${hass.locale?.language || hass.language}|${Object.keys(hass.states).length}`;
    if (signature !== this._signature) {
      const entitiesChanged = this._signature !== undefined
        && this._signature.split("|")[2] !== signature.split("|")[2];
      this._signature = signature;
      if (entitiesChanged && this._period) this._fetch();
      this._scheduleRender();
    }
  }

  connectedCallback() {
    if (this._hass) {
      // Home Assistant sets hass before the card is on the page; the power
      // view's first question could not go out then, it goes now
      if (this._connected && this._powerMode) this._poll();
      else this._connect();
    }
    if (!this._onVisible && typeof document !== "undefined") {
      this._onVisible = () => this._poll();
      document.addEventListener("visibilitychange", this._onVisible);
    }
    if (!this._resize && typeof ResizeObserver !== "undefined") {
      this._resize = new ResizeObserver(() => this._scheduleRender());
      this._resize.observe(this);
    }
  }

  disconnectedCallback() {
    this._stopWatching();
    window.clearTimeout(this._firstAnswerTimer);
    window.clearTimeout(this._pollTimer);
    this._pollTimer = undefined;
    if (this._onVisible) document.removeEventListener("visibilitychange", this._onVisible);
    this._onVisible = undefined;
    window.clearInterval(this._liveTimer);
    this._liveTimer = undefined;
    this._resize?.disconnect();
    this._resize = undefined;
    this._connected = false;
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  static getStubConfig() {
    return {};
  }

  get _t() {
    const lang = (this._hass?.locale?.language || this._hass?.language || "en").toLowerCase();
    return lang.startsWith("pl") ? TEXTS.pl : TEXTS.en;
  }

  get _powerMode() {
    return this._config?.mode === "power";
  }

  get _unit() {
    return this._powerMode ? "kW" : "kWh";
  }

  get _dark() {
    const themeDark = this._hass?.themes?.darkMode;
    if (typeof themeDark === "boolean") return themeDark;
    return Boolean(window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  }


  /* solar_cube_key -> entity id. */
  _entities() {
    const found = {};
    for (const [entityId, state] of Object.entries(this._hass.states)) {
      const key = state.attributes?.solar_cube_key;
      if (key && !(key in found)) found[key] = entityId;
    }
    // Without the attribute (integration versions before 0.5.0): the entity ids the
    // integration gives them, sensor.<key>
    const ids = {};
    for (const [field, key] of Object.entries(KEYS)) {
      ids[field] = found[key] || (this._hass.states[`sensor.${key}`] ? `sensor.${key}` : undefined);
    }
    return ids;
  }

  /* The energy collection the dashboard's date selector sets the period on. Home
   * Assistant keeps one per dashboard (_energy_<panel url>), or under the key the
   * selector was given (collection_key); _energy is the default one. */
  _collection() {
    const connection = this._hass?.connection;
    if (!connection) return null;
    const keys = [];
    if (this._config?.collection_key) keys.push(`_${this._config.collection_key}`);
    if (this._hass.panelUrl) keys.push(`_energy_${this._hass.panelUrl}`);
    keys.push("_energy");
    for (const key of keys) {
      const collection = connection[key];
      if (collection && typeof collection.subscribe === "function") return collection;
    }
    return null;
  }

  /* Follow the period of the energy collection: subscribed to it, and its start and
   * end compared every second (a selector sets them before the collection has
   * fetched anything, and the collection may only come after the card). Without a
   * collection: today, while still looking for one. */
  _connect() {
    if (this._connected || !this._hass) return;
    this._connected = true;
    this._connectedAt = Date.now();
    if (this._powerMode) {
      if (!this._liveUnsupported) {
        const cached = this._at ? null : readPowerCache();
        if (cached && Date.now() - cached.time < POWER_CACHE_MAX_AGE_MS && !this._state) {
          this._live = true;
          this._applyPower(cached.result);
        }
        window.clearTimeout(this._firstAnswerTimer);
        this._firstAnswerTimer = window.setTimeout(() => {
          if (!this._live) {
            this._liveFailed = true;
            this._updatePower();
          }
        }, POWER_FIRST_ANSWER_MS);
        this._poll();
      }
      return;
    }
    if (this._external) {
      // Back on the page: read the embedding card's period again, live if it is.
      const period = this._period;
      this._period = undefined;
      if (period) this._setPeriod(period.start, period.end);
      return;
    }
    this._watch();
    this._watchTimer = window.setInterval(() => this._watch(), WATCH_MS);
  }

  _stopWatching() {
    this._unsubscribe?.();
    this._unsubscribe = undefined;
    this._subscribed = undefined;
    window.clearInterval(this._watchTimer);
    this._watchTimer = undefined;
  }

  _watch() {
    if (!this._connected || this._external) return;
    const collection = this._collection();
    if (collection && collection !== this._subscribed) {
      this._unsubscribe?.();
      const unsubscribe = collection.subscribe((data) => {
        this._setPeriod(data?.start || collection.start, data?.end || collection.end);
      });
      this._unsubscribe = typeof unsubscribe === "function" ? unsubscribe : undefined;
      this._subscribed = collection;
    }
    if (collection?.start instanceof Date) {
      this._setPeriod(collection.start, collection.end instanceof Date ? collection.end : undefined);
    } else if (!this._period && Date.now() - this._connectedAt > COLLECTION_GRACE_MS) {
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      this._setPeriod(today, undefined, true);
    }
  }

  /* A new period: read its statistics. The same period again changes nothing, except
   * that a period found without a collection gives way to the collection's. */
  _setPeriod(start, end, fallback = false) {
    if (!start) return;
    const next = { start: new Date(start), end: end ? new Date(end) : undefined, fallback };
    const same = this._period
      && this._period.start.getTime() === next.start.getTime()
      && (this._period.end?.getTime() ?? null) === (next.end?.getTime() ?? null);
    if (same && (this._period.fallback === fallback || !fallback)) {
      this._period.fallback = this._period.fallback && fallback;
      return;
    }
    this._period = next;
    window.clearInterval(this._liveTimer);
    this._liveTimer = undefined;
    if (!this._period.end || this._period.end.getTime() > Date.now()) {
      this._liveTimer = window.setInterval(() => this._fetch(), LIVE_REFRESH_MS);
    }
    this._fetch();
  }

  /* Power mode: the flows from the power sensors now, redrawn when a value or the
   * theme or language changes. */
  /* The power sensors' entity ids, the chargers' power entities and whether the
   * grid meter measures the chargers. */
  _powerEntities() {
    const states = this._hass.states;
    const found = {};
    const chargers = {};
    for (const [entityId, state] of Object.entries(states)) {
      const attributes = state.attributes || {};
      if (attributes.solar_cube_charger && attributes.solar_cube_role === "power") chargers[attributes.solar_cube_charger] = entityId;
      else if (attributes.solar_cube_key && !(attributes.solar_cube_key in found)) found[attributes.solar_cube_key] = entityId;
    }
    const ids = {};
    for (const [field, key] of Object.entries(POWER_KEYS)) {
      ids[field] = found[key] || (states[`sensor.${key}`] ? `sensor.${key}` : undefined);
    }
    const chargerIds = Object.values(chargers).sort();
    ids.ev = chargerIds[0];
    // The batteries' state of charge, a history of its own
    ids.soc = found.ess_soc || (states["sensor.ess_soc"] ? "sensor.ess_soc" : undefined);
    const evLimit = found[KEYS.evLimit] ? states[found[KEYS.evLimit]] : undefined;
    return { ids, chargers, chargerIds, evInHome: evLimit?.attributes?.chargers_in_grid_meter !== false };
  }

  /* Power mode: the integration's flow command 10 s after each answer while the
   * card is shown and active, at now; without the command (an older integration)
   * the sensors' states, as they change. */
  async _poll() {
    if (!this._powerMode || this._liveUnsupported || !this._hass) return;
    if (this._active === false || !this.isConnected) return;
    if (!this._at && typeof document !== "undefined" && document.visibilityState === "hidden") return;
    // Only the answer to the latest question counts (the slider asks often)
    this._pollRequest = (this._pollRequest || 0) + 1;
    const request = this._pollRequest;
    // An answer that never comes (a dropped connection) does not stop the refresh
    window.clearTimeout(this._pollTimer);
    this._pollTimer = this._at ? undefined : window.setTimeout(() => this._poll(), 3 * POWER_POLL_MS);
    const message = { type: "solar_cube/flow_power" };
    if (this._at) message.time = this._at.toISOString();
    try {
      const result = await this._hass.callWS(message);
      if (request !== this._pollRequest) return;
      this._live = true;
      this._liveFailed = false;
      if (!message.time) writePowerCache(result);
      else if (result?.names) SHARED.names = result.names;
      this._applyPower(result);
      this._schedulePoll(true);
    } catch (err) {
      if (request !== this._pollRequest) return;
      this._liveFailed = true;
      if (err?.code === "unknown_command") this._liveUnsupported = true;
      // Without the command, or while it fails: the sensors' states
      this._live = false;
      this._signature = undefined;
      this._updatePower();
      this._schedulePoll(false);
    }
  }

  /* The next question 10 s from now, at now only (a past moment stays as it
   * is); the embedding card is told when, to count down to it (after a failed
   * one it is not: the sensors' states show meanwhile). */
  _schedulePoll(answered) {
    window.clearTimeout(this._pollTimer);
    this._pollTimer = undefined;
    const next = !this._at && !this._liveUnsupported && this.isConnected ? Date.now() + POWER_POLL_MS : null;
    if (next) this._pollTimer = window.setTimeout(() => this._poll(), POWER_POLL_MS);
    this.dispatchEvent(new CustomEvent(POWER_REFRESH_EVENT, { detail: { next: answered ? next : null, period: POWER_POLL_MS } }));
  }

  _applyPower(result) {
    const { ids, chargers, chargerIds, evInHome } = this._powerEntities();
    const totals = result?.totals || {};
    const number = (value) => (typeof value === "number" && Number.isFinite(value) ? value : Number.NaN);
    const watts = { pv: number(totals.pv), ess: number(totals.ess), grid: number(totals.grid), ev: number(totals.ev) };
    const devices = {};
    for (const [group, list] of Object.entries(result?.devices || {})) {
      devices[group] = (list || []).map((device) => ({ ...device, value: device.value / 1000 }));
    }
    const soc = typeof totals.soc === "number" && Number.isFinite(totals.soc) ? totals.soc : undefined;
    const signature = [this._dark, this._hass.locale?.language || this._hass.language, evInHome, soc === undefined ? "x" : Math.round(soc),
      ...["pv", "ess", "grid", "ev"].map((field) => (Number.isFinite(watts[field]) ? Math.round(watts[field] / 10) : "x")),
      ...Object.entries(devices).flatMap(([group, list]) => list.map((device) => `${group}:${device.id}:${Math.round(device.value * 100)}:${device.soc ?? ""}`))].join("|");
    if (signature === this._signature) return;
    this._signature = signature;
    if (!["pv", "ess", "grid"].some((field) => Number.isFinite(watts[field]))) {
      // A past moment without data (e.g. the device was offline)
      this._state = { status: "nodata" };
      this._scheduleRender();
      return;
    }
    this._state = {
      status: "ready",
      flows: sumBuckets([powerBucket(watts)], evInHome),
      withEv: chargerIds.length > 0 || (result?.components || []).some((component) => component.kind === "evcs"),
      ids,
      chargers,
      soc,
      devices: this._config.devices === true ? devices : undefined,
      components: result?.components,
    };
    this._scheduleRender();
  }

  _updatePower() {
    const states = this._hass.states;
    const { ids, chargers, chargerIds, evInHome } = this._powerEntities();
    const watts = {
      pv: toWatts(states[ids.pv]),
      ess: toWatts(states[ids.ess]),
      grid: toWatts(states[ids.grid]),
      ev: chargerIds.reduce((sum, id) => sum + (Number.isFinite(toWatts(states[id])) ? toWatts(states[id]) : 0), 0),
    };
    const missing = !ids.pv && !ids.ess && !ids.grid;
    const signature = [this._dark, this._hass.locale?.language || this._hass.language, missing, evInHome, chargerIds.length,
      ...["pv", "ess", "grid", "ev"].map((field) => (Number.isFinite(watts[field]) ? Math.round(watts[field] / 10) : "x"))].join("|");
    if (signature === this._signature) return;
    this._signature = signature;
    this._state = missing
      ? { status: "missing" }
      : { status: "ready", flows: sumBuckets([powerBucket(watts)], evInHome), withEv: chargerIds.length > 0, ids, chargers };
    this._scheduleRender();
  }

  async _fetch() {
    if (!this._hass || !this._period || this._powerMode) return;
    const ids = this._entities();
    const fields = ["pv", "batteryOut", "batteryIn", "gridIn", "gridOut", "home", "ev"];
    const statisticIds = fields.map((field) => ids[field]).filter(Boolean);
    if (!ids.home || statisticIds.length < 2) {
      this._state = { status: "missing" };
      this._scheduleRender();
      return;
    }
    const { start, end } = this._period;
    const stop = end || new Date();
    const days = (stop.getTime() - start.getTime()) / 86400000;
    this._request = (this._request || 0) + 1;
    const request = this._request;
    if (!this._state || this._state.status !== "ready") this._state = { status: "loading" };
    this._scheduleRender();
    try {
      // The devices' counters, beside the statistics; without them the groups only
      const devices = this._config.devices === true
        ? this._hass.callWS({ type: "solar_cube/flow_energy", start_time: start.toISOString(), end_time: stop.toISOString() })
          .then((result) => result, () => undefined)
        : Promise.resolve(undefined);
      const [statistics, deviceEnergy] = await Promise.all([this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: stop.toISOString(),
        statistic_ids: statisticIds,
        period: days > HOURLY_MAX_DAYS ? "day" : "hour",
        types: ["change"],
        units: { energy: "kWh" },
      }), devices]);
      if (request !== this._request) return;
      const limit = ids.evLimit ? this._hass.states[ids.evLimit] : undefined;
      const evInHome = limit?.attributes?.chargers_in_grid_meter !== false;
      const buckets = bucketsFromStatistics(statistics, {
        pv: ids.pv, batteryOut: ids.batteryOut, batteryIn: ids.batteryIn,
        gridIn: ids.gridIn, gridOut: ids.gridOut, ev: ids.ev,
      });
      if (deviceEnergy?.names) SHARED.names = deviceEnergy.names;
      this._state = {
        status: "ready", flows: sumBuckets(buckets, evInHome), withEv: Boolean(ids.ev), ids,
        devices: deviceEnergy?.devices, components: deviceEnergy?.components, chargers: this._powerEntities().chargers,
      };
    } catch (err) {
      if (request !== this._request) return;
      this._state = { status: "error", message: String(err?.message || err) };
    }
    this._scheduleRender();
  }

  _scheduleRender() {
    if (this._editing) {
      // A name being typed would be lost; drawn once the editor closes
      this._renderPending = true;
      return;
    }
    if (this._renderQueued) return;
    this._renderQueued = true;
    requestAnimationFrame(() => {
      this._renderQueued = false;
      this._render();
    });
  }

  _format(kwh) {
    const locale = this._hass?.locale?.language || undefined;
    const digits = kwh >= 1000 ? 0 : kwh >= 100 ? 1 : 2;
    return new Intl.NumberFormat(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(kwh);
  }

  /* A value with its unit: kWh, kW, or W below 1 kW in the power mode. */
  _quantity(value) {
    if (this._powerMode && value < 1) {
      const locale = this._hass?.locale?.language || undefined;
      return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(value * 1000)} W`;
    }
    return `${this._format(value)} ${this._unit}`;
  }

  /* A state of charge [%] as "SoC 65 %" (the locale's percent). */
  _soc(value) {
    const locale = this._hass?.locale?.language || undefined;
    return `SoC ${new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 }).format(value / 100)}`;
  }

  /* The batteries' state of charge beside a battery node (power view). */
  _nodeSoc(node, state) {
    return this._powerMode && node.id === "battery" && Number.isFinite(state?.soc) ? state.soc : undefined;
  }

  _percent(share) {
    const locale = this._hass?.locale?.language || undefined;
    return new Intl.NumberFormat(locale, { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(share);
  }

  _name(id) {
    // home_name: the house as named in Home Assistant (Settings > System >
    // General), not "Home"
    if (id === "home" && this._config?.home_name === true) {
      const own = String(this._hass?.config?.location_name || "").trim();
      if (own) return own;
    }
    return this._t[id];
  }

  /* The entity whose history a node opens. */
  _nodeEntity(node) {
    const ids = this._state?.ids || {};
    if (this._powerMode) {
      return { pv: ids.pv, battery: ids.ess, grid: ids.grid, home: ids.home, ev: ids.ev }[node.id];
    }
    if (node.id === "pv") return ids.pv;
    if (node.id === "home") return ids.home;
    if (node.id === "ev") return ids.ev;
    if (node.id === "battery") return node.side === "left" ? ids.batteryOut : ids.batteryIn;
    return node.side === "left" ? ids.gridIn : ids.gridOut;
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (this._editing) {
      // A name being typed would be lost; drawn once the editor closes
      this._renderPending = true;
      return;
    }
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._onClick(event));
      this.shadowRoot.addEventListener("keydown", (event) => {
        const tag = event.composedPath().find((element) => element.dataset?.tagKey);
        if (tag && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault();
          this._editTag(tag);
        }
      });
      this.shadowRoot.addEventListener("pointermove", (event) => this._onPointer(event));
      this.shadowRoot.addEventListener("pointerleave", () => {
        this._pointer = undefined;
        this._hideTip();
      });
    }
    const t = this._t;
    const embedded = this._config.embedded === true;
    const title = embedded ? "" : this._config.title ?? t.title;
    let body;
    const state = this._state || { status: "loading" };
    // A chart drawn before the card has a width (just put on the page, or
    // hidden) would be the narrow one without the devices: until then, loading
    // (the resize observer draws it once the card has one)
    const unsized = Boolean(this._resize) && state.status === "ready" && this._view !== "table"
      && !(this.clientWidth || this.getBoundingClientRect().width);
    if (state.status === "missing") body = `<div class="message">${escapeHtml(this._powerMode ? t.missingPower : t.missing)}</div>`;
    else if (state.status === "error") body = `<div class="message">${escapeHtml(t.error)}</div>`;
    else if (state.status === "nodata") body = `<div class="message">${escapeHtml(t.noData)}</div>`;
    else if (state.status !== "ready" || unsized) body = `<div class="message">${escapeHtml(t.loading)}</div>`;
    else body = this._view === "table" ? this._table(state) : this._chart(state);
    const toggle = state.status === "ready"
      ? `<button class="toggle" data-toggle="1">${escapeHtml(this._view === "table" ? t.chart : t.table)}</button>`
      : "";
    const head = `<div class="head">${title ? `<div class="title">${escapeHtml(title)}</div>` : ""}${toggle}</div>`;
    const inner = `${head}${body}<div class="tip" hidden></div>`;
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>${embedded
      ? `<div class="frame embedded">${inner}</div>`
      : `<ha-card class="frame">${inner}</ha-card>`}`;
    this._restoreHover();
  }

  _width() {
    const padding = this._config.embedded === true ? 0 : 32;
    return Math.max(300, Math.round(this.clientWidth || this.getBoundingClientRect?.().width || 480) - padding);
  }

  _layout(state) {
    const width = this._width();
    const height = Math.max(240, Number(this._config.height) || 340);
    const labelWidth = Math.min(150, Math.max(92, width * 0.27));
    const bar = 12;
    const box = {
      x0: labelWidth + 10,
      x1: width - labelWidth - 10 - bar,
      top: 6,
      bottom: height - 6,
      gap: 14,
      bar,
      minHeight: 2,
    };
    return { width, height, labelWidth, box, layout: layoutSankey(state.flows, state.withEv, box) };
  }

  /* Tooltips of the links and nodes drawn last, by index. */
  _linkTip(link, nodes) {
    const source = nodes.find((node) => node.side === "left" && node.id === link.source);
    const share = source && source.value > 0 ? link.value / source.value : 0;
    return `<b>${escapeHtml(this._name(link.source))} → ${escapeHtml(this._name(link.sink))}</b><br>
      ${escapeHtml(this._quantity(link.value))} <span class="muted">· ${escapeHtml(this._percent(share))} ${escapeHtml(this._t.ofSource)}</span>`;
  }

  _nodeTip(node) {
    const soc = this._nodeSoc(node, this._state);
    return `<b>${escapeHtml(this._name(node.id))}</b><br>${escapeHtml(this._quantity(node.value))} <span class="muted">· ${escapeHtml(this._percent(node.share))}${soc === undefined ? "" : ` · ${escapeHtml(this._soc(soc))}`}</span>`;
  }

  _chart(state) {
    if (this._config.devices === true && state.devices && this._width() >= DEVICES_MIN_WIDTH) {
      return this._chartDevices(state, this._width());
    }
    const { width, height, box, layout } = this._layout(state);
    if (!(layout.leftTotal > 0) && !(layout.rightTotal > 0)) {
      return `<div class="message">${escapeHtml(this._powerMode ? this._t.emptyPower : this._t.empty)}</div>`;
    }
    const opacity = this._dark ? 0.6 : 0.55;
    this._nodes = [...layout.left, ...layout.right];
    this._tips = {
      link: layout.links.map((link) => this._linkTip(link, this._nodes)),
      node: this._nodes.map((node) => this._nodeTip(node)),
    };
    const links = layout.links.map((link, index) => {
      const d = ribbon(box.x0 + box.bar, box.x1, link.from, link.to);
      return `<path class="link" data-link="${index}" d="${d}" fill="url(#sc-flow-${index})" fill-opacity="${opacity}" data-opacity="${opacity}"/>`;
    }).join("");
    const gradients = layout.links.map((link, index) => `<linearGradient id="sc-flow-${index}" gradientUnits="userSpaceOnUse" x1="${box.x0 + box.bar}" y1="0" x2="${box.x1}" y2="0">
        <stop offset="0" stop-color="${nodeColor("left", link.source)}"/><stop offset="1" stop-color="${nodeColor("right", link.sink)}"/></linearGradient>`).join("");
    const nodes = this._nodes.map((node, index) => {
      if (!(node.height > 0)) return "";
      const x = node.side === "left" ? box.x0 : box.x1;
      const entity = this._nodeEntity(node);
      return `<rect class="node" data-node="${index}"${entity ? ` data-entity="${escapeHtml(entity)}"` : ""} x="${x}" y="${node.y}" width="${box.bar}" height="${node.height}" rx="4" fill="${nodeColor(node.side, node.id)}"/>`;
    }).join("");
    const labels = this._labels(layout.left, "left", width, box) + this._labels(layout.right, "right", width, box);
    const t = this._t;
    const describe = (nodes) => nodes.map((node) => `${this._name(node.id)} ${this._quantity(node.value)}`).join(", ");
    return `<svg viewBox="0 0 ${width} ${height}" height="${height}" role="img" aria-label="${escapeHtml(t.summary(describe(layout.left), describe(layout.right)))}">
      <defs>${gradients}</defs><g>${links}</g><g>${nodes}</g><g>${labels}</g></svg>`;
  }

  /* The key a device's own name is kept under: its id, or rest:<side>:<node>. */
  static _nameKey(device) {
    return device.id === "rest" ? `rest:${device.side}:${device.group}` : device.id;
  }

  /* The chart with the devices: device columns outside, the groups inside. */
  _chartDevices(state, width) {
    const t = this._t;
    const all = [...(state.components || []), ...Object.values(state.devices).flat()];
    const panelName = deviceNames([...all, { id: "rest", kind: "rest" }], t.kinds);
    const own = SHARED.names || {};
    const name = (device) => own[SolarCubeEnergySankeyCard._nameKey(device)] || panelName(device);
    // The entity whose history a device opens: its power sensor (the integration
    // makes one per device), a charger's own, or for the rest its node's
    const sensors = {};
    const socSensors = {};
    for (const [entityId, stateObj] of Object.entries(this._hass.states)) {
      const id = stateObj.attributes?.solar_cube_flow_device;
      if (!id) continue;
      const target = stateObj.attributes.solar_cube_flow_quantity === "soc" ? socSensors : sensors;
      if (!(id in target)) target[id] = entityId;
    }
    const deviceEntity = (device) => {
      if (device.id === "rest") return this._nodeEntity({ id: device.group, side: device.side });
      if (device.kind === "evcs") return state.chargers?.[device.id] || sensors[device.id];
      return sensors[device.id];
    };
    const deviceSets = { left: {}, right: {} };
    for (const side of ["left", "right"]) {
      for (const [node, group] of Object.entries(DEVICE_GROUPS[side])) deviceSets[side][node] = state.devices[group];
    }
    const bar = 12;
    const pill = 26;
    const labelLine = 44;
    const labelWidth = Math.min(186, Math.max(128, width * 0.16 + 16));
    const c0 = labelWidth + 8;
    const c3 = width - labelWidth - 8 - bar;
    const c1 = Math.round(c0 + (c3 - c0) * 0.3);
    const c2 = Math.round(c0 + (c3 - c0) * 0.7) - bar;
    const keepZero = this._powerMode;
    // The groups in the configured height; taller device columns make the chart
    // taller, the groups centred in it
    const base = Number(this._config.height) || 340;
    const groups = layoutSankey(state.flows, state.withEv, { x0: c1, x1: c2, top: 6 + pill, bottom: base - 6, gap: 14 + pill, bar, minHeight: 2 });
    if (!(groups.leftTotal > 0) && !(groups.rightTotal > 0)) {
      return `<div class="message">${escapeHtml(this._powerMode ? t.emptyPower : t.empty)}</div>`;
    }
    // A battery's row has a third line, its state of charge (power view)
    const withSoc = (device) => this._powerMode && Number.isFinite(device.soc);
    const slot = (device) => (withSoc(device) ? labelLine + 14 : labelLine);
    const columns = layoutDevices(groups, deviceSets, { top: 6, bottom: base - 6, minHeight: 2 }, keepZero, slot);
    const height = Math.max(base, Math.ceil(columns.height) + 12);
    const lower = (height - base) / 2;
    if (lower > 0) {
      for (const node of [...groups.left, ...groups.right]) node.y += lower;
      for (const link of groups.links) {
        link.from = { ...link.from, y: link.from.y + lower };
        link.to = { ...link.to, y: link.to.y + lower };
      }
    }
    const devices = layoutDevices(groups, deviceSets, { top: 6, bottom: height - 6, minHeight: 2 }, keepZero, slot);
    const opacity = this._dark ? 0.6 : 0.55;
    const groupNodes = [...groups.left, ...groups.right];
    const deviceNodes = [...devices.left, ...devices.right];
    this._nodes = groupNodes;
    const groupName = (side, id) => this._name(id);
    const deviceTip = (device) => {
      const custom = own[SolarCubeEnergySankeyCard._nameKey(device)];
      const detail = [custom ? panelName(device) : "", device.id !== "rest" ? device.id : ""].filter(Boolean).join(" · ");
      return `<b>${escapeHtml(name(device))}</b>${detail ? ` <span class="muted">${escapeHtml(detail)}</span>` : ""}<br>
      ${escapeHtml(this._quantity(device.value))} <span class="muted">· ${escapeHtml(this._percent(device.share))} ${escapeHtml(t.ofGroup)} ${escapeHtml(groupName(device.side, device.group))}${Number.isFinite(device.soc) && this._powerMode ? ` · ${escapeHtml(this._soc(device.soc))}` : ""}</span>`;
    };
    this._tips = {
      link: [
        ...groups.links.map((link) => this._linkTip(link, groupNodes)),
        ...devices.links.map((link) => {
          const from = link.side === "left" ? name(link.device) : groupName("left", link.group);
          const to = link.side === "left" ? groupName("left", link.group) : name(link.device);
          return `<b>${escapeHtml(from)} → ${escapeHtml(to)}</b><br>${escapeHtml(this._quantity(link.value))} <span class="muted">· ${escapeHtml(this._percent(link.device.share))} ${escapeHtml(t.ofGroup)} ${escapeHtml(groupName(link.side, link.group))}</span>`;
        }),
      ],
      node: [...groupNodes.map((node) => this._nodeTip(node)), ...deviceNodes.map(deviceTip)],
    };
    const groupLinks = groups.links.map((link, index) => `<path class="link" data-link="${index}" d="${ribbon(c1 + bar, c2, link.from, link.to)}" fill="url(#sc-flow-${index})" fill-opacity="${opacity}" data-opacity="${opacity}"/>`).join("");
    const deviceLinks = devices.links.map((link, index) => {
      if (!(link.value > 0)) return "";
      const d = link.side === "left" ? ribbon(c0 + bar, c1, link.from, link.to) : ribbon(c2 + bar, c3, link.from, link.to);
      return `<path class="link" data-link="${groups.links.length + index}" d="${d}" fill="${nodeColor(link.side, link.group)}" fill-opacity="${opacity}" data-opacity="${opacity}"/>`;
    }).join("");
    const gradients = groups.links.map((link, index) => `<linearGradient id="sc-flow-${index}" gradientUnits="userSpaceOnUse" x1="${c1 + bar}" y1="0" x2="${c2}" y2="0">
        <stop offset="0" stop-color="${nodeColor("left", link.source)}"/><stop offset="1" stop-color="${nodeColor("right", link.sink)}"/></linearGradient>`).join("");
    const rect = (index, x, node, color, entity) => (node.height > 0
      ? `<rect class="node" data-node="${index}"${entity ? ` data-entity="${escapeHtml(entity)}"` : ""} x="${x}" y="${node.y}" width="${bar}" height="${node.height}" rx="${node.idle ? 3 : 4}" fill="${color}"${node.idle ? ' fill-opacity="0.45"' : ""}/>`
      : "");
    const nodes = groupNodes.map((node, index) => rect(index, node.side === "left" ? c1 : c2, node, nodeColor(node.side, node.id), this._nodeEntity(node))).join("")
      + deviceNodes.map((device, index) => rect(groupNodes.length + index, device.side === "left" ? c0 : c3, device,
        nodeColor(device.side, device.group), deviceEntity(device))).join("");
    // Group names and values: pills above the group bars
    const withDevices = new Set([...devices.left, ...devices.right].map((device) => `${device.side}:${device.group}`));
    const pills = groupNodes.map((node) => {
      if (!(node.value > 0) && !withDevices.has(`${node.side}:${node.id}`)) return "";
      // A long house name is cut, the value beside it stays whole
      const label = this._fit(this._name(node.id).toUpperCase(), "600 12px", PILL_NAME_MAX_PX);
      const soc = this._nodeSoc(node, state);
      const value = this._quantity(node.value);
      // The batteries' average state of charge beside their power, its own history
      const socText = soc === undefined ? "" : `· ${this._soc(soc)}`;
      const pillWidth = Math.ceil(this._textWidth(label, "600 12px") + 0.03 * 12 * label.length + this._textWidth(value, "500 12px")
        + (socText ? this._textWidth(socText, "600 12px") + 5 : 0)) + 26;
      const center = (node.side === "left" ? c1 : c2) + bar / 2;
      const x = Math.min(Math.max(0, center - pillWidth / 2), width - pillWidth);
      const top = node.y - pill + 2;
      const color = nodeColor(node.side, node.id);
      const entity = this._nodeEntity(node);
      return `<g class="label"${entity ? ` data-entity="${escapeHtml(entity)}"` : ""}${node.value > 0 ? "" : ' opacity="0.6"'}><title>${escapeHtml(t.history)}</title>
        <rect x="${x}" y="${top}" width="${pillWidth}" height="22" rx="11" fill="${color}"/>
        <text x="${x + pillWidth / 2}" y="${top + 15}" text-anchor="middle" fill="${textOn(color)}"><tspan class="pill-name">${escapeHtml(label)}</tspan><tspan class="pill-value" dx="6">${escapeHtml(value)}</tspan>${socText
          ? `<tspan class="pill-soc" dx="5"${state.ids?.soc ? ` data-entity="${escapeHtml(state.ids.soc)}"` : ""}>${escapeHtml(socText)}</tspan>`
          : ""}</text></g>`;
    }).join("");
    // Device names, values and shares in the outer columns, each beside its bar
    const deviceLabels = ["left", "right"].map((side) => {
      const list = devices[side];
      return list.map((device) => {
        const rowHeight = withSoc(device) ? labelLine + 14 : labelLine;
        const top = device.center - rowHeight / 2;
        const color = nodeColor(side, device.group);
        // "+" before the colour mark of a source and after that of a sink: the
        // user's own name for the device
        const x = side === "left" ? 25 : width - 25;
        const anchor = side === "left" ? "start" : "end";
        const accentX = side === "left" ? 16 : width - 20;
        const signX = side === "left" ? 0 : width - 16;
        const entity = deviceEntity(device);
        const key = SolarCubeEnergySankeyCard._nameKey(device);
        const tag = `<g class="tag" data-tag-key="${escapeHtml(key)}" data-tag-side="${side}" data-tag-default="${escapeHtml(panelName(device))}" role="button" tabindex="0" aria-label="${escapeHtml(t.rename)}: ${escapeHtml(name(device))}">
          <title>${escapeHtml(t.rename)}</title>
          <rect x="${signX}" y="${top + 4}" width="16" height="${rowHeight - 10}" rx="4" class="tag-hit"/>
          <text class="tag-sign" x="${signX + 8}" y="${top + rowHeight / 2 + 5}" text-anchor="middle">+</text></g>`;
        return `${tag}<g class="label"${entity ? ` data-entity="${escapeHtml(entity)}"` : ""}><title>${escapeHtml(t.history)}</title>
          <rect x="${accentX}" y="${top + 4}" width="4" height="${rowHeight - 10}" rx="2" fill="${color}"/>
          <text class="device-name" x="${x}" y="${top + 17}" text-anchor="${anchor}">${escapeHtml(this._fit(name(device), "600 13px", labelWidth - 30))}</text>
          <text x="${x}" y="${top + 36}" text-anchor="${anchor}"><tspan class="device-value">${escapeHtml(this._quantity(device.value))}</tspan><tspan class="label-share" dx="6">${escapeHtml(this._percent(device.share))}</tspan></text>
          ${withSoc(device) ? `<text class="device-soc" x="${x}" y="${top + 52}" text-anchor="${anchor}"${socSensors[device.id] ? ` data-entity="${escapeHtml(socSensors[device.id])}"` : ""}><title>${escapeHtml(t.history)}</title>${escapeHtml(this._soc(device.soc))}</text>` : ""}
        </g>`;
      }).join("");
    }).join("");
    const describe = (list) => list.map((node) => `${this._name(node.id)} ${this._quantity(node.value)}`).join(", ");
    return `<svg viewBox="0 0 ${width} ${height}" height="${height}" role="img" aria-label="${escapeHtml(t.summary(describe(groups.left), describe(groups.right)))}">
      <defs>${gradients}</defs><g>${deviceLinks}${groupLinks}</g><g>${nodes}</g><g>${pills}${deviceLabels}</g></svg>`;
  }

  _labels(nodes, side, width, box) {
    const lineHeight = 70;
    const pillHeight = 22;
    const wanted = nodes.map((node) => node.y + node.height / 2);
    const placed = spreadLabels(wanted, lineHeight, box.top, box.bottom);
    return nodes.map((node, index) => {
      const center = placed[index];
      const x = side === "left" ? 0 : width;
      const anchor = side === "left" ? "start" : "end";
      const name = this._fit(this._name(node.id).toUpperCase(), "600 13px", PILL_NAME_MAX_PX);
      const pillWidth = Math.ceil(this._textWidth(name, "600 13px") + 0.03 * 13 * name.length) + 18;
      const pillX = side === "left" ? 0 : width - pillWidth;
      const color = nodeColor(side, node.id);
      const entity = this._nodeEntity(node);
      const top = center - lineHeight / 2;
      const quantity = this._quantity(node.value);
      const split = quantity.lastIndexOf(" ");
      const number = quantity.slice(0, split);
      const unit = quantity.slice(split + 1);
      return `<g class="label"${entity ? ` data-entity="${escapeHtml(entity)}"` : ""} data-node-label="${side}:${node.id}">
        <title>${escapeHtml(this._t.history)}</title>
        <rect x="${pillX}" y="${top}" width="${pillWidth}" height="${pillHeight}" rx="${pillHeight / 2}" fill="${color}"/>
        <text class="label-name" x="${pillX + pillWidth / 2}" y="${top + 15.5}" text-anchor="middle" fill="${textOn(color)}">${escapeHtml(name)}</text>
        <text x="${x}" y="${top + 46}" text-anchor="${anchor}"><tspan class="label-value">${escapeHtml(number)}</tspan><tspan class="label-unit"> ${escapeHtml(unit)}</tspan></text>
        <text class="label-share" x="${x}" y="${top + 64}" text-anchor="${anchor}">${escapeHtml(this._percent(node.share))}${this._nodeSoc(node, this._state) === undefined ? "" : ` · <tspan class="label-soc"${this._state?.ids?.soc ? ` data-entity="${escapeHtml(this._state.ids.soc)}"` : ""}>${escapeHtml(this._soc(this._nodeSoc(node, this._state)))}</tspan>`}</text>
      </g>`;
    }).join("");
  }

  /* `text` cut with "…" to fit `max` px in `font`. */
  _fit(text, font, max) {
    if (this._textWidth(text, font) <= max) return text;
    let cut = text;
    while (cut.length > 1 && this._textWidth(`${cut}…`, font) > max) cut = cut.slice(0, -1);
    return `${cut.trimEnd()}…`;
  }

  /* The width of `text` in the card's font [px]. */
  _textWidth(text, font) {
    if (!this._canvas) this._canvas = document.createElement("canvas").getContext("2d");
    const family = getComputedStyle(this).fontFamily || "Roboto, sans-serif";
    this._canvas.font = `${font} ${family}`;
    return this._canvas.measureText(text).width;
  }

  _table(state) {
    const t = this._t;
    const layout = layoutSankey(state.flows, state.withEv, { top: 0, bottom: 100, gap: 0, minHeight: 0 });
    const swatch = (side, id) => `<span class="swatch" style="background:${nodeColor(side, id)}"></span>`;
    const rows = layout.links.map((link) => {
      const source = layout.left.find((node) => node.id === link.source);
      const share = source && source.value > 0 ? link.value / source.value : 0;
      return `<tr><td>${swatch("left", link.source)}${escapeHtml(this._name(link.source))}</td>
        <td>${swatch("right", link.sink)}${escapeHtml(this._name(link.sink))}</td>
        <td class="num">${escapeHtml(this._quantity(link.value))}</td>
        <td class="num">${escapeHtml(this._percent(share))}</td></tr>`;
    }).join("");
    let devices = "";
    if (state.devices) {
      const panelName = deviceNames([...(state.components || []), ...Object.values(state.devices).flat(), { id: "rest", kind: "rest" }], t.kinds);
      const name = (device) => (SHARED.names || {})[SolarCubeEnergySankeyCard._nameKey(device)] || panelName(device);
      const sideRows = (side) => (side === "left" ? layout.left : layout.right).flatMap((node) => {
        const list = composeDevices(node.value, state.devices[DEVICE_GROUPS[side][node.id]], 0.02, this._powerMode)
          .map((device) => ({ ...device, side, group: node.id }));
        return list.map((device) => `<tr><td>${swatch(side, node.id)}${escapeHtml(this._name(node.id))}</td>
          <td>${escapeHtml(name(device))}${this._powerMode && Number.isFinite(device.soc) ? ` <span class="muted">· ${escapeHtml(this._soc(device.soc))}</span>` : ""}</td>
          <td class="num">${escapeHtml(this._quantity(device.value))}</td>
          <td class="num">${escapeHtml(this._percent(node.value > 0 ? device.value / node.value : 0))}</td></tr>`);
      }).join("");
      // The sources' devices, then the sinks' under a header of their own; one
      // table, so the columns of both line up
      const header = (first, last) => `<tr><th scope="col">${escapeHtml(first)}</th><th scope="col">${escapeHtml(t.device)}</th>
          <th scope="col" class="num">${escapeHtml(this._powerMode ? t.power : t.energy)}</th><th scope="col" class="num">${escapeHtml(last)}</th></tr>`;
      const sections = [["left", t.sources, t.share], ["right", t.sinks, t.shareSink]]
        .map(([side, first, last]) => ({ rows: sideRows(side), head: header(first, last) }))
        .filter((section) => section.rows);
      if (sections.length) {
        devices = `<table class="devices">${sections.map((section, index) => (index === 0
          ? `<thead>${section.head}</thead><tbody>${section.rows}</tbody>`
          : `<tbody class="sinks-head">${section.head}</tbody><tbody>${section.rows}</tbody>`)).join("")}</table>`;
      }
    }
    return `<table><thead><tr><th>${escapeHtml(t.from)}</th><th>${escapeHtml(t.to)}</th>
      <th class="num">${escapeHtml(this._powerMode ? t.power : t.energy)}</th><th class="num">${escapeHtml(t.share)}</th></tr></thead>
      <tbody>${rows}</tbody></table>${devices}`;
  }

  _onClick(event) {
    const path = event.composedPath();
    const tag = path.find((element) => element.dataset?.tagKey);
    if (tag) {
      this._editTag(tag);
      return;
    }
    if (path.find((element) => element.dataset?.toggle)) {
      this._view = this._view === "table" ? "chart" : "table";
      this._render();
      return;
    }
    const target = path.find((element) => element.dataset?.entity);
    if (target) {
      this.dispatchEvent(new CustomEvent("hass-more-info", {
        detail: { entityId: target.dataset.entity },
        bubbles: true,
        composed: true,
      }));
    }
  }

  /* The user's own name for a device: a small form beside its "+". */
  _editTag(tag) {
    const frame = this.shadowRoot.querySelector(".frame");
    if (!frame || this._editing) return;
    const t = this._t;
    const key = tag.dataset.tagKey;
    const side = tag.dataset.tagSide;
    const current = (SHARED.names || {})[key] || "";
    this._hideTip();
    this._editing = true;
    const box = frame.getBoundingClientRect();
    const at = tag.getBoundingClientRect();
    const editor = document.createElement("form");
    editor.className = "tag-editor";
    editor.style.top = `${Math.max(0, at.top - box.top - 4)}px`;
    if (side === "left") editor.style.left = `${at.right - box.left + 4}px`;
    else editor.style.right = `${box.right - at.left + 4}px`;
    editor.innerHTML = `<input type="text" maxlength="${NAME_MAX_LENGTH}" value="${escapeHtml(current)}" placeholder="${escapeHtml(tag.dataset.tagDefault)}" aria-label="${escapeHtml(t.rename)}">
      <button type="submit" class="ok" title="${escapeHtml(t.renameSave)}" aria-label="${escapeHtml(t.renameSave)}">✓</button>
      <button type="button" class="cancel" title="${escapeHtml(t.renameCancel)}" aria-label="${escapeHtml(t.renameCancel)}">✕</button>
      <div class="tag-error" hidden></div>`;
    const input = editor.querySelector("input");
    const close = () => {
      editor.remove();
      this._editing = false;
      if (this._renderPending) {
        this._renderPending = false;
        this._render();
      }
    };
    editor.addEventListener("click", (event) => event.stopPropagation());
    editor.querySelector(".cancel").addEventListener("click", close);
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
    editor.addEventListener("submit", async (event) => {
      event.preventDefault();
      const error = editor.querySelector(".tag-error");
      try {
        const result = await this._hass.callWS({ type: "solar_cube/flow_names/set", key, name: input.value.slice(0, NAME_MAX_LENGTH) });
        SHARED.names = result?.names || {};
        if (SHARED.power?.result) writePowerCache({ ...SHARED.power.result, names: SHARED.names });
        this._renderPending = true;
        close();
      } catch (err) {
        error.textContent = err?.code === "unauthorized" ? t.renameAdmin : String(err?.message || err);
        error.hidden = false;
      }
    });
    frame.appendChild(editor);
    input.focus();
    input.select();
  }

  _onPointer(event) {
    this._pointer = { x: event.clientX, y: event.clientY };
    this._hover(event.composedPath(), event.clientX, event.clientY);
  }

  /* After a redraw (power mode, new values) the tooltip under the pointer again. */
  _restoreHover() {
    if (!this._pointer || !this.shadowRoot?.elementFromPoint) return;
    const path = [];
    for (let element = this.shadowRoot.elementFromPoint(this._pointer.x, this._pointer.y); element; element = element.parentElement) {
      path.push(element);
    }
    this._hover(path, this._pointer.x, this._pointer.y);
  }

  _hover(path, clientX, clientY) {
    const linkElement = path.find((element) => element.dataset?.link !== undefined);
    const nodeElement = path.find((element) => element.dataset?.node !== undefined);
    this.shadowRoot.querySelectorAll(".link").forEach((element) => {
      element.setAttribute("fill-opacity", element === linkElement ? "0.75" : element.dataset.opacity);
    });
    let html = null;
    if (linkElement) html = this._tips?.link?.[Number(linkElement.dataset.link)] || null;
    else if (nodeElement) html = this._tips?.node?.[Number(nodeElement.dataset.node)] || null;
    const tip = this.shadowRoot.querySelector(".tip");
    if (!tip) return;
    if (!html) {
      tip.hidden = true;
      return;
    }
    tip.innerHTML = html;
    tip.hidden = false;
    const card = this.shadowRoot.querySelector(".frame").getBoundingClientRect();
    const x = clientX - card.left;
    const y = clientY - card.top;
    const tipWidth = tip.offsetWidth;
    tip.style.left = `${Math.min(Math.max(8, x + 12), card.width - tipWidth - 8)}px`;
    tip.style.top = `${Math.max(8, y - tip.offsetHeight - 10)}px`;
  }

  _hideTip() {
    const tip = this.shadowRoot?.querySelector(".tip");
    if (tip) tip.hidden = true;
    this.shadowRoot?.querySelectorAll(".link").forEach((element) => {
      element.setAttribute("fill-opacity", element.dataset.opacity);
    });
  }
}

if (typeof customElements !== "undefined" && !customElements.get("solar-cube-energy-sankey-card")) {
  customElements.define("solar-cube-energy-sankey-card", SolarCubeEnergySankeyCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "solar-cube-energy-sankey-card",
    name: "Solar Cube energy flow",
    description: "Where the energy of the selected period came from and where it went (PV, battery, grid, house, EV chargers), as a Sankey diagram.",
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    splitBucket, sumBuckets, bucketsFromStatistics, powerBucket, toWatts, layoutSankey, spreadLabels, nodeColor, textOn,
    composeDevices, deviceNames, layoutDevices, KEYS, POWER_KEYS, PALETTE, DEVICE_GROUPS,
  };
}
