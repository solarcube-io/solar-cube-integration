/*
 * Solar Cube HVAC card.
 *
 * The top row of the Solar Cube EV card (grid connection, EMS, house load), with
 * the EMS showing the plan's heating advice, and below it the site's heat pumps
 * and air conditioners, three per row and as many rows as there are units, each
 * the size of the cards in the top row. It finds the units itself through the
 * attributes the Solar Cube integration puts on their entities (solar_cube_hvac /
 * solar_cube_role), and the site values through solar_cube_key, so renamed entity
 * ids do not matter and a unit added later shows up without editing the dashboard.
 *
 * The drawings, the top row and the colours are those of solar-cube-ev-card.js;
 * keep the two in step. Plain custom element, no build step and no third-party code.
 */

const TEXTS = {
  en: {
    unit: "Heat pump",
    noUnits: "No heat pumps or air conditioners found. The panel shows the OpenEMS units (a room temperature with a setpoint or an on/off switch) once they report.",
    room: "Room temperature",
    setpoint: "Setpoint",
    mode: "Mode",
    fan: "Fan",
    power: "Power",
    smart: "Solar Cube heating control",
    target: "target",
    on: "on",
    off: "off",
    advice: "advice",
    gridTitle: "Grid connection",
    home: "House load",
    fromPv: "PV",
    fromBattery: "Battery",
    fromGrid: "Grid",
    unitsNow: "incl. heat pumps",
    today: "Today",
    perPhase: "per phase",
    importing: "import",
    exporting: "export",
    limit: "Limit",
    ems: "EMS",
    noAdvice: "The plan has no heating advice for this site.",
    heatingAdvice: "Heating advice",
    schedule: "Heating plan",
    runNowUntil: "Recommended now, until",
    nextWindow: "Next recommended heating window",
    noWindow: "No recommended heating window in the next 24 h",
    now: "now",
    history: "Show the history",
    planHint: "Tap the bar for the times",
    unknownLevel: "no plan",
    // The levels 0..3 read like the SG Ready states of a heat pump.
    levels: ["blocked", "normal", "recommended", "forced"],
    levelNames: ["Blocked", "Normal", "Recommended", "Forced"],
    reasons: {
      pv_surplus: "PV surplus",
      cheap: "cheap energy",
      grid_limit: "grid connection limit",
      peak_price: "peak price",
      battery_would_cover: "the home battery would cover it",
      no_heating_demand: "no heating needed",
      comfort: "comfort",
      fallback_prices: "fallback prices",
      battery_export: "the battery exports to the grid",
      planned: "planned by the optimiser",
      battery_grid_charge: "the battery charges from the grid",
      min_off_time: "minimum off time",
      fast_charging: "fast charging style",
    },
  },
  pl: {
    unit: "Pompa ciepła",
    noUnits: "Nie znaleziono pomp ciepła ani klimatyzatorów. Panel pokaże urządzenia z OpenEMS (temperatura pokoju z nastawą lub włącznikiem), gdy zaczną przesyłać dane.",
    room: "Temperatura w pokoju",
    setpoint: "Temperatura zadana",
    mode: "Tryb",
    fan: "Wentylator",
    power: "Moc",
    smart: "Sterowanie grzaniem Solar Cube",
    target: "cel",
    on: "wł.",
    off: "wył.",
    advice: "rekomendacja",
    gridTitle: "Przyłącze",
    home: "Obciążenie domu",
    fromPv: "PV",
    fromBattery: "Bateria",
    fromGrid: "Sieć",
    unitsNow: "w tym pompy ciepła",
    today: "Dziś",
    perPhase: "na fazę",
    importing: "pobór",
    exporting: "oddawanie",
    limit: "Limit",
    ems: "EMS",
    noAdvice: "Plan nie zawiera rekomendacji grzania dla tej instalacji.",
    heatingAdvice: "Rekomendacja grzania",
    schedule: "Plan grzania",
    runNowUntil: "Zalecane teraz, do",
    nextWindow: "Następne zalecane okno grzania",
    noWindow: "Brak zalecanego okna grzania w ciągu 24 h",
    now: "teraz",
    history: "Pokaż historię",
    planHint: "Kliknij pasek, aby zobaczyć godziny",
    unknownLevel: "brak planu",
    // Poziomy 0..3 odpowiadają stanom SG Ready pompy ciepła.
    levels: ["blokada", "normalnie", "zalecane", "wymuszone"],
    levelNames: ["Blokada", "Normalnie", "Zalecane", "Wymuszone"],
    reasons: {
      pv_surplus: "nadwyżka PV",
      cheap: "tania energia",
      grid_limit: "limit przyłącza",
      peak_price: "wysoka cena",
      battery_would_cover: "pokryłaby to bateria domowa",
      no_heating_demand: "grzanie niepotrzebne",
      comfort: "komfort",
      fallback_prices: "ceny zastępcze",
      battery_export: "bateria oddaje do sieci",
      planned: "zaplanowane w optymalizacji",
      battery_grid_charge: "bateria ładuje się z sieci",
      min_off_time: "minimalna przerwa",
      fast_charging: "styl ładowania agresywny",
    },
  },
};

// A heat pump runs from this advice level (see load_advice.py).
const RECOMMENDED_LEVEL = 2;
const PHASE_KEYS = ["grid_active_power_l1", "grid_active_power_l2", "grid_active_power_l3"];
const NOMINAL_VOLTAGE = 230;
// Below this a flow is shown as standing still.
const FLOW_THRESHOLD_W = 30;
// Animations restart whenever the card re-renders; every one of them repeats
// within this period, so a delay taken from the clock keeps them running smoothly.
const ANIMATION_PERIOD_MS = 1600;
// The 0s and 1s running across the Solar Cube's front: one loop of the digits,
// its width in the scene's units and the time it takes to pass.
const BITS = "100110101110010100111010001101";
const BITS_WIDTH = 108;
const BITS_PERIOD_MS = 12800;
// The Solar Cube logo, measured from the brand artwork in units of the mark's
// height (554): a block with rounded left corners and the left half of a
// circle cut out of it, the right half of the circle beside it, then the name.
const LOGO_MARK =
  "M 300 0 H 55 A 55 55 0 0 0 0 55 V 499 A 55 55 0 0 0 55 554 H 300 Z M 300 55 A 222 222 0 0 0 300 499 Z " +
  "M 300 55 A 222 222 0 0 1 300 499 Z";
// The plan bar of the EMS card: 24 h from now (the sensor's "upcoming" reaches
// that far), marked at these hours.
const PLAN_HORIZON_H = 24;
const PLAN_TICKS_H = [0, 3, 6, 12, 24];
const HOUR_MS = 3600 * 1000;
// The card re-draws itself this often even without a state change.
const REFRESH_MS = 30 * 1000;
// The unit's state (sensor) -> the tone of its card and drawing.
const TONES = {
  heating: "heat",
  cooling: "cool",
  auto: "run",
  drying: "run",
  fan: "run",
  on: "run",
  no_connection: "error",
};

function num(stateObj) {
  if (!stateObj) return null;
  const value = Number(stateObj.state);
  return Number.isFinite(value) ? value : null;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

/* ---- Illustrations ------------------------------------------------------
 * Line art in one oblique projection (depth goes up and to the right), with
 * translucent faces. Colours
 * come from the --sc-* variables the card sets for the light or dark theme. */

const DEPTH = [10, -6];
const r1 = (value) => Math.round(value * 10) / 10;
const pts = (list) => list.map(([x, y]) => `${r1(x)},${r1(y)}`).join(" ");
const clamp01 = (value) => Math.max(0, Math.min(1, value));

/* A box seen from the front: front face, top face and right side face. */
function prism(x, y, w, h, cls = "", depth = 1) {
  const dx = DEPTH[0] * depth;
  const dy = DEPTH[1] * depth;
  const top = pts([[x, y], [x + dx, y + dy], [x + w + dx, y + dy], [x + w, y]]);
  const side = pts([[x + w, y], [x + w + dx, y + dy], [x + w + dx, y + h + dy], [x + w, y + h]]);
  return `<g class="prism ${cls}"><polygon class="face top" points="${top}"/><polygon class="face side" points="${side}"/><rect class="face front" x="${x}" y="${y}" width="${w}" height="${h}"/></g>`;
}


/* Moving dashes along a path; `reverse` runs them from its end to its start. */
function flow(d, cls, reverse = false) {
  return `<path class="flow ${cls}${reverse ? " reverse" : ""}" d="${d}"/>`;
}

/* A split air conditioner: the indoor unit high on the room's wall, the outdoor
 * unit on the ground outside, the refrigerant pipes through the wall between
 * them. While the unit runs, air streams from the indoor unit's louvre in the
 * colour of its tone (warm heating, cool cooling) and the outdoor fan turns
 * (not in fan-only mode, where the outdoor unit rests). The display on the
 * indoor unit shows the mode. */
function acScene(tone, mode) {
  const running = ["heat", "cool", "run"].includes(tone);
  const air = [
    "M 24 59 C 22 74, 27 90, 35 106",
    "M 44 59 C 44 76, 50 92, 60 108",
    "M 64 59 C 66 75, 74 90, 86 103",
    "M 84 59 C 87 70, 93 79, 100 85",
  ];
  const [cx, cy] = [170, 112];
  // Drawn around the display's centre.
  const glyphs = {
    heat: `<path class="glyph" d="M 0 -4.1 C 2.6 -2.1 3.2 -0.5 2.7 1.2 C 2.1 3.1 -2 3.1 -2.5 1.2 C -2.8 -0.2 -1.9 -1.2 -1.1 -1.9 C -1 -0.8 -0.5 -0.2 0.2 -0.2 C 0.6 -1.5 0.5 -2.8 0 -4.1 Z"/>`,
    cool: `<path class="glyph-line" d="M 0 -3.9 V 3.9 M -3.4 -1.9 L 3.4 1.9 M -3.4 1.9 L 3.4 -1.9"/>`,
    dry: `<path class="glyph" d="M 0 -4 C 2 -1.2 3 0.1 3 1.3 A 3 3 0 0 1 -3 1.3 C -3 0.1 -2 -1.2 0 -4 Z"/>`,
    fan_only: `<path class="glyph-line" d="M -4 -2.1 Q -2 -3.5 0 -2.1 T 4 -2.1 M -4 0.7 Q -2 -0.7 0 0.7 T 4 0.7 M -4 3.5 Q -2 2.1 0 3.5 T 4 3.5"/>`,
    auto: `<text class="glyph-text" x="0" y="2.7" text-anchor="middle">A</text>`,
    error: `<line class="glyph-line" x1="0" y1="-3.9" x2="0" y2="0.9"/><circle class="glyph" cx="0" cy="3.1" r="0.9"/>`,
  };
  const idle = `<path class="glyph-line" d="M -5.5 -1.5 H 5.5 M -5.5 1.9 H 2"/>`;
  const glyph = tone === "error" ? glyphs.error : running ? glyphs[mode] || glyphs.auto : idle;
  const blades = [0, 120, 240]
    .map((angle) => `<path class="blade" d="M 0 0 C 2.6 -3.2, 8.4 -4.5, 10.4 -0.9 C 8.2 1.5, 3.6 1.6, 0 0 Z" transform="translate(${cx} ${cy}) rotate(${angle})"/>`)
    .join("");
  const spinning = running && mode !== "fan_only";
  const fins = [193, 197, 201, 205, 209].map((x) => `M ${x} 98 V 125`).join(" ");
  return `<svg class="illu ac ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    ${prism(106, 26, 5, 104, "wall", 0.8)}
    <path class="pipe" d="M 102 45 H 118 V 108 H 150"/>
    <path class="pipe" d="M 102 49.5 H 114 V 112.5 H 150"/>
    ${prism(10, 30, 92, 24, "", 1.1)}
    <path class="edge" d="M 16 44 H 72 M 14 49 H 98"/>
    <path class="flap" d="${running ? "M 16 54 Q 56 61 96 54" : "M 16 54 Q 56 56 96 54"}"/>
    <circle class="led" cx="16" cy="37" r="1.5"/>
    <rect class="screen" x="78" y="33" width="18" height="9" rx="1.5"/>
    <g transform="translate(87 37.5)">${glyph}</g>
    ${running ? air.map((d) => `<path class="stream" d="${d}"/>${flow(d, "air")}`).join("") : ""}
    ${prism(153, 130, 8, 3, "base", 0.6)}${prism(204, 130, 8, 3, "base", 0.6)}
    ${prism(150, 92, 66, 38, "", 1.1)}
    <circle class="grille" cx="${cx}" cy="${cy}" r="14.5"/>
    <circle class="grille soft" cx="${cx}" cy="${cy}" r="10"/>
    <g class="fan${spinning ? " spin" : ""}"><circle class="fan-box" cx="${cx}" cy="${cy}" r="11"/>${blades}</g>
    <circle class="hub" cx="${cx}" cy="${cy}" r="2.2"/>
    <path class="edge" d="${fins}"/>
  </svg>`;
}

/* A lattice pylon whose three conductors (L1, L2, L3) leave to the right; each
 * carries moving dashes while its phase takes (or feeds) power. */
function pylonScene(phases) {
  const legs = "M 42 126 L 53 70 L 46 44 M 78 126 L 67 70 L 74 44";
  const bracing =
    "M 53 70 L 67 70 M 47.5 98 L 72.5 98 M 53 70 L 72.5 98 M 67 70 L 47.5 98 M 47.5 98 L 78 126 M 72.5 98 L 42 126 M 50.3 60 L 69.7 60";
  const truss = "M 16 38 L 104 38 M 22 44 L 98 44 M 16 38 L 22 44 M 104 38 L 98 44 " +
    [28, 40, 52, 64, 76, 88].map((x) => `M ${x - 6} 44 L ${x} 38 L ${x + 6} 44`).join(" ");
  const tips = [22, 60, 98];
  const wires = phases.map((phase, index) => {
    const x = tips[index];
    const endY = 66 + index * 7;
    const d = `M ${x} 54 Q ${r1((x + 150) / 2)} ${endY + 14} 152 ${endY}`;
    const moving = phase.watts !== null && Math.abs(phase.watts) >= FLOW_THRESHOLD_W;
    return `<path class="wire" d="${d}"/>${moving ? flow(d, `grid${phase.hot ? " hot" : ""}`, phase.watts < 0) : ""}`;
  });
  const insulators = tips
    .map((x) => `<line class="edge" x1="${x}" y1="44" x2="${x}" y2="54"/>` +
      [47, 49.6, 52.2].map((y) => `<ellipse class="disc-ins" cx="${x}" cy="${y}" rx="2.6" ry="0.9"/>`).join(""))
    .join("");
  return `<svg class="illu" viewBox="6 14 148 118" aria-hidden="true">
    <path class="far" d="${legs} ${bracing}" transform="translate(${DEPTH[0]} ${DEPTH[1]})"/>
    ${prism(38, 124, 9, 3, "base", 0.6)}${prism(74, 124, 9, 3, "base", 0.6)}
    <path class="frame" d="${legs}"/>
    <path class="edge" d="${bracing}"/>
    <path class="frame" d="M 54 38 L 60 26 L 66 38"/>
    <path class="edge" d="${truss}"/>
    ${insulators}
    ${wires.join("")}
  </svg>`;
}

/* The Solar Cube device, low and wide like the real one, with its logo on top
 * and a light strip along its base that shows the advice level now. Light
 * beams rise from the logo to the hologram panel above it, and 0s and 1s run
 * from right to left above the strip (the EMS analysing its data); both move
 * while there is advice to show. */
function solarCubeScene(level) {
  const logo = pts([[98.5, 21.3], [110.5, 21.3], [115.5, 18.3], [103.5, 18.3]]);
  const beam = (x) => `M 107 19.8 L ${x} 0`;
  const moving = level === null ? "" : [64, 150].map((x) => flow(beam(x), "beam")).join("");
  // Two copies side by side: when the first has passed, the second is where it started.
  const bits = [73, 73 + BITS_WIDTH]
    .map((x) => `<text x="${x}" y="45.8" textLength="${BITS_WIDTH}" lengthAdjust="spacing">${BITS}</text>`)
    .join("");
  return `<svg class="illu device-scene l${level ?? "x"}" viewBox="0 0 200 58" aria-hidden="true">
    <defs>
      <linearGradient id="sc-bits-fade">
        <stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="0.18" stop-color="#fff"/>
        <stop offset="0.82" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>
      </linearGradient>
      <mask id="sc-bits-window" maskUnits="userSpaceOnUse" x="73" y="39.5" width="54" height="7.5">
        <rect x="73" y="39.5" width="54" height="7.5" fill="url(#sc-bits-fade)"/>
      </mask>
    </defs>
    ${prism(68, 24, 64, 30, "", 1.4)}
    <polygon class="logo" points="${logo}"/>
    <g class="brand">
      <path d="${LOGO_MARK}" transform="translate(75.3 28.5) scale(0.01444)"/>
      <text x="85.6" y="34.7" textLength="39.1" lengthAdjust="spacingAndGlyphs">SOLAR CUBE</text>
    </g>
    <g mask="url(#sc-bits-window)"><g class="bits${level === null ? "" : " run"}">${bits}</g></g>
    <path class="beam" d="${[22, 64, 150, 192].map(beam).join(" ")}"/>
    ${moving}
    <rect class="led${level !== null && level >= RECOMMENDED_LEVEL ? " pulse" : ""}" x="73" y="48" width="54" height="2.4" rx="1.2"/>
  </svg>`;
}

/* A house with solar panels on its roof: the panels light up with the PV power
 * and the windows with the house load. */
function houseScene(loadShare, pvShare) {
  const [dx, dy] = [DEPTH[0] * 3, DEPTH[1] * 3];
  const apex = [52, 50];
  const eave = [80, 74];
  const roofPoint = (u, v) => [apex[0] + u * dx + v * (eave[0] - apex[0]), apex[1] + u * dy + v * (eave[1] - apex[1])];
  const panels = [];
  for (let col = 0; col < 3; col += 1) {
    for (let row = 0; row < 2; row += 1) {
      const u0 = 0.1 + col * 0.28;
      const v0 = 0.14 + row * 0.38;
      const corners = [roofPoint(u0, v0), roofPoint(u0 + 0.24, v0), roofPoint(u0 + 0.24, v0 + 0.32), roofPoint(u0, v0 + 0.32)];
      panels.push(`<polygon class="panel${pvShare > 0 ? " on" : ""}" points="${pts(corners)}"/>`);
    }
  }
  const sidePoint = (s, t) => [80 + s * dx, 74 + s * dy + t * 50];
  const sideWindow = (s0, s1) => `<polygon class="window" points="${pts([sidePoint(s0, 0.3), sidePoint(s1, 0.3), sidePoint(s1, 0.56), sidePoint(s0, 0.56)])}"/>`;
  const glow = r1(0.12 + 0.7 * clamp01(loadShare));
  const pvGlow = r1(0.25 + 0.6 * clamp01(pvShare));
  return `<svg class="illu house-scene" viewBox="6 14 128 118" aria-hidden="true" style="--sc-window:${glow};--sc-panel:${pvGlow}">
    <polygon class="face top" points="${pts([[24, 74], apex, [apex[0] + dx, apex[1] + dy], [24 + dx, 74 + dy]])}"/>
    <polygon class="face side" points="${pts([eave, [eave[0] + dx, eave[1] + dy], [eave[0] + dx, 124 + dy], [80, 124]])}"/>
    <polygon class="face top" points="${pts([apex, [apex[0] + dx, apex[1] + dy], [eave[0] + dx, eave[1] + dy], eave])}"/>
    ${panels.join("")}
    <polygon class="face front" points="${pts([[24, 124], [24, 74], apex, eave, [80, 124]])}"/>
    <rect class="window" x="30" y="84" width="12" height="12" rx="1"/>
    <rect class="window" x="62" y="84" width="12" height="12" rx="1"/>
    <rect class="door" x="46" y="100" width="12" height="24" rx="1"/>
    <circle class="window" cx="52" cy="64" r="4"/>
    ${sideWindow(0.18, 0.42)}${sideWindow(0.58, 0.82)}
  </svg>`;
}

class SolarCubeHvacCard extends HTMLElement {
  setConfig(config) {
    // max_devices: 0 (the default) shows every unit.
    this._config = { max_devices: 0, ...(config || {}) };
    this._discovered = null;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._scheduled) {
      this._scheduled = true;
      requestAnimationFrame(() => {
        this._scheduled = false;
        this._render();
      });
    }
  }

  connectedCallback() {
    // Times move on without a state change (the plan bar, the next window).
    this._timer = window.setInterval(() => this._render(), REFRESH_MS);
  }

  disconnectedCallback() {
    window.clearInterval(this._timer);
    this._timer = undefined;
  }

  getCardSize() {
    return 9;
  }

  getGridOptions() {
    return { columns: "full", rows: "auto" };
  }

  static getStubConfig() {
    return {};
  }

  get _t() {
    const lang = (this._hass?.locale?.language || this._hass?.language || "en").toLowerCase();
    return lang.startsWith("pl") ? TEXTS.pl : TEXTS.en;
  }

  get _dark() {
    const themeDark = this._hass?.themes?.darkMode;
    if (typeof themeDark === "boolean") return themeDark;
    return Boolean(window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  }

  /* Map of units and site keys to entity ids, refreshed when entities come or go. */
  _discover() {
    const states = this._hass.states;
    const count = Object.keys(states).length;
    const now = Date.now();
    if (this._discovered && this._discovered.count === count && now - this._discovered.at < 60000) {
      return this._discovered;
    }
    const units = {};
    const keys = {};
    for (const [entityId, stateObj] of Object.entries(states)) {
      const attrs = stateObj.attributes || {};
      if (attrs.solar_cube_hvac && attrs.solar_cube_role) {
        const unit = (units[attrs.solar_cube_hvac] ||= {
          id: attrs.solar_cube_hvac,
          number: attrs.solar_cube_hvac_number || 0,
          roles: {},
        });
        unit.roles[attrs.solar_cube_role] = entityId;
      } else if (attrs.solar_cube_key) {
        keys[attrs.solar_cube_key] = entityId;
      }
    }
    const max = Number(this._config.max_devices) || 0;
    const sorted = Object.values(units).sort((a, b) => a.number - b.number || a.id.localeCompare(b.id));
    this._discovered = { count, at: now, units: max > 0 ? sorted.slice(0, max) : sorted, keys };
    return this._discovered;
  }

  _state(entityId) {
    return entityId ? this._hass.states[entityId] : undefined;
  }

  _known(stateObj) {
    return Boolean(stateObj) && !["unknown", "unavailable"].includes(stateObj.state);
  }

  _format(stateObj) {
    if (!this._known(stateObj)) return "—";
    try {
      if (this._hass.formatEntityState) return this._hass.formatEntityState(stateObj);
    } catch (err) {
      /* fall through */
    }
    return stateObj.state;
  }

  _power(watts) {
    if (watts === null) return { value: "--", unit: "W" };
    const abs = Math.abs(watts);
    if (abs >= 1000) return { value: (watts / 1000).toFixed(2), unit: "kW" };
    return { value: Math.round(watts).toString(), unit: "W" };
  }

  _powerText(watts) {
    const power = this._power(watts);
    return `${power.value} ${power.unit}`;
  }

  _time(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "--:--";
    return date.toLocaleTimeString(this._hass?.locale?.language || undefined, { hour: "2-digit", minute: "2-digit" });
  }

  /* A temperature as the unit reports it: tenths for the room, whole degrees
   * for a whole-degree setpoint. */
  _degrees(value, whole = false) {
    if (value === null) return "--";
    return whole && Number.isInteger(value) ? value.toFixed(0) : value.toFixed(1);
  }

  /* Attributes that make an element open Home Assistant's dialog with the
   * history of its entity (none without an entity). */
  _historyAttrs(entityId) {
    return entityId ? ` data-entity="${escapeHtml(entityId)}" title="${escapeHtml(this._t.history)}"` : "";
  }

  /* A text that opens the history of its entity. */
  _historyLink(entityId, text) {
    if (!entityId) return escapeHtml(text);
    return `<span${this._historyAttrs(entityId)}>${escapeHtml(text)}</span>`;
  }

  _onClick(event) {
    const path = event.composedPath();
    // A value with an entity: Home Assistant's dialog with its history.
    const value = path.find((element) => element.dataset?.entity);
    if (value) {
      this.dispatchEvent(new CustomEvent("hass-more-info", {
        detail: { entityId: value.dataset.entity },
        bubbles: true,
        composed: true,
      }));
      return;
    }
    // Tapping a run of the plan bar selects it (again: deselects).
    const slot = path.find((element) => element.classList?.contains("slot") && element.dataset?.from);
    if (!slot) return;
    const run = {
      from: Number(slot.dataset.from),
      to: Number(slot.dataset.to),
      level: slot.dataset.level === "" ? null : Number(slot.dataset.level),
    };
    const same = this._selectedRun && this._selectedRun.from === run.from && this._selectedRun.to === run.to;
    this._selectedRun = same ? null : run;
    this._render();
  }

  /* The phase limit the grid phases are scaled to: the HVAC panel's own, or the
   * EV panel's (the same value). */
  _phaseLimitKey(keys) {
    return keys.grid_phase_limit || keys.ev_phase_limit;
  }

  /* One row of a small table: label, a bar for the share (none when unknown), value. */
  _meterRow(label, share, cls, value, entityId) {
    const meter = share === null
      ? "<span></span>"
      : `<span class="meter"><i class="${cls}" style="width:${r1(clamp01(share) * 100)}%"></i></span>`;
    const history = this._historyAttrs(entityId);
    return `<span class="row-name"${history}>${escapeHtml(label)}</span>${meter}<span class="row-value"${history}>${escapeHtml(value)}</span>`;
  }

  _gridCard(keys) {
    const t = this._t;
    const grid = num(this._state(keys.grid_active_power));
    // The direction is in words below the value.
    const gridText = this._power(grid === null ? null : Math.abs(grid));
    const limitKey = this._phaseLimitKey(keys);
    const limit = num(this._state(limitKey));
    const phases = PHASE_KEYS.map((key) => {
      const watts = num(this._state(keys[key]));
      const amps = watts === null ? null : Math.abs(watts) / NOMINAL_VOLTAGE;
      const share = amps === null || !limit ? null : clamp01(amps / limit);
      return { watts, amps, share, hot: share !== null && share > 0.9 };
    });
    const rows = phases
      .map((phase, index) => this._meterRow(`L${index + 1}`, phase.share, phase.hot ? "grid hot" : "grid",
        `${phase.amps === null ? "--" : phase.amps.toFixed(1)} A`, keys[PHASE_KEYS[index]]))
      .join("");
    const direction = grid === null || Math.abs(grid) < FLOW_THRESHOLD_W ? "" : grid > 0 ? t.importing : t.exporting;
    return `
      <section class="column site">
        <div class="top"><div class="name">${escapeHtml(t.gridTitle)}</div></div>
        <div class="site-body">
          <div class="site-art">${pylonScene(phases)}</div>
          <div class="site-data">
            <div class="big-power"${this._historyAttrs(keys.grid_active_power)}>${gridText.value}<span class="unit">${gridText.unit}</span></div>
            <div class="label">${escapeHtml(direction)}</div>
            <div class="rows">${rows}</div>
            <div class="label">${limit === null ? "" : this._historyLink(limitKey, `${t.limit} ${limit.toFixed(0)} A ${t.perPhase}`)}</div>
          </div>
        </div>
      </section>`;
  }

  /* The next recommended heating window (the advice at "recommended" or above)
   * from the plan's heating advice. */
  _window(advice) {
    const attrs = advice?.attributes || {};
    const now = Date.now();
    const runs = [];
    for (const run of attrs.upcoming || []) {
      if (!(Number.isInteger(run.level) && run.level >= RECOMMENDED_LEVEL)) continue;
      const last = runs[runs.length - 1];
      if (last && last.end === run.start) last.end = run.end;
      else runs.push({ start: run.start, end: run.end });
    }
    const run = runs.find((r) => Date.parse(r.end) > now);
    if (!run) return null;
    return { start: this._time(run.start), stop: this._time(run.end), running: Date.parse(run.start) <= now };
  }

  /* hems_agent's heating advice on a hologram panel above the Solar Cube: the
   * level now with its reasons and the next recommended window; below, the plan
   * for the next 24 hours. */
  _emsCard(keys) {
    const t = this._t;
    const advice = this._state(keys.heating_advice);
    const known = this._known(advice);
    const attrs = known ? advice.attributes || {} : {};
    const level = Number.isInteger(attrs.level) && t.levelNames[attrs.level] !== undefined ? attrs.level : null;
    const holo = (content) => `
      <div class="holo">
        <div class="holo-panel">
          <span class="holo-face top"></span><span class="holo-face side"></span>
          <div class="holo-head">${escapeHtml(t.heatingAdvice)}</div>
          ${content}
        </div>
        ${solarCubeScene(known ? level : null)}
      </div>`;
    if (!known) {
      return `
        <section class="column site">
          <div class="top"><div class="name">${escapeHtml(t.ems)}</div></div>
          ${holo(`<div class="label">${escapeHtml(t.noAdvice)}</div>`)}
        </section>`;
    }
    const reasonList = (attrs.reasons || []).map((key) => t.reasons[key] || key).join(", ");
    // Written as a sentence: the first reason starts with a capital letter.
    const reasons = reasonList.charAt(0).toUpperCase() + reasonList.slice(1);
    const heatWindow = this._window(advice);
    const windowText = heatWindow === null
      ? escapeHtml(t.noWindow)
      : heatWindow.running
        ? `${escapeHtml(t.runNowUntil)} <b>${escapeHtml(heatWindow.stop)}</b>`
        : `${escapeHtml(t.nextWindow)} <b>${escapeHtml(heatWindow.start)}–${escapeHtml(heatWindow.stop)}</b>`;
    return `
      <section class="column site">
        <div class="top"><div class="name">${escapeHtml(t.ems)}</div></div>
        ${holo(`
          <div class="advice-level l${level ?? "x"}"><i></i><span>${this._historyLink(keys.heating_advice, level === null ? t.unknownLevel : t.levelNames[level])}</span></div>
          ${reasons ? `<div class="label">${escapeHtml(reasons)}</div>` : ""}
          <div class="ems-window">${windowText}</div>`)}
        ${this._planBar(attrs.upcoming || [])}
      </section>`;
  }

  /* The plan's heating advice for the next 24 h as one bar: the runs of 15-minute
   * slots of one level side by side, coloured by the level. Tapping a run shows
   * its start, end and level below the bar. */
  _planBar(upcoming) {
    const t = this._t;
    const now = Date.now();
    const end = now + PLAN_HORIZON_H * HOUR_MS;
    const named = (value) => (Number.isInteger(value) && t.levels[value] !== undefined ? value : null);
    const runs = [];
    let cursor = now;
    const push = (from, to, value) => {
      if (to <= from) return;
      const last = runs[runs.length - 1];
      if (last && last.level === value && last.to === from) last.to = to;
      else runs.push({ from, to, level: value });
    };
    for (const run of upcoming) {
      const from = Math.max(Date.parse(run.start), now);
      const to = Math.min(Date.parse(run.end), end);
      if (!(to > from)) continue;
      push(cursor, from, null); // a gap in the plan
      push(from, to, named(run.level));
      cursor = Math.max(cursor, to);
    }
    push(cursor, end, null);
    const selected = this._selectedRun && this._selectedRun.to > now ? this._selectedRun : null;
    const segments = runs
      .map((run) => {
        const isSelected = selected && selected.from === run.from && selected.to === run.to;
        return `<span class="slot l${run.level ?? "x"}${isSelected ? " selected" : ""}" style="flex:${run.to - run.from}"`
          + ` data-from="${run.from}" data-to="${run.to}" data-level="${run.level ?? ""}"></span>`;
      })
      .join("");
    const ticks = PLAN_TICKS_H.map((hours) => {
      const position = (hours / PLAN_HORIZON_H) * 100;
      const edge = hours === 0 ? " first" : hours === PLAN_HORIZON_H ? " last" : "";
      return `<span class="tick${edge}" style="left:${position}%">${escapeHtml(hours === 0 ? t.now : `+${hours} h`)}</span>`;
    }).join("");
    const legend = t.levels.map((name, index) => `<span><i class="slot l${index}"></i>${escapeHtml(name)}</span>`).join("");
    const detail = selected
      ? `<b>${escapeHtml(this._time(Math.max(selected.from, now)))}–${escapeHtml(this._time(selected.to))}</b>`
        + ` · ${escapeHtml(selected.level === null ? t.unknownLevel : t.levels[selected.level])}`
      : `<span class="hint">${escapeHtml(t.planHint)}</span>`;
    return `
      <div class="ems-plan">
        <div class="ems-plan-head"><span class="label">${escapeHtml(t.schedule)}</span><span class="levels">${legend}</span></div>
        <div class="strip">${segments}</div>
        <div class="ticks">${ticks}</div>
        <div class="plan-detail">${detail}</div>
      </div>`;
  }

  /* The power of the units that report one; null when none does. */
  _unitsWatts(units) {
    const known = units.map((unit) => num(this._state(unit.roles.power))).filter((watts) => watts !== null);
    return known.length ? known.reduce((sum, watts) => sum + Math.max(0, watts), 0) : null;
  }

  /* The house load now, where it comes from (PV, battery, grid), the heat pumps'
   * share of it where they report their power, and today's energy. */
  _homeCard(keys, units) {
    const t = this._t;
    const home = num(this._state(keys.consumption_active_power));
    const homeText = this._power(home);
    const pv = Math.max(0, num(this._state(keys.pv_active_power)) || 0);
    const ess = Math.max(0, num(this._state(keys.ess_active_power)) || 0);
    const grid = Math.max(0, num(this._state(keys.grid_active_power)) || 0);
    const total = pv + ess + grid;
    // Where the load comes from: each source's share of the supply.
    const rows = [
      ["pv", t.fromPv, pv, keys.pv_active_power],
      ["battery", t.fromBattery, ess, keys.ess_active_power],
      ["grid", t.fromGrid, grid, keys.grid_active_power],
    ]
      .map(([cls, label, watts, entityId]) =>
        this._meterRow(label, total > 0 ? watts / total : 0, cls, this._powerText(watts), entityId))
      .join("");
    const unitsWatts = this._unitsWatts(units);
    const share = unitsWatts !== null && home > 0 ? ` (${Math.round(clamp01(unitsWatts / home) * 100)} %)` : "";
    const unitsText = unitsWatts > 0 ? `${t.unitsNow} ${this._powerText(unitsWatts)}${share}` : "";
    const today = num(this._state(keys.daily_consumption_energy));
    // Window light by the load (full at 10 kW), panel light by the PV power (full at 5 kW).
    const art = houseScene((home || 0) / 10000, pv >= FLOW_THRESHOLD_W ? pv / 5000 : 0);
    return `
      <section class="column site">
        <div class="top"><div class="name">${escapeHtml(t.home)}</div></div>
        <div class="site-body">
          <div class="site-art">${art}</div>
          <div class="site-data">
            <div class="big-power"${this._historyAttrs(keys.consumption_active_power)}>${homeText.value}<span class="unit">${homeText.unit}</span></div>
            <div class="label">${escapeHtml(unitsText)}</div>
            <div class="rows">${rows}</div>
            <div class="label">${this._historyLink(keys.daily_consumption_energy, `${t.today} ${today === null ? "--" : today.toFixed(1)} kWh`)}</div>
          </div>
        </div>
      </section>`;
  }

  /* One value of the unit's middle row: what it shows and what it is. */
  _cell(entityId, text, label) {
    return `<div${this._historyAttrs(entityId)}><div class="big">${escapeHtml(text)}</div><div class="label">${escapeHtml(label)}</div></div>`;
  }

  /* One heat pump or air conditioner: the drawing with the room temperature and
   * the setpoint over it, its state, mode, fan and power, and the Solar Cube
   * heating control with the advice that applies to it. */
  _unitCard(unit, advice) {
    const t = this._t;
    const r = unit.roles;
    const stateObj = this._state(r.state);
    const problem = this._state(r.problem)?.state === "on";
    const tone = problem ? "error" : TONES[stateObj?.state] || "off";
    const modeObj = this._state(r.mode);
    const mode = this._known(modeObj) ? modeObj.state : null;
    const room = num(this._state(r.room_temperature));
    const target = num(this._state(r.target_temperature));
    const cells = [
      r.mode ? this._cell(r.mode, this._format(modeObj), t.mode) : "",
      r.fan_speed ? this._cell(r.fan_speed, this._format(this._state(r.fan_speed)), t.fan) : "",
      r.power ? this._cell(r.power, this._powerText(num(this._state(r.power))), t.power) : "",
    ].filter(Boolean);
    const smart = this._state(r.smart_heating);
    const managed = this._known(smart) && smart.state !== "not_managed";
    const targetOn = smart?.attributes?.target_on;
    const extra = managed && typeof targetOn === "boolean"
      ? `${t.target} ${targetOn ? t.on : t.off}`
      : !managed && advice !== null
        ? `${t.advice} ${t.levels[advice]}`
        : "";
    const statusText = problem && stateObj?.state !== "no_connection"
      ? this._format(this._state(r.problem))
      : this._format(stateObj);
    return `
      <section class="column hvac">
        <div class="top"><div class="name">${escapeHtml(t.unit)} ${unit.number || ""}</div><div class="label">${escapeHtml(unit.id)}</div></div>
        <div class="art">
          <div class="art-box">
            ${acScene(tone, mode)}
            <div class="readout${tone === "off" ? "" : " active"}">
              <div class="big-power"${this._historyAttrs(r.room_temperature)}><ha-icon icon="mdi:home-thermometer-outline" title="${escapeHtml(t.room)}"></ha-icon>${this._degrees(room)}<span class="unit">°C</span></div>
              <div class="big-power"${this._historyAttrs(r.target_temperature)}><ha-icon icon="mdi:thermostat" title="${escapeHtml(t.setpoint)}"></ha-icon>${this._degrees(target, true)}<span class="unit">°C</span></div>
            </div>
          </div>
        </div>
        <div class="status ${tone}">${this._historyLink(problem && stateObj?.state !== "no_connection" ? r.problem : r.state, statusText)}</div>
        ${cells.length ? `<div class="row split">${cells.join("")}</div>` : ""}
        <div class="row smart"${this._historyAttrs(r.smart_heating)}>
          <ha-icon icon="mdi:brain"></ha-icon>
          <div><div class="value">${escapeHtml(this._format(smart))}${extra ? ` <span class="label">· ${escapeHtml(extra)}</span>` : ""}</div>
          <div class="label">${escapeHtml(t.smart)}</div></div>
        </div>
      </section>`;
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._onClick(event));
    }
    const { units, keys } = this._discover();
    // The advice now, for the units Solar Cube does not control.
    const adviceObj = this._state(keys.heating_advice);
    const level = this._known(adviceObj) ? adviceObj.attributes?.level : null;
    const advice = Number.isInteger(level) && this._t.levels[level] !== undefined ? level : null;
    // Top row: grid, EMS, house; the units below, three per row.
    const site = this._gridCard(keys) + this._emsCard(keys) + this._homeCard(keys, units);
    const columns = units.length
      ? units.map((unit) => this._unitCard(unit, advice)).join("")
      : `<section class="column empty wide">${escapeHtml(this._t.noUnits)}</section>`;
    const phase = -((Date.now() % ANIMATION_PERIOD_MS) / 1000);
    const bitsPhase = -((Date.now() % BITS_PERIOD_MS) / 1000);
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <ha-card class="${this._dark ? "dark" : "light"}" style="--sc-phase:${phase.toFixed(3)}s;--sc-bits-phase:${bitsPhase.toFixed(3)}s">
        <div class="columns">${site}${columns}</div>
      </ha-card>`;
  }
}

/* Colours per theme, checked for contrast against the tile background
 * (text 4.5:1, graphics 3:1): light #f8f8f8, dark #1f2526. */
const STYLE = `
  ha-card { display: block; padding: 12px; background: var(--ha-card-background, var(--card-background-color)); }
  ha-card.light {
    --sc-line: #0b6e88; --sc-soft: rgba(11, 110, 136, 0.38);
    --sc-face: rgba(11, 110, 136, 0.05); --sc-face-2: rgba(11, 110, 136, 0.11); --sc-face-3: rgba(11, 110, 136, 0.18);
    --sc-ok: #2e7d32; --sc-info: #1565c0; --sc-warn: #b45309; --sc-bad: #c62828; --sc-pv: #a87900; --sc-grid: #2f62c9; --sc-heat: #c2410c;
    --sc-tile: color-mix(in srgb, var(--primary-text-color, #212121) 3%, var(--card-background-color, #fff));
    --sc-border: rgba(11, 110, 136, 0.16); --sc-glow: none;
  }
  ha-card.dark {
    --sc-line: #5fd3ec; --sc-soft: rgba(95, 211, 236, 0.4);
    --sc-face: rgba(95, 211, 236, 0.06); --sc-face-2: rgba(95, 211, 236, 0.12); --sc-face-3: rgba(95, 211, 236, 0.2);
    --sc-ok: #5cc461; --sc-info: #5aa9f5; --sc-warn: #f5a524; --sc-bad: #ff6b5e; --sc-pv: #f2c94c; --sc-grid: #6c9cf0; --sc-heat: #ff8a5c;
    --sc-tile: color-mix(in srgb, #5fd3ec 5%, var(--card-background-color, #1c1c1c));
    --sc-border: rgba(95, 211, 236, 0.2); --sc-glow: drop-shadow(0 0 2.5px rgba(95, 211, 236, 0.45));
  }
  /* Every row as tall as the tallest card, so every card has the same size. */
  .columns { display: grid; gap: 12px; grid-template-columns: repeat(3, minmax(0, 1fr)); grid-auto-rows: 1fr; }
  @media (max-width: 900px) { .columns { grid-template-columns: 1fr; } }
  .wide { grid-column: 1 / -1; }
  .column {
    border-radius: 14px; padding: 14px; color: var(--primary-text-color); display: flex; flex-direction: column; gap: 10px;
    background: var(--secondary-background-color); background: var(--sc-tile); border: 1px solid var(--sc-border);
  }
  .dark .column { background-image: radial-gradient(120% 55% at 50% 0%, rgba(95, 211, 236, 0.07), transparent 70%); }
  .column.empty { color: var(--secondary-text-color); justify-content: center; text-align: center; min-height: 200px; }
  .top { display: flex; justify-content: space-between; align-items: flex-start; }
  .name { font-weight: 600; letter-spacing: 0.02em; }
  .row ha-icon { --mdc-icon-size: 18px; color: var(--sc-line); }
  .art { display: flex; justify-content: center; }
  /* The room temperature and the setpoint sit above the outdoor unit, over the
   * right part of the picture. */
  .art-box { position: relative; width: min(100%, 269px); aspect-ratio: 240 / 134; }
  .art-box svg { width: 100%; height: 100%; }
  .readout { position: absolute; left: 42%; right: 0; top: 2%; text-align: center; color: var(--secondary-text-color); }
  .readout.active { color: var(--primary-text-color); }
  .readout .big-power { line-height: 1.05; }
  [data-entity] { cursor: pointer; }
  [data-entity]:hover { text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 4px; }
  .status { text-align: center; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; font-size: 1.15em; }
  .row { border-top: 1px solid var(--divider-color); padding-top: 10px; display: flex; gap: 10px; align-items: center; }
  .row.split > div { flex: 1; text-align: center; }
  .row.split > div + div { border-left: 1px solid var(--divider-color); }
  .big { font-size: 1.25em; font-weight: 600; }
  .label { color: var(--secondary-text-color); font-size: 0.8em; }
  .value { font-weight: 600; }
  .site-body { display: flex; align-items: center; gap: 10px; flex: 1; }
  .site-art { flex: none; }
  .site-art svg { height: 138px; width: auto; }
  .site-data { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .big-power { font-size: 2em; font-weight: 300; line-height: 1.1; font-variant-numeric: tabular-nums; }
  .unit { color: var(--secondary-text-color); font-size: 0.6em; margin-left: 3px; }
  .rows { display: grid; grid-template-columns: auto minmax(30px, 1fr) auto; gap: 5px 8px; align-items: center; margin: 6px 0 2px;
    font-size: 0.85em; font-variant-numeric: tabular-nums; }
  .row-name { color: var(--secondary-text-color); }
  .row-value { text-align: right; font-weight: 600; }
  .meter { display: block; height: 6px; border-radius: 3px; background: var(--sc-face-3); overflow: hidden; }
  .meter i { display: block; height: 100%; border-radius: 3px; }
  .meter i.grid { background: var(--sc-grid); }
  .meter i.pv { background: var(--sc-pv); }
  .meter i.battery { background: var(--sc-ok); }
  .meter i.hot { background: var(--sc-bad); }
  .advice-level { display: flex; align-items: center; gap: 8px; font-size: 1.4em; font-weight: 300; line-height: 1.15; }
  .advice-level i { flex: none; width: 12px; height: 12px; border-radius: 50%; background: var(--sc-ok); }
  .advice-level.l0 i, .advice-level.lx i { background: var(--sc-face-3); border: 1px solid var(--sc-soft); }
  .advice-level.l1 i { opacity: 0.35; }
  .advice-level.l2 i { opacity: 0.7; }
  .ems-window { font-size: 0.85em; }
  .ems-window b { font-variant-numeric: tabular-nums; white-space: nowrap; }
  .ems-plan { border-top: 1px solid var(--divider-color); padding-top: 8px; display: flex; flex-direction: column; gap: 5px; }
  .ems-plan-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .levels { display: flex; gap: 8px; font-size: 0.75em; color: var(--secondary-text-color); }
  .levels span { display: inline-flex; align-items: center; gap: 3px; }
  .levels i { display: inline-block; width: 10px; height: 8px; border-radius: 2px; }
  .strip { display: flex; height: 14px; border-radius: 7px; overflow: hidden; border: 1px solid var(--sc-border); }
  .strip .slot { cursor: pointer; }
  .strip .slot.selected { box-shadow: inset 0 0 0 2px var(--primary-text-color); }
  .slot { background: var(--sc-ok); }
  .slot.l0 { background: var(--sc-face-3); }
  .slot.l1 { background: color-mix(in srgb, var(--sc-ok) 35%, transparent); }
  .slot.l2 { background: color-mix(in srgb, var(--sc-ok) 70%, transparent); }
  .slot.lx { background: transparent; }
  .ticks { position: relative; height: 1.2em; font-size: 0.72em; color: var(--secondary-text-color); }
  .tick { position: absolute; top: 0; transform: translateX(-50%); white-space: nowrap; }
  .tick.first { transform: none; }
  .tick.last { transform: translateX(-100%); }
  .plan-detail { font-size: 0.85em; min-height: 1.2em; }
  .plan-detail b { font-variant-numeric: tabular-nums; }
  .plan-detail .hint { color: var(--secondary-text-color); font-size: 0.9em; }

  .illu { display: block; overflow: visible; filter: var(--sc-glow); }
  .illu .face { fill: var(--sc-face); stroke: var(--sc-line); stroke-width: 1.1; stroke-linejoin: round; }
  .illu .face.side { fill: var(--sc-face-2); }
  .illu .face.top { fill: var(--sc-face-3); }
  .illu .edge { fill: none; stroke: var(--sc-line); stroke-width: 0.8; stroke-linecap: round; }
  .illu .frame { fill: none; stroke: var(--sc-line); stroke-width: 1.4; stroke-linejoin: round; stroke-linecap: round; }
  .illu .far { fill: none; stroke: var(--sc-soft); stroke-width: 0.7; }
  .illu .flow { fill: none; stroke-width: 2.2; stroke-linecap: round; stroke-dasharray: 2 6;
    animation: sc-flow 0.8s linear infinite; animation-delay: var(--sc-phase, 0s); }
  .illu .flow.reverse { animation-direction: reverse; }
  .illu .flow.grid { stroke: var(--sc-grid); stroke-width: 1.8; }
  .illu .flow.grid.hot { stroke: var(--sc-bad); }
  .illu .pulse { animation: sc-pulse 1.6s ease-in-out infinite; animation-delay: var(--sc-phase, 0s); }
  @keyframes sc-flow { to { stroke-dashoffset: -8; } }
  @keyframes sc-pulse { 50% { opacity: 0.45; } }
  @media (prefers-reduced-motion: reduce) { .illu .flow, .illu .pulse, .illu .bits { animation: none; } }


  .illu .wire { fill: none; stroke: var(--sc-soft); stroke-width: 1; }
  .illu .disc-ins { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.6; }

  /* The EMS hologram: a panel in the same projection as the scenes (its top and
   * side faces drawn by two strips with the depth's offset), the Solar Cube below. */
  .holo { --holo-dx: 10px; --holo-dy: 6px; flex: 1; display: flex; flex-direction: column; align-items: center;
    justify-content: flex-end; padding-top: var(--holo-dy); }
  .holo-panel { position: relative; align-self: stretch; margin-right: var(--holo-dx); padding: 8px 12px;
    display: flex; flex-direction: column; gap: 3px; border: 1px solid var(--sc-line); background: var(--sc-face); }
  .holo-head { font-size: 0.72em; letter-spacing: 0.08em; text-transform: uppercase; color: var(--secondary-text-color); }
  .holo-face { position: absolute; pointer-events: none; filter: var(--sc-glow);
    --holo-edge: linear-gradient(to bottom right, transparent calc(50% - 0.9px), var(--sc-line) 50%, transparent calc(50% + 0.9px)); }
  .holo-face.top { left: -1px; top: calc(-1px - var(--holo-dy)); width: calc(100% + 2px + var(--holo-dx)); height: var(--holo-dy);
    clip-path: polygon(0 100%, var(--holo-dx) 0, 100% 0, calc(100% - var(--holo-dx)) 100%);
    background: var(--holo-edge) left / var(--holo-dx) 100% no-repeat, var(--holo-edge) right / var(--holo-dx) 100% no-repeat,
      linear-gradient(var(--sc-line), var(--sc-line)) top / 100% 1px no-repeat, var(--sc-face-3); }
  .holo-face.side { right: calc(-1px - var(--holo-dx)); top: calc(-1px - var(--holo-dy)); width: var(--holo-dx);
    height: calc(100% + 2px + var(--holo-dy));
    clip-path: polygon(0 var(--holo-dy), 100% 0, 100% calc(100% - var(--holo-dy)), 0 100%);
    background: var(--holo-edge) top / 100% var(--holo-dy) no-repeat, var(--holo-edge) bottom / 100% var(--holo-dy) no-repeat,
      linear-gradient(var(--sc-line), var(--sc-line)) right / 1px 100% no-repeat, var(--sc-face-2); }
  .device-scene { width: min(100%, 250px); height: auto; }
  .device-scene .logo { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.8; }
  .device-scene .beam { fill: none; stroke: var(--sc-soft); stroke-width: 0.7; stroke-dasharray: 1.5 2.5; }
  .device-scene .flow.beam { stroke: var(--sc-line); stroke-width: 1.4; stroke-dasharray: 2 6; }
  .device-scene .brand path { fill: var(--sc-line); fill-rule: evenodd; }
  .device-scene .brand text { fill: var(--sc-line); font: 700 6.2px Arial, Helvetica, sans-serif; }
  .device-scene .bits { fill: var(--sc-line); opacity: 0.85; font: 500 6px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  .device-scene .bits.run { animation: sc-bits ${BITS_PERIOD_MS}ms linear infinite; animation-delay: var(--sc-bits-phase, 0s); }
  .device-scene.lx .bits { opacity: 0.4; }
  @keyframes sc-bits { to { transform: translateX(-${BITS_WIDTH}px); } }
  .device-scene .led { fill: var(--sc-soft); }
  .device-scene.l1 .led, .device-scene.l2 .led, .device-scene.l3 .led { fill: var(--sc-ok); }
  .device-scene.l1 .led { opacity: 0.35; }
  .device-scene.l2 .led { opacity: 0.7; }

  .house-scene .panel { fill: var(--sc-face-2); stroke: var(--sc-soft); stroke-width: 0.6; }
  .house-scene .panel.on { fill: var(--sc-pv); fill-opacity: var(--sc-panel); stroke: var(--sc-pv); }
  .house-scene .window { fill: var(--sc-line); fill-opacity: var(--sc-window); stroke: var(--sc-line); stroke-width: 0.8; }
  .house-scene .door { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.8; }
  /* The heat pumps (.hvac): the drawing a little smaller than the EV card's and
   * the gaps a little narrower, so a unit's card is no taller than those of the
   * top row. */
  .hvac .top .label { font-variant-numeric: tabular-nums; }
  .hvac .art-box { width: min(100%, 240px); }
  .hvac { gap: 8px; }
  .hvac .readout { left: 50%; }
  .hvac .readout .big-power { font-size: 1.8em; white-space: nowrap; }
  .hvac .readout ha-icon { --mdc-icon-size: 18px; color: var(--sc-line); margin-right: 3px; vertical-align: 0.15em; }
  .hvac .row.smart[data-entity]:hover { text-decoration: none; }
  .hvac .row.split > div { flex: 1 1 auto; min-width: 0; }
  .hvac .row.split .big { font-size: 1.1em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .status.heat { color: var(--sc-heat); }
  .status.cool { color: var(--sc-info); }
  .status.run { color: var(--sc-ok); }
  .status.error { color: var(--sc-bad); }
  .ac { --sc-state: var(--sc-soft); }
  .ac.heat { --sc-state: var(--sc-heat); }
  .ac.cool { --sc-state: var(--sc-info); }
  .ac.run { --sc-state: var(--sc-ok); }
  .ac.error { --sc-state: var(--sc-bad); }
  .ac .wall .face { stroke: var(--sc-soft); }
  .ac .stream { fill: none; stroke: var(--sc-state); stroke-opacity: 0.25; stroke-width: 1; }
  .ac .pipe { fill: none; stroke: var(--sc-line); stroke-width: 1.6; stroke-linejoin: round; }
  .ac .flap { fill: none; stroke: var(--sc-line); stroke-width: 1.4; stroke-linecap: round; }
  .ac .led { fill: var(--sc-state); }
  .ac.off .led { fill: none; stroke: var(--sc-soft); stroke-width: 0.8; }
  .ac .screen { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.8; }
  .ac .glyph { fill: var(--sc-state); }
  .ac .glyph-line { fill: none; stroke: var(--sc-state); stroke-width: 1.3; stroke-linecap: round; }
  .ac .glyph-text { fill: var(--sc-state); font: 700 7.5px Arial, Helvetica, sans-serif; }
  .ac.off .glyph-line { stroke: var(--sc-soft); }
  .illu .flow.air { stroke: var(--sc-state); stroke-width: 2; }
  .ac .grille { fill: var(--sc-face-2); stroke: var(--sc-line); stroke-width: 1.1; }
  .ac .grille.soft { fill: none; stroke: var(--sc-soft); stroke-width: 0.7; }
  .ac .fan-box { fill: none; stroke: none; }
  .ac .blade { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.8; stroke-linejoin: round; }
  .ac.heat .blade, .ac.cool .blade, .ac.run .blade { stroke: var(--sc-state); }
  .ac .hub { fill: var(--sc-line); }
  /* One turn per loop of ANIMATION_PERIOD_MS / 2, so the clock's phase fits. */
  .ac .spin { transform-box: fill-box; transform-origin: center; animation: sc-spin 0.8s linear infinite;
    animation-delay: var(--sc-phase, 0s); }
  @keyframes sc-spin { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .ac .spin { animation: none; } }
`;

if (!customElements.get("solar-cube-hvac-card")) {
  customElements.define("solar-cube-hvac-card", SolarCubeHvacCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "solar-cube-hvac-card",
    name: "Solar Cube HVAC",
    description: "Heat pumps and air conditioners found by the Solar Cube integration, with the grid connection, the EMS heating advice and the house load.",
  });
}
