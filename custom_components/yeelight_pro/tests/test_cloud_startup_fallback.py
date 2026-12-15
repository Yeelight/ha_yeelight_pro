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
) -> tuple[MagicMock, MagicMock, AsyncMock]:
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
    lan_runtime.health.as_dict.return_value = {"running": True}
    lan_runtime.host = "192.168.1.20"
    lan_runtime.port = 65443

    coordinator = make_setup_coordinator()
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
            "custom_components.yeelight_pro.entry_setup.async_start_lan_runtime",
            AsyncMock(return_value=lan_runtime),
        ),
        patch(
            "custom_components.yeelight_pro.async_schedule_cloud_recovery",
        ) as schedule_recovery,
    ):
        from custom_components.yeelight_pro import async_setup_entry

        result = await async_setup_entry(hass, entry)

    assert result is True
    return coordinator, forward_platforms, schedule_recovery


@pytest.mark.asyncio
async def test_cloud_unreachable_with_lan_enabled_starts_from_lan(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """云端不可达但已开启局域网网关控制时，集成必须完成启动."""
    entry = make_config_entry()
    coordinator, forward_platforms, schedule_recovery = await _setup_degraded(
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
    assert runtime_data["cloud_degraded"] is True
    assert "push_manager" not in runtime_data
    schedule_recovery.assert_called_once()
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


@pytest.mark.asyncio
async def test_cloud_degraded_token_refresh_failure_also_falls_back(
    hass: HomeAssistant,
) -> None:
    """token 刷新阶段连不上云同样走 LAN 兜底，而不是卡在刷新锁上."""
    entry = make_config_entry()
    hass.data.setdefault(DOMAIN, {})
    registered_entry = register_config_entry(hass, entry)
    registered_entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    entry.options = {
        CONF_LIVE_UPDATES: False,
        CONF_LOCAL_GATEWAY_CONTROL: True,
        CONF_LOCAL_GATEWAY_HOST: "192.168.1.20",
    }

    client = make_client()
    coordinator = make_setup_coordinator()
    lan_runtime = MagicMock()
    lan_runtime.health.as_dict.return_value = {"running": True}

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
            "custom_components.yeelight_pro.entry_setup.async_start_lan_runtime",
            AsyncMock(return_value=lan_runtime),
        ),
        patch(
            "custom_components.yeelight_pro.async_schedule_cloud_recovery",
        ) as schedule_recovery,
        patch(
            "custom_components.yeelight_pro.async_refresh_entry_token",
            AsyncMock(side_effect=YeelightConnectionError("refresh endpoint down")),
        ),
    ):
        from custom_components.yeelight_pro import async_setup_entry

        assert await async_setup_entry(hass, entry) is True

    forward_platforms.assert_awaited_once()
    schedule_recovery.assert_called_once()
    assert hass.data[DOMAIN][entry.entry_id]["cloud_degraded"] is True


@pytest.mark.asyncio
async def test_cloud_recovery_probe_reloads_entry_when_cloud_answers(
    hass: HomeAssistant,
) -> None:
    """后台探测到云端恢复后应 reload 条目，回到正常云端路径."""
    from custom_components.yeelight_pro import startup_fallback

    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    client = AsyncMock()
    reloads: list[str] = []

    async def _fake_reload(entry_id: str) -> None:
        reloads.append(entry_id)

    async def _fast_sleep(_seconds: float) -> None:
        return None

    hass.config_entries.async_reload = _fake_reload  # type: ignore[method-assign]
    with patch.object(startup_fallback.asyncio, "sleep", _fast_sleep):
        await startup_fallback.async_wait_for_cloud_recovery(hass, entry, client)

    assert reloads == ["test_entry_id"]


@pytest.mark.asyncio
async def test_cloud_recovery_probe_stops_on_auth_error(
    hass: HomeAssistant,
) -> None:
    """离线期间 token 真正失效时，探测必须停下并抛出 reauth，而不是无限重试."""
    from homeassistant.exceptions import ConfigEntryAuthFailed

    from custom_components.yeelight_pro import startup_fallback
    from custom_components.yeelight_pro.core.exceptions import TokenExpiredError

    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    client = AsyncMock()
    client.check_health.side_effect = TokenExpiredError("expired")

    async def _fast_sleep(_seconds: float) -> None:
        return None

    with patch.object(startup_fallback.asyncio, "sleep", _fast_sleep):
        with pytest.raises(ConfigEntryAuthFailed):
            await startup_fallback.async_wait_for_cloud_recovery(hass, entry, client)
