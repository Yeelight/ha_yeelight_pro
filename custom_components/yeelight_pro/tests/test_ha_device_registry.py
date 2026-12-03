"""Home Assistant device-registry synchronization tests."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
    label_registry as lr,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.ha_device_registry import async_sync_gateway_devices
from custom_components.yeelight_pro.identity import (
    entry_identity_scope,
    scoped_house_identifier,
)

from .ha_device_registry_helpers import (
    DeviceRegistryCoordinator,
    device_payload,
    fallback_device_payload,
)


def _entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, entry_id="entry-1")


async def test_sync_gateway_devices_sets_area_id_from_existing_suggested_area(
    hass: HomeAssistant,
) -> None:
    """同步 registry 时应把已有同名 HA 区域写入空白设备 area_id."""
    entry = _entry()
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("客厅")
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958")
    })

    await async_sync_gateway_devices(hass, entry, coordinator)

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "387958")})
    assert device is not None
    assert device.name == "客厅主灯"
    assert device.model == "智能筒灯"
    assert device.area_id == area.id


async def test_sync_gateway_devices_creates_area_from_source_room_name(
    hass: HomeAssistant,
) -> None:
    """有明确 Yeelight 房间名时应创建 HA area，避免集成设备页房间为空."""
    entry = _entry()
    entry.add_to_hass(hass)
    area_registry = ar.async_get(hass)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958")
    })

    await async_sync_gateway_devices(hass, entry, coordinator)

    area = area_registry.async_get_area_by_name("客厅")
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "387958")})
    assert area is not None
    assert device is not None
    assert device.area_id == area.id


async def test_sync_gateway_devices_does_not_override_user_area(
    hass: HomeAssistant,
) -> None:
    """已有用户区域不应被 suggested_area 覆盖。"""
    entry = _entry()
    entry.add_to_hass(hass)
    user_area = ar.async_get(hass).async_create("卧室")
    ar.async_get(hass).async_create("客厅")
    device_registry = dr.async_get(hass)
    existing = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "387958")},
        name="旧名称",
    )
    device_registry.async_update_device(existing.id, area_id=user_area.id)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958")
    })

    await async_sync_gateway_devices(hass, entry, coordinator)

    device = device_registry.async_get(existing.id)
    assert device is not None
    assert device.area_id == user_area.id


async def test_sync_gateway_devices_preserves_user_device_name(
    hass: HomeAssistant,
) -> None:
    """同步设备详情时不应覆盖用户在 HA 中设置的设备名称。"""
    entry = _entry()
    entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    existing = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "387958")},
        manufacturer="Yeelight",
        model="旧型号",
        name="旧名称",
    )
    device_registry.async_update_device(existing.id, name_by_user="我的厨房主灯")
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958")
    })

    await async_sync_gateway_devices(hass, entry, coordinator)

    device = device_registry.async_get(existing.id)
    assert device is not None
    assert device.name_by_user == "我的厨房主灯"
    assert device.name == "客厅主灯"
    assert device.model == "智能筒灯"


async def test_sync_gateway_devices_uses_metadata_only_fallback_device_info(
    hass: HomeAssistant,
) -> None:
    """无 ha_device_instance 时也应把设备 metadata 同步到 HA registry."""
    entry = _entry()
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("客厅")
    coordinator = DeviceRegistryCoordinator(
        {"device-1": fallback_device_payload(identifier="304784336")}
    )

    await async_sync_gateway_devices(hass, entry, coordinator)

    device = dr.async_get(hass).async_get_device(
        identifiers={(DOMAIN, "304784336")}
    )
    assert device is not None
    assert device.name == "墙壁开关1"
    assert device.model == "墙壁开关"
    assert device.area_id == area.id


async def test_sync_gateway_devices_relinks_existing_device_entities(
    hass: HomeAssistant,
) -> None:
    """已有游离实体应按 unique_id 回填到对应 HA device_id."""
    entry = _entry()
    entry.add_to_hass(hass)
    entity_registry = er.async_get(hass)
    entity_entry = entity_registry.async_get_or_create(
        "switch",
        DOMAIN,
        "yeelight_pro_304784336_switch",
        config_entry=entry,
    )
    assert entity_entry.device_id is None
    coordinator = DeviceRegistryCoordinator(
        {"device-1": fallback_device_payload(identifier="304784336")}
    )

    await async_sync_gateway_devices(hass, entry, coordinator)

    device = dr.async_get(hass).async_get_device(
        identifiers={(DOMAIN, "304784336")}
    )
    updated_entity = entity_registry.async_get(entity_entry.entity_id)
    assert device is not None
    assert updated_entity is not None
    assert updated_entity.device_id == device.id


async def test_sync_gateway_devices_updates_house_helper_device_metadata(
    hass: HomeAssistant,
) -> None:
    """家庭壳设备使用当前 scope identifier 并清理占位用户名称。"""
    entry = _entry()
    entry.add_to_hass(hass)
    coordinator = DeviceRegistryCoordinator({})
    scope = entry_identity_scope(coordinator.entry_data, coordinator.house_id)
    house_identifier = scoped_house_identifier(scope, coordinator.house_id)
    device_registry = dr.async_get(hass)
    legacy = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, house_identifier)},
        manufacturer="Yeelight",
        name="Yeelight Pro 12345",
    )
    device_registry.async_update_device(legacy.id, name_by_user="House 12345")

    await async_sync_gateway_devices(hass, entry, coordinator)

    updated = device_registry.async_get(legacy.id)
    assert updated is not None
    assert updated.name == "绿地中央公园"
    assert updated.name_by_user is None
    assert updated.model == "Yeelight Pro 家庭"
    assert updated.identifiers == {(DOMAIN, house_identifier)}


async def test_sync_gateway_devices_schedules_save_to_drop_legacy_unknown_fields(
    hass: HomeAssistant,
    monkeypatch,
) -> None:
    """当前 HA 不支持 model_id 时，应重写 registry 以丢弃旧未知字段."""
    entry = _entry()
    entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    save_calls = 0

    def _record_save() -> None:
        nonlocal save_calls
        save_calls += 1

    monkeypatch.setattr(device_registry, "async_schedule_save", _record_save)
    coordinator = DeviceRegistryCoordinator(
        {"device-1": fallback_device_payload(identifier="304784336")}
    )

    await async_sync_gateway_devices(hass, entry, coordinator)

    assert save_calls >= 1


async def test_sync_gateway_devices_assigns_floor_from_cloud_areas(
    hass: HomeAssistant,
) -> None:
    """云端区域应生成楼层，房间区域挂到对应楼层上."""
    entry = _entry()
    entry.add_to_hass(hass)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958", suggested_area="客厅")
    })
    coordinator.areas = [
        {"id": 17, "level": 1, "name": "一楼", "roomIds": [11, 12, 13]},
        {"id": 18, "level": 2, "parentId": 17, "name": "会客区", "roomIds": [12, 13]},
    ]
    coordinator.rooms = [
        {"id": 11, "name": "书房"},
        {"id": 12, "name": "客厅"},
        {"id": 13, "name": "餐厅"},
    ]

    await async_sync_gateway_devices(hass, entry, coordinator)

    floor = fr.async_get(hass).async_get_floor_by_name("一楼")
    area = ar.async_get(hass).async_get_area_by_name("客厅")
    assert floor is not None
    assert area is not None
    assert area.floor_id == floor.floor_id


async def test_sync_gateway_devices_adds_area_labels_for_nested_areas(
    hass: HomeAssistant,
) -> None:
    """子区域不建 area，只作为 label 挂到房间区域上."""
    entry = _entry()
    entry.add_to_hass(hass)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958", suggested_area="客厅")
    })
    coordinator.areas = [
        {"id": 17, "level": 1, "name": "一楼", "roomIds": [11, 12, 13]},
        {"id": 18, "level": 2, "parentId": 17, "name": "会客区", "roomIds": [12, 13]},
    ]
    coordinator.rooms = [
        {"id": 11, "name": "书房"},
        {"id": 12, "name": "客厅"},
    ]

    await async_sync_gateway_devices(hass, entry, coordinator)

    area_registry = ar.async_get(hass)
    area = area_registry.async_get_area_by_name("客厅")
    assert area is not None
    assert ar.async_get(hass).async_get_area_by_name("会客区") is None
    label = lr.async_get(hass).async_get_label_by_name("会客区")
    assert label is not None
    assert len(area.labels) == 1
    assert label.label_id in area.labels
    assert ar.async_entries_for_label(area_registry, label.label_id) == [area]


async def test_sync_gateway_devices_keeps_user_floor_on_area(
    hass: HomeAssistant,
) -> None:
    """用户已手工指定的楼层不被云端区域覆盖."""
    entry = _entry()
    entry.add_to_hass(hass)
    user_floor = fr.async_get(hass).async_create("自定义楼层", level=9)
    ar.async_get(hass).async_create("客厅", floor_id=user_floor.floor_id)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958", suggested_area="客厅")
    })
    coordinator.areas = [
        {"id": 17, "level": 1, "name": "一楼", "roomIds": [11, 12, 13]},
    ]
    coordinator.rooms = [{"id": 11, "name": "客厅"}]

    await async_sync_gateway_devices(hass, entry, coordinator)

    area = ar.async_get(hass).async_get_area_by_name("客厅")
    assert area is not None
    assert area.floor_id == user_floor.floor_id


async def test_sync_gateway_devices_without_areas_keeps_flat_rooms(
    hass: HomeAssistant,
) -> None:
    """无云端区域数据时退化为原行为：只建房间区域，不建楼层."""
    entry = _entry()
    entry.add_to_hass(hass)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958", suggested_area="客厅")
    })

    await async_sync_gateway_devices(hass, entry, coordinator)

    area = ar.async_get(hass).async_get_area_by_name("客厅")
    assert area is not None
    assert area.floor_id is None
    assert area.labels == set()
    assert list(fr.async_get(hass).async_list_floors()) == []


async def test_sync_gateway_devices_backfills_floor_on_existing_area(
    hass: HomeAssistant,
) -> None:
    """存量设备的区域已存在但没楼层时，仍应补上楼与标签."""
    entry = _entry()
    entry.add_to_hass(hass)
    existing_area = ar.async_get(hass).async_create("客厅")
    device_registry = dr.async_get(hass)
    existing = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "387958")},
        name="客厅主灯",
    )
    device_registry.async_update_device(existing.id, area_id=existing_area.id)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958", suggested_area="客厅")
    })
    coordinator.areas = [
        {"id": 17, "level": 1, "name": "一楼", "roomIds": [11, 12, 13]},
        {"id": 18, "level": 2, "parentId": 17, "name": "会客区", "roomIds": [12, 13]},
    ]
    coordinator.rooms = [{"id": 12, "name": "客厅"}]

    await async_sync_gateway_devices(hass, entry, coordinator)

    floor = fr.async_get(hass).async_get_floor_by_name("一楼")
    area = ar.async_get(hass).async_get_area_by_name("客厅")
    device = device_registry.async_get(existing.id)
    assert floor is not None
    assert area is not None
    assert area.floor_id == floor.floor_id
    assert device is not None
    assert device.area_id == existing_area.id


async def test_sync_gateway_devices_does_not_create_area_for_absent_room(
    hass: HomeAssistant,
) -> None:
    """设备已有用户区域时不应为云端房间名再建一个空区域."""
    entry = _entry()
    entry.add_to_hass(hass)
    user_area = ar.async_get(hass).async_create("卧室")
    device_registry = dr.async_get(hass)
    existing = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "387958")},
        name="客厅主灯",
    )
    device_registry.async_update_device(existing.id, area_id=user_area.id)
    coordinator = DeviceRegistryCoordinator({
        "device-1": device_payload(identifier="387958", suggested_area="客厅")
    })
    coordinator.areas = [
        {"id": 17, "level": 1, "name": "一楼", "roomIds": [11, 12, 13]},
    ]
    coordinator.rooms = [{"id": 12, "name": "客厅"}]

    await async_sync_gateway_devices(hass, entry, coordinator)

    assert ar.async_get(hass).async_get_area_by_name("客厅") is None
