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
 * Config `mode: power`: the power flowing now instead of a period's energy, from
 * the site's power sensors and the EV chargers' power, split the same way.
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
  .node, .label { cursor: pointer; }
  .label-name { font-size: 13px; font-weight: 600; letter-spacing: 0.03em; text-transform: uppercase; }
  .label-value { font-size: 20px; font-weight: 600; fill: var(--primary-text-color); }
  .label-unit { font-size: 13px; font-weight: 400; fill: var(--primary-text-color); }
  .label-share { font-size: 12px; fill: var(--secondary-text-color); }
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

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._connect();
    if (this._powerMode) {
      this._updatePower();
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
    if (this._hass) this._connect();
    if (!this._resize && typeof ResizeObserver !== "undefined") {
      this._resize = new ResizeObserver(() => this._scheduleRender());
      this._resize.observe(this);
    }
  }

  disconnectedCallback() {
    this._stopWatching();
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
    if (this._powerMode) return;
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
  _updatePower() {
    const states = this._hass.states;
    const found = {};
    const chargers = [];
    for (const [entityId, state] of Object.entries(states)) {
      const attributes = state.attributes || {};
      if (attributes.solar_cube_charger && attributes.solar_cube_role === "power") chargers.push(entityId);
      else if (attributes.solar_cube_key && !(attributes.solar_cube_key in found)) found[attributes.solar_cube_key] = entityId;
    }
    const ids = {};
    for (const [field, key] of Object.entries(POWER_KEYS)) {
      ids[field] = found[key] || (states[`sensor.${key}`] ? `sensor.${key}` : undefined);
    }
    chargers.sort();
    ids.ev = chargers[0];
    const evLimit = found[KEYS.evLimit] ? states[found[KEYS.evLimit]] : undefined;
    const evInHome = evLimit?.attributes?.chargers_in_grid_meter !== false;
    const watts = {
      pv: toWatts(states[ids.pv]),
      ess: toWatts(states[ids.ess]),
      grid: toWatts(states[ids.grid]),
      ev: chargers.reduce((sum, id) => sum + (Number.isFinite(toWatts(states[id])) ? toWatts(states[id]) : 0), 0),
    };
    const missing = !ids.pv && !ids.ess && !ids.grid;
    const signature = [this._dark, this._hass.locale?.language || this._hass.language, missing, evInHome, chargers.length,
      ...["pv", "ess", "grid", "ev"].map((field) => (Number.isFinite(watts[field]) ? Math.round(watts[field] / 10) : "x"))].join("|");
    if (signature === this._signature) return;
    this._signature = signature;
    this._state = missing
      ? { status: "missing" }
      : { status: "ready", flows: sumBuckets([powerBucket(watts)], evInHome), withEv: chargers.length > 0, ids };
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
      const statistics = await this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: stop.toISOString(),
        statistic_ids: statisticIds,
        period: days > HOURLY_MAX_DAYS ? "day" : "hour",
        types: ["change"],
        units: { energy: "kWh" },
      });
      if (request !== this._request) return;
      const limit = ids.evLimit ? this._hass.states[ids.evLimit] : undefined;
      const evInHome = limit?.attributes?.chargers_in_grid_meter !== false;
      const buckets = bucketsFromStatistics(statistics, {
        pv: ids.pv, batteryOut: ids.batteryOut, batteryIn: ids.batteryIn,
        gridIn: ids.gridIn, gridOut: ids.gridOut, ev: ids.ev,
      });
      this._state = { status: "ready", flows: sumBuckets(buckets, evInHome), withEv: Boolean(ids.ev), ids };
    } catch (err) {
      if (request !== this._request) return;
      this._state = { status: "error", message: String(err?.message || err) };
    }
    this._scheduleRender();
  }

  _scheduleRender() {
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

  _percent(share) {
    const locale = this._hass?.locale?.language || undefined;
    return new Intl.NumberFormat(locale, { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(share);
  }

  _name(id) {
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
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._onClick(event));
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
    if (state.status === "missing") body = `<div class="message">${escapeHtml(this._powerMode ? t.missingPower : t.missing)}</div>`;
    else if (state.status === "error") body = `<div class="message">${escapeHtml(t.error)}</div>`;
    else if (state.status !== "ready") body = `<div class="message">${escapeHtml(t.loading)}</div>`;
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

  _layout(state) {
    const padding = this._config.embedded === true ? 0 : 32;
    const width = Math.max(300, Math.round(this.clientWidth || this.getBoundingClientRect?.().width || 480) - padding);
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

  _chart(state) {
    const { width, height, box, layout } = this._layout(state);
    if (!(layout.leftTotal > 0) && !(layout.rightTotal > 0)) {
      return `<div class="message">${escapeHtml(this._powerMode ? this._t.emptyPower : this._t.empty)}</div>`;
    }
    const opacity = this._dark ? 0.6 : 0.55;
    this._links = layout.links;
    this._nodes = [...layout.left, ...layout.right];
    const links = layout.links.map((link, index) => {
      const x0 = box.x0 + box.bar;
      const x1 = box.x1;
      const xm = (x0 + x1) / 2;
      const a = link.from;
      const b = link.to;
      const d = `M${x0},${a.y} C${xm},${a.y} ${xm},${b.y} ${x1},${b.y} L${x1},${b.y + b.height} C${xm},${b.y + b.height} ${xm},${a.y + a.height} ${x0},${a.y + a.height} Z`;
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

  _labels(nodes, side, width, box) {
    const lineHeight = 70;
    const pillHeight = 22;
    const wanted = nodes.map((node) => node.y + node.height / 2);
    const placed = spreadLabels(wanted, lineHeight, box.top, box.bottom);
    return nodes.map((node, index) => {
      const center = placed[index];
      const x = side === "left" ? 0 : width;
      const anchor = side === "left" ? "start" : "end";
      const name = this._name(node.id).toUpperCase();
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
        <text class="label-share" x="${x}" y="${top + 64}" text-anchor="${anchor}">${escapeHtml(this._percent(node.share))}</text>
      </g>`;
    }).join("");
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
    return `<table><thead><tr><th>${escapeHtml(t.from)}</th><th>${escapeHtml(t.to)}</th>
      <th class="num">${escapeHtml(this._powerMode ? t.power : t.energy)}</th><th class="num">${escapeHtml(t.share)}</th></tr></thead>
      <tbody>${rows}</tbody></table>`;
  }

  _onClick(event) {
    const path = event.composedPath();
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
    if (linkElement) {
      const link = this._links?.[Number(linkElement.dataset.link)];
      const source = this._nodes?.find((node) => node.side === "left" && node.id === link?.source);
      if (link) {
        const share = source && source.value > 0 ? link.value / source.value : 0;
        html = `<b>${escapeHtml(this._name(link.source))} → ${escapeHtml(this._name(link.sink))}</b><br>
          ${escapeHtml(this._quantity(link.value))} <span class="muted">· ${escapeHtml(this._percent(share))} ${escapeHtml(this._t.ofSource)}</span>`;
      }
    } else if (nodeElement) {
      const node = this._nodes?.[Number(nodeElement.dataset.node)];
      if (node) {
        html = `<b>${escapeHtml(this._name(node.id))}</b><br>${escapeHtml(this._quantity(node.value))} <span class="muted">· ${escapeHtml(this._percent(node.share))}</span>`;
      }
    }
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
  module.exports = { splitBucket, sumBuckets, bucketsFromStatistics, powerBucket, toWatts, layoutSankey, spreadLabels, nodeColor, textOn, KEYS, POWER_KEYS, PALETTE };
}
