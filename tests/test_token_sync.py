"""The entry follows the read-only InfluxDB token kept in configuration.yaml."""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar_cube.api import (
    SolarCubeApiAuthError,
    SolarCubeApiRequestError,
)
from custom_components.solar_cube.config_flow import (
    async_token_from_configuration_yaml,
)
from custom_components.solar_cube.const import (
    CONF_AGENTS_BUCKET,
    CONF_CONFIGURE_ENERGY_DASHBOARD,
    CONF_DATA_BUCKET,
    CONF_IMPORT_DASHBOARDS,
    CONF_LANGUAGE,
    CONF_ORG,
    CONF_RUN_FRONTEND_INSTALLER,
    DOMAIN,
)

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant

OLD_TOKEN = "old-token-entered-at-setup"
READ_ONLY_TOKEN = "read-only-token-from-boot"

ENTRY_DATA = {
    CONF_NAME: "Solar Cube",
    CONF_URL: "http://influx:8086",
    CONF_TOKEN: OLD_TOKEN,
    CONF_ORG: "solarcube",
    CONF_DATA_BUCKET: "db",
    CONF_AGENTS_BUCKET: "agents",
    CONF_IMPORT_DASHBOARDS: False,
    CONF_CONFIGURE_ENERGY_DASHBOARD: False,
    CONF_RUN_FRONTEND_INSTALLER: False,
}

# The shape of the file on a device: includes, a secret and the token key.
CONFIGURATION_YAML = """\
default_config:

automation: !include automations.yaml

recorder:
  db_url: !secret db_url

influxdb_token: {token}
"""


@pytest.fixture
def config_dir(hass: HomeAssistant, tmp_path: Path) -> Path:
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "automations.yaml").write_text("[]\n", encoding="utf-8")
    (tmp_path / "secrets.yaml").write_text("db_url: sqlite://\n", encoding="utf-8")
    return tmp_path


def _write_token(config_dir: Path, token: str) -> None:
    (config_dir / "configuration.yaml").write_text(
        CONFIGURATION_YAML.format(token=token), encoding="utf-8"
    )


@pytest.fixture
def mock_api():
    """The client the coordinators use, with empty readings."""
    with patch("custom_components.solar_cube.SolarCubeApi", autospec=True) as api_cls:
        api = api_cls.return_value
        api.async_query_last_batch = AsyncMock(return_value={})
        api.async_get_forecast = AsyncMock(return_value=[])
        api.async_get_optimal_actions = AsyncMock(return_value=[])
        api.async_get_load_advice = AsyncMock(return_value={})
        api.async_get_charging_sessions = AsyncMock(return_value={})
        api.async_get_ev_chargers = AsyncMock(
            return_value={"chargers": {}, "controllers": {}}
        )
        api.close = MagicMock()
        yield api_cls


@pytest.fixture
def validation_api():
    """The client the read check (the setup form's validation) builds."""
    with patch(
        "custom_components.solar_cube.config_flow.SolarCubeApi", autospec=True
    ) as api_cls:
        api_cls.return_value.async_validate = AsyncMock(return_value=None)
        yield api_cls


async def _setup(
    hass: HomeAssistant, data: dict | None = None, options: dict | None = None
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        title="Solar Cube",
        data=data or ENTRY_DATA,
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


class TestTokenSync:
    async def test_a_new_token_replaces_the_stored_one(
        self, hass, config_dir, mock_api, validation_api, caplog
    ) -> None:
        _write_token(config_dir, READ_ONLY_TOKEN)
        caplog.set_level(logging.INFO, logger="custom_components.solar_cube")

        entry = await _setup(hass)

        assert entry.state is ConfigEntryState.LOADED
        assert entry.data[CONF_TOKEN] == READ_ONLY_TOKEN
        # Checked with the setup form's read check: a query on the data bucket.
        assert validation_api.call_args.kwargs["token"] == READ_ONLY_TOKEN
        validation_api.return_value.async_validate.assert_awaited_once_with(
            bucket="db"
        )
        # The entry runs with it right away, and the write did not reload it.
        assert mock_api.call_count == 1
        assert mock_api.call_args.kwargs["token"] == READ_ONLY_TOKEN
        assert "uses the InfluxDB token from configuration.yaml" in caplog.text
        assert READ_ONLY_TOKEN not in caplog.text
        assert OLD_TOKEN not in caplog.text

    async def test_a_token_kept_in_the_options_is_replaced_too(
        self, hass, config_dir, mock_api, validation_api
    ) -> None:
        """Reauth stores the token in the options, which override the data."""
        _write_token(config_dir, READ_ONLY_TOKEN)

        entry = await _setup(
            hass, options={CONF_TOKEN: "token-from-reauth", CONF_LANGUAGE: "pl"}
        )

        assert entry.options[CONF_TOKEN] == READ_ONLY_TOKEN
        assert entry.data[CONF_TOKEN] == READ_ONLY_TOKEN
        assert entry.options[CONF_LANGUAGE] == "pl"
        assert mock_api.call_args.kwargs["token"] == READ_ONLY_TOKEN

    @pytest.mark.parametrize(
        ("side_effect", "error"),
        [
            (SolarCubeApiAuthError("Unauthorized"), "invalid_auth"),
            (SolarCubeApiRequestError("timeout"), "cannot_connect"),
        ],
    )
    async def test_a_token_that_fails_the_check_is_not_taken(
        self, hass, config_dir, mock_api, validation_api, caplog, side_effect, error
    ) -> None:
        _write_token(config_dir, READ_ONLY_TOKEN)
        validation_api.return_value.async_validate.side_effect = side_effect

        entry = await _setup(hass)

        assert entry.state is ConfigEntryState.LOADED
        assert entry.data[CONF_TOKEN] == OLD_TOKEN
        assert CONF_TOKEN not in entry.options
        assert mock_api.call_args.kwargs["token"] == OLD_TOKEN
        assert f"failed validation ({error}); keeping the current token" in caplog.text
        assert READ_ONLY_TOKEN not in caplog.text
        assert OLD_TOKEN not in caplog.text

    async def test_the_same_token_is_not_checked_again(
        self, hass, config_dir, mock_api, validation_api
    ) -> None:
        _write_token(config_dir, OLD_TOKEN)

        entry = await _setup(hass)

        validation_api.assert_not_called()
        assert entry.data[CONF_TOKEN] == OLD_TOKEN

    @pytest.mark.parametrize("token", ['""', "123", "[a, b]"])
    async def test_no_usable_token_in_the_file_changes_nothing(
        self, hass, config_dir, mock_api, validation_api, token
    ) -> None:
        _write_token(config_dir, token)

        entry = await _setup(hass)

        validation_api.assert_not_called()
        assert entry.data[CONF_TOKEN] == OLD_TOKEN

    async def test_without_configuration_yaml_nothing_changes(
        self, hass, config_dir, mock_api, validation_api
    ) -> None:
        entry = await _setup(hass)

        validation_api.assert_not_called()
        assert entry.data[CONF_TOKEN] == OLD_TOKEN

    async def test_a_reload_after_the_switch_keeps_the_new_token(
        self, hass, config_dir, mock_api, validation_api
    ) -> None:
        _write_token(config_dir, READ_ONLY_TOKEN)
        entry = await _setup(hass)
        validation_api.reset_mock()

        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

        validation_api.assert_not_called()
        assert entry.data[CONF_TOKEN] == READ_ONLY_TOKEN
        assert mock_api.call_args.kwargs["token"] == READ_ONLY_TOKEN


class TestTokenFromConfigurationYaml:
    async def test_reads_the_token_through_includes_and_secrets(
        self, hass, config_dir
    ) -> None:
        _write_token(config_dir, f'"  {READ_ONLY_TOKEN}  "')
        assert await async_token_from_configuration_yaml(hass) == READ_ONLY_TOKEN

    async def test_an_unreadable_file_gives_no_token(self, hass, config_dir) -> None:
        (config_dir / "configuration.yaml").write_text(
            "influxdb_token: [unclosed\n", encoding="utf-8"
        )
        assert await async_token_from_configuration_yaml(hass) == ""

    async def test_the_setup_form_offers_the_same_token(self, hass, config_dir) -> None:
        """The flow's own helper reads through the shared one."""
        from custom_components.solar_cube.config_flow import SolarCubeConfigFlow

        _write_token(config_dir, READ_ONLY_TOKEN)
        flow = SolarCubeConfigFlow()
        flow.hass = hass
        assert await flow._async_token_from_configuration_yaml() == READ_ONLY_TOKEN
