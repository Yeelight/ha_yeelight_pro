"""Coordinator integration tests for LAN topology payloads."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    entity_registry as er,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.const import (
    CONF_CONNECTION_MODE,
    CONF_LAN_GATEWAY_IP,
    CONF_LAN_GATEWAY_PORT,
    CONNECTION_MODE_LAN,
    DOMAIN,
)
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.ha_device_registry import async_sync_gateway_devices
from custom_components.yeelight_pro.identity import (
    entry_identity_scope,
    scoped_device_identifier,
    scoped_entity_unique_id,
)

from .ha_device_registry_helpers import registry_device
from .localization_helpers import CHINESE_LOCALIZER


@pytest.mark.asyncio
async def test_lan_topology_syncs_source_devices_and_relinks_entities(
    hass: HomeAssistant,
) -> None:
    """LAN-only 拓扑设备也必须进入 HA device registry 并回链既有实体。"""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry-lan")
    entry.add_to_hass(hass)
    entity_registry = er.async_get(hass)
    lan_entry_data = {
        CONF_CONNECTION_MODE: CONNECTION_MODE_LAN,
        CONF_LAN_GATEWAY_IP: "127.0.0.1",
        CONF_LAN_GATEWAY_PORT: 65443,
    }
    lan_scope = entry_identity_scope(lan_entry_data, 0)
    entity_entry = entity_registry.async_get_or_create(
        "light",
        DOMAIN,
        scoped_entity_unique_id(lan_scope, "device", 1001, "light"),
        config_entry=entry,
    )
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=0,
        entry_data=lan_entry_data,
        localizer=CHINESE_LOCALIZER,
    )

    await coordinator.async_handle_lan_payload(
        {
            "id": 13812,
            "method": "gateway_post.topology",
            "nodes": [
                {"id": 201, "nt": 1, "n": "客厅"},
                {"id": 1001, "nt": 2, "type": 3, "n": "客厅灯", "roomid": 201},
            ],
        }
    )
    await async_sync_gateway_devices(hass, entry, coordinator)

    device = registry_device(hass, entry.entry_id, (DOMAIN, scoped_device_identifier(lan_scope, 1001)))
    linked_entity = entity_registry.async_get(entity_entry.entity_id)

    assert device is not None
    assert device.name == "客厅灯"
    assert device.model == "色温灯"
    assert linked_entity is not None
    assert linked_entity.device_id == device.id
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_coordinator_applies_lan_areas_groups_scenes(
    hass: HomeAssistant,
) -> None:
    """LAN nt=1/3/4/6 应分别进入房间、区域、组和情景缓存。"""
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=12345,
        localizer=CHINESE_LOCALIZER,
    )
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    events = await coordinator.async_handle_lan_payload(
        {
            "id": 13813,
            "method": "gateway_post.topology",
            "nodes": [
                {"id": 201, "nt": 1, "n": "客厅", "o": True, "params": {"p": True}},
                {"id": 301, "nt": 3, "n": "一楼", "o": False, "params": {"p": False}},
                {"id": 5001, "nt": 5, "n": "绿地中央公园"},
                {"id": 1001, "nt": 2, "type": 3, "n": "客厅灯", "roomid": 201},
                {
                    "id": 3001,
                    "nt": 4,
                    "type": 1,
                    "n": "客厅灯组",
                    "roomid": 201,
                    "o": True,
                    "params": {"p": True, "l": 80, "ct": 4000},
                },
                {"id": 4001, "nt": 6, "n": "回家", "params": {"state": "inactive"}},
            ],
        }
    )

    assert events == []
    assert coordinator.data == coordinator.devices
    assert list(coordinator.devices) == [1001]
    assert coordinator.rooms == [
        {
            "id": 201,
            "name": "客厅",
            "type": None,
            "node_type": 1,
            "online": True,
            "params": {"p": True},
        }
    ]
    assert coordinator.areas == [
        {
            "id": 301,
            "name": "一楼",
            "type": None,
            "node_type": 3,
            "online": False,
            "params": {"p": False},
        }
    ]
    assert coordinator.groups == [
        {
            "id": 3001,
            "name": "客厅灯组",
            "type": 1,
            "node_type": 4,
            "roomid": 201,
            "roomId": 201,
            "online": True,
            "params": {"p": True, "l": 80, "ct": 4000},
        }
    ]
    assert coordinator.houses == [
        {"id": 5001, "name": "绿地中央公园", "type": None, "node_type": 5}
    ]
    assert coordinator.scenes == [
        {"id": 4001, "name": "回家", "params": {"state": "inactive"}, "state": "inactive"}
    ]
    assert coordinator.topology_generation == 1
    listener.assert_called_once()
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_coordinator_merges_lan_scene_state_push(
    hass: HomeAssistant,
) -> None:
    """LAN prop 场景状态推送应合并进现有场景缓存并通知监听器。"""
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=12345,
        localizer=CHINESE_LOCALIZER,
    )
    coordinator.scenes = [{"id": 4001, "name": "回家"}]
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    events = await coordinator.async_handle_lan_payload(
        {
            "id": 13814,
            "method": "gateway_post.prop",
            "nodes": [
                {"id": 1001, "nt": 2, "params": {"p": True}},
            ],
            "scenes": [
                {"id": 4001, "n": "回家", "params": {"state": "active"}},
                {"id": 4002, "n": "离家", "params": {"state": "inactive"}},
            ],
        }
    )

    assert events == []
    assert coordinator.scenes == [
        {"id": 4001, "name": "回家", "state": "active", "params": {"state": "active"}},
        {"id": 4002, "name": "离家", "state": "inactive", "params": {"state": "inactive"}},
    ]
    listener.assert_called_once()
    remove_listener()
    await coordinator.async_shutdown()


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


_TOPOLOGY_WITH_ROOMID_ONLY = {
    "id": 1,
    "method": "gateway_post.topology",
    "nodes": [
        {"id": 1001, "nt": 2, "type": 3, "n": "客厅灯", "roomid": 201},
        {"id": 1002, "nt": 2, "type": 3, "n": "卧室灯", "roomid": 202},
    ],
}
_ROOM_REPLY = {
    "id": 2,
    "rooms": [
        {"id": 201, "n": "客厅", "nodes": [1001], "groups": []},
        {"id": 202, "n": "卧室", "nodes": [1002], "groups": []},
    ],
}


def _device_area_name(
    hass: HomeAssistant,
    entry_id: str,
    coordinator: YeelightProCoordinator,
    device_id: int,
) -> str | None:
    scope = entry_identity_scope(coordinator.entry_data, 0)
    device = registry_device(
        hass,
        entry_id,
        (DOMAIN, scoped_device_identifier(scope, device_id)),
    )
    assert device is not None
    if device.area_id is None:
        return None
    area = ar.async_get(hass).async_get_area(device.area_id)
    return area.name if area is not None else None


@pytest.mark.asyncio
async def test_lan_room_reply_assigns_areas_to_already_registered_devices(
    hass: HomeAssistant,
) -> None:
    """拓扑先到、设备已无区域入库后，房间回应仍应把设备归入对应区域。"""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry-lan-rooms")
    entry.add_to_hass(hass)
    coordinator = _lan_only_coordinator(hass)
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)

    await coordinator.async_handle_lan_payload(_TOPOLOGY_WITH_ROOMID_ONLY)
    await async_sync_gateway_devices(hass, entry, coordinator)
    assert _device_area_name(hass, entry.entry_id, coordinator, 1001) is None

    generation_before = coordinator.topology_generation
    listener.reset_mock()
    events = await coordinator.async_handle_lan_payload(_ROOM_REPLY)
    await async_sync_gateway_devices(hass, entry, coordinator)

    assert events == []
    assert coordinator.rooms == [
        {"id": 201, "name": "客厅"},
        {"id": 202, "name": "卧室"},
    ]
    assert coordinator.topology_generation != generation_before
    listener.assert_called_once()
    assert _device_area_name(hass, entry.entry_id, coordinator, 1001) == "客厅"
    assert _device_area_name(hass, entry.entry_id, coordinator, 1002) == "卧室"
    remove_listener()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_lan_topology_push_keeps_rooms_from_earlier_room_reply(
    hass: HomeAssistant,
) -> None:
    """房间回应先到时，后续不含房间节点的拓扑推送不能清空房间并应带上区域。"""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry-lan-rooms-first")
    entry.add_to_hass(hass)
    coordinator = _lan_only_coordinator(hass)

    await coordinator.async_handle_lan_payload(_ROOM_REPLY)
    await coordinator.async_handle_lan_payload(_TOPOLOGY_WITH_ROOMID_ONLY)
    await async_sync_gateway_devices(hass, entry, coordinator)

    assert [room["id"] for room in coordinator.rooms] == [201, 202]
    assert _device_area_name(hass, entry.entry_id, coordinator, 1001) == "客厅"
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_lan_room_reply_without_usable_rooms_keeps_existing_rooms(
    hass: HomeAssistant,
) -> None:
    """坏的房间回应（非列表、缺 id）不应抹掉已知房间。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_ROOM_REPLY)

    await coordinator.async_handle_lan_payload({"id": 3, "rooms": "bad"})
    await coordinator.async_handle_lan_payload({"id": 4, "rooms": [{"n": "无 id"}]})

    assert [room["id"] for room in coordinator.rooms] == [201, 202]
    await coordinator.async_shutdown()



@pytest.mark.asyncio
async def test_repeated_identical_lan_room_reply_does_not_notify_listeners(
    hass: HomeAssistant,
) -> None:
    """每次拓扑帧都会重新请求房间；房间未变时不应重建设备或唤醒所有实体。"""
    coordinator = _lan_only_coordinator(hass)
    await coordinator.async_handle_lan_payload(_TOPOLOGY_WITH_ROOMID_ONLY)
    await coordinator.async_handle_lan_payload(_ROOM_REPLY)
    listener = MagicMock()
    remove_listener = coordinator.async_add_listener(listener)
    generation = coordinator.topology_generation

    await coordinator.async_handle_lan_payload(dict(_ROOM_REPLY, id=3))

    listener.assert_not_called()
    assert coordinator.topology_generation == generation
    remove_listener()
    await coordinator.async_shutdown()

@pytest.mark.asyncio
async def test_cloud_coordinator_ignores_lan_room_reply(
    hass: HomeAssistant,
) -> None:
    """云端模式以云端房间为准，本地网关的房间回应不应覆盖它。"""
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=MagicMock(),
        house_id=12345,
        localizer=CHINESE_LOCALIZER,
    )
    coordinator.rooms = [{"id": 201, "name": "云端客厅", "floor": "一楼"}]

    await coordinator.async_handle_lan_payload(_ROOM_REPLY)

    assert coordinator.rooms == [{"id": 201, "name": "云端客厅", "floor": "一楼"}]
    await coordinator.async_shutdown()
