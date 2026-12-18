"""LAN-only coordinators are push-driven and must not poll on scan_interval."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.yeelight_pro.const import (
    CONF_CONNECTION_MODE,
    CONF_LAN_GATEWAY_IP,
    CONF_LAN_GATEWAY_PORT,
    CONF_SCAN_INTERVAL,
    CONNECTION_MODE_LAN,
)
from custom_components.yeelight_pro.core.client import YeelightProClient
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.startup_fallback import mark_coordinator_lan_only
from .localization_helpers import CHINESE_LOCALIZER

_SCAN_INTERVAL = 10


def _lan_only_coordinator(hass: HomeAssistant) -> YeelightProCoordinator:
    return YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=0,
        options={CONF_SCAN_INTERVAL: _SCAN_INTERVAL},
        entry_data={
            CONF_CONNECTION_MODE: CONNECTION_MODE_LAN,
            CONF_LAN_GATEWAY_IP: "127.0.0.1",
            CONF_LAN_GATEWAY_PORT: 65443,
        },
        localizer=CHINESE_LOCALIZER,
    )


async def _pass_scan_intervals(hass: HomeAssistant, count: int = 3) -> None:
    """Advance the HA clock past several scan intervals."""
    now = dt_util.utcnow()
    for index in range(1, count + 1):
        async_fire_time_changed(
            hass,
            now + timedelta(seconds=index * (_SCAN_INTERVAL + 1)),
        )
        await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_lan_only_coordinator_does_not_wake_listeners_on_scan_interval(
    hass: HomeAssistant,
) -> None:
    """LAN-only 模式没有云端可轮询，scan_interval 到期不应唤醒任何实体。"""
    coordinator = _lan_only_coordinator(hass)
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await _pass_scan_intervals(hass)

    listener.assert_not_called()
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_lan_only_options_update_does_not_start_polling(
    hass: HomeAssistant,
) -> None:
    """修改 scan_interval 选项后，LAN-only 模式也不应重新启用轮询定时器。"""
    coordinator = _lan_only_coordinator(hass)
    coordinator.apply_options({CONF_SCAN_INTERVAL: _SCAN_INTERVAL})
    # 定时器在新增监听器（例如新实体）时才会被调度
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await _pass_scan_intervals(hass)

    listener.assert_not_called()
    assert coordinator.scan_interval == _SCAN_INTERVAL
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_lan_only_manual_refresh_still_notifies_listeners(
    hass: HomeAssistant,
) -> None:
    """关闭轮询后，手动刷新仍应让实体重新读取 coordinator 状态。"""
    coordinator = _lan_only_coordinator(hass)
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await coordinator.async_refresh()

    listener.assert_called_once()
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_cloud_coordinator_keeps_polling_on_scan_interval(
    hass: HomeAssistant,
) -> None:
    """云端模式仍按 scan_interval 轮询，选项更新后使用新的间隔。"""
    client = AsyncMock(spec=YeelightProClient)
    client.get_devices.return_value = []
    client.get_gateways.return_value = []
    client.get_product_schemas.return_value = {}
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=client,
        house_id=12345,
        options={CONF_SCAN_INTERVAL: 300},
        localizer=CHINESE_LOCALIZER,
    )
    coordinator.apply_options({CONF_SCAN_INTERVAL: _SCAN_INTERVAL})
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await _pass_scan_intervals(hass, count=1)

    listener.assert_called()
    client.get_devices.assert_awaited()
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_cloud_degraded_coordinator_does_not_wake_listeners_on_scan_interval(
    hass: HomeAssistant,
) -> None:
    """云端不可达降级为 LAN-only 后，scan_interval 到期同样不应唤醒实体。"""
    client = AsyncMock(spec=YeelightProClient)
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=client,
        house_id=12345,
        options={CONF_SCAN_INTERVAL: _SCAN_INTERVAL},
        localizer=CHINESE_LOCALIZER,
    )
    mark_coordinator_lan_only(coordinator)
    coordinator.async_set_updated_data({})
    coordinator.apply_options({CONF_SCAN_INTERVAL: _SCAN_INTERVAL})
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await _pass_scan_intervals(hass)

    listener.assert_not_called()
    client.get_devices.assert_not_awaited()
    remove_listener()
    await coordinator.async_shutdown()
