/*
 * Solar Cube Flow panel card.
 *
 * The site's flows as a Sankey (solar-cube-energy-sankey-card, embedded, with the
 * devices behind each source and sink), in the tiles and colours of the EV and
 * HVAC panels. A Power / Energy toggle beside the
 * title: Power (the default) shows the power flowing now, with a slider back
 * over the last 24 hours (-24 h, -12 h, -6 h, -3 h, -1 h, now) and, at now, a
 * ring beside the time counting down to the next refresh; Energy shows the
 * energy of a chosen period, with a period selector (day, week, month, year;
 * previous, next, today and a date picker).
 *
 * Periods are calendar periods in the time zone the user's profile asks for
 * (Home Assistant's "server" or the browser's), weeks from the profile's first
 * weekday. A period that includes now moves on by itself at its end.
 *
 * Plain custom element, no build step and no third-party code.
 */

const FLOW_TEXTS = {
  en: {
    title: "Streams",
    modes: { power: "Power", energy: "Energy" },
    mode: "Show",
    units: { day: "Day", week: "Week", month: "Month", year: "Year" },
    today: "Today",
    previous: "Previous period",
    next: "Next period",
    pick: "Choose a date",
    period: "Period",
    now: "Now",
    yesterday: "yesterday",
    moment: "Moment of the last 24 hours",
    ago: (hours, minutes) => `−${hours ? `${hours} h` : ""}${hours && minutes ? " " : ""}${minutes ? `${minutes} min` : ""}`,
  },
  pl: {
    title: "Strumienie",
    modes: { power: "Moc", energy: "Energia" },
    mode: "Pokaż",
    units: { day: "Dzień", week: "Tydzień", month: "Miesiąc", year: "Rok" },
    today: "Dziś",
    previous: "Poprzedni okres",
    next: "Następny okres",
    pick: "Wybierz datę",
    period: "Okres",
    now: "Teraz",
    yesterday: "wczoraj",
    moment: "Chwila z ostatnich 24 godzin",
    ago: (hours, minutes) => `−${hours ? `${hours} h` : ""}${hours && minutes ? " " : ""}${minutes ? `${minutes} min` : ""}`,
  },
};

const UNITS = ["day", "week", "month", "year"];
const MODES = ["power", "energy"];
const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
// The unit chosen last is kept in the browser
const UNIT_STORAGE_KEY = "solar-cube-flow-unit";
// How often a period that includes now is checked for its end, and the clock
// beside the power slider set again
const ROLLOVER_CHECK_MS = 15 * 1000;
const SANKEY_HEIGHT = 440;
// The power slider: hours ago at its evenly spaced ticks, finer towards now
const SLIDER_TICKS = [24, 12, 6, 3, 1, 0];
const SLIDER_STEPS = 100; // per tick interval
// A release this close to a tick (in slider steps) lands on it
const SLIDER_SNAP = 6;
// While the slider moves, the moment is asked for once it rests this long
const SLIDER_DEBOUNCE_MS = 250;
const SANKEY_TAG = "solar-cube-energy-sankey-card";
// Sent by the power Sankey after each answer: {next: when it asks again, period}
const FLOW_REFRESH_EVENT = "solar-cube-power-refresh";
// The countdown ring's radius in its 24 x 24 box, and so its length
const RING_RADIUS = 9.5;
const RING_LENGTH = 2 * Math.PI * RING_RADIUS;

/* A calendar date {year, month (0-11), day}, normalised (day 0 = the last day of
 * the month before, month 12 = January of the year after, ...). */
function civil(year, month, day) {
  const date = new Date(Date.UTC(year, month, day));
  return { year: date.getUTCFullYear(), month: date.getUTCMonth(), day: date.getUTCDate() };
}

/* The first day of the `unit` period that contains the calendar date `date`;
 * weeks start on `firstWeekday` (0 = Sunday ... 6 = Saturday). */
function periodStart(unit, date, firstWeekday = 1) {
  if (unit === "year") return civil(date.year, 0, 1);
  if (unit === "month") return civil(date.year, date.month, 1);
  if (unit === "week") {
    const weekday = new Date(Date.UTC(date.year, date.month, date.day)).getUTCDay();
    return civil(date.year, date.month, date.day - ((weekday - firstWeekday + 7) % 7));
  }
  return civil(date.year, date.month, date.day);
}

/* Minutes ago at slider value `value` (0 = 24 h ago ... max = now), linear
 * between the ticks, to the minute. */
function sliderMinutes(value) {
  const position = Math.min(Math.max(value / SLIDER_STEPS, 0), SLIDER_TICKS.length - 1);
  const index = Math.min(Math.floor(position), SLIDER_TICKS.length - 2);
  const fraction = position - index;
  const hours = SLIDER_TICKS[index] + (SLIDER_TICKS[index + 1] - SLIDER_TICKS[index]) * fraction;
  return Math.round(hours * 60);
}

/* The slider value of a tick close to `value`, or `value` itself. */
function snapSlider(value) {
  const tick = Math.round(value / SLIDER_STEPS) * SLIDER_STEPS;
  return Math.abs(tick - value) <= SLIDER_SNAP ? tick : value;
}

/* The first day of the period `steps` periods after the one starting at `start`. */
function shiftPeriod(unit, start, steps) {
  if (unit === "year") return civil(start.year + steps, 0, 1);
  if (unit === "month") return civil(start.year, start.month + steps, 1);
  if (unit === "week") return civil(start.year, start.month, start.day + 7 * steps);
  return civil(start.year, start.month, start.day + steps);
}

const wallFormatters = new Map();

/* The calendar date and time an instant shows in `timeZone`. */
function wallClock(date, timeZone) {
  let formatter = wallFormatters.get(timeZone);
  if (!formatter) {
    formatter = new Intl.DateTimeFormat("en-US", {
      timeZone, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
      hour: "numeric", minute: "numeric", second: "numeric",
    });
    wallFormatters.set(timeZone, formatter);
  }
  const parts = {};
  for (const part of formatter.formatToParts(date)) {
    if (part.type !== "literal") parts[part.type] = Number(part.value);
  }
  return {
    year: parts.year, month: parts.month - 1, day: parts.day,
    hour: parts.hour % 24, minute: parts.minute, second: parts.second,
  };
}

/* The instant the calendar date `date` begins in `timeZone`. */
function zonedMidnight(date, timeZone) {
  const wanted = Date.UTC(date.year, date.month, date.day);
  let guess = wanted;
  // Two corrections are enough for any offset; a third covers a change of offset
  // between the guesses.
  for (let i = 0; i < 3; i += 1) {
    const shown = wallClock(new Date(guess), timeZone);
    const diff = Date.UTC(shown.year, shown.month, shown.day, shown.hour, shown.minute, shown.second) - wanted;
    if (diff === 0) break;
    guess -= diff;
  }
  return new Date(guess);
}

/* The instants [start, end) of the `unit` period starting on the date `start`. */
function periodRange(unit, start, timeZone) {
  return {
    start: zonedMidnight(start, timeZone),
    end: zonedMidnight(shiftPeriod(unit, start, 1), timeZone),
  };
}

function flowEscape(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

/* Material Design Icons paths, so the controls need no icon set. */
const ICONS = {
  previous: "M15.41,16.58L10.83,12L15.41,7.41L14,6L8,12L14,18L15.41,16.58Z",
  next: "M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z",
  calendar: "M19,19H5V8H19M16,1V3H8V1H6V3H5C3.89,3 3,3.89 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5C21,3.89 20.1,3 19,3H18V1M17,12H12V17H17V12Z",
};

const icon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name]}"/></svg>`;

const FLOW_STYLE = `
  :host { display: block; }
  ha-card { display: block; padding: 12px; background: var(--ha-card-background, var(--card-background-color)); }
  ha-card.light {
    --sc-line: #0b6e88; --sc-soft: rgba(11, 110, 136, 0.38);
    --sc-face: rgba(11, 110, 136, 0.05); --sc-face-2: rgba(11, 110, 136, 0.11); --sc-face-3: rgba(11, 110, 136, 0.18);
    --sc-tile: color-mix(in srgb, var(--primary-text-color, #212121) 3%, var(--card-background-color, #fff));
    --sc-border: rgba(11, 110, 136, 0.16); --sc-on-line: #ffffff; --sc-toggle: #ffffff;
  }
  ha-card.dark {
    --sc-line: #5fd3ec; --sc-soft: rgba(95, 211, 236, 0.4);
    --sc-face: rgba(95, 211, 236, 0.06); --sc-face-2: rgba(95, 211, 236, 0.12); --sc-face-3: rgba(95, 211, 236, 0.2);
    --sc-tile: color-mix(in srgb, #5fd3ec 5%, var(--card-background-color, #1c1c1c));
    --sc-border: rgba(95, 211, 236, 0.2); --sc-on-line: #0b1f24;
    --sc-toggle: color-mix(in srgb, #ffffff 9%, var(--card-background-color, #1c1c1c));
  }
  .columns { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); }
  .column {
    border-radius: 14px; padding: 14px; color: var(--primary-text-color); display: flex; flex-direction: column; gap: 10px;
    background: var(--secondary-background-color); background: var(--sc-tile); border: 1px solid var(--sc-border);
  }
  .dark .column { background-image: radial-gradient(120% 55% at 50% 0%, rgba(95, 211, 236, 0.07), transparent 70%); }
  /* Title and toggle | the power slider, in the middle | the moment or the period controls */
  .bar { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 10px 24px; min-height: 44px; }
  .middle { display: flex; justify-content: center; min-width: 0; }
  .end { display: flex; justify-content: flex-end; }
  .heading { display: flex; align-items: center; gap: 16px; min-width: 0; }
  .name { font-weight: 600; letter-spacing: 0.02em; font-size: 20px; }
  /* Power / Energy: the Solar Cube design's pill toggle */
  .mode { display: inline-flex; gap: 2px; padding: 4px; border-radius: 999px; background: var(--sc-toggle); box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1); }
  .mode button { font: inherit; font-size: 15px; font-weight: 700; border: 0; border-radius: 999px; padding: 7px 18px; background: none; color: var(--secondary-text-color); cursor: pointer; }
  .mode button[data-mode="power"][aria-pressed="true"] { background: linear-gradient(90deg, #ffd43b, #ffa920); color: #1f1f1f; }
  .mode button[data-mode="energy"][aria-pressed="true"] { background: linear-gradient(90deg, #ee8a3c, #c0392b); color: #ffffff; }
  .mode button:not([aria-pressed="true"]):hover { color: var(--primary-text-color); }
  .range { min-width: 9em; text-align: center; font-size: 14px; color: var(--primary-text-color); padding: 0 4px; }
  .range::first-letter { text-transform: uppercase; }
  [hidden] { display: none !important; }
  /* Power: the moment slider */
  .track { width: 100%; max-width: 560px; min-width: 240px; }
  /* The moment, as the title */
  .when { font-weight: 600; letter-spacing: 0.02em; font-size: 20px; color: var(--primary-text-color); white-space: nowrap; font-variant-numeric: tabular-nums; }
  /* At now: a ring left of the time, emptying until the next refresh */
  .now { display: flex; align-items: center; gap: 10px; }
  .countdown { width: 20px; height: 20px; flex: none; transform: rotate(-90deg); }
  .countdown circle { fill: none; stroke-width: 3; }
  .countdown .ring-track { stroke: var(--sc-border); }
  .countdown .ring { stroke: var(--sc-line); stroke-dasharray: ${RING_LENGTH.toFixed(2)}; animation-name: sc-countdown; animation-timing-function: linear; animation-fill-mode: forwards; }
  @keyframes sc-countdown { from { stroke-dashoffset: 0; } to { stroke-dashoffset: -${RING_LENGTH.toFixed(2)}; } }
  .track input { width: 100%; margin: 0; accent-color: var(--sc-line); cursor: pointer; }
  .ticks { display: flex; justify-content: space-between; padding: 0 8px; margin-top: 2px; }
  .ticks span { width: 0; display: flex; justify-content: center; white-space: nowrap; font-size: 11px; color: var(--secondary-text-color); }
  @media (max-width: 900px) {
    .bar { grid-template-columns: auto auto; justify-content: space-between; }
    .middle { grid-column: 1 / -1; grid-row: 2; }
    .track { max-width: none; min-width: 0; }
  }
  @media (max-width: 600px) { .bar { grid-template-columns: 1fr; } .end { justify-content: flex-start; } }
  .controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .units { display: inline-flex; border: 1px solid var(--sc-soft); border-radius: 18px; overflow: hidden; }
  .units button { font: inherit; font-size: 13px; border: 0; background: none; color: var(--primary-text-color); padding: 6px 12px; cursor: pointer; }
  .units button + button { border-left: 1px solid var(--sc-border); }
  .units button[aria-pressed="true"] { background: var(--sc-line); color: var(--sc-on-line); font-weight: 600; }
  .units button:not([aria-pressed="true"]):hover { background: var(--sc-face-2); }
  .nav { display: inline-flex; align-items: center; gap: 4px; }
  .nav button, .nav .pick { box-sizing: border-box; font: inherit; font-size: 13px; display: inline-flex; align-items: center; justify-content: center; gap: 4px;
    min-width: 32px; height: 32px; padding: 0 8px; border-radius: 16px; border: 1px solid var(--sc-border); background: var(--sc-face); color: var(--sc-line); cursor: pointer; }
  .nav button:hover:not(:disabled), .nav .pick:hover { background: var(--sc-face-3); }
  .nav button:disabled { opacity: 0.38; cursor: default; }
  .nav button.today[aria-pressed="true"] { border-color: var(--sc-line); }
  .nav svg { width: 20px; height: 20px; fill: currentColor; }
  .pick { position: relative; }
  .pick input { position: absolute; inset: 0; opacity: 0; width: 100%; height: 100%; border: 0; padding: 0; cursor: pointer; }
  .pick input::-webkit-calendar-picker-indicator { position: absolute; inset: 0; width: 100%; height: 100%; cursor: pointer; }
  button:focus-visible, .pick input:focus-visible + svg { outline: 2px solid var(--sc-line); outline-offset: 2px; }
  @media (max-width: 600px) { .bar { flex-direction: column; align-items: stretch; } .controls { justify-content: space-between; } }
`;

// Outside a browser (the unit tests in Node) only the functions above are used.
const FlowCardBase = typeof HTMLElement !== "undefined" ? HTMLElement : class {};

class SolarCubeFlowCard extends FlowCardBase {
  setConfig(config) {
    this._config = { ...(config || {}) };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._start) this._init();
    for (const sankey of Object.values(this._sankeys || {})) sankey.hass = hass;
    const signature = `${this._dark}|${this._lang}|${this._timeZone}`;
    if (signature !== this._signature) {
      this._signature = signature;
      this._render();
    }
  }

  connectedCallback() {
    if (!this._rollover) this._rollover = window.setInterval(() => this._checkRollover(), ROLLOVER_CHECK_MS);
  }

  disconnectedCallback() {
    window.clearInterval(this._rollover);
    this._rollover = undefined;
  }

  getCardSize() {
    return 9;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  static getStubConfig() {
    return {};
  }

  get _lang() {
    return (this._hass?.locale?.language || this._hass?.language || "en").toLowerCase();
  }

  get _t() {
    return this._lang.startsWith("pl") ? FLOW_TEXTS.pl : FLOW_TEXTS.en;
  }

  get _dark() {
    const themeDark = this._hass?.themes?.darkMode;
    if (typeof themeDark === "boolean") return themeDark;
    return Boolean(window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  }

  /* The time zone the user's profile asks dates to be shown in. */
  get _timeZone() {
    const browser = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return this._hass?.locale?.time_zone === "server" && this._hass?.config?.time_zone
      ? this._hass.config.time_zone
      : browser;
  }

  /* 0 = Sunday ... 6 = Saturday: the profile's choice, else the language's. */
  get _firstWeekday() {
    const chosen = WEEKDAYS.indexOf(this._hass?.locale?.first_weekday);
    if (chosen >= 0) return chosen;
    try {
      const locale = new Intl.Locale(this._lang);
      const info = locale.getWeekInfo?.() || locale.weekInfo;
      if (info?.firstDay) return info.firstDay % 7;
    } catch (err) {
      // An unknown language: Monday
    }
    return 1;
  }

  _today() {
    return wallClock(new Date(), this._timeZone);
  }

  _init() {
    let unit = this._config?.period;
    try {
      unit = window.localStorage?.getItem(UNIT_STORAGE_KEY) || unit;
    } catch (err) {
      // Storage blocked: the configured or default unit
    }
    this._unit = UNITS.includes(unit) ? unit : "day";
    // Power first, every time the panel opens, at now
    this._mode = MODES.includes(this._config?.mode) ? this._config.mode : "power";
    this._slider = SLIDER_STEPS * (SLIDER_TICKS.length - 1);
    this._start = periodStart(this._unit, this._today(), this._firstWeekday);
  }

  _range() {
    return periodRange(this._unit, this._start, this._timeZone);
  }

  _includesNow() {
    const { start, end } = this._range();
    const now = Date.now();
    return start.getTime() <= now && now < end.getTime();
  }

  /* A period that includes now moves on with it, e.g. at midnight to the new day. */
  _checkRollover() {
    // The clock beside the slider at now
    if (this._mode === "power" && !sliderMinutes(this._slider ?? 0)) this._showMoment();
    if (!this._start || !this._following || this._mode !== "energy") return;
    const current = periodStart(this._unit, this._today(), this._firstWeekday);
    if (current.year !== this._start.year || current.month !== this._start.month || current.day !== this._start.day) {
      this._select(this._unit, current);
    }
  }

  _select(unit, start) {
    this._unit = unit;
    this._start = periodStart(unit, start, this._firstWeekday);
    try {
      window.localStorage?.setItem(UNIT_STORAGE_KEY, unit);
    } catch (err) {
      // Storage blocked: the unit is not remembered
    }
    this._render();
  }

  _label() {
    const { start, end } = this._range();
    const timeZone = this._timeZone;
    const lang = this._lang;
    const lastDay = new Date(end.getTime() - 1);
    if (this._unit === "day") {
      return new Intl.DateTimeFormat(lang, { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone }).format(start);
    }
    if (this._unit === "week") {
      const format = new Intl.DateTimeFormat(lang, { day: "numeric", month: "short", year: "numeric", timeZone });
      return format.formatRange ? format.formatRange(start, lastDay) : `${format.format(start)} – ${format.format(lastDay)}`;
    }
    if (this._unit === "month") {
      return new Intl.DateTimeFormat(lang, { month: "long", year: "numeric", timeZone }).format(start);
    }
    return new Intl.DateTimeFormat(lang, { year: "numeric", timeZone }).format(start);
  }

  _render() {
    if (!this._hass || !this._start) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (event) => this._onClick(event));
      this.shadowRoot.addEventListener("change", (event) => this._onPick(event));
      this.shadowRoot.addEventListener("input", (event) => this._onSlide(event, false));
      this.shadowRoot.addEventListener("change", (event) => this._onSlide(event, true));
      this.shadowRoot.innerHTML = `<style>${FLOW_STYLE}</style>
        <ha-card>
          <div class="columns">
            <section class="column toolbar"></section>
            <section class="column flow"><div class="power"></div><div class="energy" hidden></div></section>
          </div>
        </ha-card>`;
    }
    // The Sankey card is a script of its own and may load after this one; values set
    // on an element before its class is defined would hide the class's setters.
    // The energy one is made the first time Energy is chosen.
    if (customElements.get(SANKEY_TAG)) {
      this._sankeys = this._sankeys || {};
      for (const mode of this._mode === "energy" ? MODES : ["power"]) {
        if (this._sankeys[mode]) continue;
        const sankey = document.createElement(SANKEY_TAG);
        sankey.setConfig({ embedded: true, mode, devices: true, home_name: true, height: this._config?.height || SANKEY_HEIGHT });
        if (mode === "power") {
          sankey.addEventListener(FLOW_REFRESH_EVENT, (event) => {
            this._refresh = event.detail;
            // The time beside the ring with each refresh
            this._showMoment();
          });
        }
        this.shadowRoot.querySelector(`.flow .${mode}`).appendChild(sankey);
        this._sankeys[mode] = sankey;
      }
    } else if (!this._waiting) {
      this._waiting = customElements.whenDefined(SANKEY_TAG).then(() => this._render());
    }
    const t = this._t;
    this.shadowRoot.querySelector("ha-card").className = this._dark ? "dark" : "light";
    const range = this._range();
    const now = new Date();
    this._following = this._includesNow();
    const today = wallClock(now, this._timeZone);
    const max = `${today.year}-${String(today.month + 1).padStart(2, "0")}-${String(today.day).padStart(2, "0")}`;
    const energy = this._mode === "energy";
    const units = UNITS.map((unit) => `<button type="button" data-unit="${unit}" aria-pressed="${unit === this._unit}">${flowEscape(t.units[unit])}</button>`).join("");
    const modes = MODES.map((mode) => `<button type="button" data-mode="${mode}" aria-pressed="${mode === this._mode}">${flowEscape(t.modes[mode])}</button>`).join("");
    this.shadowRoot.querySelector(".toolbar").innerHTML = `
      <div class="bar">
        <div class="heading">
          <div class="name">${flowEscape(this._config?.title || t.title)}</div>
          <div class="mode" role="group" aria-label="${flowEscape(t.mode)}">${modes}</div>
        </div>
        <div class="middle">
          <div class="track"${energy ? " hidden" : ""}>
            <input type="range" class="moment" min="0" max="${SLIDER_STEPS * (SLIDER_TICKS.length - 1)}" step="1" value="${this._slider}" aria-label="${flowEscape(t.moment)}">
            <div class="ticks">${SLIDER_TICKS.map((hours) => `<span>−${hours} h</span>`).join("")}</div>
          </div>
        </div>
        <div class="end">
        <div class="now"${energy ? " hidden" : ""}>
          <svg class="countdown" viewBox="0 0 24 24" aria-hidden="true" hidden></svg>
          <div class="when" aria-live="polite"></div>
        </div>
        <div class="controls"${energy ? "" : " hidden"}>
          <div class="units" role="group" aria-label="${flowEscape(t.period)}">${units}</div>
          <div class="nav">
            <button type="button" data-step="-1" aria-label="${flowEscape(t.previous)}" title="${flowEscape(t.previous)}">${icon("previous")}</button>
            <div class="range" aria-live="polite">${flowEscape(this._label())}</div>
            <button type="button" data-step="1" aria-label="${flowEscape(t.next)}" title="${flowEscape(t.next)}"${range.end.getTime() > now.getTime() ? " disabled" : ""}>${icon("next")}</button>
            <button type="button" class="today" data-today="1" aria-pressed="${this._following}">${flowEscape(t.today)}</button>
            <label class="pick" title="${flowEscape(t.pick)}"><input type="date" max="${max}" aria-label="${flowEscape(t.pick)}">${icon("calendar")}</label>
          </div>
        </div>
        </div>
      </div>`;
    this._showMoment();
    this.shadowRoot.querySelector(".flow .power").hidden = energy;
    this.shadowRoot.querySelector(".flow .energy").hidden = !energy;
    const sankeys = this._sankeys || {};
    if (sankeys.power) {
      sankeys.power.hass = this._hass;
      sankeys.power.at = this._moment();
      // Asked for every 10 s only while the Power view is shown
      sankeys.power.active = !energy;
    }
    if (sankeys.energy) {
      sankeys.energy.hass = this._hass;
      sankeys.energy.period = { start: range.start, end: new Date(range.end.getTime() - 1) };
    }
  }

  _onClick(event) {
    const path = event.composedPath();
    const button = path.find((element) => element.dataset && (element.dataset.mode || element.dataset.unit || element.dataset.step || element.dataset.today));
    if (!button || button.disabled) return;
    if (button.dataset.mode) {
      this._mode = button.dataset.mode;
      this._render();
    } else if (button.dataset.unit) {
      // The new unit's period that contains the first day of the current one
      this._select(button.dataset.unit, this._start);
    } else if (button.dataset.today) {
      this._select(this._unit, this._today());
    } else {
      this._select(this._unit, shiftPeriod(this._unit, this._start, Number(button.dataset.step)));
    }
  }

  /* The slider's moment: null for now, else the minute that many minutes ago. */
  _moment() {
    const minutes = sliderMinutes(this._slider);
    if (!minutes) return null;
    if (!this._momentAt || this._momentAt.minutes !== minutes) {
      const at = new Date(Date.now() - minutes * 60000);
      at.setSeconds(0, 0);
      this._momentAt = { minutes, at };
    }
    return this._momentAt.at;
  }

  /* The moment in words beside the slider: now, or the time and how long ago. */
  _showMoment() {
    const when = this.shadowRoot?.querySelector(".when");
    const input = this.shadowRoot?.querySelector("input.moment");
    if (!when) return;
    const t = this._t;
    const minutes = sliderMinutes(this._slider);
    // The exact time shown: now, or the slider's moment (the day before: "yesterday")
    const at = minutes ? this._moment() : new Date();
    const time = new Intl.DateTimeFormat(this._lang, { hour: "2-digit", minute: "2-digit", timeZone: this._timeZone }).format(at);
    const today = wallClock(new Date(), this._timeZone);
    const day = wallClock(at, this._timeZone);
    const sameDay = today.year === day.year && today.month === day.month && today.day === day.day;
    when.textContent = sameDay ? time : `${t.yesterday} ${time}`;
    const spoken = minutes ? `${when.textContent}, ${t.ago(Math.floor(minutes / 60), minutes % 60)}` : `${t.now}, ${time}`;
    if (input) input.setAttribute("aria-valuetext", spoken);
    this._showCountdown();
  }

  /* The ring left of the time: at now in the Power view, from the last answer
   * to the next question. Drawn again only for a new answer (or after being
   * hidden), so the countdown runs on by itself in between. */
  _showCountdown() {
    const ring = this.shadowRoot?.querySelector(".countdown");
    if (!ring) return;
    const refresh = this._refresh;
    const shown = this._mode === "power" && !sliderMinutes(this._slider ?? 0) && Boolean(refresh?.next);
    // An SVG element has no hidden property, only the attribute
    ring.toggleAttribute("hidden", !shown);
    if (!shown) {
      delete ring.dataset.next;
      return;
    }
    if (ring.dataset.next === String(refresh.next)) return;
    ring.dataset.next = String(refresh.next);
    const elapsed = Math.min(Math.max(refresh.period - (refresh.next - Date.now()), 0), refresh.period);
    ring.innerHTML = `<circle class="ring-track" cx="12" cy="12" r="${RING_RADIUS}"/>
      <circle class="ring" cx="12" cy="12" r="${RING_RADIUS}" style="animation-duration:${refresh.period}ms;animation-delay:-${Math.round(elapsed)}ms"/>`;
  }

  /* Moving the slider: the words at once, the moment once it rests; let go near
   * a tick, it lands on it. The toolbar is not redrawn, so dragging goes on. */
  _onSlide(event, released) {
    const input = event.composedPath().find((element) => element.classList?.contains("moment"));
    if (!input) return;
    this._slider = released ? snapSlider(Number(input.value)) : Number(input.value);
    if (released) input.value = String(this._slider);
    this._momentAt = undefined;
    this._showMoment();
    window.clearTimeout(this._slideTimer);
    const apply = () => {
      if (this._sankeys?.power) this._sankeys.power.at = this._moment();
    };
    if (released) apply();
    else this._slideTimer = window.setTimeout(apply, SLIDER_DEBOUNCE_MS);
  }

  _onPick(event) {
    const input = event.composedPath().find((element) => element instanceof HTMLInputElement && element.type === "date");
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(input?.value || "");
    if (!match) return;
    this._select(this._unit, civil(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  }
}

if (typeof customElements !== "undefined" && !customElements.get("solar-cube-flow-card")) {
  customElements.define("solar-cube-flow-card", SolarCubeFlowCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "solar-cube-flow-card",
    name: "Solar Cube Flow",
    description: "The energy flow of a chosen day, week, month or year, with its own period selector.",
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { civil, periodStart, shiftPeriod, wallClock, zonedMidnight, periodRange, sliderMinutes, snapSlider, SLIDER_TICKS, SLIDER_STEPS };
}
