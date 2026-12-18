"""Rebuilding LAN topology must keep the state the gateway already reported.

Devices keep it through runtime overrides. Mesh groups, rooms, areas, houses
and scenes have no override store, so a rebuild must carry their state over.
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
        {"id": 3001, "nt": 4, "type": 3, "n": "客厅灯组"},
        {"id": 4001, "nt": 6, "n": "回家"},
    ],
}
_FULL_SYNC: dict[str, Any] = {
    "id": 2,
    "method": "gateway_post.prop",
    "nodes": [
        {"id": 1001, "nt": 2, "o": True, "params": {"p": True, "l": 50}},
        {"id": 3001, "nt": 4, "o": True, "params": {"p": True, "l": 80}},
    ],
    "scenes": [{"id": 4001, "params": {"state": "active"}}],
}
_ROOM_REPLY: dict[str, Any] = {
    "id": 3,
    "rooms": [{"id": 201, "n": "客厅", "nodes": [1001], "groups": [3001]}],
}
_ROOM_STATE: dict[str, Any] = {
    "id": 4,
    "method": "gateway_post.prop",
    "nodes": [{"id": 201, "nt": 1, "o": True, "params": {"p": True}}],
}


def _lan_only_coordinator(hass: HomeAssistant) -> YeelightProCoordinator:
    return YeelightProCoordinator(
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


def _group(coordinator: YeelightProCoordinator) -> dict[str, Any]:
    return next(group for group in coordinator.groups if group["id"] == 3001)


def _scene(coordinator: YeelightProCoordinator) -> dict[str, Any]:
    return next(scene for scene in coordinator.scenes if scene["id"] == 4001)


@pytest.mark.asyncio
async def test_late_room_reply_keeps_group_and_scene_state(
    hass: HomeAssistant,
) -> None:
    """启动时房间回应晚于全量同步到达，不应把灯组和情景状态清空。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_FULL_SYNC)

    await coordinator.async_handle_lan_payload(_ROOM_REPLY)

    assert coordinator.rooms == [{"id": 201, "name": "客厅"}]
    assert _group(coordinator)["params"]["p"] is True
    assert _group(coordinator)["params"]["l"] == 80
    assert _group(coordinator)["online"] is True
    assert _scene(coordinator)["state"] == "active"
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_changed_topology_keeps_group_and_scene_state(
    hass: HomeAssistant,
) -> None:
    """拓扑变化（新增设备）触发重建时，已有灯组和情景保留最新状态。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_FULL_SYNC)
    grown = {
        **_TOPOLOGY,
        "id": 9,
        "nodes": [
            *_TOPOLOGY["nodes"],
            {"id": 1002, "nt": 2, "type": 3, "n": "书房灯", "roomid": 201},
            {"id": 3002, "nt": 4, "type": 3, "n": "书房灯组"},
        ],
    }

    await coordinator.async_handle_lan_payload(grown)

    assert coordinator.get_device(1002) is not None
    assert _group(coordinator)["params"] == {"p": True, "l": 80, "o": True}
    assert _scene(coordinator)["state"] == "active"
    new_group = next(group for group in coordinator.groups if group["id"] == 3002)
    assert "params" not in new_group
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_removed_group_does_not_come_back_from_carried_state(
    hass: HomeAssistant,
) -> None:
    """拓扑里已删除的灯组不应因为保留状态而重新出现。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_FULL_SYNC)
    shrunk = {
        **_TOPOLOGY,
        "id": 9,
        "nodes": [node for node in _TOPOLOGY["nodes"] if node["id"] != 3001],
    }

    await coordinator.async_handle_lan_payload(shrunk)

    assert coordinator.groups == []
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_changed_room_reply_keeps_room_state(
    hass: HomeAssistant,
) -> None:
    """房间改名触发重建时，房间总控已收到的状态不应丢失。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_ROOM_REPLY)
    await coordinator.async_handle_lan_payload(_ROOM_STATE)

    await coordinator.async_handle_lan_payload(
        {"id": 5, "rooms": [{"id": 201, "n": "起居室"}]}
    )

    assert coordinator.rooms[0]["name"] == "起居室"
    assert coordinator.rooms[0]["params"]["p"] is True
    assert coordinator.rooms[0]["online"] is True
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_repeated_room_reply_after_room_state_wakes_no_listener(
    hass: HomeAssistant,
) -> None:
    """房间已带运行时状态后，相同的房间回应仍应视为未变化。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_ROOM_REPLY)
    await coordinator.async_handle_lan_payload(_ROOM_STATE)
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)
    generation = coordinator.topology_generation

    await coordinator.async_handle_lan_payload(dict(_ROOM_REPLY, id=6))

    listener.assert_not_called()
    assert coordinator.topology_generation == generation
    assert coordinator.rooms[0]["params"]["p"] is True
    remove_listener()
    await coordinator.async_shutdown()
