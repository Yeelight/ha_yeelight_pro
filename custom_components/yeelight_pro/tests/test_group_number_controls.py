"""Group number control-key tests."""
from __future__ import annotations

from types import MethodType
from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.identity import entry_identity_scope, scoped_house_identifier
from custom_components.yeelight_pro.number import (
    YeelightProGroupBrightness,
    YeelightProGroupColorTemp,
)
from .localization_helpers import CHINESE_LOCALIZER


@pytest.mark.asyncio
async def test_group_brightness_number_uses_iot_property_key(mock_coordinator) -> None:
    """灯组亮度控制必须发送 Yeelight IoT 属性缩写 l."""
    mock_coordinator.entry_data = {"house_name": "House 12345"}
    mock_coordinator.houses = [{"id": 5001, "name": "绿地中央公园"}]
    entity = YeelightProGroupBrightness(mock_coordinator, "group_1", "一楼灯组")
    entity.async_write_ha_state = lambda: None

    await entity.async_set_native_value(42)

    mock_coordinator.async_control_group.assert_awaited_once_with(
        "group_1",
        {"l": 42},
    )
    scope = entry_identity_scope(mock_coordinator.entry_data, mock_coordinator.house_id)
    assert entity.device_info["identifiers"] == {
        ("yeelight_pro", scoped_house_identifier(scope, mock_coordinator.house_id)),
    }
    assert entity.device_info["name"] == "绿地中央公园"


@pytest.mark.asyncio
async def test_group_color_temp_number_uses_iot_property_key(mock_coordinator) -> None:
    """灯组色温控制必须发送 Yeelight IoT 属性缩写 ct."""
    entity = YeelightProGroupColorTemp(mock_coordinator, "group_1", "一楼灯组")
    entity.async_write_ha_state = lambda: None

    await entity.async_set_native_value(4100)

    mock_coordinator.async_control_group.assert_awaited_once_with(
        "group_1",
        {"ct": 4100},
    )


@pytest.mark.asyncio
async def test_group_number_entities_refresh_from_group_push(hass: HomeAssistant) -> None:
    """灯组亮度/色温 number 应随 WebSocket 灯组推送即时刷新."""
    coordinator = YeelightProCoordinator(hass=hass, client=None, house_id=12345, localizer=CHINESE_LOCALIZER)
    coordinator.groups = [
        {"id": 8001, "name": "客厅灯组", "params": {"l": 20, "ct": 3000}},
    ]
    brightness = YeelightProGroupBrightness(coordinator, "8001", "客厅灯组")
    color_temp = YeelightProGroupColorTemp(coordinator, "8001", "客厅灯组")
    updates = 0

    def _handle_update(_self: YeelightProGroupBrightness) -> None:
        nonlocal updates
        updates += 1

    brightness._handle_coordinator_update = MethodType(_handle_update, brightness)
    remove_listener = coordinator.async_add_listener(
        brightness._handle_coordinator_update,
        brightness.coordinator_context,
    )

    try:
        assert brightness.native_value == 20
        assert color_temp.native_value == 3000

        await coordinator.async_handle_push_payload(
            {
                "type": "prop",
                "nodes": [
                    {
                        "id": 8001,
                        "nt": 4,
                        "params": {"l": 45, "ct": 4200},
                    }
                ],
            }
        )

        assert updates == 1
        assert brightness.native_value == 45
        assert color_temp.native_value == 4200
        assert coordinator.last_push_property_summary.affected_contexts == (
            ("group", "8001"),
        )
    finally:
        remove_listener()


def test_iter_number_entities_recognizes_group_id_aliases_and_tracks_name_and_availability(
    hass: HomeAssistant,
) -> None:
    """number 平台应识别 groupId/group_id，且群组 number 动态读取名称并正确覆写 available."""
    from custom_components.yeelight_pro.number import _iter_number_entities

    coordinator = YeelightProCoordinator(hass=hass, client=MagicMock(), house_id=12345, localizer=CHINESE_LOCALIZER)
    coordinator.data = {}
    coordinator.groups = [
        {"groupId": "grp-camel", "name": "客厅灯组", "online": True, "params": {"l": 30, "ct": 3500}},
        {"group_id": "grp-snake", "groupName": "卧室灯组", "online": False, "params": {"l": 50, "ct": 4000}},
    ]

    entities = _iter_number_entities(coordinator)
    by_uid = {entity.unique_id: entity for entity in entities}
    assert len(entities) == 4

    camel_b = next(e for e in entities if isinstance(e, YeelightProGroupBrightness) and e._group_id == 'grp-camel')
    camel_ct = next(e for e in entities if isinstance(e, YeelightProGroupColorTemp) and e._group_id == 'grp-camel')
    snake_b = next(e for e in entities if isinstance(e, YeelightProGroupBrightness) and e._group_id == 'grp-snake')
    assert len(by_uid) == 4

    assert camel_b.name == "客厅灯组 亮度"
    assert camel_ct.name == "客厅灯组 色温"
    assert camel_b.available is True
    assert camel_ct.available is True
    assert snake_b.name == "卧室灯组 亮度"
    assert snake_b.available is False
    assert snake_b.native_value == 50.0

    # 动态改名 + 离线/失联状态同步
    coordinator.groups[0]["name"] = "大客厅主灯组"
    assert camel_b.name == "大客厅主灯组 亮度"
    assert camel_ct.name == "大客厅主灯组 色温"

    coordinator.last_update_success = False
    assert camel_b.available is False
    assert camel_ct.available is False

    coordinator.last_update_success = True
    coordinator.groups = []
    assert camel_b.available is False
    assert camel_ct.available is False
