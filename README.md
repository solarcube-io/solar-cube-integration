# Solar Cube Home Assistant Integration

Custom integration that connects Home Assistant to your Solar Cube HEMS by reading metrics and forecasts from InfluxDB 2.x.

**Current release: v0.5.2.** Available in the HACS default store as **Solar Cube HEMS**; the changes of each version are in the [releases](https://github.com/solarcube-io/solar-cube-integration/releases).

## Features
- Config-flow based setup for InfluxDB URL, token, organization, and bucket names.
- [Read-only by design](#read-only-by-design): only reads InfluxDB, and a read-only token is all it needs.
- Sensors for live power, voltages, accumulated energy, SoC, prices, controller metadata, and optimisation savings — all grouped under a single **Solar Cube** device.
- Attribute-rich sensors that expose hourly energy forecasts and optimal charge/discharge actions pulled directly from InfluxDB.
- Hourly/daily/weekly/monthly period meters that survive restarts and inverter counter resets.
- [Flexible-load advice](#flexible-load-advice) for EV charging, heating and hot water, ready for automations.
- Bundled Lovelace dashboards (under `custom_components/solar_cube/dashboards/`) that can be auto-imported during setup as editable Storage dashboards: the main panel, history and forecasts, in English or Polish, plus the optional [EV, HVAC and Flow panels](#optional-panels).
- The [Energy dashboard](#energy-dashboard) of Home Assistant set up from the Solar Cube sensors: grid with buy and sell prices, battery and solar.
- An energy flow card (`custom:solar-cube-energy-sankey-card`) on the main panel: where the energy of the selected period came from and where it went, EV charging included.

## Compatibility
- Requires Home Assistant Core 2026.1.3 or newer, with the frontend it ships
  (20260107.2) or newer. The test suite runs against exactly that core version.
- Home Assistant's entity naming of 2026.4 and later (device and area names in
  the entity ids) is supported: see the [note on entity ids](#entity-ids).

## Read-only by design

Home Assistant only reads. The integration runs Flux queries on InfluxDB (the
data, agents and profile buckets) and lists the buckets to check its settings.
It never writes to InfluxDB, and it sends nothing to OpenEMS or hems_agent: it
sees both only through the data they write to InfluxDB. `tests/test_read_only.py`
fails if the package uses any InfluxDB write, delete or admin API, a Flux
function that writes, or an HTTP request to OpenEMS or hems_agent.

So the token it gets should be a read-only one, and InfluxDB then refuses any
write by itself. On a Solar Cube device the boot script keeps such a token in
`configuration.yaml` as `influxdb_read_only_token` (description `sc-read-only`,
read access to the buckets Home Assistant reads and nothing else), and the same
token as `influxdb_token`:

- the setup form uses it when the token field is left empty
  (`influxdb_read_only_token`, or else `influxdb_token`);
- at every start the integration compares `influxdb_read_only_token` with the
  token in its settings. When they differ and the one in `configuration.yaml`
  passes the setup form's read check (a query on the data bucket), the
  integration switches to it and says so in the log at info level, without the
  token. A token that fails the check is ignored with a warning and the current
  one stays. Without that key nothing changes. `influxdb_token` is never
  followed: on a device whose boot script predates the read-only token it still
  holds an all-access one.

Elsewhere, create a read-only token for Home Assistant yourself, limited to the
buckets it reads (ids from `influx bucket list --org solarcube`), for example:

```bash
influx auth create --org solarcube --description home-assistant \
  --read-bucket <data bucket id> --read-bucket <agents bucket id> --read-bucket <profile bucket id>
```

## Installation (HACS)

If you previously added this repository as a custom repository in HACS, you can remove it from HACS → Integrations → Installed repositories.

Install via HACS (recommended — now included in the official HACS store):

1. Open HACS in Home Assistant and go to *Integrations → Explore & Add repositories*.
2. Search for **Solar Cube HEMS** and click *Install*.
3. Restart Home Assistant if prompted.
4. In **Settings → Devices & Services**, add the **Solar Cube** integration and provide:
   - InfluxDB URL (default: `http://influxdb2:8086`)
   - Token (optional if `influxdb_token` is set in `configuration.yaml`; a [read-only token](#read-only-by-design) is enough)
   - Organization (default: `solarcube`)
   - Buckets (defaults: `db` for live data, `agents` for forecasts/actions)

   and choose the options (all can be changed later in the integration's options):
   - **Import dashboards** (on) and **Dashboard language** (English or Polish);
   - **Automatically download the required dashboard cards** (on, see *Automatic frontend resources* below);
   - **Configure Home Assistant Energy dashboard** (on, see [Energy dashboard](#energy-dashboard));
   - the [optional panels](#optional-panels) EV, HVAC and Flow (off).

5. Local Calendar and weather: with **Import dashboards** on, the integration adds the local calendar `solar_cube` (the bundled MeteoAlarm automation writes its warnings there, one event per alert) and the Met.no weather for the home location (`weather.forecast_home`, used by the main dashboard) where they are missing. Without the dashboard import, add them yourself:

	- Go to *Settings → Devices & Services → Add Integration* and select **Local Calendar**.
	- Create a calendar with the name "solar_cube". The included automation uses `calendar.solar_cube` to create events; without this calendar the automation will not be able to create calendar events.

6. The integration will create the sensors automatically. By default it also imports the bundled dashboards as editable Lovelace Storage dashboards. If you prefer to manage dashboards manually, disable **Import dashboards** in the setup form.
7. Dashboard custom cards are downloaded automatically so the dashboards work out of the box — see the note below.

> **Note on dashboard import:** Home Assistant does not expose an API for adding Storage dashboards to an already-running `lovelace` component, so newly created dashboards appear in the sidebar only after the restart the integration prompts for. The import runs once; if any part of it fails it is retried on the next restart.
>
> When a release ships newer dashboards, a dashboard you have not edited is updated by itself. An edited one is left alone and Home Assistant shows a "dashboards outdated" repair; the option **Restore the built-in dashboards (replaces your own changes)** brings back the shipped versions.

<a name="entity-ids"></a>

> **Note on entity ids:** Home Assistant names the entities, and you can rename them. Since Home Assistant 2026.4 a new entity gets the device's name in front of its id (since 2026.7 also the area's, depending on your settings), so on a new install most Solar Cube sensors are called `sensor.solar_cube_…`. The imported dashboards and the Energy dashboard find the Solar Cube sensors by their unique ids and are written with the ids the sensors have on your site; a dashboard you have not edited follows when an id changes. The ids in this README are the ones of a site installed before 2026.4, e.g. `sensor.grid_buy_active_energy_total`, which a newer site has as `sensor.solar_cube_grid_buy_active_energy_total`.

---

### ⚠️ Automatic frontend resources (on by default)

Solar Cube ships as an appliance: its users have no filesystem access and no way to install Lovelace cards by hand, so **"Automatically download the required dashboard cards" is enabled by default**. Untick it during setup if you would rather manage the cards yourself.

- **What happens:** the integration downloads a set of third-party Lovelace resources (JavaScript modules) into `/config/www/solar_cube` and registers them in Home Assistant's Lovelace resource storage under `/local/solar_cube/`. Those modules then run in every browser that opens your dashboards.
- **Why this matters:** these are external projects maintained by third parties, fetched over the network at setup time. Every download is version-pinned — review the list below. The installer also writes directly to `/config/.storage/lovelace_resources`, which is not a public Home Assistant API; a timestamped backup is kept next to it.
- **Retries:** if the download fails (no network, GitHub rate limit) the integration leaves the option enabled, raises a notification, and tries again on the next restart rather than leaving the dashboards permanently broken.
- **Updates:** when a release pins other card versions, the cards are installed again on the first start after the update, without ticking the option, as long as the dashboard resources load them from `/local/solar_cube/` (cards you manage through HACS are left alone).
- **Resources & versions downloaded:**

  | Repository | Pinned version |
  | --- | --- |
  | kalkih/mini-graph-card | v0.13.0 |
  | flixlix/power-flow-card-plus | v0.2.6 |
  | rejuvenate/lovelace-horizon-card | v1.4.0 |
  | totaldebug/atomic-calendar-revive | v10.2.0 |
  | mlamberts78/weather-chart-card | V2.4.11 |
  | flixlix/energy-flow-card-plus | v0.5.1 |
  | SpangleLabs/history-explorer-card | v1.0.54 |
  | hulkhaugen/hass-bha-icons | commit `1868659` (upstream publishes no tags) |
  | MrBartusek/MeteoalarmCard | v2.7.2 |
  | flixlix/energy-period-selector-plus | v0.3.2 |
  | zeronounours/lovelace-energy-entity-row | v1.2.1 |
  | RomRider/apexcharts-card | v2.2.3 |

- **Cache-busting:** the installer appends `?v=<manifest version>` (fallback: a timestamp) to each resource URL, e.g. `/local/solar_cube/apexcharts-card/apexcharts-card.js?v=0.5.2`. There is one resource per card file: a new install changes its `?v=` instead of adding another entry.
- **Managing them yourself instead:** untick the option and add the cards through HACS → Frontend, or manually under Settings → Dashboards → Resources. Hard-refresh the browser afterwards.

---

## Currency

The monetary sensors follow the currency configured in Home Assistant (Settings → System → General), falling back to `PLN` when none is set.

Sensor units must be valid ISO 4217 codes — Home Assistant rejects anything else for `device_class: monetary`.

## Energy dashboard

With **Configure Home Assistant Energy dashboard** on (the default), the integration sets up Home Assistant's Energy dashboard from the Solar Cube sensors:

| Source | Energy | Price / power |
| --- | --- | --- |
| Grid | bought `sensor.grid_buy_active_energy_total`, sold `sensor.grid_sell_active_energy_total` | `sensor.solar_cube_buy_energy_price`, `sensor.solar_cube_sell_energy_price`; power `sensor.solar_cube_grid_active_power` |
| Battery | discharged `sensor.ess_discharged_energy`, charged `sensor.ess_charged_energy` | power `sensor.solar_cube_ess_active_power` |
| Solar | `sensor.pv_active_energy_total` | power `sensor.solar_cube_pv_active_power` |

- The sources replace the Energy dashboard's energy sources; devices you track under individual devices stay, and a backup of the previous settings is kept next to them in `.storage`.
- They are written once the sensors are registered, with the ids the sensors have on your site (see the [note on entity ids](#entity-ids)). If one is missing, the integration logs which and tries again on the next start. Home Assistant shows the new sources after a restart.
- A source that names a Solar Cube sensor by an id that does not exist is pointed at that sensor at start-up; sources you set up yourself are not changed.
- The cost and compensation sensors of the grid (`…_cost`, `…_compensation`) belong to Home Assistant's energy integration. The main panel's "Value of sold and bought energy" card finds them through the entity registry, also when Home Assistant named them `…_cost_2`. Costs are counted from the moment those sensors work: Home Assistant does not price the past.

## Flexible-load advice

Solar Cube HEMS plans, per 15-minute slot, whether a flexible load should run (`cs/advice/<load>` in the agents bucket). Entities are created only for the loads the site's profile declares — EV charging (`ev_charge`), heating (`heating`), hot water (`water_heating`) — and appear without a restart once the plan first carries them. They move to the next slot on the quarter hour and are unavailable while the plan has no slot in progress, e.g. when the HEMS has stopped writing it.

| Entity | State | Attributes |
| --- | --- | --- |
| `sensor.solar_cube_<load>_advice` | `certainly_not`, `rather_not`, `rather_yes`, `certainly_yes` | `level` (0–3), `reasons`, `next_change`, `next_level`, `upcoming`, `level_since` |
| `binary_sensor.solar_cube_<load>_recommended` | `on` from `rather_yes` (level ≥ 2) | `next_change` (when it next turns on or off) |
| `sensor.solar_cube_<load>_cost_per_kwh` | the plan's cost of the load's energy in this slot, per kWh; unknown with fallback prices | — |

- `reasons` lists the decoded reason bits: `pv_surplus`, `cheap`, `grid_limit`, `peak_price`, `battery_would_cover`, `no_heating_demand`, `comfort`, `fallback_prices`, `battery_export`, `planned`, `battery_grid_charge`, `min_off_time`, `fast_charging`.
- `level_since` is when the level in progress began (the plan is read up to 12 h back), e.g. the start of a charging window under way.
- `upcoming` covers the next 24 h, one entry per run of equal levels: `{start, end, level}`. It is not recorded in the history database.
- A binary consumer (charger, boiler relay) follows the `recommended` binary sensor. A heat pump with SG Ready maps the level to states 1–4: 0 blocked, 1 normal, 2 recommended on, 3 forced on.

```yaml
automation:
  - alias: Hot water when Solar Cube recommends it
    triggers:
      - trigger: state
        entity_id: binary_sensor.solar_cube_water_heating_recommended
        to: ["on", "off"]  # leaves the switch alone while the advice is unavailable
    actions:
      - action: "switch.turn_{{ trigger.to_state.state }}"
        target:
          entity_id: switch.boiler
```

## Optional panels

Three dashboards are off by default and can be ticked in the setup form or later in the integration's options. Unticking one removes the dashboard again, if the integration created it. All three are display only: nothing is written to the chargers, heating devices or anything else.

- **Solar Cube EV** (`dashboard_ev`): the grid connection with its phases, the Solar Cube EMS with hems_agent's EV charging advice and plan, the house load, and up to three chargers (power, current, status, charging start and estimated end). Each OpenEMS charger becomes a device with its own entities as soon as it appears. Related options:
  - `ev_chargers_in_grid_meter`: whether the grid meter measures the chargers (automatic from the site profile, yes or no). Where it does not, the panel and the energy flow card add the chargers to the grid connection.
  - `ev_phase_limit_a`: the grid current per phase in A (0 = from the grid connection power in the profile).
  - `ev_charge_energy_kwh`: the energy of one charge of the car (0 = from the Solar Cube plan).
- **Solar Cube HVAC** (`dashboard_hvac`): the same top row with the heating and hot water advice, then one card per heating device OpenEMS has: heat pumps and air conditioners, hot water cylinders and fuel boilers, found by their channels. `hvac_heat_pump_type` and `hvac_heating_system` label them when the channels and the profile do not say.
- **Solar Cube Flow** (`dashboard_flow`, titled "Streams"): the site's flows as a Sankey, made for sites with more than one device on a side. A Power / Energy toggle sits beside the title.
  - **Power** (the default): the power flowing now, asked from InfluxDB every 10 s while the view is open (the sensors' 30-s polling and the recorder are left alone). A ring beside the time counts down to the next refresh. Every device of the site is shown, also at 0 W. A slider goes back over the last 24 hours (-24 h to -0 h) to the readings of a past moment, its time beside it.
  - **Energy**: the energy of a chosen day, week, month or year, with a period selector (previous, next, today and a date picker). Periods follow the time zone and first weekday of the user's profile; a period that includes now moves on by itself at its end.
  - **Devices**: on both sides a second column shows the devices behind each source and sink: batteries, DC PV inputs, PV inverters, PV and grid meters, EV chargers and sub-meters of the house, with what they do not cover as "other". Batteries, PV inputs, inverters and chargers are told apart by their OpenEMS ids; a meter's role (grid, PV, sub-meter) by which of OpenEMS's sums its power adds up to over the last week.
  - **Names**: the house is called by the name set in Home Assistant (Settings → System → General). A "+" beside each device gives it a name of your own (up to 15 characters, administrators only), kept by the integration for every browser.
  - **History**: every name and node opens the history of its entity: the site's sensors for the groups, and for each device a power sensor the integration adds while the panel is on (`sensor.<name>_flow_<device>_power`, + discharging for a battery, + buying for a grid meter; history from the moment it is added); chargers keep their own. In the power view each battery also shows its state of charge and the battery groups the site's average (`_sum/EssSoc`); each opens its own history (`sensor.<name>_flow_<battery>_soc`, the site's SoC sensor).
  - **Table**: the flows, then the devices of the sources and, under a header of their own, the devices of the sinks.

The panels' cards (`solar-cube-ev-card`, `solar-cube-hvac-card`, `solar-cube-flow-card`) and the energy flow card are served by the integration itself, so they need no download.

## Installing without HACS

For a device that cannot reach HACS, build a tarball and copy it across:

```bash
./scripts/build_release_archive.sh
```

See [docs/INSTALL_FROM_ARCHIVE.md](docs/INSTALL_FROM_ARCHIVE.md) for the transfer
and install steps, including the Docker and Docker-in-Docker cases.

## Development

The test plugin pins Home Assistant 2026.1.3, the minimum this integration supports; use Python 3.13 in a virtual environment:

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements-test.txt ruff
pytest                      # unit tests
ruff check .                # lint
python scripts/validate_assets.py   # translations + dashboards parse and match
```

## Releases

Development happens on `main` through pull requests. A release raises the version in `manifest.json`, `pyproject.toml`, [docs/INSTALL_FROM_ARCHIVE.md](docs/INSTALL_FROM_ARCHIVE.md) and this README, is tagged `vX.Y.Z` and is published on GitHub with its release notes; HACS then offers it as an update.
