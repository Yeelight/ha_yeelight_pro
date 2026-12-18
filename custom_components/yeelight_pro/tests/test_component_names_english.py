"""Yeelight component names and raw identifiers stay out of English entity names.

Yeelight names components in Chinese (色温灯, 开关, 背光指示灯组件, dali情景按键).
Simplified Chinese systems keep that text exactly as before. Other languages
show the catalogued label, a label built from the component identifier, or no
component part when it adds nothing. A channel name the user typed stays.
"""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest

from custom_components.yeelight_pro.core.device_payload import DevicePayloadBuilder
from custom_components.yeelight_pro.core.lan_topology_payload import (
    build_lan_topology_payloads,
)
from custom_components.yeelight_pro.device_display import channel_name_label
from custom_components.yeelight_pro.entity_candidates import iter_device_entity_candidates
from custom_components.yeelight_pro.localization import (
    ENGLISH,
    SIMPLIFIED_CHINESE,
    Localizer,
)

from .lan_fixture_house import FIXTURE_NODES
from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER

# Catalogued products whose component names only the sensor path shows.
EXTRA_NODES = (
    {"id": 31, "nt": 2, "type": 138, "pid": 17000005},
    {"id": 32, "nt": 2, "type": 2049, "pid": 17000000},
)
LOCALIZERS = {ENGLISH: ENGLISH_LOCALIZER, SIMPLIFIED_CHINESE: CHINESE_LOCALIZER}

# unique id: (English name, Simplified Chinese name)
NAMES = {
    "yeelight_pro_16_scene_panel_3_event": ("Button 3 event", "scene_panel_3 事件"),
    "yeelight_pro_21_knob_switch_3_event": ("Button 3 event", "knob_switch_3 事件"),
    "yeelight_pro_23_light_min_level_number": (
        "Minimum output level",
        "色温灯 设备的最小输出等级",
    ),
    "yeelight_pro_23_light_max_level_number": (
        "Maximum output level",
        "色温灯 设备的最大输出等级",
    ),
    "yeelight_pro_23_light_dd_number": ("Default transition time", "色温灯 默认渐变时长"),
    "yeelight_pro_23_light_slisaon_select": ("Flash-off", "色温灯 是否开启闪断"),
    "yeelight_pro_23_light_bp_select": ("Power-on behavior", "色温灯 上电后状态"),
    "yeelight_pro_24_switch_1_event": ("Switch 1", "开关"),
    "yeelight_pro_24_switch_2_event": ("Switch 2", "开关"),
    "yeelight_pro_25_backlight_indicator_blp_switch": (
        "Backlight indicator Backlight",
        "背光指示灯组件 背光灯开关",
    ),
    "yeelight_pro_28_knob_switch_event": ("Knob switch event", "旋钮开关事件"),
    "yeelight_pro_29_scene_panel_event": ("Scene panel event", "dali情景按键事件"),
    "yeelight_pro_29_human_sensor_event": ("Human sensor", "dali人感传感器"),
    "yeelight_pro_29_light_sensor_event": ("Light sensor", "dali光感传感器"),
    "yeelight_pro_30_light_2": ("Circuit 2", "彩光灯"),
    "yeelight_pro_30_light_2_dd_number": (
        "Light 2 Default transition time",
        "彩光灯 默认渐变时长",
    ),
    "yeelight_pro_30_light_2_slisaon_ready": (
        "Light 2 Flash-off supported",
        "彩光灯 支持闪断",
    ),
    "yeelight_pro_31_human_sensor_illuminance": (
        "Motion sensor Illuminance",
        "dali人感传感器 光照",
    ),
    "yeelight_pro_31_light_sensor_illuminance": (
        "Light sensor Illuminance",
        "dali光感传感器 光照",
    ),
    "yeelight_pro_32_climate_fan_mode": ("Thermostat Fan level", "温控器组件 风扇档位"),
}


@cache
def _candidate_names(language: str) -> dict[str, str | None]:
    localizer = LOCALIZERS[language]
    devices = build_lan_topology_payloads(
        [*FIXTURE_NODES, *EXTRA_NODES],
        builder=DevicePayloadBuilder(localizer=localizer),
        apply_runtime_overrides=lambda payload: payload,
    ).devices
    return {
        candidate.unique_id: candidate.name
        for device in devices.values()
        for candidate in iter_device_entity_candidates(device, localizer=localizer)
    }


@pytest.mark.parametrize("unique_id", list(NAMES))
def test_english_names_show_no_yeelight_component_text(unique_id: str) -> None:
    """English names use catalogued or identifier-based labels."""
    assert _candidate_names(ENGLISH).get(unique_id) == NAMES[unique_id][0]


@pytest.mark.parametrize("unique_id", list(NAMES))
def test_chinese_names_keep_yeelight_component_text(unique_id: str) -> None:
    """Simplified Chinese names keep Yeelight's component text as before."""
    assert _candidate_names(SIMPLIFIED_CHINESE).get(unique_id) == NAMES[unique_id][1]


@pytest.mark.parametrize(
    ("index", "component", "english", "chinese"),
    [
        (
            None,
            {"component_id": "knob_switch", "name": "旋钮开关", "category": "knob_switch"},
            "Knob switch",
            "旋钮开关",
        ),
        (
            2,
            {"component_id": "scene_panel_2", "name": "dali情景按键", "category": "scene_panel"},
            "Button 2",
            "dali情景按键",
        ),
        (3, {"component_id": "scene_panel_3", "category": "scene_panel"}, "Button 3", "scene_panel_3"),
        (1, {"name": "左键"}, "Left button", "左键"),
        (3, {"name": "右键"}, "Right button", "右键"),
        (
            1,
            {"component_id": "switch_1", "name": "吊灯", "category": "relay_switch"},
            "吊灯",
            "吊灯",
        ),
        (
            1,
            {"component_id": "scene_panel_1", "name": "窗帘", "category": "scene_panel"},
            "窗帘",
            "窗帘",
        ),
    ],
    ids=[
        "yeelight-knob-name",
        "yeelight-dali-key-name",
        "identifier",
        "yeelight-left-key",
        "yeelight-right-key",
        "user-name",
        "user-name-matching-a-curtain-component",
    ],
)
@pytest.mark.parametrize("language", [ENGLISH, SIMPLIFIED_CHINESE])
def test_channel_label_replaces_yeelight_key_names_only_on_english(
    language: str,
    index: int | None,
    component: dict[str, Any],
    english: str,
    chinese: str,
) -> None:
    """Yeelight's key names and identifiers turn English; a user's key name stays."""
    localizer: Localizer = LOCALIZERS[language]

    label = channel_name_label(index=index, component=component, localizer=localizer)

    assert label == (chinese if localizer.is_chinese else english)
