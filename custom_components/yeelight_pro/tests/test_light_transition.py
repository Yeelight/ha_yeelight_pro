"""Light transition and device-default fade regression tests.

Two related contracts:

* Light entities advertise ``LightEntityFeature.TRANSITION`` so Home Assistant
  forwards an explicit ``transition`` instead of silently dropping it.
* A light command without a transition omits ``duration`` on every LAN and
  cloud path, so the device or group applies the fade saved in the Yeelight
  app. An explicit ``0`` stays an instant change and is never confused with
  "unspecified".
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from homeassistant.components.light import (
    ATTR_TRANSITION,
    LightEntityFeature,
    filter_turn_off_params,
    filter_turn_on_params,
)
from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core.client import YeelightProClient
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.light import YeelightProLight
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.node_light import YeelightProNodeLight

from .lan_control_helpers import _connected_lan_runtime
from .projection_helpers import projection_payload
from .localization_helpers import CHINESE_LOCALIZER


def _device_light(coordinator: Any) -> YeelightProLight:
    coordinator.get_device.return_value = projection_payload(
        device_id="12345",
        category="light",
        component_id="main_light",
        component_category="color temperature light",
        state={"p": False, "l": 60, "ct": 3000},
    )
    return YeelightProLight(coordinator, 12345)


def _group_light(coordinator: Any) -> YeelightProGroupLight:
    coordinator.groups = [
        {"id": "146", "name": "Group", "online": True, "params": {"p": False, "l": 50}}
    ]
    return YeelightProGroupLight(coordinator, "146")


def _room_light(coordinator: Any) -> YeelightProNodeLight:
    coordinator.rooms = [
        {"id": "201", "name": "Room", "online": True, "params": {"p": False}}
    ]
    return YeelightProNodeLight(coordinator, "room", "201")


ENTITY_BUILDERS = [
    pytest.param(_device_light, id="device"),
    pytest.param(_group_light, id="group"),
    pytest.param(_room_light, id="node"),
]

ENTITY_CONTROL_CASES = [
    pytest.param(_device_light, "async_control_device", id="device"),
    pytest.param(_group_light, "async_control_group", id="group"),
    pytest.param(_room_light, "async_control_node", id="node"),
]


@pytest.mark.parametrize("build", ENTITY_BUILDERS)
def test_home_assistant_keeps_requested_transition(mock_coordinator, build) -> None:
    """HA strips transition from entities that do not declare support for it."""
    entity = build(mock_coordinator)

    assert entity.supported_features & LightEntityFeature.TRANSITION
    assert filter_turn_on_params(entity, {ATTR_TRANSITION: 10}) == {
        ATTR_TRANSITION: 10
    }
    assert filter_turn_off_params(entity, {ATTR_TRANSITION: 10}) == {
        ATTR_TRANSITION: 10
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(("build", "control"), ENTITY_CONTROL_CASES)
@pytest.mark.parametrize(
    ("kwargs", "expected_duration"),
    [
        pytest.param({}, None, id="unspecified"),
        pytest.param({ATTR_TRANSITION: 0}, 0, id="instant"),
        pytest.param({ATTR_TRANSITION: 60}, 60_000, id="sixty-seconds"),
    ],
)
async def test_entity_turn_on_and_off_forward_duration(
    mock_coordinator, build, control, kwargs, expected_duration
) -> None:
    """Entities pass None when HA sent no transition, never a hidden 500 ms."""
    entity = build(mock_coordinator)
    control_mock = getattr(mock_coordinator, control)

    await entity.async_turn_on(**kwargs)
    await entity.async_turn_off(**kwargs)

    assert [call.kwargs for call in control_mock.await_args_list] == [
        {"duration": expected_duration},
        {"duration": expected_duration},
    ]


def _lan_coordinator(hass: HomeAssistant) -> tuple[YeelightProCoordinator, Any]:
    coordinator = YeelightProCoordinator(
        hass=hass,
        client=AsyncMock(spec=YeelightProClient),
        house_id=12345,
        localizer=CHINESE_LOCALIZER,
    )
    coordinator.devices = {67890: {"id": 67890, "name": "Light"}}
    coordinator.groups = [{"id": 146, "params": {"p": False}}]
    coordinator.rooms = [{"id": 201, "params": {"p": False}}]
    lan_runtime = _connected_lan_runtime()
    coordinator.set_lan_runtime(lan_runtime)
    return coordinator, lan_runtime


def _cloud_coordinator(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> tuple[YeelightProCoordinator, AsyncMock]:
    client = YeelightProClient(
        domain="https://api.yeelight.com/apis/iot",
        access_token="test-token",
        session=MagicMock(),
    )
    request = AsyncMock(return_value={})
    monkeypatch.setattr(client, "_request", request)
    coordinator = YeelightProCoordinator(hass=hass, client=client, house_id=12345, localizer=CHINESE_LOCALIZER)
    coordinator.devices = {67890: {"id": 67890, "name": "Light"}}
    return coordinator, request


async def _control(coordinator: YeelightProCoordinator, target: str, **kwargs: Any):
    if target == "device":
        await coordinator.async_control_device(67890, {"p": True}, **kwargs)
    elif target == "group":
        await coordinator.async_control_group("146", {"p": True}, **kwargs)
    else:
        await coordinator.async_control_node("room", "201", {"p": True}, **kwargs)


DURATION_CASES = [
    pytest.param(None, {}, id="unspecified"),
    pytest.param(0, {"duration": 0}, id="instant"),
    pytest.param(2000, {"duration": 2000}, id="two-seconds"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "node_type"),
    [("device", 2), ("group", 4), ("room", 1)],
)
@pytest.mark.parametrize(("duration", "duration_field"), DURATION_CASES)
async def test_lan_command_omits_unspecified_duration(
    hass: HomeAssistant, target, node_type, duration, duration_field
) -> None:
    """LAN nodes carry duration only when HA asked for one."""
    coordinator, lan_runtime = _lan_coordinator(hass)
    node_id = {"device": 67890, "group": 146, "room": 201}[target]

    await _control(coordinator, target, duration=duration)

    lan_runtime.async_set_properties.assert_awaited_once_with(
        [{"id": node_id, "nt": node_type, **duration_field, "set": {"p": True}}]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "path"),
    [
        ("device", "/v1/open/control/house/12345/control/2/67890/w/properties"),
        ("group", "/v1/open/control/house/12345/control/4/146/w/properties"),
        ("room", "/v1/open/control/house/12345/control/1/201/w/properties"),
    ],
)
@pytest.mark.parametrize(("duration", "duration_field"), DURATION_CASES)
async def test_cloud_request_omits_unspecified_duration(
    hass: HomeAssistant, monkeypatch, target, path, duration, duration_field
) -> None:
    """Cloud request bodies carry duration only when HA asked for one."""
    coordinator, request = _cloud_coordinator(hass, monkeypatch)

    await _control(coordinator, target, duration=duration)

    request.assert_awaited_once_with(
        "POST",
        path,
        json={
            "command": "set",
            "params": [{"propName": "p", "value": True}],
            **duration_field,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["device", "group", "room"])
async def test_non_light_callers_keep_500ms_lan_default(
    hass: HomeAssistant, target
) -> None:
    """Callers that never pass duration (switch, cover, number, ...) are unchanged."""
    coordinator, lan_runtime = _lan_coordinator(hass)

    await _control(coordinator, target)

    (nodes,), _ = lan_runtime.async_set_properties.await_args
    assert nodes[0]["duration"] == 500


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["device", "group", "room"])
async def test_non_light_callers_keep_500ms_cloud_default(
    hass: HomeAssistant, monkeypatch, target
) -> None:
    """The cloud path keeps the same 500 ms default for non-light callers."""
    coordinator, request = _cloud_coordinator(hass, monkeypatch)

    await _control(coordinator, target)

    assert request.await_args.kwargs["json"]["duration"] == 500
