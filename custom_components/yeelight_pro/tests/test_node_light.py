"""Topology node light entity tests."""

from __future__ import annotations

import pytest

from homeassistant.components.light import ATTR_TRANSITION, ColorMode

from custom_components.yeelight_pro.core.member_command_feedback import MemberPowerWrites
from custom_components.yeelight_pro.identity import entry_identity_scope, scoped_entity_unique_id
from custom_components.yeelight_pro.node_device import node_device_fields
from custom_components.yeelight_pro.node_light import YeelightProNodeLight


@pytest.mark.parametrize(
    ("node_kind", "collection", "node_id", "expected_name", "expected_model"),
    [
        # 房间灯是房间设备的主实体, 实体名为 None, 由 HA 只显示一次房间名
        ("room", "rooms", "room_1", None, "房间"),
        ("area", "areas", "area_1", "客厅", "Yeelight Pro 家庭"),
        # 整屋节点与家庭设备同名, 实体名为 None, 由 HA 只显示一次家庭名
        ("house", "houses", "house_1", None, "Yeelight Pro 家庭"),
    ],
)
def test_node_light_reads_cached_topology_state(
    mock_coordinator,
    node_kind: str,
    collection: str,
    node_id: str,
    expected_name: str | None,
    expected_model: str,
) -> None:
    """节点 light 应从对应拓扑缓存读取名称和属性；没有灯的节点开关状态未知."""
    setattr(
        mock_coordinator,
        collection,
        [
            {
                "id": node_id,
                "name": "客厅",
                "online": True,
                "params": {"p": True, "l": 80, "ct": 4000},
            }
        ],
    )
    entity = YeelightProNodeLight(mock_coordinator, node_kind, node_id)

    scope = entry_identity_scope(mock_coordinator.entry_data, mock_coordinator.house_id)
    assert entity.unique_id == scoped_entity_unique_id(scope, node_kind, node_id, "light")
    assert entity.name == expected_name
    assert entity.available is True
    assert entity.is_on is None
    assert entity.brightness == 204
    assert entity.color_temp_kelvin == 4000
    assert entity.supported_color_modes == {ColorMode.COLOR_TEMP}
    fields = node_device_fields(
        mock_coordinator, node_kind, node_id, localizer=mock_coordinator.localizer
    )
    assert fields["model"] == expected_model


def test_node_light_parses_string_power_and_online_values(mock_coordinator) -> None:
    """节点 light 应按协议布尔字符串解析在线状态，开关状态不取自节点行。"""
    mock_coordinator.rooms = [
        {"id": "room_1", "name": "客厅", "online": "false", "params": {"p": "false"}}
    ]
    entity = YeelightProNodeLight(mock_coordinator, "room", "room_1")

    assert entity.available is False
    assert entity.is_on is None


def test_node_light_uses_kind_fallback_for_numeric_topology_name(
    mock_coordinator,
) -> None:
    """区域/房间原始名称为数字时不应在 HA 设备页显示裸数字."""
    mock_coordinator.areas = [
        {"id": "18422", "name": "1", "online": True, "params": {"p": True}}
    ]
    entity = YeelightProNodeLight(mock_coordinator, "area", "18422")

    assert entity.name == "区域 18422"


@pytest.mark.asyncio
async def test_node_light_turn_on_maps_ha_brightness_to_iot_percent(
    mock_coordinator,
) -> None:
    """节点 light 开灯时应把 HA 亮度转换为 Yeelight l 百分比."""
    mock_coordinator.rooms = [
        {
            "id": "room_1",
            "name": "客厅",
            "online": True,
            "params": {"p": False, "l": 50, "ct": 4000},
        }
    ]
    entity = YeelightProNodeLight(mock_coordinator, "room", "room_1")

    await entity.async_turn_on(brightness=128, color_temp_kelvin=4100)

    mock_coordinator.async_control_node.assert_awaited_once_with(
        "room",
        "room_1",
        {"p": True, "l": 50, "ct": 4100},
        duration=None,
        member_power=MemberPowerWrites(),
    )


@pytest.mark.asyncio
async def test_node_light_turn_off_controls_power(mock_coordinator) -> None:
    """节点 light 关灯时只下发 p=false."""
    mock_coordinator.areas = [
        {"id": "area_1", "name": "一楼", "online": True, "params": {"p": True}}
    ]
    entity = YeelightProNodeLight(mock_coordinator, "area", "area_1")

    await entity.async_turn_off()

    mock_coordinator.async_control_node.assert_awaited_once_with(
        "area",
        "area_1",
        {"p": False},
        duration=None,
        member_power=MemberPowerWrites(),
    )


@pytest.mark.asyncio
async def test_node_light_passes_transition_duration(mock_coordinator) -> None:
    """拓扑节点 light 应把 HA transition 透传为易来 duration。"""
    mock_coordinator.rooms = [
        {"id": "room_1", "name": "客厅", "online": True, "params": {"p": False}}
    ]
    entity = YeelightProNodeLight(mock_coordinator, "room", "room_1")

    await entity.async_turn_on(**{ATTR_TRANSITION: 1.25})
    await entity.async_turn_off(**{ATTR_TRANSITION: 0.5})

    assert mock_coordinator.async_control_node.await_args_list[0].kwargs == {
        "duration": 1250,
        "member_power": MemberPowerWrites(),
    }
    assert mock_coordinator.async_control_node.await_args_list[1].kwargs == {
        "duration": 500,
        "member_power": MemberPowerWrites(),
    }


def test_node_light_unavailable_when_node_missing(mock_coordinator) -> None:
    """节点缓存缺失时实体应不可用，避免误导控制状态."""
    entity = YeelightProNodeLight(mock_coordinator, "house", "house_1")

    assert entity.available is False
    assert entity.name is None
    assert entity.is_on is None


@pytest.mark.asyncio
async def test_node_light_supports_rgb_only_with_color_param(mock_coordinator) -> None:
    """节点总控只有在 params 含 c 时才暴露并控制 RGB。"""
    mock_coordinator.rooms = [
        {
            "id": "room_1",
            "name": "客厅",
            "online": True,
            "params": {"p": True, "l": 50, "ct": 4100, "c": 0x112233, "m": 1},
        }
    ]
    entity = YeelightProNodeLight(mock_coordinator, "room", "room_1")

    assert entity.rgb_color == (0x11, 0x22, 0x33)
    assert entity.supported_color_modes == {ColorMode.COLOR_TEMP, ColorMode.RGB}
    assert entity.color_mode == ColorMode.RGB

    await entity.async_turn_on(rgb_color=(0x44, 0x55, 0x66))

    mock_coordinator.async_control_node.assert_awaited_once_with(
        "room",
        "room_1",
        {"p": True, "c": 0x445566},
        duration=None,
        member_power=MemberPowerWrites(),
    )
