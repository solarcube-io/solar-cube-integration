/*
 * Solar Cube EV card.
 *
 * A fixed top row with the grid connection, the EMS advice and the house load, and
 * below it the site's EV chargers side by side (up to `max_chargers`, default 3).
 * It finds the chargers itself through the attributes the Solar Cube integration
 * puts on their entities (solar_cube_charger / solar_cube_role), and the site
 * values through solar_cube_key, so renamed entity ids do not matter and a
 * charger added later shows up without editing the dashboard.
 *
 * Plain custom element, no build step and no third-party code.
 */

const TEXTS = {
  en: {
    charger: "Charger",
    noChargers: "No EV chargers found. The panel shows the OpenEMS chargers (evcs0, evcs1, ...) once they report.",
    vehicleConnected: "Vehicle connected",
    sessionEnergy: "Energy added last session",
    mode: "Charge mode",
    smart: "Solar Cube smart charging",
    target: "target",
    start: "Charge start time",
    stop: "Charge stop time",
    now: "now",
    total: "Total",
    limit: "Limit",
    problem: "Problem",
    gridTitle: "Grid connection",
    home: "House load",
    fromPv: "PV",
    fromBattery: "Battery",
    fromGrid: "Grid",
    chargersNow: "incl. chargers",
    today: "Today",
    todayWithoutChargers: "Today, without the chargers",
    perPhase: "per phase",
    importing: "import",
    exporting: "export",
    ems: "EMS",
    noAdvice: "The plan has no EV charging advice for this site.",
    evAdvice: "EV charging advice",
    schedule: "Planned EV charging",
    chargeNowUntil: "Full power now, until",
    nextWindow: "Next full-power charging window",
    noWindow: "No full-power charging window in the next 24 h",
    soon: "soon",
    history: "Show the history",
    over24h: "over 24 h ago",
    perCharge: (total) => `at ~${total} kWh a charge`,
    sinceStart: "Energy since the charge started",
    planHint: "Tap the bar for the times",
    unknownLevel: "no plan",
    levels: ["no", "rather not", "rather yes", "yes"],
    reasons: {
      pv_surplus: "PV surplus",
      cheap: "cheap energy",
      grid_limit: "grid connection limit",
      peak_price: "peak price",
      battery_would_cover: "the home battery would cover it",
      // Bit 32 is "not needed"; the integration names it after the heat pump.
      no_heating_demand: "charging for this day in other hours",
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
    charger: "Ładowarka",
    noChargers: "Nie znaleziono ładowarek. Panel pokaże ładowarki z OpenEMS (evcs0, evcs1, ...), gdy zaczną przesyłać dane.",
    vehicleConnected: "Pojazd podłączony",
    sessionEnergy: "Energia ostatniej sesji",
    mode: "Tryb ładowania",
    smart: "Inteligentne ładowanie Solar Cube",
    target: "cel",
    start: "Start ładowania",
    stop: "Koniec ładowania",
    now: "teraz",
    total: "Łącznie",
    limit: "Limit",
    problem: "Problem",
    gridTitle: "Przyłącze",
    home: "Obciążenie domu",
    fromPv: "PV",
    fromBattery: "Bateria",
    fromGrid: "Sieć",
    chargersNow: "w tym ładowarki",
    today: "Dziś",
    todayWithoutChargers: "Dziś, bez ładowarek",
    perPhase: "na fazę",
    importing: "pobór",
    exporting: "oddawanie",
    ems: "EMS",
    noAdvice: "Plan nie zawiera rekomendacji ładowania EV dla tej instalacji.",
    evAdvice: "Rekomendacja ładowania EV",
    schedule: "Plan ładowania EV",
    chargeNowUntil: "Pełna moc teraz, do",
    nextWindow: "Następne okno ładowania z pełną mocą",
    noWindow: "Brak okna ładowania z pełną mocą w ciągu 24 h",
    soon: "wkrótce",
    history: "Pokaż historię",
    over24h: "ponad 24 h temu",
    perCharge: (total) => `przy ~${total} kWh na ładowanie`,
    sinceStart: "Energia od startu ładowania",
    planHint: "Kliknij pasek, aby zobaczyć godziny",
    unknownLevel: "brak planu",
    levels: ["nie", "raczej nie", "raczej tak", "tak"],
    reasons: {
      pv_surplus: "nadwyżka PV",
      cheap: "tania energia",
      grid_limit: "limit przyłącza",
      peak_price: "wysoka cena",
      battery_would_cover: "pokryłaby to bateria domowa",
      // Bit 32 to "niepotrzebne"; integracja nazywa go od pompy ciepła.
      no_heating_demand: "ładowanie w tej dobie w innych godzinach",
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

// A recommended charging run starts at this advice level (see load_advice.py).
const RECOMMENDED_LEVEL = 2;
// "Certainly yes": the charging the plan schedules, at full power. hems_agent sizes
// it to the car's typical daily energy less what the car plugged in has taken.
const FULL_POWER_LEVEL = 3;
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

/* An electric SUV seen from the side, nose to the left: a tall body with a
 * high waistline, a short hood, an upright tail, roof rails and large wheels
 * under thick arch trims. Its far side is offset by the depth so it matches the
 * boxes. The charge port is on the front wing, where the cable ends (113, 104). */
function carSvg() {
  const body =
    "M 98 117 L 96.5 104 Q 97 98 104 96.5 L 133 92.5 Q 142 81.5 151 76.5 L 203 75.5 Q 211 75.5 214 81 " +
    "L 219.5 97 Q 221.5 106 220.5 117 L 209.5 117 A 13.5 13.5 0 0 0 182.5 117 L 140.5 117 A 13.5 13.5 0 0 0 113.5 117 Z";
  const edges = [[96.5, 104], [151, 76.5], [203, 75.5], [220.5, 117]]
    .map(([x, y]) => `<line x1="${x}" y1="${y}" x2="${x + DEPTH[0]}" y2="${y + DEPTH[1]}"/>`)
    .join("");
  const wheel = (x) =>
    `<circle class="wheel" cx="${x}" cy="119.5" r="11"/><circle class="hub" cx="${x}" cy="119.5" r="4.2"/>`;
  return `<g class="car">
    <path class="far" d="${body}" transform="translate(${DEPTH[0]} ${DEPTH[1]})"/>
    <g class="edge">${edges}</g>
    <path class="shell" d="${body}"/>
    <path class="glass" d="M 136 92 Q 144 83 152 79 L 202 78.5 Q 207.5 79 210 84 L 212.5 92 Z"/>
    <path class="edge" d="M 175 78.8 L 175 114 M 198 78.6 L 201.5 92 M 99 103 L 218.5 102"/>
    <path class="edge" d="M 157 73.5 L 201 73 M 159 73.5 L 159 76.4 M 199 73 L 199 75.6"/>
    <path class="arch" d="M 111.5 117 A 15.5 15.5 0 0 1 142.5 117 M 180.5 117 A 15.5 15.5 0 0 1 211.5 117"/>
    <line class="lamp" x1="97.5" y1="100.5" x2="105" y2="98.5"/>
    <line class="lamp" x1="217.5" y1="88" x2="219.8" y2="96"/>
    ${wheel(127)}${wheel(196)}
  </g>`;
}

/* A charging station; a car on the bay when a vehicle is plugged
 * in, an empty marked bay otherwise. `tone` colours its light bar and socket. */
function chargerScene(tone, connected) {
  // The cable leaves the socket: to the car's charge port, or hanging down with the plug docked.
  const cable = connected ? "M 52 80 C 54 128, 100 130, 113 104" : "M 52 80 C 50 104, 66 118, 74 110";
  const glyphs = {
    charging: `<polygon class="glyph" points="53,31 45,41 50,41 48,48 56,37 51,37"/>`,
    error: `<line class="glyph-line" x1="51" y1="32" x2="51" y2="42"/><circle class="glyph" cx="51" cy="46" r="1.3"/>`,
  };
  const screen = glyphs[tone] ||
    `<line class="glyph-line" x1="45" y1="36" x2="57" y2="36"/><line class="glyph-line" x1="45" y1="41" x2="54" y2="41"/>`;
  const bay = connected
    ? carSvg()
    : `<polygon class="bay" points="${pts([[104, 138], [212, 138], [222, 128], [114, 128]])}"/>`;
  return `<svg class="illu scene ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    ${bay}
    ${prism(32, 122, 40, 4, "base")}
    ${prism(36, 22, 32, 100)}
    ${prism(32, 16, 40, 6, "cap")}
    <rect class="screen" x="41" y="28" width="22" height="23" rx="2"/>
    ${screen}
    <rect class="led${tone === "charging" ? " pulse" : ""}" x="41" y="55" width="22" height="2.6" rx="1.3"/>
    <circle class="socket" cx="52" cy="73" r="7"/>
    <circle class="pin" cx="49" cy="71" r="1.2"/><circle class="pin" cx="55" cy="71" r="1.2"/><circle class="pin" cx="52" cy="76" r="1.2"/>
    <line class="edge" x1="44" y1="104" x2="60" y2="104"/><line class="edge" x1="44" y1="108" x2="60" y2="108"/>
    <path class="cable" d="${cable}"/>
    ${tone === "charging" && connected ? flow(cable, "charge") : ""}
    ${connected ? `<circle class="plug" cx="113" cy="104" r="2.4"/>` : `<circle class="plug docked" cx="52" cy="73" r="4"/>`}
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

class SolarCubeEvCard extends HTMLElement {
  setConfig(config) {
    this._config = { max_chargers: 3, ...(config || {}) };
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
    // Times move on without a state change (the plan bar, the estimated ends).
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
    return { max_chargers: 3 };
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

  /* Map of chargers and site keys to entity ids, refreshed when entities come or go. */
  _discover() {
    const states = this._hass.states;
    const count = Object.keys(states).length;
    const now = Date.now();
    if (this._discovered && this._discovered.count === count && now - this._discovered.at < 60000) {
      return this._discovered;
    }
    const chargers = {};
    const keys = {};
    for (const [entityId, stateObj] of Object.entries(states)) {
      const attrs = stateObj.attributes || {};
      if (attrs.solar_cube_charger && attrs.solar_cube_role) {
        const charger = (chargers[attrs.solar_cube_charger] ||= {
          id: attrs.solar_cube_charger,
          number: attrs.solar_cube_charger_number || 0,
          roles: {},
        });
        charger.roles[attrs.solar_cube_role] = entityId;
      } else if (attrs.solar_cube_key) {
        keys[attrs.solar_cube_key] = entityId;
      }
    }
    const list = Object.values(chargers)
      .sort((a, b) => a.number - b.number)
      .slice(0, Math.max(1, Number(this._config.max_chargers) || 3));
    this._discovered = { count, at: now, chargers: list, keys };
    return this._discovered;
  }

  _state(entityId) {
    return entityId ? this._hass.states[entityId] : undefined;
  }

  _format(stateObj) {
    if (!stateObj || ["unknown", "unavailable"].includes(stateObj.state)) return "—";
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

  /* The next full-power charging window from the plan's EV advice. */
  _window(keys) {
    const advice = this._state(keys.ev_charge_advice);
    const attrs = advice?.attributes || {};
    const now = Date.now();
    const run = (attrs.upcoming || []).find((r) => r.level === FULL_POWER_LEVEL && Date.parse(r.end) > now);
    if (!run) return { start: "--:--", stop: "--:--", running: false };
    const running = Date.parse(run.start) <= now;
    // A window in progress began when the plan's level did (older integrations do
    // not say: "now").
    const since = running && attrs.level === FULL_POWER_LEVEL ? attrs.level_since : null;
    return {
      start: running ? (since ? this._time(since) : this._t.now) : this._time(run.start),
      stop: this._time(run.end),
      running,
    };
  }

  _chargerTone(statusObj, problemObj) {
    if (problemObj?.state === "on" || statusObj?.state === "error") return "error";
    if (statusObj?.state === "charging") return "charging";
    if (["ready", "limit_reached", "rejected"].includes(statusObj?.state)) return "connected";
    return "idle";
  }

  /* Start and estimated end of the charge in progress: the start is when the
   * charger last rose from below the minimum power (or zero), the end the energy
   * of one charge less what it has taken since, at the current power. */
  _sessionTimes(powerObj, plugged, chargeKwh) {
    const t = this._t;
    const attrs = powerObj?.attributes || {};
    if (!plugged || attrs.charged_kwh === null || attrs.charged_kwh === undefined) {
      return { start: "—", stop: "—", note: "" };
    }
    const start = attrs.charging_since ? this._time(attrs.charging_since) : t.over24h;
    const end = attrs.estimated_end ? Date.parse(attrs.estimated_end) : null;
    const stop = end === null ? "—" : end <= Date.now() + 60000 ? t.soon : `≈ ${this._time(end)}`;
    const note = Number.isFinite(chargeKwh) && chargeKwh > 0 ? t.perCharge(Math.round(chargeKwh)) : "";
    return { start, stop, note };
  }

  _chargerColumn(charger, keys) {
    const t = this._t;
    const r = charger.roles;
    const status = this._state(r.status);
    const current = num(this._state(r.current));
    const watts = num(this._state(r.power));
    const power = this._power(watts);
    const connected = this._state(r.vehicle_connected);
    const problem = this._state(r.problem);
    // While charging, the energy since the charge started (from the power
    // history); the charger's own session counter otherwise.
    const charged = Number(this._state(r.power)?.attributes?.charged_kwh);
    const charging = this._state(r.power)?.attributes?.charged_kwh != null && Number.isFinite(charged);
    const session = charging ? charged : num(this._state(r.session_energy));
    const total = num(this._state(r.total_energy));
    const limit = this._powerText(num(this._state(r.charge_power_limit)));
    const mode = this._state(r.charge_mode);
    const smart = this._state(r.smart_charging);
    const target = smart?.attributes?.charge_power_target;
    const tone = this._chargerTone(status, problem);
    const plugged = connected ? connected.state === "on" : tone !== "idle";
    // The status already says "no vehicle"; the line below only adds a plugged-in vehicle.
    const connectedText = connected?.state === "on" && status?.state !== "ready" ? t.vehicleConnected : "";
    const managed = smart && smart.state !== "not_managed";
    const chargeKwh = Number(this._state(keys.ev_phase_limit)?.attributes?.charge_energy_kwh);
    const times = this._sessionTimes(this._state(r.power), plugged, chargeKwh);
    const targetText = target !== null && target !== undefined && managed
      ? ` <span class="label">· ${escapeHtml(t.target)} ${escapeHtml(this._powerText(Number(target)))}</span>`
      : "";
    return `
      <section class="column">
        <div class="top"><div class="name">${escapeHtml(t.charger)} ${charger.number}</div></div>
        <div class="art">
          <div class="art-box">
            ${chargerScene(tone, plugged)}
            <div class="readout${watts ? " active" : ""}">
              <div class="big-power"${this._historyAttrs(r.power)}>${power.value}<span class="unit">${power.unit}</span></div>
              <div class="big-power"${this._historyAttrs(r.current)}>${current === null ? "--" : current.toFixed(1)}<span class="unit">A</span></div>
            </div>
          </div>
        </div>
        <div class="status ${tone}">${this._historyLink(r.status, this._format(status))}</div>
        <div class="sub">${[
          connectedText ? this._historyLink(r.vehicle_connected, connectedText) : "",
          problem?.state === "on" ? `<span class="bad">${escapeHtml(t.problem)}</span>` : "",
        ].filter(Boolean).join(" · ")}</div>
        <div class="row split">
          <div><div class="big">${session === null ? "--" : session.toFixed(charging ? 1 : 2)} kWh</div><div class="label">${escapeHtml(charging ? t.sinceStart : t.sessionEnergy)}</div></div>
          <div><div class="big">${escapeHtml(this._format(mode))}</div><div class="label">${escapeHtml(t.mode)}</div></div>
        </div>
        <div class="row smart">
          <ha-icon icon="mdi:brain"></ha-icon>
          <div><div class="value">${escapeHtml(this._format(smart))}${targetText}</div>
          <div class="label">${escapeHtml(t.smart)}</div></div>
        </div>
        <div class="row time"><ha-icon icon="mdi:timer-play-outline"></ha-icon><span>${escapeHtml(t.start)}</span><span class="clock">${escapeHtml(times.start)}</span></div>
        <div class="row time"><ha-icon icon="mdi:timer-stop-outline"></ha-icon><span>${escapeHtml(t.stop)}${times.note ? `<span class="label time-note">${escapeHtml(times.note)}</span>` : ""}</span><span class="clock">${escapeHtml(times.stop)}</span></div>
        <div class="foot">${escapeHtml(t.total)} ${total === null ? "--" : total.toFixed(1)} kWh · ${escapeHtml(t.limit)} ${escapeHtml(limit)}</div>
      </section>`;
  }

  /* One row of a small table: label, a bar for the share (none when unknown), value. */
  _meterRow(label, share, cls, value, entityId) {
    const meter = share === null
      ? "<span></span>"
      : `<span class="meter"><i class="${cls}" style="width:${r1(clamp01(share) * 100)}%"></i></span>`;
    const history = this._historyAttrs(entityId);
    return `<span class="row-name"${history}>${escapeHtml(label)}</span>${meter}<span class="row-value"${history}>${escapeHtml(value)}</span>`;
  }

  _gridCard(keys, site) {
    const t = this._t;
    const grid = site.grid;
    // The direction is in words below the value.
    const gridText = this._power(grid === null ? null : Math.abs(grid));
    const limit = num(this._state(keys.ev_phase_limit));
    const phases = site.phases.map((watts) => {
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
            ${site.outside && site.evWatts > 0
              ? `<div class="label">${escapeHtml(t.chargersNow)} ${escapeHtml(this._powerText(site.evWatts))}</div>`
              : ""}
            <div class="rows">${rows}</div>
            <div class="label">${limit === null ? "" : this._historyLink(keys.ev_phase_limit, `${t.limit} ${limit.toFixed(0)} A ${t.perPhase}`)}</div>
          </div>
        </div>
      </section>`;
  }

  /* Grid power, grid phases and house load at the grid connection. Where the grid
   * meter does not measure the chargers (integration option, by default from the
   * Solar Cube profile), their power is added to all three. */
  _site(keys, chargers) {
    const evPhases = [0, 0, 0];
    let evWatts = 0;
    for (const charger of chargers) {
      const power = this._state(charger.roles.power);
      const watts = num(power);
      if (!watts) continue;
      evWatts += watts;
      const amps = [1, 2, 3].map((phase) => Number(power.attributes?.[`current_l${phase}`]));
      const perPhase = amps.every(Number.isFinite) && amps.some((value) => value > 0);
      amps.forEach((value, index) => {
        evPhases[index] += perPhase ? value * NOMINAL_VOLTAGE : watts / 3;
      });
    }
    const outside = this._state(keys.ev_phase_limit)?.attributes?.chargers_in_grid_meter === false;
    const add = (watts, extra) => (watts === null ? null : watts + (outside ? extra : 0));
    return {
      outside,
      evWatts,
      grid: add(num(this._state(keys.grid_active_power)), evWatts),
      phases: PHASE_KEYS.map((key, index) => add(num(this._state(keys[key])), evPhases[index])),
      home: add(num(this._state(keys.consumption_active_power)), evWatts),
    };
  }

  /* hems_agent's EV charging advice on a hologram panel above the Solar Cube:
   * the level now with its reasons and the next full-power window; below, the
   * plan for the next 24 hours. */
  _emsCard(keys) {
    const t = this._t;
    const advice = this._state(keys.ev_charge_advice);
    const known = advice && !["unknown", "unavailable"].includes(advice.state);
    const attrs = known ? advice.attributes || {} : {};
    const level = Number.isInteger(attrs.level) ? attrs.level : null;
    const holo = (content) => `
      <div class="holo">
        <div class="holo-panel">
          <span class="holo-face top"></span><span class="holo-face side"></span>
          <div class="holo-head">${escapeHtml(t.evAdvice)}</div>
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
    const chargeWindow = this._window(keys);
    const windowText = chargeWindow.start === "--:--"
      ? escapeHtml(t.noWindow)
      : chargeWindow.running
        ? `${escapeHtml(t.chargeNowUntil)} <b>${escapeHtml(chargeWindow.stop)}</b>`
        : `${escapeHtml(t.nextWindow)} <b>${escapeHtml(chargeWindow.start)}–${escapeHtml(chargeWindow.stop)}</b>`;
    return `
      <section class="column site">
        <div class="top"><div class="name">${escapeHtml(t.ems)}</div></div>
        ${holo(`
          <div class="advice-level l${level ?? "x"}"><i></i><span>${this._historyLink(keys.ev_charge_advice, this._format(advice))}</span></div>
          ${reasons ? `<div class="label">${escapeHtml(reasons)}</div>` : ""}
          <div class="ems-window">${windowText}</div>`)}
        ${this._planBar(attrs.upcoming || [])}
      </section>`;
  }

  /* The plan's EV advice for the next 24 h as one bar: the runs of 15-minute slots
   * of one level side by side, coloured by the level. Tapping a run shows its
   * start, end and level below the bar. */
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

  /* Tapping a run of the plan bar selects it (again: deselects). */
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

  /* The house load now, where it comes from (PV, battery, grid) and today's energy. */
  _homeCard(keys, site) {
    const t = this._t;
    const home = site.home;
    const homeText = this._power(home);
    const pv = Math.max(0, num(this._state(keys.pv_active_power)) || 0);
    const ess = Math.max(0, num(this._state(keys.ess_active_power)) || 0);
    const grid = Math.max(0, site.grid || 0);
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
    const evWatts = site.evWatts;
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
            <div class="label">${evWatts > 0 ? `${escapeHtml(t.chargersNow)} ${escapeHtml(this._powerText(evWatts))}` : ""}</div>
            <div class="rows">${rows}</div>
            <div class="label">${this._historyLink(keys.daily_consumption_energy, `${site.outside ? t.todayWithoutChargers : t.today} ${today === null ? "--" : today.toFixed(1)} kWh`)}</div>
          </div>
        </div>
      </section>`;
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._onClick(event));
    }
    const { chargers, keys } = this._discover();
    // Top row: grid, EMS, house; the chargers below, one per column.
    const values = this._site(keys, chargers);
    const site = this._gridCard(keys, values) + this._emsCard(keys) + this._homeCard(keys, values);
    const columns = chargers.length
      ? chargers.map((charger) => this._chargerColumn(charger, keys)).join("")
      : `<section class="column empty wide">${escapeHtml(this._t.noChargers)}</section>`;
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
    --sc-ok: #2e7d32; --sc-info: #1565c0; --sc-warn: #b45309; --sc-bad: #c62828; --sc-pv: #a87900; --sc-grid: #2f62c9;
    --sc-tile: color-mix(in srgb, var(--primary-text-color, #212121) 3%, var(--card-background-color, #fff));
    --sc-border: rgba(11, 110, 136, 0.16); --sc-glow: none;
  }
  ha-card.dark {
    --sc-line: #5fd3ec; --sc-soft: rgba(95, 211, 236, 0.4);
    --sc-face: rgba(95, 211, 236, 0.06); --sc-face-2: rgba(95, 211, 236, 0.12); --sc-face-3: rgba(95, 211, 236, 0.2);
    --sc-ok: #5cc461; --sc-info: #5aa9f5; --sc-warn: #f5a524; --sc-bad: #ff6b5e; --sc-pv: #f2c94c; --sc-grid: #6c9cf0;
    --sc-tile: color-mix(in srgb, #5fd3ec 5%, var(--card-background-color, #1c1c1c));
    --sc-border: rgba(95, 211, 236, 0.2); --sc-glow: drop-shadow(0 0 2.5px rgba(95, 211, 236, 0.45));
  }
  .columns { display: grid; gap: 12px; grid-template-columns: repeat(3, minmax(0, 1fr)); }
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
  /* No taller than the pictures of the top row (150 px); the power and current
   * sit above the car, over the right part of the picture. */
  .art-box { position: relative; width: min(100%, 269px); aspect-ratio: 240 / 134; }
  .art-box svg { width: 100%; height: 100%; }
  .readout { position: absolute; left: 42%; right: 0; top: 2%; text-align: center; color: var(--secondary-text-color); }
  .readout.active { color: var(--primary-text-color); }
  .readout .big-power { line-height: 1.05; }
  [data-entity] { cursor: pointer; }
  [data-entity]:hover { text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 4px; }
  .status { text-align: center; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; font-size: 1.15em; }
  .status.charging { color: var(--sc-ok); }
  .status.connected { color: var(--sc-info); }
  .status.error { color: var(--sc-bad); }
  .sub { text-align: center; color: var(--secondary-text-color); font-size: 0.8em; text-transform: uppercase; min-height: 1em; }
  .bad { color: var(--sc-bad); }
  .row { border-top: 1px solid var(--divider-color); padding-top: 10px; display: flex; gap: 10px; align-items: center; }
  .row.split > div { flex: 1; text-align: center; }
  .row.split > div + div { border-left: 1px solid var(--divider-color); }
  .big { font-size: 1.25em; font-weight: 600; }
  .label { color: var(--secondary-text-color); font-size: 0.8em; }
  .value { font-weight: 600; }
  .time span:first-of-type { flex: 1; display: flex; flex-direction: column; }
  .time-note { font-size: 0.75em; }
  .clock { font-variant-numeric: tabular-nums; background: var(--card-background-color); border: 1px solid var(--sc-border); border-radius: 8px; padding: 2px 8px; }
  .foot { color: var(--secondary-text-color); font-size: 0.75em; text-align: center; }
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
  /* Charging: round green dots wider than the cable, one every 8 units (the
   * distance sc-flow moves them per loop, so the loop does not jump). */
  .illu .flow.charge { stroke: var(--sc-ok); stroke-width: 3.6; stroke-dasharray: 0.01 7.99; }
  .illu .flow.grid { stroke: var(--sc-grid); stroke-width: 1.8; }
  .illu .flow.grid.hot { stroke: var(--sc-bad); }
  .illu .pulse { animation: sc-pulse 1.6s ease-in-out infinite; animation-delay: var(--sc-phase, 0s); }
  @keyframes sc-flow { to { stroke-dashoffset: -8; } }
  @keyframes sc-pulse { 50% { opacity: 0.45; } }
  @media (prefers-reduced-motion: reduce) { .illu .flow, .illu .pulse, .illu .bits { animation: none; } }

  .scene { --sc-state: var(--sc-soft); }
  .scene.charging { --sc-state: var(--sc-ok); }
  .scene.connected { --sc-state: var(--sc-info); }
  .scene.error { --sc-state: var(--sc-bad); }
  .scene .screen { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.8; }
  .scene .glyph { fill: var(--sc-state); }
  .scene .glyph-line { stroke: var(--sc-state); stroke-width: 1.6; stroke-linecap: round; }
  .scene.idle .glyph-line { stroke: var(--sc-soft); }
  .scene .led { fill: var(--sc-state); }
  .scene .socket { fill: var(--sc-face-3); stroke: var(--sc-state); stroke-width: 2; }
  .scene .pin { fill: var(--sc-line); }
  .scene .cable { fill: none; stroke: var(--sc-line); stroke-width: 2.4; stroke-linecap: round; }
  .scene .plug { fill: var(--sc-line); }
  .scene .plug.docked { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 1.2; }
  .scene .bay { fill: var(--sc-face); stroke: var(--sc-line); stroke-opacity: 0.55; stroke-width: 1.1; stroke-dasharray: 5 4; }
  .scene .car .shell { fill: var(--sc-face-2); stroke: var(--sc-line); stroke-width: 1.2; stroke-linejoin: round; }
  .scene .car .glass { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.8; }
  .scene .car .arch { fill: none; stroke: var(--sc-line); stroke-width: 2.4; stroke-linecap: round; }
  .scene .car .lamp { stroke: var(--sc-line); stroke-width: 2; stroke-linecap: round; }
  .scene .car .wheel { fill: var(--sc-tile, transparent); stroke: var(--sc-line); stroke-width: 1.2; }
  .scene .car .hub { fill: none; stroke: var(--sc-soft); stroke-width: 1; }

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
`;

if (!customElements.get("solar-cube-ev-card")) {
  customElements.define("solar-cube-ev-card", SolarCubeEvCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "solar-cube-ev-card",
    name: "Solar Cube EV",
    description: "EV chargers found by the Solar Cube integration, with the grid connection, the EMS charging advice and the house load.",
  });
}
