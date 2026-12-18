"""Advanced per-device config and diagnostic entities start disabled.

Home Assistant registers an entity as "disabled by integration" when its
``entity_registry_enabled_default`` is False. The integration's own registry
maintenance also restores "disabled by integration" entries, so it must leave
these alone or the default is undone.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from custom_components.yeelight_pro import entity_lifecycle
from custom_components.yeelight_pro.binary_sensor import _iter_binary_sensor_entities
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.core.device_payload import DevicePayloadBuilder
from custom_components.yeelight_pro.core.lan_topology_payload import (
    build_lan_topology_payloads,
)
from custom_components.yeelight_pro.device_select import iter_device_select_entities
from custom_components.yeelight_pro.dynamic_entities import async_track_dynamic_entities
from custom_components.yeelight_pro.entity_candidates import (
    iter_device_entity_candidates,
)
from custom_components.yeelight_pro.number import _iter_number_entities
from custom_components.yeelight_pro.sensor import _iter_sensor_entities

from .dynamic_entity_helpers import (
    DummyEntity,
    entry_with_unload_hook,
    hass_with_state,
    patch_entity_registry as patch_dynamic_registry,
    registry_entry as dynamic_registry_entry,
)
from .entity_lifecycle_helpers import (
    FakeEntityRegistry,
    lifecycle_coordinator,
    patch_entity_registry,
    registry_entry,
)
from .localization_helpers import CHINESE_LOCALIZER

_DOWNLIGHT = 1001
_SCENE_PANEL = 2001
_METERED_LIGHT = 3001


def _devices() -> dict[int, dict[str, Any]]:
    """A downlight, a battery scene panel and an energy-metering light."""
    return build_lan_topology_payloads(
        [
            {"id": _DOWNLIGHT, "nt": 2, "type": 3, "n": "射灯", "pid": 198675,
             "params": {"o": True}},
            {"id": _SCENE_PANEL, "nt": 2, "type": 128, "n": "面板", "ch_num": 6,
             "pid": 8391427},
            {"id": _METERED_LIGHT, "nt": 2, "type": 3, "n": "计量灯",
             "pid": 17000004},
        ],
        builder=DevicePayloadBuilder(localizer=CHINESE_LOCALIZER),
        apply_runtime_overrides=lambda payload: payload,
    ).devices


def _enabled_defaults(device: dict[str, Any]) -> dict[tuple[str, str | None], bool]:
    return {
        (candidate.platform, candidate.component_id): candidate.enabled_by_default
        for candidate in iter_device_entity_candidates(device, localizer=CHINESE_LOCALIZER)
    }


def _coordinator(devices: dict[int, dict[str, Any]]) -> MagicMock:
    coordinator = MagicMock()
    coordinator.data = devices
    coordinator.groups = [{"id": 3001, "name": "灯组"}]
    coordinator.hide_unknown_entities = False
    coordinator.get_device.side_effect = devices.get
    return coordinator


def test_downlight_keeps_only_its_light_enabled_by_default() -> None:
    """筒射灯的配置项和诊断项默认禁用，主灯实体默认启用。"""
    assert _enabled_defaults(_devices()[_DOWNLIGHT]) == {
        ("light", "light"): True,
        ("number", "light_dd_number"): False,
        ("number", "light_max_level_number"): False,
        ("number", "light_min_level_number"): False,
        ("select", "light_bp_select"): False,
        ("select", "light_slisaon_select"): False,
        ("binary_sensor", "slisaon_ready"): False,
        ("sensor", "online_status"): False,
    }


def test_scene_panel_keeps_events_and_battery_level_enabled_by_default() -> None:
    """面板的按键事件和电量默认启用，充电相关诊断项默认禁用。"""
    defaults = _enabled_defaults(_devices()[_SCENE_PANEL])

    assert defaults[("sensor", "battery")] is True
    assert defaults[("binary_sensor", "battery_chargeable")] is False
    assert defaults[("binary_sensor", "battery_charging")] is False
    assert all(
        enabled for (platform, _), enabled in defaults.items() if platform == "event"
    )


def test_power_and_energy_sensors_stay_enabled_by_default() -> None:
    """功率和电能常用于能源面板，虽属诊断分类仍默认启用。"""
    defaults = _enabled_defaults(_devices()[_METERED_LIGHT])

    assert defaults[("sensor", "active_power")] is True
    assert defaults[("sensor", "active_energy")] is True
    assert defaults[("sensor", "power_factor")] is False
    assert defaults[("sensor", "system_starts")] is False


def test_entities_report_the_same_default_to_home_assistant() -> None:
    """HA 读取实体上的 entity_registry_enabled_default 决定注册时是否禁用。"""
    coordinator = _coordinator(_devices())
    entities = [
        *_iter_number_entities(coordinator),
        *iter_device_select_entities(coordinator),
        *_iter_sensor_entities(coordinator),
        *_iter_binary_sensor_entities(coordinator),
    ]
    by_unique_id = {
        entity.unique_id: entity.entity_registry_enabled_default
        for entity in entities
    }
    expected = {
        candidate.unique_id: candidate.enabled_by_default
        for device in coordinator.data.values()
        for candidate in iter_device_entity_candidates(device, localizer=CHINESE_LOCALIZER)
        if candidate.platform in {"number", "select", "sensor", "binary_sensor"}
    }

    assert {uid: by_unique_id[uid] for uid in expected} == expected
    assert False in expected.values() and True in expected.values()
    group_numbers = [uid for uid in by_unique_id if uid not in expected]
    assert len(group_numbers) == 2
    assert all(by_unique_id[uid] is True for uid in group_numbers)


class _DefaultDisabledEntity(DummyEntity):
    _attr_entity_registry_enabled_default = False


def _track(coordinator: MagicMock, entity_class: type[DummyEntity]) -> MagicMock:
    add_entities = MagicMock()
    async_track_dynamic_entities(
        entry_with_unload_hook(),
        coordinator,
        add_entities,
        lambda current: [entity_class(f"{DOMAIN}_one")],
        logger=MagicMock(),
        platform_name="number",
    )
    return add_entities


def _dynamic_coordinator() -> MagicMock:
    coordinator = MagicMock()
    coordinator.hass = hass_with_state(None)
    coordinator.options = {}
    coordinator.async_add_listener = MagicMock(return_value=lambda: None)
    return coordinator


def test_dynamic_scan_leaves_default_disabled_entity_disabled(monkeypatch) -> None:
    """默认禁用的实体在 registry 中保持禁用，扫描不应解除禁用或重复提交。"""
    entries = [
        dynamic_registry_entry(
            unique_id=f"{DOMAIN}_one",
            entity_id="number.one",
            domain="number",
            disabled_by="integration",
        )
    ]
    patch_dynamic_registry(monkeypatch, entries)
    registry = entity_lifecycle.er.async_get(None)

    add_entities = _track(_dynamic_coordinator(), _DefaultDisabledEntity)

    add_entities.assert_not_called()
    registry.async_update_entity.assert_not_called()
    assert entries[0].disabled_by == "integration"


def test_dynamic_scan_still_registers_new_default_disabled_entity(monkeypatch) -> None:
    """尚未注册的默认禁用实体仍要提交给 HA，由 HA 以禁用状态注册。"""
    patch_dynamic_registry(monkeypatch, [])

    add_entities = _track(_dynamic_coordinator(), _DefaultDisabledEntity)

    assert [entity.unique_id for entity in add_entities.call_args.args[0]] == [
        f"{DOMAIN}_one"
    ]


def test_dynamic_scan_adds_default_disabled_entity_the_user_enabled(
    monkeypatch,
) -> None:
    """用户手动启用后（disabled_by 为空），实体应正常加入运行。"""
    patch_dynamic_registry(
        monkeypatch,
        [
            dynamic_registry_entry(
                unique_id=f"{DOMAIN}_one",
                entity_id="number.one",
                domain="number",
            )
        ],
    )

    add_entities = _track(_dynamic_coordinator(), _DefaultDisabledEntity)

    assert [entity.unique_id for entity in add_entities.call_args.args[0]] == [
        f"{DOMAIN}_one"
    ]


@pytest.mark.asyncio
async def test_reconcile_restores_only_entities_enabled_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """对账只恢复默认启用的实体；默认禁用的配置项保持禁用。"""
    device = _devices()[_DOWNLIGHT]
    candidates = {
        (item.platform, item.component_id): item
        for item in iter_device_entity_candidates(device, localizer=CHINESE_LOCALIZER)
    }
    light = candidates[("light", "light")]
    fade = candidates[("number", "light_dd_number")]
    registry = FakeEntityRegistry(
        [
            registry_entry(
                unique_id=light.unique_id,
                entity_id="light.downlight",
                domain="light",
                disabled_by="integration",
            ),
            registry_entry(
                unique_id=fade.unique_id,
                entity_id="number.downlight_fade",
                domain="number",
                disabled_by="integration",
            ),
        ]
    )
    patch_entity_registry(monkeypatch, registry)
    coordinator = lifecycle_coordinator(data={_DOWNLIGHT: device})

    await entity_lifecycle.async_reconcile_entity_registry(
        MagicMock(),
        SimpleNamespace(entry_id="entry_1", data={}, options={}),
        coordinator,
    )

    # 元数据同步也会更新这两个条目；只有恢复调用是单独传 disabled_by=None。
    restored_entity_ids = [
        entity_id
        for entity_id, kwargs in registry.updated_entities
        if kwargs == {"disabled_by": None}
    ]
    assert restored_entity_ids == ["light.downlight"]
    summary = entity_lifecycle.entity_registry_reconcile_diagnostics(coordinator)
    assert summary is not None
    assert summary["restored"] == 1
