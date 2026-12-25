"""Config-flow reauth account identity fallback tests."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.config_flow_account import (
    redacted_token_fingerprint,
)
from custom_components.yeelight_pro.config_flow_scan_login import ScanLoginFlowState
from custom_components.yeelight_pro.const import (
    CONF_ACCESS_TOKEN,
    CONF_CLOUD_DOMAIN,
    CONF_CLOUD_REGION,
    CONF_CONNECTION_MODE,
    CONF_HOUSE_ID,
    CONF_SCAN_LOGIN_DEVICE,
    CONNECTION_MODE_CLOUD,
)
from custom_components.yeelight_pro.scan_login_contract import (
    parse_scan_login_response,
)

from custom_components.yeelight_pro.config_flow import YeelightProConfigFlow
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.entry_migration import normalize_entry_data

from .p0_client_helpers import scan_login_login_payload


@pytest.mark.asyncio
async def test_cloud_reauth_rejects_different_token_without_account_metadata(
    config_flow,
) -> None:
    """账号元数据缺失时，reauth 不允许不同 token 覆盖当前 entry."""
    login = _scan_login_without_account_metadata("new-access-token")
    _prepare_scan_login_reauth(config_flow, login, old_access_token="old-access-token")

    config_flow.hass = MagicMock()

    result = await config_flow.async_step_cloud_scan_login_wait()

    assert result["type"] == FlowResultType.SHOW_PROGRESS_DONE
    assert result["step_id"] == "cloud_scan_login"
    assert config_flow._scan_login_state.last_error == "invalid_auth"
    assert config_flow._reauth_in_progress is True
    config_flow.hass.config_entries.async_update_entry.assert_not_called()


@pytest.mark.asyncio
async def test_cloud_reauth_ignores_blank_stored_user_id_for_identity(
    config_flow,
) -> None:
    """旧 entry 的空白 user id 不能让不同账号 token 误通过 reauth。"""
    login = _scan_login_without_account_metadata("new-access-token")
    _prepare_scan_login_reauth(config_flow, login, old_access_token="old-access-token")
    config_flow._reauth_entry_data["account_user_id"] = " "

    config_flow.hass = MagicMock()

    result = await config_flow.async_step_cloud_scan_login_wait()

    assert result["type"] == FlowResultType.SHOW_PROGRESS_DONE
    assert result["step_id"] == "cloud_scan_login"
    assert config_flow._scan_login_state.last_error == "invalid_auth"
    config_flow.hass.config_entries.async_update_entry.assert_not_called()


@pytest.mark.asyncio
async def test_cloud_reauth_accepts_matching_token_fingerprint_without_metadata(
    config_flow,
) -> None:
    """账号元数据缺失时，相同 token 指纹可以完成当前 entry 的 reauth."""
    login = _scan_login_without_account_metadata("same-access-token")
    _prepare_scan_login_reauth(
        config_flow,
        login,
        old_access_token="same-access-token",
    )
    entry = MagicMock()
    entry.data = dict(config_flow._reauth_entry_data)
    config_flow.hass = MagicMock()
    config_flow.hass.config_entries.async_update_entry.return_value = True

    with patch.object(
        config_flow,
        "_get_reauth_entry",
        return_value=entry,
        create=True,
    ):
        result = await config_flow.async_step_cloud_scan_login_wait()

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    new_data = config_flow.hass.config_entries.async_update_entry.call_args.kwargs["data"]
    assert new_data[CONF_ACCESS_TOKEN] == "same-access-token"
    assert config_flow._scan_login_account_key == redacted_token_fingerprint(
        "same-access-token"
    )
    assert config_flow._reauth_in_progress is False


def _prepare_scan_login_reauth(
    config_flow,
    login,
    *,
    old_access_token: str,
) -> None:
    """Prepare a cloud reauth flow using a completed scan-login future."""
    config_flow._connection_mode = CONNECTION_MODE_CLOUD
    config_flow._domain = "https://api-us.yeelight.com/apis/iot"
    config_flow._cloud_region = "us"
    config_flow._reauth_in_progress = True
    config_flow._reauth_entry_data = {
        CONF_CONNECTION_MODE: CONNECTION_MODE_CLOUD,
        CONF_CLOUD_DOMAIN: "https://api-us.yeelight.com/apis/iot",
        CONF_CLOUD_REGION: "us",
        CONF_ACCESS_TOKEN: old_access_token,
        CONF_HOUSE_ID: 7,
        CONF_SCAN_LOGIN_DEVICE: "ha-device-1",
    }
    config_flow._scan_login_state = ScanLoginFlowState(qr_code=login)
    config_flow._scan_login_device = "ha-device-1"
    config_flow._scan_login_poll_task_ref = asyncio.Future()
    config_flow._scan_login_poll_task_ref.set_result(login)


def _scan_login_without_account_metadata(access_token: str):
    """Return a LOGIN response whose token has no strong account metadata."""
    payload = scan_login_login_payload()
    token_payload = payload["data"]["token"]  # type: ignore[index]
    assert isinstance(token_payload, dict)
    token_payload["accessToken"] = access_token
    token_payload["region"] = "US"
    token_payload.pop("id")
    token_payload.pop("clientId")
    token_payload.pop("username")
    return parse_scan_login_response(payload)


def _private_entry(state: ConfigEntryState) -> MockConfigEntry:
    """Return a private-deployment entry in the given lifecycle state."""
    return MockConfigEntry(
        domain=DOMAIN,
        entry_id="reauth-entry",
        state=state,
        data=normalize_entry_data({
            "connection_mode": "private",
            "private_domain": "https://10.0.0.10:8080",
            "access_token": "old-token",
            "house_id": 1001,
        }),
    )


async def _run_private_reauth(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    token: str,
):
    """Run private reauth confirm for the entry and return (result, reload mock)."""
    flow = YeelightProConfigFlow()
    flow.hass = hass
    flow._connection_mode = "private"
    flow._domain = "https://10.0.0.10:8080"
    flow._reauth_entry_data = dict(entry.data)
    with patch(
        "custom_components.yeelight_pro.config_flow_reauth.async_validate_private_auth",
        AsyncMock(),
    ), patch.object(
        flow, "_get_reauth_entry", return_value=entry, create=True
    ), patch.object(
        hass.config_entries, "async_schedule_reload"
    ) as schedule_reload:
        result = await flow.async_step_reauth_confirm({"access_token": token})
    return result, schedule_reload


@pytest.mark.parametrize(
    ("state", "has_update_listener"),
    [
        (ConfigEntryState.SETUP_ERROR, False),
        (ConfigEntryState.LOADED, True),
    ],
)
async def test_reauth_with_changed_credentials_updates_and_reloads(
    hass: HomeAssistant,
    state: ConfigEntryState,
    has_update_listener: bool,
) -> None:
    """Changed credentials update the entry, schedule a reload and abort successfully."""
    entry = _private_entry(state)
    entry.add_to_hass(hass)
    if has_update_listener:
        entry.add_update_listener(AsyncMock())

    result, schedule_reload = await _run_private_reauth(hass, entry, "new-token")

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["access_token"] == "new-token"
    schedule_reload.assert_called_once_with(entry.entry_id)


async def test_reauth_with_unchanged_credentials_aborts_without_reload(
    hass: HomeAssistant,
) -> None:
    """Re-entering the stored token on a loaded entry aborts without scheduling a reload."""
    entry = _private_entry(ConfigEntryState.LOADED)
    entry.add_to_hass(hass)

    result, schedule_reload = await _run_private_reauth(hass, entry, "old-token")

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["access_token"] == "old-token"
    schedule_reload.assert_not_called()


async def test_reauth_with_unchanged_credentials_reloads_a_failed_entry(
    hass: HomeAssistant,
) -> None:
    """Re-entering the stored token on an entry that failed setup reloads it."""
    entry = _private_entry(ConfigEntryState.SETUP_ERROR)
    entry.add_to_hass(hass)

    result, schedule_reload = await _run_private_reauth(hass, entry, "old-token")

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["access_token"] == "old-token"
    schedule_reload.assert_called_once_with(entry.entry_id)


async def test_reauth_with_unchanged_credentials_reloads_an_entry_on_its_gateway(
    hass: HomeAssistant,
) -> None:
    """A loaded entry that runs from its gateway only needs a reload to reach the cloud."""
    entry = _private_entry(ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    hass.data[DOMAIN] = {
        entry.entry_id: {"coordinator": SimpleNamespace(cloud_degraded=True)}
    }

    _, schedule_reload = await _run_private_reauth(hass, entry, "old-token")

    schedule_reload.assert_called_once_with(entry.entry_id)
