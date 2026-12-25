"""Issue #8: cloud unreachable at startup must not block LAN control."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from custom_components.yeelight_pro.const import (
    CONF_LIVE_UPDATES,
    CONF_LOCAL_GATEWAY_CONTROL,
    CONF_LOCAL_GATEWAY_HOST,
    DOMAIN,
)
from custom_components.yeelight_pro.core.exceptions import (
    ConnectionError as YeelightConnectionError,
)

from .config_entry_lifecycle_helpers import (
    make_client,
    make_config_entry,
    make_setup_coordinator,
    register_config_entry,
)


async def _setup_degraded(
    hass: HomeAssistant,
    entry: MagicMock,
    *,
    lan_enabled: bool,
    side_effect: Exception,
) -> tuple[MagicMock, AsyncMock, MagicMock]:
    """Run async_setup_entry with the cloud health check failing."""
    hass.data.setdefault(DOMAIN, {})
    registered_entry = register_config_entry(hass, entry)
    registered_entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    options: dict[str, Any] = {CONF_LIVE_UPDATES: False}
    if lan_enabled:
        options[CONF_LOCAL_GATEWAY_CONTROL] = True
        options[CONF_LOCAL_GATEWAY_HOST] = "192.168.1.20"
    entry.options = options

    client = make_client()
    client.check_health.side_effect = side_effect
    lan_runtime = MagicMock()
    lan_runtime.health.as_dict.return_value = {"running": True, "connected": True}
    lan_runtime.host = "192.168.1.20"
    lan_runtime.port = 65443

    coordinator = make_setup_coordinator()
    coordinator.devices = {1: {}}
    with (
        patch(
            "custom_components.yeelight_pro.YeelightProClient",
            return_value=client,
        ),
        patch(
            "custom_components.yeelight_pro.YeelightProCoordinator",
            return_value=coordinator,
        ),
        patch(
            "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
            new_callable=AsyncMock,
        ) as forward_platforms,
        patch(
            "custom_components.yeelight_pro.startup_fallback.async_start_lan_runtime",
            AsyncMock(return_value=lan_runtime),
        ),
        patch(
            "custom_components.yeelight_pro.async_wait_for_cloud_recovery",
            new=MagicMock(),
        ) as recovery,
    ):
        from custom_components.yeelight_pro import async_setup_entry

        result = await async_setup_entry(hass, entry)

    assert result is True
    return coordinator, forward_platforms, recovery


@pytest.mark.asyncio
async def test_cloud_unreachable_with_lan_enabled_starts_from_lan(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """云端不可达但已开启局域网网关控制时，集成必须完成启动."""
    entry = make_config_entry()
    coordinator, forward_platforms, recovery = await _setup_degraded(
        hass,
        entry,
        lan_enabled=True,
        side_effect=YeelightConnectionError(
            "https://api.yeelight.com token=secret-token"
        ),
    )

    coordinator.async_config_entry_first_refresh.assert_not_awaited()
    forward_platforms.assert_awaited_once()
    assert coordinator.client is None
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    assert coordinator.cloud_degraded is True
    assert "push_manager" not in runtime_data
    recovery.assert_called_once()
    assert "LAN gateway" in caplog.text
    assert "secret-token" not in caplog.text
    assert "api.yeelight.com" not in caplog.text


@pytest.mark.asyncio
async def test_cloud_unreachable_without_lan_stays_not_ready(
    hass: HomeAssistant,
) -> None:
    """未开启局域网网关控制时，云端不可达仍必须触发 HA 的重试语义."""
    entry = make_config_entry()
    hass.data.setdefault(DOMAIN, {})
    registered_entry = register_config_entry(hass, entry)
    registered_entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    entry.options = {CONF_LIVE_UPDATES: False, CONF_LOCAL_GATEWAY_CONTROL: False}

    client = make_client()
    client.check_health.side_effect = YeelightConnectionError("wan down")

    with (
        patch(
            "custom_components.yeelight_pro.YeelightProClient",
            return_value=client,
        ),
        patch(
            "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
            new_callable=AsyncMock,
        ) as forward_platforms,
    ):
        from custom_components.yeelight_pro import async_setup_entry

        with pytest.raises(ConfigEntryNotReady):
            await async_setup_entry(hass, entry)

    forward_platforms.assert_not_awaited()
    assert entry.entry_id not in hass.data[DOMAIN]
