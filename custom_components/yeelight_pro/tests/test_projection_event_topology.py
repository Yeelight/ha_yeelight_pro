"""Yeelight IoT 事件输入与网关拓扑投影回归测试."""

from __future__ import annotations

from custom_components.yeelight_pro.canonical.models import HADeviceInstanceModel
from custom_components.yeelight_pro.entity_lifecycle import collect_active_entity_keys
from custom_components.yeelight_pro.projector.binary_sensor import project_binary_sensors
from custom_components.yeelight_pro.projector.climate import project_climate
from custom_components.yeelight_pro.projector.cover import project_cover
from custom_components.yeelight_pro.projector.device import project_device_info
from custom_components.yeelight_pro.projector.event import (
    project_device_triggers,
    project_events,
)
from custom_components.yeelight_pro.projector.light import project_light
from custom_components.yeelight_pro.projector.sensor import project_sensors
from custom_components.yeelight_pro.projector.switch import project_switches

from .projection_helpers import DOMAIN, LifecycleCoordinator, projection_payload
from .localization_helpers import CHINESE_LOCALIZER


def test_scene_panel_projects_events_not_sensors() -> None:
    """情景面板应投影为 event/device trigger，不应误投影 sensor/binary_sensor。"""
    device = projection_payload(
        device_id="panel-1",
        category="scene_panel",
        component_id="scene_panel",
        state={"alm": True, "mv": True, "dc": True, "luminance": 88},
        product_type=128,
        component_category="scene_panel",
        product_events=[
            {"event_id": 1, "name": "click"},
            {"event_id": 2, "name": "hold"},
            {"event_id": 10, "name": "knob spin"},
        ],
    )

    events = project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)
    triggers = project_device_triggers(device, localizer=CHINESE_LOCALIZER)

    assert len(events) == 1
    assert events[0].event_types == ["click", "hold", "knob_spin"]
    assert [trigger.subtype for trigger in triggers] == ["click", "hold", "knob_spin"]
    assert project_binary_sensors(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    assert project_sensors(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []


def test_scene_panel_button_property_does_not_project_as_switch() -> None:
    """情景按键的 p/m 属性属于事件输入，不应显示成普通开关控制。"""
    device = projection_payload(
        device_id="panel-button-1",
        category="scene_panel",
        component_id="button_1",
        state={"p": True, "m": 1},
        product_type=128,
        component_category="scene control button",
        product_events=[
            {"event_id": 1, "name": "click"},
            {"event_id": 2, "name": "hold"},
        ],
    )

    events = project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)

    assert len(events) == 1
    assert events[0].name == "按键 1 事件"
    assert events[0].event_types == ["click", "hold"]
    assert project_switches(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []


def test_three_key_scene_panel_event_names_use_positions() -> None:
    """官方三键情景面板事件应显示左中右，不依赖用户设备名称。"""
    device = projection_payload(
        device_id="panel-button-3",
        category="scene_panel",
        component_id="scene_control_button_2",
        state={"p": True},
        product_type=128,
        component_category="scene control button",
        product_events=[{"event_id": 1, "name": "click"}],
    )
    device["pid"] = 8390657
    device["name"] = "玄关自定义名称"
    device["ha_device_instance"]["name"] = "玄关自定义名称"
    device["ha_device_instance"]["device_info"]["name"] = "玄关自定义名称"

    events = project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)

    assert len(events) == 1
    assert events[0].name == "中键事件"
    assert project_switches(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []


def test_user_name_does_not_mark_relay_switch_as_event_input() -> None:
    """用户名称包含情景面板时，不能覆盖 relay_switch 的物模型能力。"""
    device = projection_payload(
        device_id="named-panel-relay",
        category="relay_switch",
        component_id="switch_1",
        state={"p": True},
        params={"1-p": True},
        component_category="relay_switch",
    )
    device["name"] = "玄关情景面板"
    device["ha_device_instance"]["name"] = "玄关情景面板"

    switches = project_switches(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)

    assert [item.component_id for item in switches] == ["switch_1"]
    assert project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []


def test_user_name_does_not_project_sensor_as_event_input() -> None:
    """用户名称包含旋钮/情景时，不能把普通传感器投影成事件设备。"""
    device = projection_payload(
        device_id="named-panel-sensor",
        category="light_sensor",
        component_id="light_sensor",
        state={"luminance": 88},
        component_category="light_sensor",
    )
    device["name"] = "客厅旋钮情景面板"
    device["ha_device_instance"]["name"] = "客厅旋钮情景面板"

    assert project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []


def test_gateway_only_provides_topology_device_info() -> None:
    """网关类应作为拓扑父设备存在，不生成普通控制实体。"""
    device = projection_payload(
        device_id="gateway-1",
        category="gateway",
        component_id="gateway",
        state={},
        component_category="gateway",
    )
    device["is_gateway"] = True
    device["type"] = "gateway"
    assert project_light(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) is None
    assert project_switches(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    assert project_cover(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) is None
    assert project_climate(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) is None
    assert project_binary_sensors(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    assert project_sensors(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    assert project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    instance = HADeviceInstanceModel.from_dict(device["ha_device_instance"])
    device_info = project_device_info(instance)
    assert device_info is not None
    assert device_info["identifiers"] == {(DOMAIN, "gateway-1")}
    coordinator = LifecycleCoordinator(data={"gateway-1": device})
    assert collect_active_entity_keys(coordinator) == set()


def test_knob_switch_projects_event_only_and_not_sensors() -> None:
    """旋钮是事件输入设备，不应因 alm/p 等状态误投影为 sensor/binary_sensor/switch。"""
    device = projection_payload(
        device_id="knob-1",
        category="knob_switch",
        component_id="knob_switch",
        state={"alm": True, "mv": True, "dc": True, "luminance": 88, "p": True},
        product_type=132,
        component_category="knob_switch",
        product_events=[
            {"event_id": 10, "name": "knob spin"},
        ],
    )
    events = project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)
    assert len(events) == 1
    assert events[0].event_types == ["knob_spin"]
    assert project_binary_sensors(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    assert project_sensors(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []
    assert project_switches(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER) == []


def test_registry_knob_component_projects_event_without_user_name_guess() -> None:
    """官方组件表里的 knob switch 能投影事件，不依赖产品或设备名称 token。"""
    device = projection_payload(
        device_id="knob-registry",
        category="other",
        component_id="knob_1",
        state={},
        component_category="knob switch",
        product_events=[{"event_id": 10, "name": "knob.spin"}],
    )
    device["name"] = "自定义输入设备"
    device["ha_device_instance"]["name"] = "自定义输入设备"
    device["ha_product_model"]["product"]["model"] = "自定义输入设备"
    device["ha_product_model"]["product"]["category"] = "other"

    events = project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)

    assert len(events) == 1
    assert events[0].event_types == ["knob_spin"]
    assert events[0].icon == "mdi:knob"
