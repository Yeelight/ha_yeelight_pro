"""HA 实际注册的 entity_id 测试."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockEntityPlatform,
)

from custom_components.yeelight_pro.binary_sensor import YeelightProBinarySensor
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.entity_candidate_topology import (
    iter_topology_entity_candidates,
)
from custom_components.yeelight_pro.fan import YeelightProFan
from custom_components.yeelight_pro.light import YeelightProLight
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.node_light import YeelightProNodeLight
from custom_components.yeelight_pro.sensor import YeelightProSensor
from custom_components.yeelight_pro.switch import YeelightProSwitch

from .projection_helpers import projection_payload
from .localization_helpers import CHINESE_LOCALIZER


async def _registered_entity_id(
    hass: HomeAssistant,
    domain: str,
    entity: Any,
) -> str:
    """Add one entity through a real EntityPlatform and return its registry id."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id=f"entry-{domain}")
    entry.add_to_hass(hass)
    platform = MockEntityPlatform(hass, domain=domain, platform_name=DOMAIN)
    platform.config_entry = entry
    await platform.async_add_entities([entity])
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, entity.unique_id)
    assert entity_id is not None
    return entity_id


def _named_device(payload: dict, name: str) -> dict:
    """Give a projection payload one consistent device name."""
    payload["name"] = name
    payload["ha_device_instance"]["name"] = name
    payload["ha_device_instance"]["device_info"]["name"] = name
    return payload


async def test_main_light_entity_id_is_device_name_once(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """单主灯 entity_id 只包含一次设备名 (light.lounge_cove)."""
    mock_coordinator.get_device.return_value = _named_device(
        projection_payload(
            device_id="304784333",
            category="light",
            component_id="main_light",
            component_category="color temperature light",
            state={"p": True, "l": 80, "ct": 4000},
        ),
        "Lounge Cove",
    )

    entity_id = await _registered_entity_id(
        hass, "light", YeelightProLight(mock_coordinator, 304784333)
    )

    assert entity_id == "light.lounge_cove"


async def test_switch_channel_entity_id_is_device_then_channel(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """多键开关通道 entity_id 是 设备名 + 英文通道名, 设备名不重复."""
    payload = _named_device(
        projection_payload(
            device_id="304784336",
            category="relay_switch",
            component_id="switch_1",
            component_category="switch control",
            state={"p": True},
            params={"1-p": True, "2-p": False},
        ),
        "Kitchen Switch",
    )
    payload["pid"] = 854018
    mock_coordinator.get_device.return_value = payload
    switch = YeelightProSwitch(mock_coordinator, 304784336, component_id="switch_1")

    entity_id = await _registered_entity_id(hass, "switch", switch)

    assert entity_id == "switch.kitchen_switch_left_button"


async def test_mesh_group_entity_id_is_house_then_group(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """灯组 entity_id 是 家庭名 + 灯组名, 不重复家庭设备名."""
    mock_coordinator.houses = [{"id": 12345, "name": "Maple House"}]
    mock_coordinator.groups = [{"id": "group_1", "name": "Dining Track Lights"}]

    entity_id = await _registered_entity_id(
        hass, "light", YeelightProGroupLight(mock_coordinator, "group_1")
    )

    assert entity_id == "light.maple_house_dining_track_lights"


@pytest.mark.parametrize(
    ("node_kind", "node_id", "expected_entity_id", "expected_name"),
    [
        ("house", "12345", "light.maple_house", "Maple House"),
        ("room", "r1", "light.maple_house_dining", "Maple House Dining"),
    ],
)
async def test_node_light_entity_id_does_not_repeat_house_name(
    hass: HomeAssistant,
    mock_coordinator,
    node_kind: str,
    node_id: str,
    expected_entity_id: str,
    expected_name: str,
) -> None:
    """整屋总控灯与家庭设备同名时只显示一次家庭名; 房间总控灯仍为 家庭名 + 房间名."""
    mock_coordinator.houses = [{"id": 12345, "name": "Maple House"}]
    mock_coordinator.rooms = [{"id": "r1", "name": "Dining"}]
    light = YeelightProNodeLight(mock_coordinator, node_kind, node_id)

    entity_id = await _registered_entity_id(hass, "light", light)

    assert entity_id == expected_entity_id
    assert hass.states.get(entity_id).attributes["friendly_name"] == expected_name
    candidate = next(
        c
        for c in iter_topology_entity_candidates(mock_coordinator, analytics_enabled=False, localizer=CHINESE_LOCALIZER)
        if c.unique_id == light.unique_id
    )
    assert candidate.name == light.name


async def test_raw_single_switch_entity_id_is_device_name_once(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """无实例模型的单键开关走原始参数回退, entity_id 只含一次设备名."""
    mock_coordinator.get_device.return_value = {
        "id": "500",
        "device_id": "500",
        "name": "Porch Switch",
        "category": "relay_switch",
        "type": "switch",
        "online": True,
        "params": {"p": True},
        "device_info": {
            "identifiers": [[DOMAIN, "500"]],
            "manufacturer": "Yeelight",
            "name": "Porch Switch",
        },
    }
    switch = YeelightProSwitch(mock_coordinator, 500, component_id="switch")

    entity_id = await _registered_entity_id(hass, "switch", switch)

    assert entity_id == "switch.porch_switch"


@pytest.mark.parametrize(
    "entity_cls",
    [YeelightProSensor, YeelightProBinarySensor, YeelightProFan, YeelightProSwitch],
)
def test_missing_projection_name_defers_to_device_name(
    mock_coordinator,
    entity_cls,
) -> None:
    """投影暂缺时实体名为 None, 由 HA 显示一次设备名而不是 设备名+设备名."""
    mock_coordinator.get_device.return_value = {
        "id": "501",
        "device_id": "501",
        "name": "Hall Device",
        "category": "unknown_category",
        "type": "unknown",
        "params": {},
    }

    entity = entity_cls(mock_coordinator, 501, component_id="missing_component")

    assert entity.name is None


async def test_existing_doubled_entity_id_survives_readd(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """升级后重新加载时, v1.0.7 已注册的重复 entity_id 保持不变."""
    mock_coordinator.get_device.return_value = _named_device(
        projection_payload(
            device_id="304784333",
            category="light",
            component_id="main_light",
            component_category="color temperature light",
            state={"p": True, "l": 80, "ct": 4000},
        ),
        "Lounge Cove",
    )
    light = YeelightProLight(mock_coordinator, 304784333)
    er.async_get(hass).async_get_or_create(
        "light",
        DOMAIN,
        light.unique_id,
        suggested_object_id="lounge_cove_lounge_cove",
    )

    entity_id = await _registered_entity_id(hass, "light", light)

    assert entity_id == "light.lounge_cove_lounge_cove"


def test_no_entity_overrides_suggested_object_id() -> None:
    """实体不得覆盖 suggested_object_id; HA 已为 has_entity_name 实体前缀设备名."""
    package = Path(__file__).resolve().parents[1]
    offenders = [
        str(path.relative_to(package))
        for path in package.rglob("*.py")
        if "tests" not in path.parts
        and "def suggested_object_id" in path.read_text(encoding="utf-8")
    ]

    assert offenders == []
