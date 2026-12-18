"""Event entity behavior tests."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.event import YeelightProEventEntity
from .localization_helpers import CHINESE_LOCALIZER


def _event_device(events: list[dict]) -> dict:
    """Build a minimal event device payload."""
    return {
        "id": 228215,
        "device_id": 228215,
        "category": "scene_panel",
        "type": "event",
        "online": True,
        "ha_product_model": {
            "product": {
                "model_id": "scene-panel-model",
                "category": "scene_panel",
                "name": "Scene Panel",
                "manufacturer": "Yeelight",
            },
            "components": [
                {
                    "component_id": "scene_panel",
                    "name": "Scene Panel",
                    "category": "scene_panel",
                    "component_type": "normal",
                    "events": events,
                }
            ],
        },
        "ha_device_instance": {
            "device_id": "228215",
            "name": "Scene Panel",
            "online": True,
            "components": [
                {
                    "component_id": "scene_panel",
                    "category": "scene_panel",
                    "available": True,
                    "state": {},
                }
            ],
        },
    }


def test_event_entity_event_types_follow_latest_projection() -> None:
    """schema 刷新后已有 event 实体应读取最新事件类型."""
    coordinator = MagicMock()
    coordinator.get_device.return_value = _event_device(
        [{"event_id": 1, "name": "click"}]
    )
    entity = YeelightProEventEntity(
        coordinator,
        228215,
        component_id="scene_panel",
    )

    assert entity.event_types == ["click"]

    coordinator.get_device.return_value = _event_device(
        [
            {"event_id": 1, "name": "click"},
            {"event_id": 2, "name": "hold"},
            {"event_id": 10, "name": "knob spin"},
        ]
    )

    assert entity.event_types == ["click", "hold", "knob_spin"]


def test_event_entity_handles_missing_device_payload() -> None:
    """设备拓扑短暂缺失时 event 不能向 projector 传 None."""
    coordinator = MagicMock()
    coordinator.get_device.return_value = None

    entity = YeelightProEventEntity(
        coordinator,
        228215,
        component_id="scene_panel",
    )

    assert entity.available is False
    assert entity.name is None
    assert entity.device_info is None


@pytest.mark.asyncio
async def test_event_entity_isolates_multiple_entries_with_same_device_id(
    hass: HomeAssistant,
) -> None:
    """多条目存在相同 source_device_id 时，event 实体只响应所属条目的事件并兼容旧载荷。"""
    from custom_components.yeelight_pro.const import (
        ATTR_COMPONENT_ID,
        ATTR_EVENT_TYPE,
        ATTR_SOURCE_DEVICE_ID,
        DEVICE_EVENT_TYPE,
    )
    from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator

    payload = _event_device([{"event_id": 1, "name": "click"}])
    coord_a = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=0,
        entry_data={"connection_mode": "lan", "lan_gateway_ip": "192.168.1.10"},
        entry_id="entry-a",
        localizer=CHINESE_LOCALIZER,
    )
    coord_a.devices = {228215: payload}
    coord_a.data = coord_a.devices
    coord_b = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=0,
        entry_data={"connection_mode": "lan", "lan_gateway_ip": "192.168.1.20"},
        entry_id="entry-b",
        localizer=CHINESE_LOCALIZER,
    )
    coord_b.devices = {228215: payload}
    coord_b.data = coord_b.devices

    entity_a = YeelightProEventEntity(coord_a, 228215, component_id="scene_panel")
    entity_b = YeelightProEventEntity(coord_b, 228215, component_id="scene_panel")
    entity_a.hass = hass
    entity_b.hass = hass
    triggered_a: list[str] = []
    triggered_b: list[str] = []
    entity_a._trigger_event = lambda event_type, attrs=None: triggered_a.append(event_type)  # type: ignore[method-assign]
    entity_b._trigger_event = lambda event_type, attrs=None: triggered_b.append(event_type)  # type: ignore[method-assign]
    entity_a.async_write_ha_state = MagicMock()  # type: ignore[method-assign]
    entity_b.async_write_ha_state = MagicMock()  # type: ignore[method-assign]

    await entity_a.async_added_to_hass()
    await entity_b.async_added_to_hass()
    try:
        await coord_a.async_handle_runtime_event(
            {
                ATTR_SOURCE_DEVICE_ID: "228215",
                ATTR_COMPONENT_ID: "scene_panel",
                ATTR_EVENT_TYPE: "click",
            }
        )
        await hass.async_block_till_done()
        assert triggered_a == ["click"]
        assert triggered_b == []

        # Legacy payload without entry_id/scope still triggers
        hass.bus.async_fire(
            DEVICE_EVENT_TYPE,
            {
                ATTR_SOURCE_DEVICE_ID: "228215",
                ATTR_COMPONENT_ID: "scene_panel",
                ATTR_EVENT_TYPE: "click",
            },
        )
        await hass.async_block_till_done()
        assert triggered_a == ["click", "click"]
        assert triggered_b == ["click"]
    finally:
        await entity_a.async_will_remove_from_hass()
        await entity_b.async_will_remove_from_hass()
        await coord_a.async_shutdown()
        await coord_b.async_shutdown()
