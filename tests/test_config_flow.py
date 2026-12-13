"""Tests for the config, options and reauth flows."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube.api import (
    SolarCubeApiAuthError,
    SolarCubeApiRequestError,
)
from custom_components.solar_cube.const import (
    CONF_AGENTS_BUCKET,
    CONF_DATA_BUCKET,
    CONF_ORG,
    CONF_RUN_FRONTEND_INSTALLER,
    DOMAIN,
    INTERNAL_OPTION_KEYS,
    OPT_ORPHAN_CLEANUP_DONE,
    normalize_language,
)

from homeassistant import config_entries, data_entry_flow
from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL

USER_INPUT = {
    CONF_NAME: "Solar Cube",
    CONF_URL: "http://influx:8086",
    CONF_TOKEN: "tok",
    CONF_ORG: "solarcube",
    CONF_DATA_BUCKET: "db",
    CONF_AGENTS_BUCKET: "agents",
}


@pytest.fixture
def mock_validate():
    with patch(
        "custom_components.solar_cube.config_flow.SolarCubeApi", autospec=True
    ) as api_cls:
        api_cls.return_value.async_validate = AsyncMock(return_value=None)
        yield api_cls


class TestNormalizeLanguage:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("pl", "pl"),
            ("pl-PL", "pl"),
            ("EN-gb", "en"),
            ("de", "en"),
            (None, "en"),
            ("", "en"),
        ],
    )
    def test_locale_tags_collapse_to_supported_codes(self, value, expected) -> None:
        assert normalize_language(value) == expected

    def test_unsupported_value_uses_the_fallback(self) -> None:
        assert normalize_language("de", "pl-PL") == "pl"
        assert normalize_language("de", "fr") == "en"


class TestUserFlow:
    async def test_happy_path_creates_the_entry(self, hass, mock_validate) -> None:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is data_entry_flow.FlowResultType.FORM

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
        assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_TOKEN] == "tok"

    async def test_frontend_installer_defaults_to_on(self, hass) -> None:
        """Appliance users have no filesystem access and cannot install the
        dashboard cards themselves, so the dashboards would be unusable without
        this running automatically."""
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        schema = result["data_schema"].schema
        key = next(k for k in schema if k == CONF_RUN_FRONTEND_INSTALLER)
        assert key.default() is True

    async def test_optional_panels_are_unticked(self, hass) -> None:
        from custom_components.solar_cube.const import (
            CONF_DASHBOARD_EV,
            CONF_DASHBOARD_FLOW,
            CONF_DASHBOARD_HVAC,
        )

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        schema = result["data_schema"].schema
        for option in (CONF_DASHBOARD_EV, CONF_DASHBOARD_HVAC, CONF_DASHBOARD_FLOW):
            key = next(k for k in schema if k == option)
            assert key.default() is False

    async def test_no_lcd_field_is_offered(self, hass, mock_validate) -> None:
        """The Solar LCD Bridge reads InfluxDB itself; nothing to configure here."""
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert not [k for k in result["data_schema"].schema if "lcd" in str(k)]

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
        assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
        assert not [k for k in result["data"] if "lcd" in k]

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (SolarCubeApiAuthError(), "invalid_auth"),
            (SolarCubeApiRequestError("x"), "cannot_connect"),
            (RuntimeError("boom"), "unknown"),
        ],
    )
    async def test_validation_errors_are_surfaced(
        self, hass, mock_validate, error, expected
    ) -> None:
        mock_validate.return_value.async_validate = AsyncMock(side_effect=error)

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )

        assert result["type"] is data_entry_flow.FlowResultType.FORM
        assert result["errors"] == {"base": expected}

    async def test_client_is_closed_even_when_construction_fails(self, hass) -> None:
        """Regression: the old finally-block referenced a possibly-unbound name."""
        from custom_components.solar_cube.config_flow import (
            _async_validate_connection,
        )

        with patch(
            "custom_components.solar_cube.config_flow.SolarCubeApi",
            side_effect=RuntimeError("cannot construct"),
        ):
            assert (
                await _async_validate_connection(
                    hass, "http://x", "t", "o", "db"
                )
                == "unknown"
            )

    async def test_missing_token_is_reported(self, hass, mock_validate) -> None:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_TOKEN: "   "}
        )
        assert result["errors"] == {"base": "missing_token"}

    async def test_single_instance_only(self, hass, mock_validate) -> None:
        MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN).add_to_hass(hass)

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
        assert result["type"] is data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "already_configured"


class TestOptionsFlow:
    @pytest.fixture
    def entry(self, hass):
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=DOMAIN,
            title="Solar Cube",
            data=USER_INPUT,
            options={OPT_ORPHAN_CLEANUP_DONE: True, CONF_TOKEN: "old"},
        )
        entry.add_to_hass(hass)
        return entry

    async def test_internal_options_survive_an_options_save(
        self, hass, entry, mock_validate
    ) -> None:
        """Regression: async_create_entry replaces the whole options mapping, so
        one-shot markers were wiped and the imports re-ran on every save."""
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
            },
        )

        assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
        assert result["data"][OPT_ORPHAN_CLEANUP_DONE] is True
        assert INTERNAL_OPTION_KEYS & set(result["data"])

    async def test_the_ev_panel_and_phase_limit_are_stored(
        self, hass, entry, mock_validate
    ) -> None:
        from custom_components.solar_cube.const import (
            CONF_DASHBOARD_EV,
            CONF_EV_CHARGERS_IN_GRID_METER,
            CONF_EV_PHASE_LIMIT_A,
        )

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
                CONF_DASHBOARD_EV: True,
                CONF_EV_PHASE_LIMIT_A: 25,
                CONF_EV_CHARGERS_IN_GRID_METER: "no",
            },
        )
        assert result["data"][CONF_DASHBOARD_EV] is True
        # Not ticked: the HVAC panel stays off.
        assert result["data"]["dashboard_hvac"] is False
        assert result["data"][CONF_EV_PHASE_LIMIT_A] == 25
        assert result["data"][CONF_EV_CHARGERS_IN_GRID_METER] == "no"

    async def test_the_hvac_panel_is_stored(self, hass, entry, mock_validate) -> None:
        from custom_components.solar_cube.const import CONF_DASHBOARD_HVAC

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
                CONF_DASHBOARD_HVAC: True,
            },
        )
        assert result["data"][CONF_DASHBOARD_HVAC] is True
        assert result["data"]["dashboard_ev"] is False
        assert result["data"]["dashboard_flow"] is False
        # Not chosen: both HVAC choices stay automatic.
        assert result["data"]["hvac_heat_pump_type"] == "auto"
        assert result["data"]["hvac_heating_system"] == "auto"

    async def test_the_hvac_choices_are_stored(self, hass, entry, mock_validate) -> None:
        from custom_components.solar_cube.const import (
            CONF_HVAC_HEAT_PUMP_TYPE,
            CONF_HVAC_HEATING_SYSTEM,
        )

        result = await hass.config_entries.options.async_init(entry.entry_id)
        schema = result["data_schema"].schema
        for option, default in ((CONF_HVAC_HEAT_PUMP_TYPE, "auto"), (CONF_HVAC_HEATING_SYSTEM, "auto")):
            key = next(k for k in schema if k == option)
            assert key.default() == default
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
                CONF_HVAC_HEAT_PUMP_TYPE: "air_water",
                CONF_HVAC_HEATING_SYSTEM: "pellet",
            },
        )
        assert result["data"][CONF_HVAC_HEAT_PUMP_TYPE] == "air_water"
        assert result["data"][CONF_HVAC_HEATING_SYSTEM] == "pellet"

    async def test_empty_token_keeps_the_existing_one(
        self, hass, entry, mock_validate
    ) -> None:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_TOKEN: "",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
            },
        )
        assert result["data"][CONF_TOKEN] == "old"

    async def test_new_token_replaces_the_old_one(
        self, hass, entry, mock_validate
    ) -> None:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_TOKEN: "brand-new",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
            },
        )
        assert result["data"][CONF_TOKEN] == "brand-new"


    async def test_no_lcd_field_is_offered_and_stale_keys_are_dropped(
        self, hass, mock_validate
    ) -> None:
        """An entry upgraded from 0.2.x still stores s1_lcd_*; saving the
        options must not offer them again nor carry them over."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=DOMAIN,
            title="Solar Cube",
            data={**USER_INPUT, "s1_lcd_display": True},
            options={
                CONF_TOKEN: "old",
                "s1_lcd_display": True,
                "s1_lcd_bridge_url": "http://solar_lcd_bridge:8765",
                "s1_lcd_bridge_token": "solar-cube-lcd-default",
            },
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is data_entry_flow.FlowResultType.FORM
        assert not [k for k in result["data_schema"].schema if "lcd" in str(k)]

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_URL: "http://influx:8086",
                CONF_ORG: "solarcube",
                CONF_DATA_BUCKET: "db",
                CONF_AGENTS_BUCKET: "agents",
                "import_dashboards": True,
                "configure_energy_dashboard": False,
            },
        )
        assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
        assert not [k for k in result["data"] if "lcd" in k]


class TestReauthFlow:
    async def test_successful_reauth_stores_the_token_in_options_only(
        self, hass, mock_validate
    ) -> None:
        entry = MockConfigEntry(
            domain=DOMAIN, unique_id=DOMAIN, data=USER_INPUT, options={}
        )
        entry.add_to_hass(hass)

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        assert result["step_id"] == "reauth_confirm"

        with patch.object(hass.config_entries, "async_reload", AsyncMock()):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {CONF_TOKEN: "fresh-token"}
            )

        assert result["type"] is data_entry_flow.FlowResultType.ABORT
        assert result["reason"] == "reauth_successful"
        assert entry.options[CONF_TOKEN] == "fresh-token"
        # The stale copy in data is never read, so it is no longer duplicated.
        assert entry.data[CONF_TOKEN] == "tok"
