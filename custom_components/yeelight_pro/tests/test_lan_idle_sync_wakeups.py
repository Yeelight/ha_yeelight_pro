"""Repeated LAN frames that change nothing must not wake Home Assistant entities.

The gateway re-sends every node's state every ten minutes, and re-sends the
topology after each reconnect. On an idle home both carry no new information.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.const import (
    CONF_CONNECTION_MODE,
    CONF_LAN_GATEWAY_IP,
    CONF_LAN_GATEWAY_PORT,
    CONNECTION_MODE_LAN,
)
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from .localization_helpers import CHINESE_LOCALIZER

_TOPOLOGY: dict[str, Any] = {
    "id": 1,
    "method": "gateway_post.topology",
    "nodes": [
        {"id": 1001, "nt": 2, "type": 3, "n": "客厅灯", "roomid": 201},
        {"id": 1002, "nt": 2, "type": 3, "n": "卧室灯", "roomid": 202},
        {"id": 3001, "nt": 4, "type": 3, "n": "客厅灯组"},
    ],
}
_FULL_SYNC: dict[str, Any] = {
    "id": 2,
    "method": "gateway_post.prop",
    "nodes": [
        {"id": 1001, "nt": 2, "o": True, "params": {"p": True, "l": 50, "ct": 4000}},
        {"id": 1002, "nt": 2, "o": True, "params": {"p": False, "l": 30, "ct": 3000}},
        {"id": 3001, "nt": 4, "o": True, "params": {"p": True, "l": 80, "ct": 4000}},
    ],
}


def _full_sync_with(node_id: int, **params: Any) -> dict[str, Any]:
    """Return the full sync frame with one node's params changed."""
    return {
        **_FULL_SYNC,
        "id": 3,
        "nodes": [
            {**node, "params": {**node["params"], **params}}
            if node["id"] == node_id
            else node
            for node in _FULL_SYNC["nodes"]
        ],
    }


class _Listeners:
    """One listener per node, registered the way node-bound entities are."""

    def __init__(self, coordinator: YeelightProCoordinator) -> None:
        self.light_1001 = MagicMock()
        self.light_1002 = MagicMock()
        self.group_3001 = MagicMock()
        self.unbound = MagicMock()
        self._removers = [
            coordinator.async_add_listener(self.light_1001, ("device", "1001")),
            coordinator.async_add_listener(self.light_1002, ("device", "1002")),
            coordinator.async_add_listener(self.group_3001, ("group", "3001")),
            coordinator.async_add_listener(self.unbound),
        ]

    @property
    def all(self) -> list[MagicMock]:
        return [self.light_1001, self.light_1002, self.group_3001, self.unbound]

    def reset(self) -> None:
        for listener in self.all:
            listener.reset_mock()

    def remove(self) -> None:
        for remove in self._removers:
            remove()


async def _synced_coordinator(
    hass: HomeAssistant,
) -> tuple[YeelightProCoordinator, _Listeners]:
    """Return a LAN-only coordinator that has received topology and state."""
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=0,
        entry_data={
            CONF_CONNECTION_MODE: CONNECTION_MODE_LAN,
            CONF_LAN_GATEWAY_IP: "127.0.0.1",
            CONF_LAN_GATEWAY_PORT: 65443,
        },
        localizer=CHINESE_LOCALIZER,
    )
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_FULL_SYNC)
    listeners = _Listeners(coordinator)
    return coordinator, listeners


@pytest.mark.asyncio
async def test_repeated_full_sync_without_changes_wakes_no_listener(
    hass: HomeAssistant,
) -> None:
    """网关每十分钟的全量同步若与当前状态一致，不应唤醒任何实体。"""
    coordinator, listeners = await _synced_coordinator(hass)

    await coordinator.async_handle_lan_payload(dict(_FULL_SYNC, id=3))

    for listener in listeners.all:
        listener.assert_not_called()
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_full_sync_wakes_only_the_device_that_changed(
    hass: HomeAssistant,
) -> None:
    """全量同步里只有一个设备变化时，只唤醒该设备的实体并写入新状态。"""
    coordinator, listeners = await _synced_coordinator(hass)

    await coordinator.async_handle_lan_payload(_full_sync_with(1002, p=True, l=65))

    listeners.light_1002.assert_called_once()
    listeners.light_1001.assert_not_called()
    listeners.group_3001.assert_not_called()
    device = coordinator.get_device(1002)
    assert device is not None
    assert device["params"]["p"] is True
    assert device["params"]["l"] == 65
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_full_sync_wakes_only_the_group_that_changed(
    hass: HomeAssistant,
) -> None:
    """全量同步里只有灯组变化时，不应连带唤醒状态未变的设备实体。"""
    coordinator, listeners = await _synced_coordinator(hass)

    await coordinator.async_handle_lan_payload(_full_sync_with(3001, l=10))

    listeners.group_3001.assert_called_once()
    listeners.light_1001.assert_not_called()
    listeners.light_1002.assert_not_called()
    assert coordinator.groups[0]["params"]["l"] == 10
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_full_sync_wakes_device_that_went_offline(
    hass: HomeAssistant,
) -> None:
    """在线状态变化即使 params 不变，也必须唤醒对应实体。"""
    coordinator, listeners = await _synced_coordinator(hass)
    offline = {
        **_FULL_SYNC,
        "id": 3,
        "nodes": [
            {**node, "o": False} if node["id"] == 1001 else node
            for node in _FULL_SYNC["nodes"]
        ],
    }

    await coordinator.async_handle_lan_payload(offline)

    listeners.light_1001.assert_called_once()
    listeners.light_1002.assert_not_called()
    device = coordinator.get_device(1001)
    assert device is not None
    assert device["online"] is False
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_identical_topology_resend_wakes_no_listener_and_keeps_state(
    hass: HomeAssistant,
) -> None:
    """重连后网关重发相同拓扑时，不应重建设备、唤醒实体或丢失灯组状态。"""
    coordinator, listeners = await _synced_coordinator(hass)
    generation = coordinator.topology_generation
    devices_before = coordinator.devices

    await coordinator.async_handle_lan_payload(
        {**_TOPOLOGY, "id": 9, "nodes": [dict(node) for node in _TOPOLOGY["nodes"]]}
    )

    for listener in listeners.all:
        listener.assert_not_called()
    assert coordinator.topology_generation == generation
    assert coordinator.devices is devices_before
    assert coordinator.groups[0]["params"]["l"] == 80
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_changed_topology_still_rebuilds_and_wakes_all_listeners(
    hass: HomeAssistant,
) -> None:
    """拓扑确实变化（新增设备）时仍需重建并通知全部监听器。"""
    coordinator, listeners = await _synced_coordinator(hass)
    generation = coordinator.topology_generation
    grown = {
        **_TOPOLOGY,
        "id": 9,
        "nodes": [
            *_TOPOLOGY["nodes"],
            {"id": 1003, "nt": 2, "type": 3, "n": "书房灯", "roomid": 201},
        ],
    }

    await coordinator.async_handle_lan_payload(grown)

    for listener in listeners.all:
        listener.assert_called_once()
    assert coordinator.topology_generation == generation + 1
    assert coordinator.get_device(1003) is not None
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_first_empty_topology_is_still_applied(
    hass: HomeAssistant,
) -> None:
    """首个拓扑即使为空也要应用，这样拓扑监听方能看到第一次快照。"""
    coordinator = YeelightProCoordinator(hass=hass, client=None, house_id=0, localizer=CHINESE_LOCALIZER)
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await coordinator.async_handle_lan_payload(
        {"id": 1, "method": "gateway_post.topology", "nodes": []}
    )

    listener.assert_called_once()
    assert coordinator.topology_generation == 1
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_full_sync_with_same_value_of_another_type_still_wakes_device(
    hass: HomeAssistant,
) -> None:
    """值相等但类型不同（``True`` 变 ``1``）也算变化，宁可多通知也不漏通知。"""
    coordinator, listeners = await _synced_coordinator(hass)

    await coordinator.async_handle_lan_payload(_full_sync_with(1001, p=1))

    listeners.light_1001.assert_called_once()
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_cloud_push_that_repeats_current_state_wakes_no_listener(
    hass: HomeAssistant,
) -> None:
    """云端推送重复当前状态时不唤醒实体，真正变化时仍唤醒该设备的实体。"""
    coordinator = YeelightProCoordinator(hass=hass, client=MagicMock(), house_id=12345, localizer=CHINESE_LOCALIZER)
    coordinator.devices = {
        228218: {
            "id": 228218,
            "device_id": 228218,
            "name": "四键开关",
            "category": "relay_switch",
            "type": "switch",
            "online": True,
            "params": {"1-sp": True, "2-sp": False},
        }
    }
    coordinator.data = coordinator.devices
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener, ("device", "228218"))

    def _push(value: bool) -> dict[str, Any]:
        row = {"propId": "sp", "index": 2, "value": value}
        return {"type": "prop", "nodes": [{"resId": "228218", "data": [row]}]}

    await coordinator.async_handle_push_payload(_push(False))
    listener.assert_not_called()

    await coordinator.async_handle_push_payload(_push(True))
    listener.assert_called_once()
    assert coordinator.devices[228218]["params"]["2-sp"] is True
    remove_listener()
    await coordinator.async_shutdown()
