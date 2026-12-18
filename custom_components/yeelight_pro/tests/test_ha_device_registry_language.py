"""Device-registry model lines and helper names in the system language."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.canonical.models import HADeviceInstanceModel
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.core.device_payload import DevicePayloadBuilder
from custom_components.yeelight_pro.core.lan_topology_payload import (
    build_lan_topology_payloads,
)
from custom_components.yeelight_pro.ha_device_registry import async_sync_gateway_devices
from custom_components.yeelight_pro.ha_registry_compat import method_supports
from custom_components.yeelight_pro.localization import Localizer
from custom_components.yeelight_pro.projector.device import project_payload_device_info

from .ha_device_registry_helpers import DeviceRegistryCoordinator, registry_device
from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER

BOTH_LANGUAGES = pytest.mark.parametrize(
    "localizer",
    [ENGLISH_LOCALIZER, CHINESE_LOCALIZER],
    ids=["en", "zh-Hans"],
)
S20_GATEWAY = {
    "id": 7001,
    "name": "主网关",
    "category": "gateway",
    "pid": 14336,
    "productName": "S20蓝牙Mesh网关（增强版）",
}
HOUSE = "cloud_cn_account_unknown_house_12345:house:12345"
OFFICIALLY_NAMED_LIGHT = {
    "id": 7002,
    "name": "Yeelight Pro 吸顶灯",
    "category": "light",
    "pid": 5010,
    "properties": [{"propId": "p", "value": True}],
}


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry-1")
    entry.add_to_hass(hass)
    return entry


def _cloud_coordinator(localizer: Localizer) -> DeviceRegistryCoordinator:
    data, gateways = DevicePayloadBuilder(localizer=localizer).build_runtime_payloads(
        devices=[dict(OFFICIALLY_NAMED_LIGHT)],
        gateways=[dict(S20_GATEWAY)],
        product_schemas={},
        apply_runtime_overrides=lambda payload: payload,
    )
    coordinator = DeviceRegistryCoordinator(data, gateways, localizer=localizer)
    coordinator.entry_data = {"house_name": "易来家庭"}
    return coordinator


def _lan_coordinator(localizer: Localizer) -> DeviceRegistryCoordinator:
    devices = build_lan_topology_payloads(
        [
            {"id": 101, "nt": 2, "type": 3, "n": "客厅灯"},
            {"id": 102, "nt": 2, "type": 130},
        ],
        builder=DevicePayloadBuilder(localizer=localizer),
        apply_runtime_overrides=lambda payload: payload,
    ).devices
    return DeviceRegistryCoordinator(devices, localizer=localizer)


def _registry_lines(hass: HomeAssistant, entry_id: str) -> dict[str, tuple[Any, Any]]:
    """Return each device's (model, name) keyed by its Yeelight identifier."""
    lines: dict[str, tuple[Any, Any]] = {}
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry_id):
        identifier = min(value for domain, value in device.identifiers if domain == DOMAIN)
        lines[identifier] = (device.model, device.name)
    return lines


def _add_entities_device_info(
    hass: HomeAssistant,
    entry_id: str,
    coordinator: DeviceRegistryCoordinator,
) -> None:
    """Write each device's entity device_info the way HA's entity platform does."""
    registry = dr.async_get(hass)
    payloads = [*coordinator.get_gateway_devices().values(), *coordinator.data.values()]
    for payload in payloads:
        raw_instance = payload.get("ha_device_instance")
        instance = HADeviceInstanceModel.from_dict(raw_instance) if raw_instance else None
        device_info = project_payload_device_info(payload, instance) or {}
        kwargs = {
            key: value
            for key, value in device_info.items()
            if method_supports(registry.async_get_or_create, key)
        }
        registry.async_get_or_create(config_entry_id=entry_id, **kwargs)


@pytest.mark.parametrize(
    ("localizer", "expected_model"),
    [
        (ENGLISH_LOCALIZER, "Gateway (product 14336)"),
        (CHINESE_LOCALIZER, "S20蓝牙Mesh网关（增强版）"),
    ],
    ids=["en", "zh-Hans"],
)
async def test_cloud_gateway_model_line_follows_system_language(
    hass: HomeAssistant,
    localizer: Localizer,
    expected_model: str,
) -> None:
    """云端网关的型号行：英文用品类与产品 ID，中文用云端产品名。"""
    entry = _entry(hass)

    await async_sync_gateway_devices(hass, entry, _cloud_coordinator(localizer))

    device = registry_device(hass, entry.entry_id, (DOMAIN, "7001"))
    assert device is not None
    assert device.model == expected_model
    assert device.name == "主网关"


@pytest.mark.parametrize(
    ("localizer", "expected"),
    [
        (
            ENGLISH_LOCALIZER,
            {
                "7001": ("Gateway (product 14336)", "主网关"),
                "7002": ("Light (product 5010)", "Yeelight Pro 吸顶灯"),
            },
        ),
        (
            CHINESE_LOCALIZER,
            {
                "7001": ("S20蓝牙Mesh网关（增强版）", "主网关"),
                "7002": ("Yeelight Pro 吸顶灯", "Yeelight Pro 吸顶灯"),
            },
        ),
    ],
    ids=["en", "zh-Hans"],
)
async def test_entry_setup_then_maintenance_keeps_model_and_name(
    hass: HomeAssistant,
    localizer: Localizer,
    expected: dict[str, tuple[str, str]],
) -> None:
    """启动时实体写入与随后的维护同步必须给出相同的型号与名称。"""
    entry = _entry(hass)
    coordinator = _cloud_coordinator(localizer)

    await async_sync_gateway_devices(hass, entry, coordinator)
    _add_entities_device_info(hass, entry.entry_id, coordinator)
    after_setup = _registry_lines(hass, entry.entry_id)
    await async_sync_gateway_devices(hass, entry, coordinator)
    after_first_maintenance = _registry_lines(hass, entry.entry_id)
    await async_sync_gateway_devices(hass, entry, coordinator)

    assert {key: after_setup[key] for key in expected} == expected
    assert after_first_maintenance == after_setup
    assert _registry_lines(hass, entry.entry_id) == after_setup


@pytest.mark.parametrize(
    ("localizer", "expected"),
    [
        (
            ENGLISH_LOCALIZER,
            {
                "101": ("Color temperature light", "客厅灯"),
                "102": ("Door sensor", "Door sensor 102"),
            },
        ),
        (
            CHINESE_LOCALIZER,
            {
                "101": ("色温灯", "客厅灯"),
                "102": ("门磁传感器", "门磁传感器 102"),
            },
        ),
    ],
    ids=["en", "zh-Hans"],
)
async def test_lan_device_model_line_comes_from_its_type(
    hass: HomeAssistant,
    localizer: Localizer,
    expected: dict[str, tuple[str, str]],
) -> None:
    """LAN 设备型号行来自 LAN 类型；未命名设备名称同样随系统语言。"""
    entry = _entry(hass)

    await async_sync_gateway_devices(hass, entry, _lan_coordinator(localizer))

    lines = _registry_lines(hass, entry.entry_id)
    assert {key: lines[key] for key in expected} == expected


async def test_rebuilding_snapshot_in_chinese_switches_registry_text(
    hass: HomeAssistant,
) -> None:
    """系统语言从英文切到中文并重建快照后，型号与家庭设备名变为中文，实体 ID 不变。"""
    entry = _entry(hass)
    entity_registry = er.async_get(hass)
    english = _cloud_coordinator(ENGLISH_LOCALIZER)
    await async_sync_gateway_devices(hass, entry, english)
    light = registry_device(hass, entry.entry_id, (DOMAIN, "7002"))
    assert light is not None
    entity = entity_registry.async_get_or_create(
        "light",
        DOMAIN,
        "yeelight_pro_7002_light",
        config_entry=entry,
        device_id=light.id,
        suggested_object_id="yeelight_pro_xi_ding_deng",
    )
    house = _registry_lines(hass, entry.entry_id)
    assert house[HOUSE] == ("Yeelight Pro home", "Yeelight home")

    await async_sync_gateway_devices(hass, entry, _cloud_coordinator(CHINESE_LOCALIZER))

    house_lines = _registry_lines(hass, entry.entry_id)
    assert house_lines["7001"] == ("S20蓝牙Mesh网关（增强版）", "主网关")
    assert house_lines[HOUSE] == ("Yeelight Pro 家庭", "易来家庭")
    assert entity_registry.async_get(entity.entity_id) is not None
    assert [
        item.entity_id
        for item in er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    ] == ["light.yeelight_pro_xi_ding_deng"]


@BOTH_LANGUAGES
async def test_house_helper_keeps_user_typed_house_name(
    hass: HomeAssistant,
    localizer: Localizer,
) -> None:
    """用户自己起的家庭名称在任何语言下都原样显示。"""
    entry = _entry(hass)
    coordinator = DeviceRegistryCoordinator({}, localizer=localizer)

    await async_sync_gateway_devices(hass, entry, coordinator)

    lines = _registry_lines(hass, entry.entry_id)
    assert lines[HOUSE][1] == "绿地中央公园"
