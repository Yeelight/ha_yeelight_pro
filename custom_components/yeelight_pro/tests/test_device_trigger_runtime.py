"""Device trigger runtime event bus matching tests."""

from __future__ import annotations

import pytest

from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.trigger import TriggerInfo

from custom_components.yeelight_pro.const import (
    ATTR_COMPONENT_ID,
    ATTR_EVENT_TYPE,
    ATTR_SOURCE_DEVICE_ID,
    DEVICE_EVENT_TYPE,
    DOMAIN,
)
from custom_components.yeelight_pro.device_trigger import (
    CONF_SUBTYPE,
    async_attach_trigger,
)

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.identity import entry_identity_scope
from .device_trigger_helpers import (
    event_device_payload,
    register_event_device,
    register_scoped_event_device,
    register_switch_event_device,
)
from .localization_helpers import CHINESE_LOCALIZER


@pytest.mark.asyncio
async def test_device_trigger_matches_runtime_event_bus_payload(
    hass: HomeAssistant,
) -> None:
    """device trigger 应匹配 runtime event bus 的稳定 payload 契约."""
    device_id = register_event_device(hass)
    calls: list[dict] = []

    remove = await async_attach_trigger(
        hass,
        {
            CONF_PLATFORM: "device",
            CONF_DEVICE_ID: device_id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: "scene_panel",
            CONF_SUBTYPE: "click",
        },
        lambda variables, context=None: calls.append(variables),
        TriggerInfo(
            domain=DOMAIN,
            name="Scene panel click",
            home_assistant_start=False,
            trigger_data={},
            variables={},
        ),
    )

    hass.bus.async_fire(
        DEVICE_EVENT_TYPE,
        {
            ATTR_SOURCE_DEVICE_ID: "228215",
            ATTR_COMPONENT_ID: "scene_panel",
            ATTR_EVENT_TYPE: "hold",
        },
    )
    hass.bus.async_fire(
        DEVICE_EVENT_TYPE,
        {
            ATTR_SOURCE_DEVICE_ID: "228215",
            ATTR_COMPONENT_ID: "scene_panel",
            ATTR_EVENT_TYPE: "click",
        },
        context=Context(id="trigger-context"),
    )
    await hass.async_block_till_done()

    assert len(calls) == 1
    assert calls[0]["trigger"]["event"].data[ATTR_EVENT_TYPE] == "click"
    remove()


@pytest.mark.asyncio
async def test_switch_device_trigger_matches_runtime_event_bus_payload(
    hass: HomeAssistant,
) -> None:
    """开关组件事件 trigger 应按 source/component/event 精确命中。"""
    device_id = register_switch_event_device(hass)
    calls: list[dict] = []

    remove = await async_attach_trigger(
        hass,
        {
            CONF_PLATFORM: "device",
            CONF_DEVICE_ID: device_id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: "relay_switch_1",
            CONF_SUBTYPE: "hold",
        },
        lambda variables, context=None: calls.append(variables),
        TriggerInfo(
            domain=DOMAIN,
            name="Switch hold",
            home_assistant_start=False,
            trigger_data={},
            variables={},
        ),
    )

    hass.bus.async_fire(
        DEVICE_EVENT_TYPE,
        {
            ATTR_SOURCE_DEVICE_ID: "228215",
            ATTR_COMPONENT_ID: "relay_switch_1",
            ATTR_EVENT_TYPE: "click",
        },
    )
    hass.bus.async_fire(
        DEVICE_EVENT_TYPE,
        {
            ATTR_SOURCE_DEVICE_ID: "228215",
            ATTR_COMPONENT_ID: "relay_switch_1",
            ATTR_EVENT_TYPE: "hold",
        },
    )
    await hass.async_block_till_done()

    assert len(calls) == 1
    assert calls[0]["trigger"]["event"].data[ATTR_EVENT_TYPE] == "hold"
    remove()


@pytest.mark.asyncio
async def test_device_trigger_isolates_multiple_entries_with_same_device_id(
    hass: HomeAssistant,
) -> None:
    """多 ConfigEntry 存在相同 source_device_id 时，device trigger 按 entry_id/scope 隔离不串扰。"""
    scope_a = entry_identity_scope({"connection_mode": "lan", "lan_gateway_ip": "192.168.1.10"}, 0)
    scope_b = entry_identity_scope({"connection_mode": "lan", "lan_gateway_ip": "192.168.1.20"}, 0)
    device_a = register_scoped_event_device(
        hass,
        entry_id="entry-a",
        scope=scope_a,
        source_device_id="228215",
        name="Panel A",
    )
    device_b = register_scoped_event_device(
        hass,
        entry_id="entry-b",
        scope=scope_b,
        source_device_id="228215",
        name="Panel B",
    )
    calls_a: list[dict] = []
    calls_b: list[dict] = []
    trigger_info = TriggerInfo(
        domain=DOMAIN,
        name="Scoped click",
        home_assistant_start=False,
        trigger_data={},
        variables={},
    )
    remove_a = await async_attach_trigger(
        hass,
        {
            CONF_PLATFORM: "device",
            CONF_DEVICE_ID: device_a,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: "scene_panel",
            CONF_SUBTYPE: "click",
        },
        lambda variables, context=None: calls_a.append(variables),
        trigger_info,
    )
    remove_b = await async_attach_trigger(
        hass,
        {
            CONF_PLATFORM: "device",
            CONF_DEVICE_ID: device_b,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: "scene_panel",
            CONF_SUBTYPE: "click",
        },
        lambda variables, context=None: calls_b.append(variables),
        trigger_info,
    )

    coordinator_a = YeelightProCoordinator(
        hass=hass,
        client=None,
        house_id=0,
        entry_data={"connection_mode": "lan", "lan_gateway_ip": "192.168.1.10"},
        entry_id="entry-a",
        localizer=CHINESE_LOCALIZER,
    )
    coordinator_a.devices = {228215: event_device_payload()}
    coordinator_a.data = coordinator_a.devices

    await coordinator_a.async_handle_runtime_event(
        {
            ATTR_SOURCE_DEVICE_ID: "228215",
            ATTR_COMPONENT_ID: "scene_panel",
            ATTR_EVENT_TYPE: "click",
        }
    )
    await hass.async_block_till_done()

    assert len(calls_a) == 1
    assert calls_a[0]["trigger"]["event"].data["entry_id"] == "entry-a"
    assert calls_a[0]["trigger"]["event"].data["scope"] == scope_a
    assert calls_b == []

    # Legacy unscoped bus payload (without entry_id/scope) remains backward compatible
    hass.bus.async_fire(
        DEVICE_EVENT_TYPE,
        {
            ATTR_SOURCE_DEVICE_ID: "228215",
            ATTR_COMPONENT_ID: "scene_panel",
            ATTR_EVENT_TYPE: "click",
        },
    )
    await hass.async_block_till_done()
    assert len(calls_a) == 2
    assert len(calls_b) == 1
    remove_a()
    remove_b()
