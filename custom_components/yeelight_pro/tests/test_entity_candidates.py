"""Entity candidate tests for Yeelight Pro."""

from __future__ import annotations

from custom_components.yeelight_pro.entity_candidates import (
    collect_entity_candidate_keys,
    iter_device_entity_candidates,
    iter_entity_candidates,
)
from custom_components.yeelight_pro.entity_lifecycle import collect_active_entity_keys
from custom_components.yeelight_pro.identity import entry_identity_scope

from .entity_candidate_test_helpers import _Coordinator, _light_payload, _uid
from .localization_helpers import CHINESE_LOCALIZER


_SCOPE_HOUSE_0 = entry_identity_scope({}, 0)
_SCOPE_HOUSE_12345 = entry_identity_scope({}, 12345)


def test_entity_candidates_match_lifecycle_active_keys() -> None:
    """候选 key 必须与 lifecycle 当前 active key 完全等价."""
    coordinator = _Coordinator(
        data={
            "light-1": _light_payload(),
            "relay-1": {
                "device_id": "relay-1",
                "category": "relay_switch",
                "type": "switch",
                "online": True,
                "params": {"1-p": True, "2-sp": False},
            },
            "vacuum-1": {
                "device_id": "vacuum-1",
                "category": "other",
                "type": "vacuum",
                "online": True,
                "params": {"status": "cleaning", "battery": 80},
            },
        },
        scenes=[{"id": "scene_1"}],
        groups=[{"id": "group_1"}],
        rooms=[{"id": "room_1", "name": "客厅"}],
        areas=[{"id": "area_1", "name": "一楼"}],
        houses=[{"id": "house_1", "name": "星河暖居"}],
        house_id=12345,
    )

    candidate_keys = collect_entity_candidate_keys(coordinator)

    assert candidate_keys == collect_active_entity_keys(coordinator)
    assert ("light", "yeelight_pro_light-1_main_light") in candidate_keys
    assert ("switch", "yeelight_pro_relay-1_switch_1") in candidate_keys
    assert ("switch", "yeelight_pro_relay-1_switch_2") in candidate_keys
    assert all(platform != "vacuum" for platform, _unique_id in candidate_keys)
    assert ("button", _uid(_SCOPE_HOUSE_12345, "scene", "scene_1")) in candidate_keys
    assert ("light", _uid(_SCOPE_HOUSE_12345, "group", "group_1", "light")) in candidate_keys
    assert ("light", _uid(_SCOPE_HOUSE_12345, "room", "room_1", "light")) in candidate_keys
    assert ("light", _uid(_SCOPE_HOUSE_12345, "area", "area_1", "light")) in candidate_keys
    assert ("light", _uid(_SCOPE_HOUSE_12345, "house", "house_1", "light")) in candidate_keys
    assert ("scene", _uid(_SCOPE_HOUSE_12345, "scene", "scene_1")) not in candidate_keys


def test_entity_candidates_apply_device_import_filter_to_device_sources_only() -> None:
    """真实设备 picker/filter 只影响设备来源候选，保留拓扑辅助候选."""
    blocked_payload = _light_payload()
    blocked_payload["device_id"] = "blocked-light"
    blocked_payload["ha_device_instance"]["device_id"] = "blocked-light"
    blocked_payload["ha_device_instance"]["device_info"]["identifiers"] = [
        ["yeelight_pro", "blocked-light"]
    ]
    coordinator = _Coordinator(
        data={
            "light-1": _light_payload(),
            "blocked-light": blocked_payload,
        },
        scenes=[{"id": "scene_1"}],
        options={
            "device_import_filter": {
                "enabled": True,
                "exclude": {"devices": ["blocked-light"]},
            }
        },
    )

    candidate_keys = collect_entity_candidate_keys(coordinator)

    assert ("light", "yeelight_pro_light-1_main_light") in candidate_keys
    assert ("light", "yeelight_pro_blocked-light_main_light") not in candidate_keys
    assert ("button", _uid(_SCOPE_HOUSE_0, "scene", "scene_1")) in candidate_keys


def test_device_entity_candidate_metadata_is_diagnostics_safe() -> None:
    """候选元数据只保留平台、来源、设备和组件索引，不携带 raw payload."""
    candidates = list(iter_device_entity_candidates(_light_payload(), localizer=CHINESE_LOCALIZER))

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.platform == "light"
    assert candidate.unique_id == "yeelight_pro_light-1_main_light"
    assert candidate.source == "device"
    assert candidate.device_id == "light-1"
    assert candidate.component_id == "main_light"
    assert candidate.available is True
    assert candidate.availability_reason is None


def test_device_entity_candidate_tracks_unavailable_projection() -> None:
    """候选层应保留可用性聚合所需的 unavailable 状态."""
    payload = _light_payload()
    payload["online"] = False
    payload["ha_device_instance"]["online"] = False

    candidates = list(iter_device_entity_candidates(payload, localizer=CHINESE_LOCALIZER))

    assert len(candidates) == 1
    assert candidates[0].available is False
    assert candidates[0].availability_reason == "unavailable"


def test_gateway_and_unknown_indexed_power_do_not_create_ordinary_candidates() -> None:
    """params-only 网关只生成诊断，未知 indexed p/sp 仍不生成普通实体候选."""
    coordinator = _Coordinator(
        data={
            "gateway": {
                "device_id": "gateway-1",
                "category": "gateway",
                "type": "gateway",
                "online": True,
                "params": {"fm": 1024, "lf": 60, "lc": 1},
            },
            "unknown": {
                "device_id": "unknown-1",
                "category": "other",
                "type": "sensor",
                "online": True,
                "params": {"1-p": True, "2-sp": False},
                "hide_unknown_entities": False,
            },
        },
        hide_unknown_entities=False,
    )

    candidates = list(iter_entity_candidates(coordinator, localizer=CHINESE_LOCALIZER))

    assert {
        (item.platform, item.component_id, item.name)
        for item in candidates
    } == {
        ("sensor", "free_memory", "剩余内存"),
        ("sensor", "uptime", "运行时间"),
    }
    assert not any(item.platform in {"light", "switch"} for item in candidates)


def test_empty_schema_state_keeps_available_unknown_sensor_candidates() -> None:
    """只有 schema、没有当前值时仍生成 available 实体，状态由 HA 显示 unknown。"""
    coordinator = _Coordinator(
        data={
            "temp": {
                "device_id": "temp-empty",
                "category": "other",
                "online": True,
                "ha_device_instance": {
                    "device_id": "temp-empty",
                    "name": "温湿度传感器",
                    "online": True,
                    "device_info": {
                        "identifiers": [["yeelight_pro", "device:temp-empty"]],
                        "manufacturer": "Yeelight",
                        "model": "温湿度传感器",
                        "name": "温湿度传感器",
                    },
                    "components": [
                        {
                            "component_id": "temp_humidity",
                            "category": "temperature humidity sensor",
                            "available": True,
                            "state": {},
                        }
                    ],
                },
                "ha_product_model": {
                    "schema_version": "v1",
                    "product": {
                        "model_id": "model-temp",
                        "manufacturer": "Yeelight",
                        "model": "温湿度传感器",
                        "category": "other",
                    },
                    "components": [
                        {
                            "component_id": "temp_humidity",
                            "category": "temperature humidity sensor",
                            "properties": [
                                {"prop_id": "t", "access": "read"},
                                {"prop_id": "h", "access": "read"},
                            ],
                            "events": [],
                        }
                    ],
                },
            }
        },
    )

    candidates = list(iter_entity_candidates(coordinator, localizer=CHINESE_LOCALIZER))

    assert {
        (item.platform, item.component_id, item.available)
        for item in candidates
    } == {
        ("sensor", "temperature", True),
        ("sensor", "humidity", True),
    }


def test_entity_candidates_include_registry_metadata_for_major_platforms() -> None:
    """生命周期同步需要候选层提供主要平台的中文名称和图标。"""
    coordinator = _Coordinator(
        data={
            "light": _light_payload(),
            "cover": {
                "device_id": "cover-1",
                "category": "curtain",
                "online": True,
                "params": {"cp": 20, "tp": 80},
            },
            "climate": {
                "device_id": "climate-1",
                "category": "temp_control",
                "online": True,
                "params": {"aco": True, "acct": 24, "actt": 26},
            },
        },
        scenes=[{"id": "scene_1", "name": "回家"}],
        groups=[{"id": "group_1", "name": "客厅灯组"}],
        rooms=[{"id": "room_1", "name": "客厅"}],
        areas=[{"id": "area_1", "name": "一楼"}],
        houses=[{"id": "house_1", "name": "星河暖居"}],
        house_id=12345,
    )

    candidates = {
        (item.platform, item.unique_id): item
        for item in iter_entity_candidates(coordinator, localizer=CHINESE_LOCALIZER)
    }

    assert candidates[("light", "yeelight_pro_light-1_main_light")].name is None
    assert candidates[("light", "yeelight_pro_light-1_main_light")].icon == "mdi:lightbulb"
    assert candidates[("cover", "yeelight_pro_cover-1_cover")].name == "窗帘"
    assert candidates[("climate", "yeelight_pro_climate-1_climate")].name == "温控"
    assert candidates[("button", _uid(_SCOPE_HOUSE_12345, "scene", "scene_1"))].name == "回家"
    # 灯组灯和房间灯是各自设备的主实体, 由 HA 只显示一次设备名
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "group", "group_1", "light"))].name is None
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "group", "group_1", "light"))].icon == "mdi:lightbulb-group"
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "room", "room_1", "light"))].name is None
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "room", "room_1", "light"))].icon == "mdi:floor-plan"
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "area", "area_1", "light"))].name == "一楼"
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "area", "area_1", "light"))].icon == "mdi:select-group"
    # 整屋总控灯与家庭设备同名, original_name 为 None, 由 HA 只显示一次家庭名
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "house", "house_1", "light"))].name is None
    assert candidates[("light", _uid(_SCOPE_HOUSE_12345, "house", "house_1", "light"))].icon == "mdi:home-lightbulb"
    assert candidates[("number", _uid(_SCOPE_HOUSE_12345, "group", "group_1", "brightness"))].name == "客厅灯组 亮度"
    assert candidates[("select", _uid(_SCOPE_HOUSE_12345, "select", "room"))].name is None


def test_house_select_candidates_keep_lan_only_zero_house_id() -> None:
    """LAN-only house_id=0 也必须保留固定 select 候选，避免被误判 stale。"""
    candidate_keys = collect_entity_candidate_keys(_Coordinator(data={}, house_id=0))

    assert ("select", _uid(_SCOPE_HOUSE_0, "select", "room")) in candidate_keys
    assert ("select", _uid(_SCOPE_HOUSE_0, "select", "group")) in candidate_keys
    assert ("select", _uid(_SCOPE_HOUSE_0, "select", "scene")) in candidate_keys


def test_analytics_candidates_are_house_level_diagnostic_sensors() -> None:
    """analytics 候选随云端能力启用生成，初次 API 失败时仍保留 unavailable 实体。"""
    coordinator = _Coordinator(
        data={},
        house_id=12345,
        analytics_enabled=True,
    )

    candidates = {
        (item.platform, item.unique_id): item
        for item in iter_entity_candidates(coordinator, localizer=CHINESE_LOCALIZER)
    }

    alarm_total_uid = _uid(_SCOPE_HOUSE_12345, "analytics", "alarm_total")
    endpoint_uid = _uid(_SCOPE_HOUSE_12345, "analytics", "endpoint_success_count")
    assert candidates[("sensor", endpoint_uid)].name == "数据分析可用端点"
    assert candidates[("sensor", endpoint_uid)].entity_category == "diagnostic"
    assert candidates[("sensor", alarm_total_uid)].name == "报警总数"
    assert candidates[("sensor", alarm_total_uid)].entity_category == "diagnostic"
    assert candidates[("sensor", alarm_total_uid)].suggested_object_id == "易来家庭 报警总数"
    assert ("sensor", _uid(_SCOPE_HOUSE_12345, "analytics", "energy_total")) in candidates
    assert ("sensor", _uid(_SCOPE_HOUSE_12345, "analytics", "user_action_count")) in candidates
