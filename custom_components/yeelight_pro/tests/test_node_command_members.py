"""Switching a room, area or the whole home shows at once on what it contains."""

from __future__ import annotations

import asyncio

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.exceptions import CommandError
from custom_components.yeelight_pro.light import YeelightProLight
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.node_light import YeelightProNodeLight
from custom_components.yeelight_pro.projector.light import project_lights

from .lan_control_helpers import _connected_lan_runtime
from .localization_helpers import CHINESE_LOCALIZER
from .node_member_helpers import (
    cloud_home,
    gateway_home,
    group_row,
    lamp,
    lan_push,
    two_channel_lamp,
)


def _lights_on(coordinator: YeelightProCoordinator, *lamp_ids: int) -> list[bool]:
    return [YeelightProLight(coordinator, lamp_id).is_on for lamp_id in lamp_ids]


def _group_on(coordinator: YeelightProCoordinator, group_id: int = 3001) -> bool:
    return YeelightProGroupLight(coordinator, str(group_id)).is_on


def _node(coordinator: YeelightProCoordinator, kind: str, node_id: int) -> YeelightProNodeLight:
    return YeelightProNodeLight(coordinator, kind, str(node_id))


async def test_room_on_shows_on_its_lights_and_groups_before_any_poll(
    hass: HomeAssistant,
) -> None:
    coordinator = await cloud_home(
        hass,
        [lamp(1, on=False), lamp(2, on=False), lamp(3, on=False, room=202)],
        groups=[group_row(3001, on=False), group_row(3002, on=False, room=202)],
    )
    room = _node(coordinator, "room", 201)
    snapshots = []
    coordinator.async_add_listener(
        lambda: snapshots.append((room.is_on, _lights_on(coordinator, 1)[0])),
        ("room", "201"),
    )
    woken: list[str] = []
    for context in (("room", "201"), ("device", "1"), ("group", "3001"), ("device", "3")):
        coordinator.async_add_listener(lambda c=context: woken.append(c[1]), context)

    await room.async_turn_on()

    assert room.is_on is True
    assert _lights_on(coordinator, 1, 2, 3) == [True, True, False]
    assert _group_on(coordinator) is True
    assert _group_on(coordinator, 3002) is False
    assert snapshots == [(True, True)]
    assert {"201", "1", "3001"} <= set(woken)
    assert "3" not in woken


async def test_poll_with_the_old_state_does_not_undo_a_room_command(hass: HomeAssistant) -> None:
    """The cloud keeps returning the old power for several seconds."""
    old = [lamp(1, on=False), lamp(2, on=False)]
    coordinator = await cloud_home(hass, old, old, groups=[group_row(3001, on=False)])
    room = _node(coordinator, "room", 201)

    await room.async_turn_on()
    await coordinator.async_refresh()

    assert room.is_on is True
    assert _lights_on(coordinator, 1, 2) == [True, True]
    assert _group_on(coordinator) is True


async def test_failed_room_command_changes_nothing(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(
        hass, [lamp(1, on=False)], groups=[group_row(3001, on=False)]
    )
    assert coordinator.client is not None
    coordinator.client.control_node_properties.side_effect = CommandError("refused")
    room = _node(coordinator, "room", 201)

    with pytest.raises(HomeAssistantError):
        await room.async_turn_on()

    assert room.is_on is False
    assert _lights_on(coordinator, 1) == [False]
    assert _group_on(coordinator) is False


async def test_room_command_switches_every_channel(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(hass, [two_channel_lamp(1, first=False, second=False)])

    await _node(coordinator, "room", 201).async_turn_on()

    channels = project_lights(
        coordinator.devices[1], domain="yeelight_pro", localizer=CHINESE_LOCALIZER
    )
    assert [channel.is_on for channel in channels] == [True, True]


async def test_gateway_room_off_then_a_light_reports_on(hass: HomeAssistant) -> None:
    """The gateway does not place grouped lights, so they wait for its own report."""
    coordinator = await gateway_home(
        hass, lamps={1: (True, 201), 2: (True, None)}, groups={3001: (True, 201)}
    )
    coordinator.set_lan_runtime(_connected_lan_runtime())
    room = _node(coordinator, "room", 201)

    await room.async_turn_off()

    assert room.is_on is False
    assert _lights_on(coordinator, 1, 2) == [False, True]
    assert _group_on(coordinator) is False

    await lan_push(coordinator, 1, on=True)

    assert room.is_on is True


async def test_whole_home_off_reaches_every_light_and_group(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(
        hass,
        [lamp(1, on=True), lamp(2, on=True, room=202), lamp(3, on=True, room=None)],
        groups=[group_row(3001, on=True), group_row(3002, on=True, room=202)],
    )
    home = _node(coordinator, "house", 5001)

    await home.async_turn_off()

    assert home.is_on is False
    assert _lights_on(coordinator, 1, 2, 3) == [False, False, False]
    assert [_group_on(coordinator, 3001), _group_on(coordinator, 3002)] == [False, False]


async def test_brightness_only_room_command_leaves_member_power(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(hass, [lamp(1, on=False)], groups=[group_row(3001, on=False)])

    await coordinator.async_control_node("room", 201, {"l": 40})

    assert _lights_on(coordinator, 1) == [False]
    assert _group_on(coordinator) is False


async def test_room_without_an_available_light_stays_unknown_after_a_command(
    hass: HomeAssistant,
) -> None:
    coordinator = await cloud_home(hass, [lamp(1, on=False, online=False)])
    room = _node(coordinator, "room", 201)

    await room.async_turn_on()

    assert room.is_on is None


async def test_group_id_alias_keeps_room_power_across_poll(hass: HomeAssistant) -> None:
    old = [lamp(1, on=False)]
    coordinator = await cloud_home(
        hass, old, old, groups=[{"groupId": 3001, "roomId": 201, "params": {"p": False}}]
    )
    await _node(coordinator, "room", 201).async_turn_on()
    assert _group_on(coordinator) is True
    await coordinator.async_refresh()
    assert _group_on(coordinator) is True


async def test_late_lamp_failure_preserves_room_acknowledgement(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(hass, [lamp(1, on=False)])
    started, finish = asyncio.Event(), asyncio.Event()

    async def fail(*args: object) -> None:
        started.set()
        await finish.wait()
        raise CommandError("refused")

    coordinator.client.control_device.side_effect = fail
    pending = asyncio.create_task(coordinator.async_control_device(1, {"p": True, "l": 80}))
    await asyncio.wait_for(started.wait(), timeout=2)
    await _node(coordinator, "room", 201).async_turn_on()
    finish.set()
    with pytest.raises(CommandError):
        await pending

    assert _lights_on(coordinator, 1) == [True]
    assert coordinator.get_device(1)["params"]["l"] == 20
