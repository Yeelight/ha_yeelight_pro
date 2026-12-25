"""LAN-only setup must load gateway rooms before it starts watching topology."""

from __future__ import annotations

from typing import Any

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.yeelight_pro.const import (
    CONF_CONNECTION_MODE,
    CONF_LAN_GATEWAY_IP,
    CONF_LAN_GATEWAY_PORT,
    CONF_LAN_GATEWAY_PRODUCT_ID,
    CONNECTION_MODE_LAN,
    DOMAIN,
)

from .config_entry_lifecycle_helpers import register_config_entry


def _lan_entry(hass: HomeAssistant, entry_id: str, **extra_data) -> ConfigEntry:
    """构造一个处于 setup 中的 LAN-only 配置条目。"""
    hass.data.setdefault(DOMAIN, {})
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = entry_id
    entry.domain = DOMAIN
    entry.data = {
        CONF_CONNECTION_MODE: CONNECTION_MODE_LAN,
        CONF_LAN_GATEWAY_IP: "192.168.1.20",
        CONF_LAN_GATEWAY_PORT: 65443,
        **extra_data,
    }
    entry.options = {}
    entry.async_on_unload = MagicMock()
    entry.add_update_listener = MagicMock(return_value=MagicMock())
    registered_entry = register_config_entry(hass, entry)
    registered_entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    return entry


@pytest.mark.asyncio
async def test_lan_entry_waits_for_late_room_reply_before_watching_topology(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """房间回应晚于属性同步到达时，setup 应先等到它，避免每次启动都报拓扑变化。"""
    entry = _lan_entry(hass, "lan_entry_rooms")

    class FakeRuntime:
        def __init__(self, *, host: str, port: int, endpoint_kind: str, **_kw: Any):
            self.callback = None

        async def async_start(self, callback) -> None:
            self.callback = callback

        async def async_get_topology(self) -> None:
            callback = self.callback
            assert callback is not None
            await callback(
                {
                    "method": "gateway_post.topology",
                    "nodes": [{"id": 67890, "nt": 2, "type": 3, "n": "客厅灯", "roomid": 201}],
                }
            )
            await callback(
                {
                    "method": "gateway_post.prop",
                    "nodes": [{"id": 67890, "nt": 2, "params": {"p": True}}],
                }
            )

            async def _late_room_reply() -> None:
                await asyncio.sleep(0.05)
                await callback({"id": 2, "rooms": [{"id": 201, "n": "客厅"}]})

            hass.async_create_background_task(_late_room_reply(), "late room reply")

    with patch(
        "custom_components.yeelight_pro.lan_runtime.LanGatewayRuntime",
        FakeRuntime,
    ), patch(
        "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
        new_callable=AsyncMock,
    ), patch(
        "custom_components.yeelight_pro.entry_setup.async_sync_gateway_devices",
        AsyncMock(),
    ), patch(
        "custom_components.yeelight_pro.entry_setup.async_reconcile_entity_registry",
        AsyncMock(return_value=set()),
    ):
        from custom_components.yeelight_pro import async_setup_entry

        assert await async_setup_entry(hass, entry) is True
        coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
        rooms_at_setup_end = list(coordinator.rooms)
        await asyncio.sleep(0.1)
        await hass.async_block_till_done()

    assert rooms_at_setup_end == [{"id": 201, "name": "客厅"}]
    topology_issues = [
        issue_id
        for (domain, issue_id) in ir.async_get(hass).issues
        if domain == DOMAIN and issue_id.startswith("device_topology_changed")
    ]
    assert topology_issues == []
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_wifi_panel_lan_entry_does_not_wait_for_rooms(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """WiFi 全面屏协议没有房间请求，setup 不应等待房间回应超时。"""
    entry = _lan_entry(hass, "lan_entry_panel", **{CONF_LAN_GATEWAY_PRODUCT_ID: 2})
    endpoint_kinds: list[str] = []

    class FakePanelRuntime:
        def __init__(self, *, host: str, port: int, endpoint_kind: str, **_kw: Any):
            endpoint_kinds.append(endpoint_kind)
            self.callback = None

        async def async_start(self, callback) -> None:
            self.callback = callback

        async def async_get_topology(self) -> None:
            callback = self.callback
            assert callback is not None
            await callback(
                {
                    "method": "getway_post.topology",
                    "nodes": [{"id": 67890, "nt": 2, "type": 3, "n": "面板灯"}],
                }
            )
            await callback(
                {
                    "method": "device_post.prop",
                    "nodes": [{"id": 67890, "nt": 2, "params": {"p": True}}],
                }
            )

    with patch(
        "custom_components.yeelight_pro.lan_runtime.LanGatewayRuntime",
        FakePanelRuntime,
    ), patch(
        "custom_components.yeelight_pro.lan_first_frames.ROOMS_READY_TIMEOUT",
        30.0,
    ), patch(
        "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
        new_callable=AsyncMock,
    ), patch(
        "custom_components.yeelight_pro.entry_setup.async_sync_gateway_devices",
        AsyncMock(),
    ), patch(
        "custom_components.yeelight_pro.entry_setup.async_reconcile_entity_registry",
        AsyncMock(return_value=set()),
    ):
        from custom_components.yeelight_pro import async_setup_entry

        # 房间等待被放大到 30 秒；若面板仍等待房间，这里会超时失败
        assert await asyncio.wait_for(async_setup_entry(hass, entry), 5.0) is True
        coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    assert endpoint_kinds == ["wifi_panel"]
    await coordinator.async_shutdown()
