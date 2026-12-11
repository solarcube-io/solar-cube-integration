/*
 * Solar Cube EV card.
 *
 * Shows the site's EV chargers side by side (up to `max_chargers`, default 3)
 * and, next to them, the grid connection per phase and the battery. It finds
 * the chargers itself through the attributes the Solar Cube integration puts
 * on their entities (solar_cube_charger / solar_cube_role), and the site values
 * through solar_cube_key, so renamed entity ids do not matter and a charger
 * added later shows up without editing the dashboard.
 *
 * Plain custom element, no build step and no third-party code.
 */

const TEXTS = {
  en: {
    charger: "Charger",
    noChargers: "No EV chargers found. The panel shows the OpenEMS chargers (evcs0, evcs1, ...) once they report.",
    vehicleConnected: "Vehicle connected",
    noVehicle: "No vehicle",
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
    grid: "Grid",
    battery: "Battery",
    gridTitle: "Grid connection",
    home: "House load",
    fromPv: "PV",
    fromBattery: "Battery",
    fromGrid: "Grid",
    chargersNow: "incl. chargers",
    today: "Today",
    perPhase: "per phase",
    importing: "import",
    exporting: "export",
    charging: "charging",
    discharging: "discharging",
  },
  pl: {
    charger: "Ładowarka",
    noChargers: "Nie znaleziono ładowarek. Panel pokaże ładowarki z OpenEMS (evcs0, evcs1, ...), gdy zaczną przesyłać dane.",
    vehicleConnected: "Pojazd podłączony",
    noVehicle: "Brak pojazdu",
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
    grid: "Sieć",
    battery: "Bateria",
    gridTitle: "Przyłącze",
    home: "Obciążenie domu",
    fromPv: "PV",
    fromBattery: "Bateria",
    fromGrid: "Sieć",
    chargersNow: "w tym ładowarki",
    today: "Dziś",
    perPhase: "na fazę",
    importing: "pobór",
    exporting: "oddawanie",
    charging: "ładowanie",
    discharging: "rozładowanie",
  },
};

// A recommended charging run starts at this advice level (see load_advice.py).
const RECOMMENDED_LEVEL = 2;
const PHASE_KEYS = ["grid_active_power_l1", "grid_active_power_l2", "grid_active_power_l3"];
const NOMINAL_VOLTAGE = 230;

function num(stateObj) {
  if (!stateObj) return null;
  const value = Number(stateObj.state);
  return Number.isFinite(value) ? value : null;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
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

  _time(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "--:--";
    return date.toLocaleTimeString(this._hass?.locale?.language || undefined, { hour: "2-digit", minute: "2-digit" });
  }

  /* Next recommended charging window from the plan's EV advice. */
  _window(keys) {
    const advice = this._state(keys.ev_charge_advice);
    const runs = advice?.attributes?.upcoming || [];
    const now = Date.now();
    const run = runs.find((r) => r.level !== null && r.level >= RECOMMENDED_LEVEL && Date.parse(r.end) > now);
    if (!run) return { start: "--:--", stop: "--:--" };
    const started = Date.parse(run.start) <= now;
    return { start: started ? this._t.now : this._time(run.start), stop: this._time(run.end) };
  }

  _chargerTone(statusObj, problemObj) {
    if (problemObj?.state === "on" || statusObj?.state === "error") return "error";
    if (statusObj?.state === "charging") return "charging";
    if (["ready", "limit_reached", "rejected"].includes(statusObj?.state)) return "connected";
    return "idle";
  }

  _chargerColumn(charger, chargeWindow) {
    const t = this._t;
    const r = charger.roles;
    const status = this._state(r.status);
    const power = this._power(num(this._state(r.power)));
    const current = num(this._state(r.current));
    const connected = this._state(r.vehicle_connected);
    const problem = this._state(r.problem);
    const session = num(this._state(r.session_energy));
    const total = num(this._state(r.total_energy));
    const limit = this._power(num(this._state(r.charge_power_limit)));
    const mode = this._state(r.charge_mode);
    const smart = this._state(r.smart_charging);
    const target = smart?.attributes?.charge_power_target;
    const tone = this._chargerTone(status, problem);
    // The status already says "no vehicle"; the line below only adds a plugged-in vehicle.
    const connectedText = connected?.state === "on" && status?.state !== "ready" ? t.vehicleConnected : "";
    // The plan's charging window only concerns a charger Solar Cube controls.
    const times = !smart || smart.state === "not_managed" ? { start: "—", stop: "—" } : chargeWindow;
    return `
      <section class="column">
        <div class="top">
          <div class="name"><ha-icon icon="mdi:ev-station"></ha-icon><span>${escapeHtml(t.charger)} ${charger.number}</span></div>
          <div class="live">
            <div>${current === null ? "--" : current.toFixed(1)} A <ha-icon icon="mdi:sine-wave"></ha-icon></div>
            <div>${power.value} ${power.unit} <ha-icon icon="mdi:lightning-bolt"></ha-icon></div>
          </div>
        </div>
        <div class="charger ${tone}">${this._chargerSvg()}</div>
        <div class="status ${tone}">${escapeHtml(this._format(status))}</div>
        <div class="sub">${escapeHtml(connectedText)}${problem?.state === "on" ? ` · <span class="bad">${escapeHtml(t.problem)}</span>` : ""}</div>
        <div class="row split">
          <div><div class="big">${session === null ? "--" : session.toFixed(2)} kWh</div><div class="label">${escapeHtml(t.sessionEnergy)}</div></div>
          <div><div class="big">${escapeHtml(this._format(mode))}</div><div class="label">${escapeHtml(t.mode)}</div></div>
        </div>
        <div class="row smart">
          <ha-icon icon="mdi:brain"></ha-icon>
          <div><div class="value">${escapeHtml(this._format(smart))}${target !== null && target !== undefined && smart?.state !== "not_managed" ? ` <span class="label">· ${escapeHtml(t.target)} ${escapeHtml(this._power(Number(target)).value)} ${this._power(Number(target)).unit}</span>` : ""}</div>
          <div class="label">${escapeHtml(t.smart)}</div></div>
        </div>
        <div class="row time"><ha-icon icon="mdi:timer-play-outline"></ha-icon><span>${escapeHtml(t.start)}</span><span class="clock">${escapeHtml(times.start)}</span></div>
        <div class="row time"><ha-icon icon="mdi:timer-stop-outline"></ha-icon><span>${escapeHtml(t.stop)}</span><span class="clock">${escapeHtml(times.stop)}</span></div>
        <div class="foot">${escapeHtml(t.total)} ${total === null ? "--" : total.toFixed(1)} kWh · ${escapeHtml(t.limit)} ${limit.value} ${limit.unit}</div>
      </section>`;
  }

  _chargerSvg() {
    return `
      <svg viewBox="0 0 120 150" aria-hidden="true">
        <rect x="22" y="8" width="76" height="118" rx="18" class="body"/>
        <rect x="36" y="26" width="48" height="30" rx="6" class="screen"/>
        <circle cx="60" cy="88" r="17" class="socket"/>
        <circle cx="53" cy="84" r="3" class="pin"/><circle cx="67" cy="84" r="3" class="pin"/><circle cx="60" cy="95" r="3" class="pin"/>
        <rect x="40" y="132" width="40" height="8" rx="4" class="stand"/>
      </svg>`;
  }

  /* Three arcs, one per phase, filled from the bottom by the share of the phase
   * limit in use; phase 1 is the outermost (leftmost), as on the meter display. */
  _phaseArcs(phasePowers, limitAmps) {
    const radii = [94, 80, 66];
    const sweep = 110; // degrees, centred on the left
    const cx = 104;
    const cy = 100;
    const point = (deg, radius) => {
      const rad = (deg * Math.PI) / 180;
      return [cx + radius * Math.cos(rad), cy - radius * Math.sin(rad)];
    };
    const bottom = 180 + sweep / 2;
    const top = 180 - sweep / 2;
    const arcs = radii.map((radius, index) => {
      const watts = phasePowers[index];
      const amps = watts === null ? null : Math.abs(watts) / NOMINAL_VOLTAGE;
      const share = amps === null || !limitAmps ? 0 : Math.min(1, amps / limitAmps);
      const [x0, y0] = point(bottom, radius);
      const [x1, y1] = point(top, radius);
      const [xf, yf] = point(bottom - sweep * share, radius);
      const track = `<path d="M ${x0} ${y0} A ${radius} ${radius} 0 0 1 ${x1} ${y1}" class="arc-track"/>`;
      const fill = share > 0.005
        ? `<path d="M ${x0} ${y0} A ${radius} ${radius} 0 0 1 ${xf} ${yf}" class="arc-fill${share > 0.9 ? " hot" : ""}"/>`
        : "";
      const label = `<text x="${x0}" y="${y0 + 14}" text-anchor="middle" class="arc-label">${index + 1}</text>`;
      return track + fill + label;
    });
    return `<svg viewBox="0 12 80 186" class="arcs" aria-hidden="true">${arcs.join("")}</svg>`;
  }

  _gridCard(keys) {
    const t = this._t;
    const grid = num(this._state(keys.grid_active_power));
    const gridText = this._power(grid);
    const phasePowers = PHASE_KEYS.map((key) => num(this._state(keys[key])));
    const limit = num(this._state(keys.ev_phase_limit));
    const phases = phasePowers
      .map((watts, index) => `L${index + 1} ${watts === null ? "--" : (Math.abs(watts) / NOMINAL_VOLTAGE).toFixed(1)} A`)
      .join(" · ");
    return `
      <section class="column site">
        <div class="top"><div class="name"><ha-icon icon="mdi:transmission-tower"></ha-icon><span>${escapeHtml(t.gridTitle)}</span></div></div>
        <div class="grid-block">
          ${this._phaseArcs(phasePowers, limit)}
          <div class="grid-value">
            <div class="big-power">${gridText.value}<span class="unit">${gridText.unit}</span></div>
            <div class="label">${grid === null ? "" : escapeHtml(grid >= 0 ? t.importing : t.exporting)}</div>
            <div class="label">${escapeHtml(phases)}</div>
            <div class="label">${limit === null ? "" : `${escapeHtml(t.limit)} ${limit.toFixed(0)} A ${escapeHtml(t.perPhase)}`}</div>
          </div>
        </div>
      </section>`;
  }

  _batteryCard(keys) {
    const t = this._t;
    const soc = num(this._state(keys.ess_soc));
    const voltage = num(this._state(keys.battery_voltage));
    const essWatts = num(this._state(keys.ess_active_power)); // discharge positive
    const essPower = this._power(essWatts === null ? null : Math.abs(essWatts));
    const essDirection = essWatts === null || Math.abs(essWatts) < 1 ? "" : `${essWatts > 0 ? t.discharging : t.charging} `;
    const circumference = 2 * Math.PI * 52;
    const socShare = soc === null ? 0 : Math.max(0, Math.min(100, soc)) / 100;
    return `
      <section class="column site">
        <div class="top"><div class="name"><ha-icon icon="mdi:home-battery-outline"></ha-icon><span>${escapeHtml(t.battery)}</span></div></div>
        <div class="battery">
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <circle cx="60" cy="60" r="52" class="ring-track"/>
            <circle cx="60" cy="60" r="52" class="ring-fill" stroke-dasharray="${(circumference * socShare).toFixed(1)} ${circumference.toFixed(1)}" transform="rotate(-90 60 60)"/>
          </svg>
          <div class="battery-text">
            <div class="soc">${soc === null ? "--" : Math.round(soc)}<span class="unit">%</span></div>
            <div class="label">${voltage === null ? "--" : voltage.toFixed(0)} V</div>
            <div class="label">${escapeHtml(essDirection)}${essPower.value} ${essPower.unit}</div>
          </div>
        </div>
      </section>`;
  }

  /* The house load now, where it comes from (PV, battery, grid) and today's energy. */
  _homeCard(keys, chargers) {
    const t = this._t;
    const home = num(this._state(keys.consumption_active_power));
    const homeText = this._power(home);
    const pv = Math.max(0, num(this._state(keys.pv_active_power)) || 0);
    const ess = Math.max(0, num(this._state(keys.ess_active_power)) || 0);
    const grid = Math.max(0, num(this._state(keys.grid_active_power)) || 0);
    const total = pv + ess + grid;
    const parts = [
      ["pv", t.fromPv, pv],
      ["battery", t.fromBattery, ess],
      ["grid", t.fromGrid, grid],
    ];
    const bar = total > 0
      ? parts.filter(([, , watts]) => watts > 0).map(([cls, , watts]) => `<span class="seg ${cls}" style="flex:${watts}"></span>`).join("")
      : `<span class="seg empty" style="flex:1"></span>`;
    const legend = parts
      .map(([cls, label, watts]) => `<div><span class="dot ${cls}"></span>${escapeHtml(label)} <b>${this._power(watts).value} ${this._power(watts).unit}</b></div>`)
      .join("");
    const evWatts = chargers.reduce((sum, charger) => sum + (num(this._state(charger.roles.power)) || 0), 0);
    const today = num(this._state(keys.daily_consumption_energy));
    return `
      <section class="column site">
        <div class="top"><div class="name"><ha-icon icon="mdi:home-lightning-bolt-outline"></ha-icon><span>${escapeHtml(t.home)}</span></div></div>
        <div class="home-value">
          <div class="big-power"><ha-icon icon="mdi:home-outline"></ha-icon>${homeText.value}<span class="unit">${homeText.unit}</span></div>
          ${evWatts > 0 ? `<div class="label">${escapeHtml(t.chargersNow)} ${this._power(evWatts).value} ${this._power(evWatts).unit}</div>` : ""}
        </div>
        <div class="bar">${bar}</div>
        <div class="legend">${legend}</div>
        <div class="foot">${escapeHtml(t.today)} ${today === null ? "--" : today.toFixed(1)} kWh</div>
      </section>`;
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const { chargers, keys } = this._discover();
    const chargeWindow = this._window(keys);
    // Top row: grid, battery, house; the chargers below, one per column.
    const site = this._gridCard(keys) + this._batteryCard(keys) + this._homeCard(keys, chargers);
    const columns = chargers.length
      ? chargers.map((charger) => this._chargerColumn(charger, chargeWindow)).join("")
      : `<section class="column empty wide">${escapeHtml(this._t.noChargers)}</section>`;
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card><div class="columns">${site}${columns}</div></ha-card>`;
  }
}

const STYLE = `
  ha-card { display: block; padding: 12px; background: var(--ha-card-background, var(--card-background-color)); }
  .columns { display: grid; gap: 12px; grid-template-columns: repeat(3, minmax(0, 1fr)); }
  @media (max-width: 900px) { .columns { grid-template-columns: 1fr; } }
  .wide { grid-column: 1 / -1; }
  .column { border-radius: 14px; padding: 14px; background: var(--secondary-background-color); color: var(--primary-text-color); display: flex; flex-direction: column; gap: 10px; }
  .column.empty { color: var(--secondary-text-color); justify-content: center; text-align: center; min-height: 200px; }
  .top { display: flex; justify-content: space-between; align-items: flex-start; }
  .name { display: flex; align-items: center; gap: 6px; font-weight: 600; }
  .live { text-align: right; font-size: 0.95em; line-height: 1.6; }
  .live ha-icon, .name ha-icon, .row ha-icon { --mdc-icon-size: 18px; }
  .charger { display: flex; justify-content: center; }
  .charger svg { width: 110px; height: 135px; }
  .charger .body { fill: #2b2d31; stroke: var(--divider-color); stroke-width: 2; }
  .charger .screen { fill: #0c1a24; }
  .charger .socket { fill: #18191c; stroke-width: 4; stroke: var(--disabled-text-color); }
  .charger .pin { fill: #555; }
  .charger .stand { fill: #3a3c41; }
  .charger.charging .socket { stroke: var(--success-color, #43a047); }
  .charger.connected .socket { stroke: var(--info-color, #039be5); }
  .charger.error .socket { stroke: var(--error-color, #db4437); }
  .status { text-align: center; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; font-size: 1.15em; }
  .status.charging { color: var(--success-color, #43a047); }
  .status.error { color: var(--error-color, #db4437); }
  .sub { text-align: center; color: var(--secondary-text-color); font-size: 0.8em; text-transform: uppercase; min-height: 1em; }
  .bad { color: var(--error-color, #db4437); }
  .row { border-top: 1px solid var(--divider-color); padding-top: 10px; display: flex; gap: 10px; align-items: center; }
  .row.split > div { flex: 1; text-align: center; }
  .row.split > div + div { border-left: 1px solid var(--divider-color); }
  .big { font-size: 1.25em; font-weight: 600; }
  .label { color: var(--secondary-text-color); font-size: 0.8em; }
  .value { font-weight: 600; }
  .time span:first-of-type { flex: 1; }
  .clock { font-variant-numeric: tabular-nums; background: var(--card-background-color); border-radius: 8px; padding: 2px 8px; }
  .foot { color: var(--secondary-text-color); font-size: 0.75em; text-align: center; }
  .grid-block { display: flex; align-items: center; gap: 8px; }
  .arcs { width: 78px; height: 180px; flex: none; }
  .arc-track { fill: none; stroke: rgba(74, 127, 208, 0.25); stroke-width: 7; stroke-linecap: round; }
  .arc-fill { fill: none; stroke: #4a7fd0; stroke-width: 7; stroke-linecap: round; }
  .arc-fill.hot { stroke: var(--error-color, #db4437); }
  .arc-label { fill: var(--secondary-text-color); font-size: 11px; }
  .grid-value { display: flex; flex-direction: column; gap: 2px; }
  .big-power { font-size: 2em; font-weight: 300; display: flex; align-items: center; gap: 4px; }
  .big-power ha-icon { --mdc-icon-size: 28px; }
  .unit { color: var(--secondary-text-color); font-size: 0.7em; margin-left: 2px; }
  .battery { position: relative; display: flex; justify-content: center; }
  .battery svg { width: 190px; height: 190px; }
  .ring-track { fill: none; stroke: var(--divider-color); stroke-width: 8; }
  .ring-fill { fill: none; stroke: var(--success-color, #43a047); stroke-width: 8; stroke-linecap: round; }
  .battery-text { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; }
  .soc { font-size: 2.4em; font-weight: 300; }
  .site { min-height: 230px; }
  .home-value { display: flex; flex-direction: column; gap: 2px; margin-top: 8px; }
  .bar { display: flex; height: 12px; border-radius: 6px; overflow: hidden; gap: 2px; margin-top: 10px; }
  .seg.pv, .dot.pv { background: #f2c94c; }
  .seg.battery, .dot.battery { background: var(--success-color, #43a047); }
  .seg.grid, .dot.grid { background: #4a7fd0; }
  .seg.empty { background: var(--divider-color); }
  .legend { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 6px; font-size: 0.85em; color: var(--secondary-text-color); }
  .legend b { color: var(--primary-text-color); font-weight: 600; }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; }
  .battery svg { width: 170px; height: 170px; }
`;

if (!customElements.get("solar-cube-ev-card")) {
  customElements.define("solar-cube-ev-card", SolarCubeEvCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "solar-cube-ev-card",
    name: "Solar Cube EV",
    description: "EV chargers found by the Solar Cube integration, with the grid connection and the battery.",
  });
}
