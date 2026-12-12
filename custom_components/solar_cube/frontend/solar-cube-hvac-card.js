/*
 * Solar Cube HVAC card.
 *
 * The top row of the Solar Cube EV card (grid connection, EMS, house load), with
 * the EMS showing the plan's heating and hot water advice, and below it one card
 * per heating device of the site: heat pumps and air conditioners, then water
 * heaters, then a fuel boiler; three per row and as many rows as needed, each the
 * size of the cards in the top row. Relations between the devices (main or
 * backup source, what heats the hot water) are short lines on their cards. It
 * finds the devices itself through the attributes the Solar Cube integration puts
 * on their entities (solar_cube_hvac / solar_cube_hvac_kind / solar_cube_role),
 * and the site values through solar_cube_key, so renamed entity ids do not
 * matter and a device added later shows up without editing the dashboard.
 *
 * The drawings, the top row and the colours are those of solar-cube-ev-card.js;
 * keep the two in step. Plain custom element, no build step and no third-party code.
 */

const TEXTS = {
  en: {
    unit: "Heat pump",
    airConditioner: "Air conditioner",
    waterHeater: "Hot water cylinder",
    boiler: "Boiler",
    flow: "Flow temperature",
    returnTemp: "Return",
    hotWater: "Hot water temperature",
    outdoor: "Outdoor",
    brine: "Brine in → out",
    tank: "Tank temperature",
    target: "Target",
    elementLevel: "Element",
    phases: (n) => `${n} of 3 phases`,
    sgReady: "SG Ready",
    comfort: "Comfort temperature",
    comfortBelow: (t) => `on below ${t} °C`,
    comfortOff: "off",
    comfortActive: "Comfort active",
    coldest: (room, limit) => `coldest room ${room} °C < ${limit} °C`,
    main: "main heat source",
    backup: "backup heat source",
    heatsWater: "also heats hot water",
    heatedByHeatPump: "heated by the heat pump",
    fuel: "Fuel",
    boilerTemp: "Boiler temperature",
    waterAdvice: "Hot water advice",
    heatingTab: "Heating",
    waterTab: "Hot water",
    waterSchedule: "Hot water plan",
    waterRunNowUntil: "Recommended now, until",
    waterNextWindow: "Next recommended hot water window",
    waterNoWindow: "No recommended hot water window in the next 24 h",
    noUnits: "No heat pumps, air conditioners, water heaters or boilers found. The panel shows the OpenEMS devices once they report.",
    room: "Room temperature",
    setpoint: "Setpoint",
    mode: "Mode",
    fan: "Fan",
    power: "Power",
    smart: "Solar Cube heating control",
    smartWater: "Solar Cube hot water control",
    targetWord: "target",
    on: "on",
    off: "off",
    advice: "advice",
    gridTitle: "Grid connection",
    home: "House load",
    fromPv: "PV",
    fromBattery: "Battery",
    fromGrid: "Grid",
    unitsNow: "incl. heating",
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
    airConditioner: "Klimatyzator",
    waterHeater: "Bojler / ciepła woda",
    boiler: "Kocioł",
    flow: "Temperatura zasilania",
    returnTemp: "Powrót",
    hotWater: "Temperatura c.w.u.",
    outdoor: "Na zewnątrz",
    brine: "Dolne źródło wej. → wyj.",
    tank: "Temperatura w zasobniku",
    target: "Zadana",
    elementLevel: "Grzałka",
    phases: (n) => `${n} z 3 faz`,
    sgReady: "SG Ready",
    comfort: "Temperatura komfortu",
    comfortBelow: (t) => `włącza poniżej ${t} °C`,
    comfortOff: "wyłączona",
    comfortActive: "Komfort aktywny",
    coldest: (room, limit) => `najzimniejszy pokój ${room} °C < ${limit} °C`,
    main: "główne źródło ciepła",
    backup: "rezerwowe źródło ciepła",
    heatsWater: "grzeje też c.w.u.",
    heatedByHeatPump: "ogrzewany przez pompę ciepła",
    fuel: "Paliwo",
    boilerTemp: "Temperatura kotła",
    waterAdvice: "Rekomendacja c.w.u.",
    heatingTab: "Grzanie",
    waterTab: "Ciepła woda",
    waterSchedule: "Plan c.w.u.",
    waterRunNowUntil: "Zalecane teraz, do",
    waterNextWindow: "Następne zalecane okno c.w.u.",
    waterNoWindow: "Brak zalecanego okna c.w.u. w ciągu 24 h",
    noUnits: "Nie znaleziono pomp ciepła, klimatyzatorów, podgrzewaczy wody ani kotłów. Panel pokaże urządzenia z OpenEMS, gdy zaczną przesyłać dane.",
    room: "Temperatura w pokoju",
    setpoint: "Temperatura zadana",
    mode: "Tryb",
    fan: "Wentylator",
    power: "Moc",
    smart: "Sterowanie grzaniem Solar Cube",
    smartWater: "Sterowanie c.w.u. Solar Cube",
    targetWord: "cel",
    on: "wł.",
    off: "wył.",
    advice: "rekomendacja",
    gridTitle: "Przyłącze",
    home: "Obciążenie domu",
    fromPv: "PV",
    fromBattery: "Bateria",
    fromGrid: "Sieć",
    unitsNow: "w tym ogrzewanie",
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
const KINDS = ["heat_pump", "water_heater", "boiler"];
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

/* ---- Heating devices: shared parts --------------------------------------- */

// The glyph on a unit's display, drawn around the display's centre: the mode
// while it runs, two lines while it stands by, "!" without a connection.
const GLYPHS = {
  heat: `<path class="glyph" d="M 0 -4.1 C 2.6 -2.1 3.2 -0.5 2.7 1.2 C 2.1 3.1 -2 3.1 -2.5 1.2 C -2.8 -0.2 -1.9 -1.2 -1.1 -1.9 C -1 -0.8 -0.5 -0.2 0.2 -0.2 C 0.6 -1.5 0.5 -2.8 0 -4.1 Z"/>`,
  cool: `<path class="glyph-line" d="M 0 -3.9 V 3.9 M -3.4 -1.9 L 3.4 1.9 M -3.4 1.9 L 3.4 -1.9"/>`,
  dry: `<path class="glyph" d="M 0 -4 C 2 -1.2 3 0.1 3 1.3 A 3 3 0 0 1 -3 1.3 C -3 0.1 -2 -1.2 0 -4 Z"/>`,
  fan_only: `<path class="glyph-line" d="M -4 -2.1 Q -2 -3.5 0 -2.1 T 4 -2.1 M -4 0.7 Q -2 -0.7 0 0.7 T 4 0.7 M -4 3.5 Q -2 2.1 0 3.5 T 4 3.5"/>`,
  auto: `<text class="glyph-text" x="0" y="2.7" text-anchor="middle">A</text>`,
  error: `<line class="glyph-line" x1="0" y1="-3.9" x2="0" y2="0.9"/><circle class="glyph" cx="0" cy="3.1" r="0.9"/>`,
  idle: `<path class="glyph-line" d="M -5.5 -1.5 H 5.5 M -5.5 1.9 H 2"/>`,
};

const isRunning = (tone) => ["heat", "cool", "run"].includes(tone);

function display(x, y, w, h, tone, mode) {
  const glyph = tone === "error" ? GLYPHS.error : isRunning(tone) ? GLYPHS[mode] || GLYPHS.heat : GLYPHS.idle;
  return `<rect class="screen" x="${x}" y="${y}" width="${w}" height="${h}" rx="1.5"/>`
    + `<g transform="translate(${r1(x + w / 2)} ${r1(y + h / 2)})">${glyph}</g>`;
}

/* A round fan grille with three blades that turn while ``spinning``. */
function fan(cx, cy, r, spinning) {
  const scale = r / 14.5;
  const blades = [0, 120, 240]
    .map((angle) => `<path class="blade" d="M 0 0 C 2.6 -3.2, 8.4 -4.5, 10.4 -0.9 C 8.2 1.5, 3.6 1.6, 0 0 Z" transform="translate(${cx} ${cy}) rotate(${angle}) scale(${r1(scale * 10) / 10})"/>`)
    .join("");
  return `<circle class="grille" cx="${cx}" cy="${cy}" r="${r}"/>`
    + `<circle class="grille soft" cx="${cx}" cy="${cy}" r="${r1(r * 0.69)}"/>`
    + `<g class="fan${spinning ? " spin" : ""}"><circle class="fan-box" cx="${cx}" cy="${cy}" r="${r1(r * 0.76)}"/>${blades}</g>`
    + `<circle class="hub" cx="${cx}" cy="${cy}" r="2.2"/>`;
}

/* A panel radiator on the wall, its sections drawn as vertical lines. */
function radiator(x, y, w, h) {
  const sections = [];
  for (let sx = x + 4; sx < x + w - 1; sx += 4) sections.push(`M ${sx} ${y + 2} V ${y + h - 2}`);
  return `${prism(x, y, w, h, "rad", 0.4)}<path class="edge" d="${sections.join(" ")}"/>`;
}

/* Water pipes: the line, and warm (or brine) dots moving along it while it runs. */
function pipe(d, running, cls = "water") {
  return `<path class="pipe" d="${d}"/>${running ? flow(d, cls) : ""}`;
}

/* A split air conditioner: the indoor unit high on the room's wall, the outdoor
 * unit on the ground outside, the refrigerant pipes through the wall between
 * them. While the unit runs, air streams from the indoor unit's louvre in the
 * colour of its tone (warm heating, cool cooling) and the outdoor fan turns
 * (not in fan-only mode, where the outdoor unit rests). The display on the
 * indoor unit shows the mode. */
function acScene(tone, mode) {
  const running = isRunning(tone);
  const air = [
    "M 24 59 C 22 74, 27 90, 35 106",
    "M 44 59 C 44 76, 50 92, 60 108",
    "M 64 59 C 66 75, 74 90, 86 103",
    "M 84 59 C 87 70, 93 79, 100 85",
  ];
  const fins = [193, 197, 201, 205, 209].map((x) => `M ${x} 98 V 125`).join(" ");
  return `<svg class="illu ac ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    ${prism(106, 26, 5, 104, "wall", 0.8)}
    <path class="pipe" d="M 102 45 H 118 V 108 H 150"/>
    <path class="pipe" d="M 102 49.5 H 114 V 112.5 H 150"/>
    ${prism(10, 30, 92, 24, "", 1.1)}
    <path class="edge" d="M 16 44 H 72 M 14 49 H 98"/>
    <path class="flap" d="${running ? "M 16 54 Q 56 61 96 54" : "M 16 54 Q 56 56 96 54"}"/>
    <circle class="led" cx="16" cy="37" r="1.5"/>
    ${display(78, 33, 18, 9, tone, mode)}
    ${running ? air.map((d) => `<path class="stream" d="${d}"/>${flow(d, "air")}`).join("") : ""}
    ${prism(153, 130, 8, 3, "base", 0.6)}${prism(204, 130, 8, 3, "base", 0.6)}
    ${prism(150, 92, 66, 38, "", 1.1)}
    ${fan(170, 112, 14.5, running && mode !== "fan_only")}
    <path class="edge" d="${fins}"/>
  </svg>`;
}

/* An air-to-water heat pump: the monobloc outdoor unit with its fan, the water
 * pipes through the wall to the hydro module indoors, and from there to a
 * radiator and an underfloor loop. Warm dots run along the pipes while it heats. */
function airWaterScene(tone, mode) {
  const running = isRunning(tone);
  const fins = [186, 190, 194, 198, 202, 206, 210, 214].map((x) => `M ${x} 92 V 124`).join(" ");
  const floor = "M 84 74 V 112 L 100 118 H 30 L 22 123 H 92 L 84 128 H 14";
  return `<svg class="illu ac hp ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    ${prism(112, 26, 5, 104, "wall", 0.8)}
    ${radiator(10, 46, 42, 24)}
    ${pipe("M 70 50 H 52", running)}
    <path class="pipe return" d="M 70 62 H 52"/>
    ${pipe(floor, running)}
    ${pipe("M 136 96 H 106 V 44 H 96", running)}
    <path class="pipe return" d="M 136 102 H 102 V 50 H 96"/>
    ${prism(70, 34, 26, 40, "", 0.8)}
    ${display(74, 40, 18, 9, tone, mode)}
    <circle class="led" cx="76" cy="66" r="1.5"/>
    ${prism(140, 130, 8, 3, "base", 0.6)}${prism(206, 130, 8, 3, "base", 0.6)}
    ${prism(136, 84, 86, 46, "", 1.1)}
    ${fan(160, 107, 16, running)}
    <path class="edge" d="${fins}"/>
  </svg>`;
}

/* A ground-source (brine-to-water) heat pump: the unit indoors on the floor, a
 * radiator on the wall, and below the ground line a vertical borehole loop.
 * While it heats, cool brine dots run round the loop and warm ones to the radiator. */
function groundWaterScene(tone, mode) {
  const running = isRunning(tone);
  const hatch = [];
  for (let x = 6; x < 240; x += 12) hatch.push(`M ${x} 99 l -4 5`);
  const loop = "M 90 96 V 104 H 166 V 132 Q 170 138 174 132 V 108 H 96 V 96";
  return `<svg class="illu ac hp ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    <rect class="soil" x="0" y="96" width="240" height="44"/>
    <path class="ground" d="M 0 96 H 240"/>
    <path class="edge soft" d="${hatch.join(" ")}"/>
    <rect class="bore" x="159" y="101" width="22" height="38" rx="3"/>
    ${pipe(loop, running, "brine")}
    ${prism(112, 26, 5, 70, "wall", 0.8)}
    ${radiator(10, 46, 42, 24)}
    ${pipe("M 68 52 H 52", running)}
    <path class="pipe return" d="M 68 62 H 52"/>
    ${prism(68, 46, 32, 50, "", 0.9)}
    ${display(74, 52, 20, 9, tone, mode)}
    <path class="edge" d="M 72 70 H 96 M 72 74 H 96 M 72 78 H 96"/>
    <circle class="led" cx="74" cy="88" r="1.5"/>
  </svg>`;
}

/* A heat pump whose kind is not known: a neutral box on the heating circuit,
 * pipes to a radiator. */
function genericHeatPumpScene(tone, mode) {
  const running = isRunning(tone);
  return `<svg class="illu ac hp ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    ${radiator(10, 76, 50, 28)}
    ${pipe("M 150 88 H 60", running)}
    <path class="pipe return" d="M 150 98 H 60"/>
    ${prism(150, 82, 62, 48, "", 1.1)}
    ${display(158, 90, 22, 10, tone, mode)}
    <path class="edge" d="M 156 112 H 206 M 156 117 H 206 M 156 122 H 206"/>
    <circle class="led" cx="200" cy="95" r="1.5"/>
  </svg>`;
}

/* A hot water cylinder: the tank with its water coloured by the temperature
 * (``warmth`` 0 cold .. 1 hot, warmer at the top). Heated by an electric
 * element, by a coil from the heat pump that also heats it, or by its own heat
 * pump on top (``heaters``: element, coil, own_heat_pump). While it heats, the
 * element glows and warm dots rise through the water. ``level``: the relay
 * element's phases switched on (0..3), drawn as three lamps. ``uid`` keeps the
 * water's gradient apart from the other cylinders' on the card. */
function cylinderScene(tone, heaters, warmth, level, uid) {
  const running = tone === "heat";
  const own = heaters.includes("own_heat_pump");
  const top = own ? 44 : 34;
  const warm = warmth === null ? null : Math.round(clamp01(warmth) * 100);
  const water = `M 41 ${top + 3} V 121 A 19 5 0 0 0 79 121 V ${top + 3} A 19 5 0 0 1 41 ${top + 3} Z`;
  const coil = heaters.includes("coil") || own
    ? `<path class="element coil${running && !heaters.includes("element") ? " on" : ""}" d="M 79 96 C 40 98 40 102 79 104 C 40 106 40 110 79 112 C 40 114 40 118 79 119"/>`
      + (own ? "" : `<path class="pipe" d="M 79 96 H 98 M 79 119 H 98"/>`)
    : "";
  const element = heaters.includes("element")
    ? `<path class="element${running ? " on pulse" : ""}" d="M 82 ${coil ? 74 : 104} H 52 Q 46 ${coil ? 74 : 104} 46 ${coil ? 78 : 108} Q 46 ${coil ? 82 : 112} 52 ${coil ? 82 : 112} H 82"/>`
      + `<rect class="screen" x="82" y="${coil ? 68 : 98}" width="10" height="20" rx="1.5"/>`
      + [0, 1, 2].map((i) => `<circle class="lamp${level !== null && i < level ? " on" : ""}" cx="87" cy="${(coil ? 73 : 103) + i * 5}" r="1.4"/>`).join("")
    : "";
  const cap = own
    ? `${prism(38, 22, 44, 18, "", 0.9)}${fan(52, 31, 6.5, running)}<path class="edge" d="M 64 26 V 36 M 68 26 V 36 M 72 26 V 36 M 76 26 V 36"/>`
    : `<path class="pipe" d="M 52 ${top - 4} V ${top - 12} M 68 ${top - 4} V ${top - 14}"/>`;
  const rising = running ? ["M 52 116 V " + (top + 10), "M 60 112 V " + (top + 8), "M 68 116 V " + (top + 10)].map((d) => flow(d, "rise")).join("") : "";
  return `<svg class="illu ac tank ${tone}${warm === null ? " unknown" : ""}" viewBox="0 6 240 134" aria-hidden="true" style="--sc-warm:${warm ?? 0}%">
    <defs><linearGradient id="sc-water-${uid}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" class="water-top"/><stop offset="1" class="water-bottom"/>
    </linearGradient></defs>
    ${prism(30, 128, 60, 3, "base", 0.6)}
    <path class="face front" d="M 38 ${top} V 122 A 22 6 0 0 0 82 122 V ${top}"/>
    <path class="water" d="${water}" fill="url(#sc-water-${uid})"/>
    ${coil}${element}
    ${rising}
    <ellipse class="face top" cx="60" cy="${top}" rx="22" ry="6"/>
    ${cap}
  </svg>`;
}

/* A fuel-fired boiler: the boiler with its flame window, the flue up through
 * the ceiling, a feeder hopper for coal or pellets, and the heating circuit to
 * a radiator. While the burner is on the flame glows and warm dots run to the
 * radiator. */
function boilerScene(tone, fuel) {
  const running = tone === "heat";
  const hopper = ["coal", "pellet"].includes(fuel)
    ? `${prism(8, 52, 26, 70, "", 0.9)}<path class="edge" d="M 8 60 H 34 M 34 110 H 44"/>`
      + [[14, 57], [20, 55.5], [26, 57.5], [17, 54]].map(([x, y]) => `<circle class="lump" cx="${x}" cy="${y}" r="1.6"/>`).join("")
    : "";
  return `<svg class="illu ac boiler ${tone}" viewBox="0 6 240 134" aria-hidden="true">
    ${prism(61, 6, 8, 22, "flue", 0.5)}
    ${hopper}
    ${prism(44, 34, 42, 88, "", 1.0)}
    <rect class="screen" x="50" y="42" width="30" height="8" rx="1.5"/>
    <rect class="screen" x="52" y="84" width="26" height="22" rx="2"/>
    <path class="flame${running ? " on pulse" : ""}" d="M 65 102 C 58 100 58 93 62 89 C 62 93 64 94 65 94 C 64 90 66 86 69 85 C 68 89 72 92 71 96 C 71 100 68 102 65 102 Z"/>
    ${radiator(96, 66, 22, 30)}
    ${pipe("M 86 72 H 96", running)}
    <path class="pipe return" d="M 86 90 H 96"/>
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
          kind: attrs.solar_cube_hvac_kind || "heat_pump",
          roles: {},
        });
        unit.roles[attrs.solar_cube_role] = entityId;
      } else if (attrs.solar_cube_key) {
        keys[attrs.solar_cube_key] = entityId;
      }
    }
    const max = Number(this._config.max_devices) || 0;
    // Heat pumps and air conditioners first, then water heaters, then a boiler.
    const order = (unit) => Math.max(0, KINDS.indexOf(unit.kind));
    const sorted = Object.values(units)
      .sort((a, b) => order(a) - order(b) || a.number - b.number || a.id.localeCompare(b.id));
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
    // A tab of the EMS card: the heating or the hot water advice.
    const tab = path.find((element) => element.dataset?.load);
    if (tab) {
      this._emsLoad = tab.dataset.load;
      this._selectedRun = null;
      this._render();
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
   * for the next 24 hours. With hot water advice as well, two tabs on the panel
   * switch between the two (the other's level shows as a dot on its tab), so the
   * card keeps its height. */
  _emsCard(keys) {
    const t = this._t;
    const loads = [
      { load: "heating", key: "heating_advice", tab: t.heatingTab, head: t.heatingAdvice },
      { load: "water_heating", key: "water_heating_advice", tab: t.waterTab, head: t.waterAdvice },
    ].filter((item) => this._known(this._state(keys[item.key])));
    const levelOf = (entityId) => {
      const level = this._state(entityId)?.attributes?.level;
      return Number.isInteger(level) && t.levelNames[level] !== undefined ? level : null;
    };
    const current = loads.find((item) => item.load === this._emsLoad) || loads[0];
    const head = loads.length > 1
      ? loads.map((item) => {
        const active = item === current;
        const dot = active ? "" : `<i class="tab-dot l${levelOf(keys[item.key]) ?? "x"}"></i>`;
        return `<span class="tab${active ? " active" : ""}" data-load="${item.load}">${dot}${escapeHtml(item.tab)}</span>`;
      }).join("")
      : escapeHtml(current ? current.head : t.heatingAdvice);
    const advice = current ? this._state(keys[current.key]) : undefined;
    const attrs = advice?.attributes || {};
    const level = current ? levelOf(keys[current.key]) : null;
    const holo = (content) => `
      <div class="holo">
        <div class="holo-panel">
          <span class="holo-face top"></span><span class="holo-face side"></span>
          <div class="holo-head${loads.length > 1 ? " tabs" : ""}">${head}</div>
          ${content}
        </div>
        ${solarCubeScene(current ? level : null)}
      </div>`;
    if (!current) {
      return `
        <section class="column site">
          <div class="top"><div class="name">${escapeHtml(t.ems)}</div></div>
          ${holo(`<div class="label">${escapeHtml(t.noAdvice)}</div>`)}
        </section>`;
    }
    const water = current.load === "water_heating";
    const reasonList = (attrs.reasons || []).map((key) => t.reasons[key] || key).join(", ");
    // Written as a sentence: the first reason starts with a capital letter.
    const reasons = reasonList.charAt(0).toUpperCase() + reasonList.slice(1);
    const runWindow = this._window(advice);
    const windowText = runWindow === null
      ? escapeHtml(water ? t.waterNoWindow : t.noWindow)
      : runWindow.running
        ? `${escapeHtml(water ? t.waterRunNowUntil : t.runNowUntil)} <b>${escapeHtml(runWindow.stop)}</b>`
        : `${escapeHtml(water ? t.waterNextWindow : t.nextWindow)} <b>${escapeHtml(runWindow.start)}–${escapeHtml(runWindow.stop)}</b>`;
    return `
      <section class="column site">
        <div class="top"><div class="name">${escapeHtml(t.ems)}</div></div>
        ${holo(`
          <div class="advice-level l${level ?? "x"}"><i></i><span>${this._historyLink(keys[current.key], level === null ? t.unknownLevel : t.levelNames[level])}</span></div>
          ${reasons ? `<div class="label">${escapeHtml(reasons)}</div>` : ""}
          <div class="ems-window">${windowText}</div>`)}
        ${this._planBar(attrs.upcoming || [], water ? t.waterSchedule : t.schedule)}
      </section>`;
  }

  /* The plan's heating advice for the next 24 h as one bar: the runs of 15-minute
   * slots of one level side by side, coloured by the level. Tapping a run shows
   * its start, end and level below the bar. */
  _planBar(upcoming, title) {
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
        <div class="ems-plan-head"><span class="label">${escapeHtml(title)}</span><span class="levels">${legend}</span></div>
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

  /* A temperature line of the readout over a drawing: an icon saying what it is,
   * the value large, the unit. */
  _readoutLine(entityId, icon, title, value, whole = false) {
    return `<div class="big-power"${this._historyAttrs(entityId)}><ha-icon icon="${icon}" title="${escapeHtml(title)}"></ha-icon>`
      + `${this._degrees(value, whole)}<span class="unit">°C</span></div>`;
  }

  /* A word large over a drawing (an SG Ready state, a fuel), with a caption. */
  _readoutText(entityId, caption, text) {
    return `<div class="big-text"${this._historyAttrs(entityId)}><span class="cap">${escapeHtml(caption)}</span>${escapeHtml(text)}</div>`;
  }

  /* The card's header: the device's name (its OpenEMS id on hover) and, on the
   * right, how it relates to the other devices. */
  _cardTop(name, unit) {
    const t = this._t;
    const r = unit.roles;
    const attrs = this._state(r.heat_pump_type || r.water_heater_type || r.fuel)?.attributes || {};
    const relations = [
      attrs.role === "main" ? t.main : attrs.role === "backup" ? t.backup : "",
      attrs.heats_water ? t.heatsWater : "",
      attrs.heated_by_heat_pump ? t.heatedByHeatPump : "",
    ].filter(Boolean);
    const relationEntity = attrs.role ? r.heating_role : r.heat_pump_type || r.water_heater_type || r.fuel;
    return `<div class="top"><div class="name" title="${escapeHtml(unit.id)}">${escapeHtml(name)}</div>`
      + `<div class="label relation">${relations.length ? this._historyLink(relationEntity, relations.join(" · ")) : ""}</div></div>`;
  }

  _name(base, unit) {
    return unit.number ? `${base} ${unit.number}` : base;
  }

  /* The Solar Cube control of a unit with the advice that applies to it, and for
   * the room units of a heating controller its comfort temperature. */
  _smartRow(unit, ctx, water = false) {
    const t = this._t;
    const r = unit.roles;
    const smart = this._state(r.smart_heating);
    const managed = this._known(smart) && smart.state !== "not_managed";
    const attrs = smart?.attributes || {};
    const target = typeof attrs.target_on === "boolean" ? attrs.target_on : attrs.heater_on;
    const advice = water ? ctx.waterAdvice : ctx.heatingAdvice;
    let value;
    let extra = "";
    let entityId = r.smart_heating;
    if (smart) {
      value = this._format(smart);
      if (managed && typeof target === "boolean") extra = `${t.targetWord} ${target ? t.on : t.off}`;
      else if (!managed && advice.level !== null) extra = `${t.advice} ${t.levels[advice.level]}`;
    } else if (advice.level !== null) {
      // A device OpenEMS does not see: the plan's advice for its load.
      value = t.levelNames[advice.level];
      entityId = advice.entity;
    } else {
      return "";
    }
    return `
      <div class="row smart"${this._historyAttrs(entityId)}>
        <ha-icon icon="mdi:brain"></ha-icon>
        <div><div class="value">${escapeHtml(value)}${extra ? ` <span class="label">· ${escapeHtml(extra)}</span>` : ""}</div>
        <div class="label">${escapeHtml(smart ? (water ? t.smartWater : t.smart) : water ? t.waterAdvice : t.heatingAdvice)}</div>
        ${water ? "" : this._comfortLine(unit, ctx)}</div>
      </div>`;
  }

  /* The comfort temperature of the heating controller that drives the unit:
   * below it the unit runs even at a "normal" advice. */
  _comfortLine(unit, ctx) {
    const t = this._t;
    const comfort = this._state(unit.roles.comfort_temperature);
    if (!comfort) return "";
    const attrs = comfort.attributes || {};
    const degrees = num(comfort);
    let text;
    if (attrs.comfort_floor === "off") text = escapeHtml(`${t.comfort}: ${t.comfortOff}`);
    else if (degrees === null) return "";
    else if (attrs.comfort_active) {
      // Running for comfort: which room is below which temperature.
      const limit = this._degrees(degrees, true);
      const coldest = ctx.coldestRoom === null ? "" : `: ${t.coldest(this._degrees(ctx.coldestRoom), limit)}`;
      text = `<b class="warm">${escapeHtml(t.comfortActive)}</b>${escapeHtml(coldest)}`;
    } else text = escapeHtml(`${t.comfort}: ${t.comfortBelow(this._degrees(degrees, true))}`);
    return `<div class="label comfort"${this._historyAttrs(unit.roles.comfort_temperature)}>${text}</div>`;
  }

  /* The state line: the unit's state, or what is wrong with it. */
  _statusLine(unit, tone) {
    const r = unit.roles;
    const stateObj = this._state(r.state);
    const problem = this._state(r.problem)?.state === "on" && stateObj?.state !== "no_connection";
    const text = problem ? this._format(this._state(r.problem)) : this._format(stateObj);
    return `<div class="status ${tone}">${this._historyLink(problem ? r.problem : r.state, text)}</div>`;
  }

  _tone(unit) {
    const stateObj = this._state(unit.roles.state);
    if (this._state(unit.roles.problem)?.state === "on") return "error";
    return TONES[stateObj?.state] || "off";
  }

  /* One heat pump or air conditioner. An air conditioner shows the room
   * temperature and the setpoint over its drawing, with its mode, fan and power;
   * a central heating heat pump the flow and hot water temperatures (or, with
   * none, its SG Ready state), with the outdoor, return or brine temperatures.
   * Below, the Solar Cube heating control with the advice that applies to it. */
  _heatPumpCard(unit, ctx) {
    const t = this._t;
    const r = unit.roles;
    const typeObj = this._state(r.heat_pump_type);
    const type = this._known(typeObj) ? typeObj.state : r.room_temperature ? "split" : "generic";
    const tone = this._tone(unit);
    const modeObj = this._state(r.mode);
    const mode = this._known(modeObj) ? modeObj.state : null;
    const value = (role) => num(this._state(r[role]));
    const degrees = (role) => `${this._degrees(value(role))} °C`;
    const powerCell = r.power ? this._cell(r.power, this._powerText(value("power")), t.power) : "";
    let scene;
    let readout;
    let cells;
    if (type === "split") {
      scene = acScene(tone, mode);
      readout = this._readoutLine(r.room_temperature, "mdi:home-thermometer-outline", t.room, value("room_temperature"))
        + this._readoutLine(r.target_temperature, "mdi:thermostat", t.setpoint, value("target_temperature"), true);
      cells = [
        r.mode ? this._cell(r.mode, this._format(modeObj), t.mode) : "",
        r.fan_speed ? this._cell(r.fan_speed, this._format(this._state(r.fan_speed)), t.fan) : "",
        powerCell,
      ];
    } else {
      scene = { air_water: airWaterScene, ground_water: groundWaterScene }[type]?.(tone, mode)
        ?? genericHeatPumpScene(tone, mode);
      const lines = [
        r.flow_temperature ? this._readoutLine(r.flow_temperature, "mdi:radiator", t.flow, value("flow_temperature")) : "",
        r.dhw_temperature ? this._readoutLine(r.dhw_temperature, "mdi:water-boiler", t.hotWater, value("dhw_temperature")) : "",
      ].filter(Boolean);
      if (!lines.length) {
        // No temperatures: the SG Ready state (or the advice level the unit follows).
        const sg = this._state(r.sg_ready);
        const smart = this._state(r.smart_heating);
        const level = smart?.attributes?.advice_level ?? ctx.heatingAdvice.level;
        if (this._known(sg)) lines.push(this._readoutText(r.sg_ready, t.sgReady, this._format(sg)));
        else if (Number.isInteger(level) && t.levelNames[level]) {
          lines.push(this._readoutText(r.smart_heating || ctx.heatingAdvice.entity, t.sgReady, t.levelNames[level]));
        }
      }
      readout = lines.join("");
      const brine = r.brine_in_temperature || r.brine_out_temperature
        ? `<div><div class="big"><span${this._historyAttrs(r.brine_in_temperature)}>${this._degrees(value("brine_in_temperature"))}</span>`
          + ` → <span${this._historyAttrs(r.brine_out_temperature)}>${this._degrees(value("brine_out_temperature"))}</span> °C</div>`
          + `<div class="label">${escapeHtml(t.brine)}</div></div>`
        : "";
      cells = [
        r.outdoor_temperature ? this._cell(r.outdoor_temperature, degrees("outdoor_temperature"), t.outdoor) : "",
        brine,
        r.return_temperature ? this._cell(r.return_temperature, degrees("return_temperature"), t.returnTemp) : "",
        r.room_temperature ? this._cell(r.room_temperature, degrees("room_temperature"), t.room) : "",
        powerCell,
      ];
    }
    cells = cells.filter(Boolean).slice(0, 3);
    return `
      <section class="column hvac">
        ${this._cardTop(this._name(type === "split" ? t.airConditioner : t.unit, unit), unit)}
        <div class="art"><div class="art-box">${scene}<div class="readout${tone === "off" ? "" : " active"}">${readout}</div></div></div>
        ${this._statusLine(unit, tone)}
        ${cells.length ? `<div class="row split">${cells.join("")}</div>` : ""}
        ${this._smartRow(unit, ctx)}
      </section>`;
  }

  /* One hot water cylinder: an electric water heater (a heating rod with its
   * thermometer, a relay heating element, a relay-switched boiler) or a heat
   * pump for the hot water. The tank temperature and its target over the
   * drawing (the element's power and phases without a thermometer), the state
   * and the hot water advice. */
  _waterCard(unit, ctx) {
    const t = this._t;
    const r = unit.roles;
    const typeObj = this._state(r.water_heater_type);
    const heaters = typeObj?.state === "heat_pump"
      ? ["own_heat_pump"]
      : typeObj?.attributes?.heated_by_heat_pump ? ["element", "coil"] : ["element"];
    const tone = this._tone(unit);
    const tank = num(this._state(r.tank_temperature));
    const target = num(this._state(r.target_temperature));
    const level = num(this._state(r.heating_level));
    const power = num(this._state(r.power));
    const warmth = tank === null ? null : (tank - 15) / 50;
    const lines = [
      r.tank_temperature ? this._readoutLine(r.tank_temperature, "mdi:water-thermometer", t.tank, tank) : "",
      r.target_temperature ? this._readoutLine(r.target_temperature, "mdi:thermostat", t.target, target, true) : "",
    ].filter(Boolean);
    const powerBig = !lines.length && r.power;
    if (powerBig) {
      const text = this._power(power);
      lines.push(`<div class="big-power"${this._historyAttrs(r.power)}>${text.value}<span class="unit">${text.unit}</span></div>`);
      if (r.heating_level) lines.push(this._readoutText(r.heating_level, t.elementLevel, level === null ? "—" : t.phases(level)));
    }
    const cells = powerBig ? [] : [
      r.power ? this._cell(r.power, this._powerText(power), t.power) : "",
      r.heating_level ? this._cell(r.heating_level, level === null ? "—" : t.phases(level), t.elementLevel) : "",
    ].filter(Boolean);
    return `
      <section class="column hvac">
        ${this._cardTop(this._name(t.waterHeater, unit), unit)}
        <div class="art"><div class="art-box">${cylinderScene(tone, heaters, warmth, level, unit.id)}<div class="readout${tone === "off" ? "" : " active"}">${lines.join("")}</div></div></div>
        ${this._statusLine(unit, tone)}
        ${cells.length ? `<div class="row split">${cells.join("")}</div>` : ""}
        ${this._smartRow(unit, ctx, true)}
      </section>`;
  }

  /* A fuel-fired boiler: its boiler (or flow) temperature over the drawing, the
   * burner's state, the fuel and the return temperature; the fuel and whether it
   * is the main or the backup source come from the profile or the options. */
  _boilerCard(unit) {
    const t = this._t;
    const r = unit.roles;
    const tone = this._tone(unit);
    const fuelObj = this._state(r.fuel);
    const value = (role) => num(this._state(r[role]));
    const lines = [
      r.boiler_temperature ? this._readoutLine(r.boiler_temperature, "mdi:fire", t.boilerTemp, value("boiler_temperature")) : "",
      r.flow_temperature ? this._readoutLine(r.flow_temperature, "mdi:radiator", t.flow, value("flow_temperature")) : "",
    ].filter(Boolean).slice(0, 2);
    if (!lines.length && this._known(fuelObj)) lines.push(this._readoutText(r.fuel, t.fuel, this._format(fuelObj)));
    const cells = [
      r.fuel ? this._cell(r.fuel, this._format(fuelObj), t.fuel) : "",
      r.return_temperature ? this._cell(r.return_temperature, `${this._degrees(value("return_temperature"))} °C`, t.returnTemp) : "",
    ].filter(Boolean);
    return `
      <section class="column hvac">
        ${this._cardTop(this._name(t.boiler, unit), unit)}
        <div class="art"><div class="art-box">${boilerScene(tone, fuelObj?.state)}<div class="readout${tone === "off" ? "" : " active"}">${lines.join("")}</div></div></div>
        ${this._statusLine(unit, tone)}
        ${cells.length ? `<div class="row split">${cells.join("")}</div>` : ""}
      </section>`;
  }

  _unitCard(unit, ctx) {
    if (unit.kind === "water_heater") return this._waterCard(unit, ctx);
    if (unit.kind === "boiler") return this._boilerCard(unit);
    return this._heatPumpCard(unit, ctx);
  }

  /* What the cards share: the plan's advice now for each load, and the coldest
   * room of the units a heating controller keeps above its comfort temperature. */
  _context(units, keys) {
    const advice = (key) => {
      const entity = keys[key];
      const level = this._known(this._state(entity)) ? this._state(entity).attributes?.level : null;
      return { entity, level: Number.isInteger(level) && this._t.levels[level] !== undefined ? level : null };
    };
    const rooms = units
      .filter((unit) => unit.roles.comfort_temperature)
      .map((unit) => num(this._state(unit.roles.room_temperature)))
      .filter((value) => value !== null);
    return {
      heatingAdvice: advice("heating_advice"),
      waterAdvice: advice("water_heating_advice"),
      coldestRoom: rooms.length ? Math.min(...rooms) : null,
    };
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._onClick(event));
    }
    const { units, keys } = this._discover();
    const ctx = this._context(units, keys);
    // Top row: grid, EMS, house; one card per device below, three per row.
    const site = this._gridCard(keys) + this._emsCard(keys) + this._homeCard(keys, units);
    const columns = units.length
      ? units.map((unit) => this._unitCard(unit, ctx)).join("")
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
  /* The devices (.hvac): the drawing a little smaller than the EV card's and the
   * gaps a little narrower, so a device's card, with the comfort temperature
   * line, is no taller than those of the top row. */
  .hvac .top .label { font-variant-numeric: tabular-nums; }
  .hvac .art-box { width: min(100%, 228px); }
  .hvac { gap: 7px; }
  .hvac .row { padding-top: 8px; }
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
  .big-text { font-size: 1.45em; font-weight: 300; line-height: 1.1; }
  .big-text .cap { display: block; font-size: 0.5em; letter-spacing: 0.08em; text-transform: uppercase; color: var(--secondary-text-color); }
  .relation { text-align: right; max-width: 62%; }
  .comfort { margin-top: 2px; }
  .warm { color: var(--sc-heat); }
  .holo-head.tabs { display: flex; gap: 10px; }
  .holo-head .tab { cursor: pointer; display: inline-flex; align-items: center; gap: 4px; padding-bottom: 1px; }
  .holo-head .tab.active { color: var(--primary-text-color); box-shadow: inset 0 -1px 0 var(--sc-line); }
  .tab-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--sc-ok); }
  .tab-dot.l0, .tab-dot.lx { background: var(--sc-face-3); border: 1px solid var(--sc-soft); }
  .tab-dot.l1 { opacity: 0.35; }
  .tab-dot.l2 { opacity: 0.7; }
  .ac .rad .face { stroke-width: 0.9; }
  .ac .pipe.return { stroke: var(--sc-soft); }
  .ac .soil { fill: var(--sc-face); }
  .ac .ground { fill: none; stroke: var(--sc-line); stroke-width: 1.2; }
  .ac .edge.soft { stroke: var(--sc-soft); }
  .ac .bore { fill: none; stroke: var(--sc-soft); stroke-width: 0.8; stroke-dasharray: 3 3; }
  /* Warm water (or brine) dots one every 8 units, the distance sc-flow moves them per loop. */
  .illu .flow.water, .illu .flow.brine, .illu .flow.rise { stroke-width: 3.2; stroke-dasharray: 0.01 7.99; }
  .illu .flow.water, .illu .flow.rise { stroke: var(--sc-heat); }
  .illu .flow.brine { stroke: var(--sc-info); }
  .tank .water { fill-opacity: 0.35; }
  .tank.unknown .water { fill: var(--sc-face-2); fill-opacity: 1; }
  .tank .water-top { stop-color: color-mix(in srgb, var(--sc-heat) var(--sc-warm), var(--sc-info)); }
  .tank .water-bottom { stop-color: color-mix(in srgb, var(--sc-heat) calc(var(--sc-warm) * 0.5), var(--sc-info)); }
  .tank .element { fill: none; stroke: var(--sc-line); stroke-width: 2; stroke-linecap: round; }
  .tank .element.coil { stroke-width: 1.3; }
  .tank .element.on { stroke: var(--sc-heat); }
  .tank .lamp { fill: var(--sc-face-3); stroke: var(--sc-soft); stroke-width: 0.6; }
  .tank .lamp.on { fill: var(--sc-heat); stroke: var(--sc-heat); }
  .boiler .flame { fill: var(--sc-face-3); stroke: var(--sc-line); stroke-width: 0.9; }
  .boiler .flame.on { fill: var(--sc-heat); fill-opacity: 0.35; stroke: var(--sc-heat); }
  .boiler .lump { fill: var(--sc-soft); }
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
