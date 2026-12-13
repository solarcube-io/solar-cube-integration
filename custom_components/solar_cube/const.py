"""Constants for the Solar Cube HEMS integration."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Final

DOMAIN: Final = "solar_cube"

DEFAULT_NAME: Final = "Solar Cube"
DEFAULT_URL: Final = "http://influxdb2:8086"
DEFAULT_ORG: Final = "solarcube"
DEFAULT_DATA_BUCKET: Final = "db"
DEFAULT_AGENTS_BUCKET: Final = "agents"
DEFAULT_IMPORT_DASHBOARDS: Final = True
DEFAULT_CONFIGURE_ENERGY_DASHBOARD: Final = True
# On by default: Solar Cube is shipped as an appliance whose users have no
# filesystem access and no way to install the dashboard cards themselves, so the
# dashboards would be unusable without this. Every download is version-pinned in
# tools/install_frontend_deps.sh and listed in the README.
DEFAULT_RUN_FRONTEND_INSTALLER: Final = True

CONF_DATA_BUCKET: Final = "data_bucket"
CONF_AGENTS_BUCKET: Final = "agents_bucket"
CONF_ORG: Final = "org"
CONF_IMPORT_DASHBOARDS: Final = "import_dashboards"
CONF_RUN_FRONTEND_INSTALLER: Final = "run_frontend_installer"
CONF_CONFIGURE_ENERGY_DASHBOARD: Final = "configure_energy_dashboard"
CONF_LANGUAGE: Final = "language"

# Solar Cube is sold into a PLN market, so monetary sensors fall back to PLN
# when Home Assistant has no currency configured. A configured currency always
# wins. Must stay a valid ISO 4217 code: Home Assistant rejects anything else
# for device_class "monetary".
DEFAULT_CURRENCY: Final = "PLN"

SUPPORTED_LANGUAGES: Final = {"pl": "Polski", "en": "English"}
DEFAULT_LANGUAGE: Final = "en"

# Keys used inside hass.data[DOMAIN]. Per-entry state lives under DATA_ENTRIES so
# that module-level bookkeeping flags can never be mistaken for a config entry.
DATA_ENTRIES: Final = "entries"
DATA_AUTOMATIONS_IMPORTED: Final = "automations_imported"
DATA_STORAGE_DASHBOARDS_IMPORTED: Final = "storage_dashboards_imported"
DATA_LOVELACE_RETRY_SCHEDULED: Final = "lovelace_retry_scheduled"
DATA_RESTART_NOTIFICATION_SHOWN: Final = "restart_notification_shown"

# Persisted in entry.options so one-shot imports never repeat across restarts.
OPT_STORAGE_DASHBOARDS_IMPORTED: Final = "_storage_dashboards_imported"
OPT_ORPHAN_CLEANUP_DONE: Final = "_orphan_cleanup_done"

# Fingerprint of the dashboard config this integration last wrote, per url_path.
# Lets an upgrade tell three cases apart: nothing changed, the shipped copy
# changed while the user's copy is untouched (safe to refresh), and the user has
# edited theirs (must not be overwritten without being asked).
OPT_SEEDED_DASHBOARDS: Final = "_seeded_dashboards"

# Fingerprint of the card installer (tools/) that last ran successfully. A new
# release that pins other card versions changes it, so the cards are installed
# again without the user having to ask for it.
OPT_FRONTEND_DEPS_REVISION: Final = "_frontend_deps_revision"

# Optional dashboards: off when the integration is installed, each one added
# next to the default dashboards only when its option is ticked, and removed
# again when it is unticked.
CONF_DASHBOARD_EV: Final = "dashboard_ev"
CONF_DASHBOARD_HVAC: Final = "dashboard_hvac"
CONF_DASHBOARD_FLOW: Final = "dashboard_flow"
OPTIONAL_DASHBOARD_OPTIONS: Final = (
    CONF_DASHBOARD_EV,
    CONF_DASHBOARD_HVAC,
    CONF_DASHBOARD_FLOW,
)

# Current per phase (A) the EV and HVAC panels scale the grid phases to. 0 =
# derived from the grid connection power in the hems profile (kW / 3 / 230 V).
CONF_EV_PHASE_LIMIT_A: Final = "ev_phase_limit_a"
# Whether the grid meter measures the EV chargers: "auto" follows hems_agent's
# profile (flex_advice.ev.in_grid_meter), "yes"/"no" override it.
CONF_EV_CHARGERS_IN_GRID_METER: Final = "ev_chargers_in_grid_meter"
# The energy of one charge of the car [kWh] for the end estimate; 0 = hems_agent's.
CONF_EV_CHARGE_ENERGY_KWH: Final = "ev_charge_energy_kwh"
DEFAULT_EV_CHARGE_ENERGY_KWH: Final = 0
EV_IN_GRID_METER_CHOICES: Final = ("auto", "yes", "no")
DEFAULT_EV_CHARGERS_IN_GRID_METER: Final = "auto"
DEFAULT_EV_PHASE_LIMIT_A: Final = 0
# hems_agent's snapshot of the device profile (bucket/measurement it writes).
PROFILE_BUCKET: Final = "profile"
PROFILE_MEASUREMENT: Final = "device_profile"
# Fields of the profile snapshot the EV panel uses.
PROFILE_GRID_MAX_POWER_FIELD: Final = "grid_max_power_kw"
PROFILE_EV_IN_GRID_METER_FIELD: Final = "cfg.flex_advice.ev.in_grid_meter"
PROFILE_EV_DAILY_KWH_FIELD: Final = "cfg.flex_advice.ev.daily_kwh"
PROFILE_EV_MIN_POWER_FIELD: Final = "cfg.flex_advice.ev.min_power_kw"
# The kind of heat pump the HVAC panel draws: "auto" takes it from the OpenEMS
# channels of each unit, then from hems_agent's profile; the others set it.
CONF_HVAC_HEAT_PUMP_TYPE: Final = "hvac_heat_pump_type"
HVAC_HEAT_PUMP_TYPE_CHOICES: Final = ("auto", "split", "air_water", "ground_water")
DEFAULT_HVAC_HEAT_PUMP_TYPE: Final = "auto"
# The fuel a boiler OpenEMS has is labelled with: "auto" takes it from
# hems_agent's profile (heating_system), "none" leaves it unlabelled.
CONF_HVAC_HEATING_SYSTEM: Final = "hvac_heating_system"
HVAC_HEATING_SYSTEM_CHOICES: Final = ("auto", "gas", "coal", "pellet", "oil", "none")
DEFAULT_HVAC_HEATING_SYSTEM: Final = "auto"
# Fields of the profile snapshot the HVAC panel uses, by the key the panel
# knows them under. Any of them may be missing.
PROFILE_HVAC_FIELDS: Final = {
    "heat_pump_type": "cfg.flex_advice.profile.heat_pump_type",
    "heating_system": "cfg.flex_advice.profile.heating_system",
    "water_heating": "cfg.flex_advice.profile.water_heating",
    # The heating controller's comfort temperature [°C], for an OpenEMS without
    # its ComfortTemperature channel.
    "comfort_temperature": "cfg.flex_advice.heating.comfort_temperature",
}
# What hems_agent's plan works with for the EV (agents bucket, measurement cs).
HEMS_EV_CHARGE_KWH_FIELD: Final = "cs/flex/ev/charge_kwh"

# One-shot: overwrite the shipped dashboards, the Energy dashboard and the
# shipped automations, discarding local edits to them.
CONF_REAPPLY_DASHBOARDS: Final = "reapply_dashboards"
DEFAULT_REAPPLY_DASHBOARDS: Final = False

# Option keys that are internal bookkeeping and must not be surfaced in, or
# dropped by, the options flow.
INTERNAL_OPTION_KEYS: Final = frozenset(
    {
        OPT_STORAGE_DASHBOARDS_IMPORTED,
        OPT_ORPHAN_CLEANUP_DONE,
        OPT_SEEDED_DASHBOARDS,
        OPT_FRONTEND_DEPS_REVISION,
    }
)

# The cards this integration serves itself (frontend/), registered once per Home
# Assistant run. A top-level hass.data key, not under DOMAIN: that is cleared when
# the last entry unloads, and the static route cannot be registered twice.
FRONTEND_DIR: Final = Path(__file__).parent / "frontend"
FRONTEND_URL_PATH: Final = f"/{DOMAIN}_frontend"
FRONTEND_CARDS: Final = (
    "solar-cube-ev-card.js",
    "solar-cube-hvac-card.js",
    "solar-cube-energy-sankey-card.js",
    "solar-cube-flow-card.js",
)
DATA_FRONTEND_REGISTERED: Final = f"{DOMAIN}_frontend_registered"

ISSUE_RESTART_REQUIRED: Final = "restart_required"
# Raised when a shipped dashboard has been updated but the user's copy was
# edited, so it was left alone rather than overwritten.
ISSUE_DASHBOARDS_OUTDATED: Final = "dashboards_outdated"

# Dashboards and dependencies are bundled with the integration so they are available
# even when installed via HACS (which installs only custom_components/<domain>).
PACKAGED_DASHBOARDS_DIR: Final = Path(__file__).parent / "dashboards"
DASHBOARD_DEPENDENCIES_PATH: Final = PACKAGED_DASHBOARDS_DIR / "dependencies.json"

# Lovelace Storage dashboards created on first setup, per language.
# url_path values must be slug-like and contain a hyphen (Home Assistant validation).
# A spec with "option" is optional: created only while that option is ticked.
DASHBOARD_SPECS: Final[dict[str, tuple[dict[str, str], ...]]] = {
    "en": (
        {
            "url_path": "panel-solar-cube",
            "title": "Solar Cube",
            "icon": "mdi:solar-panel",
            "filename": "panel_solar_cube_en.yaml",
        },
        {
            "url_path": "historia-solar-cube",
            "title": "Solar Cube History",
            "icon": "mdi:history",
            "filename": "history_solar_cube_en.yaml",
        },
        {
            "url_path": "prognozy-solar-cube",
            "title": "Solar Cube Forecasts",
            "icon": "mdi:weather-sunny-alert",
            "filename": "forecasts_solar_cube_en.yaml",
        },
        {
            "url_path": "solar-cube-ev",
            "title": "Solar Cube EV",
            "icon": "mdi:ev-station",
            "filename": "ev_solar_cube.yaml",
            "option": CONF_DASHBOARD_EV,
        },
        {
            "url_path": "solar-cube-hvac",
            "title": "Solar Cube HVAC",
            "icon": "mdi:heat-pump",
            "filename": "hvac_solar_cube.yaml",
            "option": CONF_DASHBOARD_HVAC,
        },
        {
            "url_path": "solar-cube-flow",
            "title": "Solar Cube Flow",
            "icon": "mdi:chart-sankey",
            "filename": "flow_solar_cube.yaml",
            "option": CONF_DASHBOARD_FLOW,
        },
    ),
    "pl": (
        {
            "url_path": "panel-solar-cube",
            "title": "Solar Cube",
            "icon": "mdi:solar-panel",
            "filename": "panel_solar_cube_pl.yaml",
        },
        {
            "url_path": "historia-solar-cube",
            "title": "Solar Cube Historia",
            "icon": "mdi:history",
            "filename": "history_solar_cube_pl.yaml",
        },
        {
            "url_path": "prognozy-solar-cube",
            "title": "Solar Cube Prognozy",
            "icon": "mdi:weather-sunny-alert",
            "filename": "forecasts_solar_cube_pl.yaml",
        },
        {
            "url_path": "solar-cube-ev",
            "title": "Solar Cube EV",
            "icon": "mdi:ev-station",
            "filename": "ev_solar_cube.yaml",
            "option": CONF_DASHBOARD_EV,
        },
        {
            "url_path": "solar-cube-hvac",
            "title": "Solar Cube HVAC",
            "icon": "mdi:heat-pump",
            "filename": "hvac_solar_cube.yaml",
            "option": CONF_DASHBOARD_HVAC,
        },
        {
            "url_path": "solar-cube-flow",
            "title": "Solar Cube Flow",
            "icon": "mdi:chart-sankey",
            "filename": "flow_solar_cube.yaml",
            "option": CONF_DASHBOARD_FLOW,
        },
    ),
}

UPDATE_INTERVAL: Final = timedelta(seconds=30)
FORECAST_UPDATE_INTERVAL: Final = timedelta(minutes=30)
OPTIMAL_ACTIONS_UPDATE_INTERVAL: Final = timedelta(minutes=30)
# The advice entities move to the next slot on the quarter hour from the cached
# plan; the poll only picks up a new plan.
LOAD_ADVICE_UPDATE_INTERVAL: Final = timedelta(minutes=5)
# EV chargers: as often as the live data while there are any, rarely otherwise.
EV_UPDATE_INTERVAL: Final = timedelta(seconds=30)
EV_IDLE_UPDATE_INTERVAL: Final = timedelta(minutes=10)
# The grid connection power in the profile changes rarely.
PROFILE_UPDATE_INTERVAL: Final = timedelta(minutes=30)
# How often the chargers' charging starts and energies are read again.
EV_SESSION_UPDATE_INTERVAL: Final = timedelta(minutes=5)
# Heat pumps and air conditioners: like the EV chargers.
HVAC_UPDATE_INTERVAL: Final = timedelta(seconds=30)
HVAC_IDLE_UPDATE_INTERVAL: Final = timedelta(minutes=10)


def normalize_language(value: str | None, fallback: str = DEFAULT_LANGUAGE) -> str:
    """Return a supported two-letter language code.

    Accepts full locale tags such as ``pl-PL`` and falls back to ``fallback``
    (then to English) when the language is unknown or missing.
    """

    code = (value or "").split("-")[0].strip().lower()
    if code in SUPPORTED_LANGUAGES:
        return code
    fallback_code = (fallback or "").split("-")[0].strip().lower()
    if fallback_code in SUPPORTED_LANGUAGES:
        return fallback_code
    return DEFAULT_LANGUAGE
