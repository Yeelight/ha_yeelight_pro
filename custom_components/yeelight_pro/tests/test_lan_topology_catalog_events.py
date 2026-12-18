"""LAN event declarations for devices whose product is in the catalog."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.core.device_payload import DevicePayloadBuilder
from custom_components.yeelight_pro.core.lan_topology_payload import (
    build_lan_topology_payloads,
)
from custom_components.yeelight_pro.entity_candidates import iter_device_entity_candidates
from custom_components.yeelight_pro.projector.event import project_events
from .localization_helpers import CHINESE_LOCALIZER


def _build(nodes: list[dict], *, live_params: dict | None = None) -> dict[int, dict]:
    """构建 LAN 设备载荷；live_params 模拟运行时状态回放的实时属性。"""

    def _apply_runtime_overrides(payload: dict) -> dict:
        if live_params:
            payload["params"] = {**payload.get("params", {}), **live_params}
        return payload

    return build_lan_topology_payloads(
        nodes,
        builder=DevicePayloadBuilder(localizer=CHINESE_LOCALIZER),
        apply_runtime_overrides=_apply_runtime_overrides,
    ).devices


def _event_component_ids(device: dict) -> list[str]:
    return [
        item.component_id
        for item in iter_device_entity_candidates(device, localizer=CHINESE_LOCALIZER)
        if item.platform == "event"
    ]


def test_lan_catalog_scene_panel_has_no_phantom_button_beyond_ch_num() -> None:
    """目录已声明 6 个情景按键时，LAN 不应再额外生成 scene_panel_7。"""
    device = _build([
        {"id": 1010, "nt": 2, "type": 128, "n": "卧室面板", "ch_num": 6, "pid": 8391427},
    ])[1010]

    assert _event_component_ids(device) == [f"scene_panel_{index}" for index in range(1, 7)]


def test_lan_catalog_four_button_panel_has_no_phantom_button_beyond_ch_num() -> None:
    """目录已声明 4 个情景按键时，LAN 不应再额外生成 scene_panel_5。"""
    device = _build([
        {"id": 1011, "nt": 2, "type": 128, "n": "书房面板", "ch_num": 4, "pid": 8980736},
    ])[1011]

    assert _event_component_ids(device) == [f"scene_panel_{index}" for index in range(1, 5)]


def test_lan_catalog_knob_has_single_event_component() -> None:
    """目录已声明旋钮组件时，LAN 不应再额外生成 knob_switch_2。"""
    device = _build([
        {"id": 1012, "nt": 2, "type": 132, "n": "客厅旋钮", "ch_num": 1, "pid": 8653058},
    ])[1012]

    assert _event_component_ids(device) == ["knob_switch"]


def test_lan_keeps_type_events_the_catalog_does_not_provide() -> None:
    """目录产品未声明 LAN 类型事件（TOF handwave）时，仍保留 LAN 事件实体。"""
    device = _build([
        {"id": 1013, "nt": 2, "type": 2052, "n": "走廊 TOF", "pid": 1312769},
    ])[1013]
    handwave = [
        event
        for event in project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)
        if "handwave" in event.event_types
    ]

    assert len(handwave) == 1


def test_lan_keeps_type_events_when_catalog_events_belong_to_another_category() -> None:
    """人体光感传感器（light_sensor）配人感目录 pid 时，目录组件不会投影，LAN 移动事件仍需保留。"""
    device = _build([
        {"id": 1014, "nt": 2, "type": 134, "n": "玄关人体光感", "pid": 8456192},
    ])[1014]
    motion = [
        event
        for event in project_events(device, domain=DOMAIN, localizer=CHINESE_LOCALIZER)
        if "motion_detected" in event.event_types
    ]

    assert len(motion) == 1


def test_lan_keeps_type_events_when_catalog_covers_only_some_of_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同品类目录组件只声明部分 LAN 事件（仅 click）时，LAN 事件和合成事件组件都应保留。"""
    partial_catalog = SimpleNamespace(
        components=[
            SimpleNamespace(
                category="scene_panel",
                events=[SimpleNamespace(name="click", semantic="click")],
            )
        ]
    )
    monkeypatch.setattr(
        "custom_components.yeelight_pro.core.lan_topology_payload.product_model_from_catalog",
        lambda _pid: partial_catalog,
    )

    device = _build([
        {"id": 1015, "nt": 2, "type": 128, "n": "客厅面板", "ch_num": 2},
    ])[1015]

    assert device["events"] == [
        {"name": "click"},
        {"name": "hold"},
        {"name": "release_after_hold"},
    ]
    assert _event_component_ids(device) == ["scene_panel_3"]


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (
            {"id": 1010, "nt": 2, "type": 128, "n": "卧室面板", "ch_num": 6, "pid": 8391427},
            [f"scene_panel_{index}" for index in range(1, 7)],
        ),
        (
            {"id": 1011, "nt": 2, "type": 128, "n": "书房面板", "ch_num": 4, "pid": 8980736},
            [f"scene_panel_{index}" for index in range(1, 5)],
        ),
        (
            {"id": 1012, "nt": 2, "type": 132, "n": "客厅旋钮", "ch_num": 1, "pid": 8653058},
            ["knob_switch"],
        ),
    ],
)
def test_lan_catalog_events_gain_no_unindexed_component_after_live_props(
    node: dict,
    expected: list[str],
) -> None:
    """目录设备收到实时属性后重建模型，不应多出未编号的 scene_panel 事件组件。"""
    device = _build([node], live_params={"bl": 80})[node["id"]]

    assert _event_component_ids(device) == expected


def test_lan_uncatalogued_panel_keeps_event_component_after_live_props() -> None:
    """目录外面板收到实时属性后，LAN 合成的事件组件仍需保留。"""
    device = _build(
        [{"id": 1016, "nt": 2, "type": 128, "n": "客厅面板", "ch_num": 2}],
        live_params={"bl": 80},
    )[1016]

    assert _event_component_ids(device) == ["scene_panel_3"]
