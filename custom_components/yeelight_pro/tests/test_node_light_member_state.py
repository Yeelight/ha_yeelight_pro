"""Room, area and whole-home lights show the power of their lights."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.node_light import YeelightProNodeLight

from .coordinator_helpers import _lamp_schema
from .node_member_helpers import (
    cloud_home,
    cloud_push,
    gateway_home,
    group_row,
    lamp,
    lan_push,
    motion_sensor,
    two_channel_lamp,
)


def _is_on(coordinator: YeelightProCoordinator, kind: str, node_id: int) -> bool | None:
    return YeelightProNodeLight(coordinator, kind, str(node_id)).is_on


def _listen(coordinator: YeelightProCoordinator, *contexts: tuple[str, str]) -> list[MagicMock]:
    listeners = [MagicMock() for _ in contexts]
    for listener, context in zip(listeners, contexts, strict=True):
        coordinator.async_add_listener(listener, context)
    return listeners


async def test_gateway_room_is_on_without_any_command(hass: HomeAssistant) -> None:
    """The gateway sends no power for a room; its lights and group are on."""
    coordinator = await gateway_home(
        hass, lamps={1: (True, 201), 2: (True, None)}, groups={3001: (True, 201)}
    )

    assert _is_on(coordinator, "room", 201) is True


async def test_cloud_room_power_property_without_value_does_not_read_as_off(
    hass: HomeAssistant,
) -> None:
    """The cloud lists a power property for a room but gives it no value."""
    room = {"id": 201, "name": "Dining", "properties": [{"propId": "p", "operators": ["set"]}]}
    coordinator = await cloud_home(hass, [lamp(1, on=True), lamp(2, on=False)], rooms=[room])

    assert _is_on(coordinator, "room", 201) is True


async def test_cloud_room_ignores_a_stale_group(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(
        hass, [lamp(1, on=False), lamp(2, on=False)], groups=[group_row(3001, on=True)]
    )

    assert _is_on(coordinator, "room", 201) is False


async def test_cloud_room_ignores_groups_when_a_light_has_no_room(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(
        hass,
        [lamp(1, on=False), lamp(2, on=False, room=None)],
        groups=[group_row(3001, on=True, room=201)],
    )

    assert _is_on(coordinator, "room", 201) is False


async def test_gateway_room_counts_the_group_that_stands_for_its_lights(
    hass: HomeAssistant,
) -> None:
    coordinator = await gateway_home(
        hass, lamps={1: (False, 201), 2: (True, None)}, groups={3001: (True, 201)}
    )

    assert _is_on(coordinator, "room", 201) is True


async def test_whole_home_is_on_when_any_light_is_on(hass: HomeAssistant) -> None:
    lamps = [lamp(number, on=number <= 14, room=None) for number in range(1, 79)]
    coordinator = await cloud_home(hass, lamps)

    assert _is_on(coordinator, "house", 5001) is True


async def test_whole_home_does_not_count_groups(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(hass, [lamp(1, on=False)], groups=[group_row(3001, on=True)])

    assert _is_on(coordinator, "house", 5001) is False


async def test_area_follows_the_rooms_its_row_lists(hass: HomeAssistant) -> None:
    areas = [{"id": 301, "name": "Up", "roomIds": [202]}, {"id": 302, "name": "Attic"}]
    coordinator = await cloud_home(
        hass, [lamp(1, on=False), lamp(2, on=True, room=202)], areas=areas
    )

    assert _is_on(coordinator, "area", 301) is True
    assert _is_on(coordinator, "area", 302) is None


async def test_one_lit_channel_turns_the_room_on(hass: HomeAssistant) -> None:
    coordinator = await cloud_home(hass, [two_channel_lamp(1, first=False, second=True)])

    assert _is_on(coordinator, "room", 201) is True


async def test_room_without_an_available_light_is_unknown_and_available(
    hass: HomeAssistant,
) -> None:
    coordinator = await cloud_home(hass, [lamp(1, on=True, online=False), motion_sensor(5)])
    entity = YeelightProNodeLight(coordinator, "room", "201")

    assert entity.is_on is None
    assert entity.available is True


async def test_last_light_off_reaches_the_room_in_the_same_notification(
    hass: HomeAssistant,
) -> None:
    coordinator = await cloud_home(hass, [lamp(1, on=True), lamp(2, on=False)])
    entity = YeelightProNodeLight(coordinator, "room", "201")
    seen: list[bool | None] = []
    coordinator.async_add_listener(lambda: seen.append(entity.is_on), ("room", "201"))

    await cloud_push(coordinator, 1, {"p": False})

    assert seen == [False]


async def test_gateway_group_report_reaches_its_room(hass: HomeAssistant) -> None:
    coordinator = await gateway_home(
        hass, lamps={1: (False, 201), 2: (False, None)}, groups={3001: (False, 201)}
    )
    (room,) = _listen(coordinator, ("room", "201"))

    await lan_push(coordinator, 3001, on=True, nt=4)

    room.assert_called_once()
    assert _is_on(coordinator, "room", 201) is True


@pytest.mark.parametrize(
    ("node_id", "params"),
    [(2, {"p": True}), (5, {"mv": True})],
    ids=["light in another room", "sensor in this room"],
)
async def test_unrelated_push_does_not_wake_the_room(
    hass: HomeAssistant, node_id: int, params: dict[str, bool]
) -> None:
    coordinator = await cloud_home(
        hass, [lamp(1, on=False), lamp(2, on=False, room=202), motion_sensor(5)]
    )
    room, device = _listen(coordinator, ("room", "201"), ("device", str(node_id)))

    await cloud_push(coordinator, node_id, params)

    device.assert_called_once()
    room.assert_not_called()


async def test_poll_wakes_the_light_its_room_and_the_house(hass: HomeAssistant) -> None:
    other = lamp(2, on=False, room=202)
    coordinator = await cloud_home(hass, [lamp(1, on=False), other], [lamp(1, on=True), other])
    light, room, house, other_room = _listen(
        coordinator, ("device", "1"), ("room", "201"), ("house", "5001"), ("room", "202")
    )

    await coordinator.async_refresh()

    light.assert_called_once()
    room.assert_called_once()
    house.assert_called_once()
    other_room.assert_not_called()


async def test_power_only_light_wakes_room_and_home(hass: HomeAssistant) -> None:
    def power_only(on: bool) -> dict:
        return {**lamp(1, on=on), "properties": [{"propId": "p", "value": on}]}

    schema = _lamp_schema()
    schema["components"][0]["properties"] = [{"propId": "p", "operators": ["set"]}]
    coordinator = await cloud_home(
        hass, [power_only(False)], [power_only(True)], product_schemas={100: schema}
    )
    room = YeelightProNodeLight(coordinator, "room", "201")
    home = YeelightProNodeLight(coordinator, "house", "5001")
    assert room.is_on is home.is_on is False
    listeners = _listen(coordinator, ("room", "201"), ("house", "5001"))
    await coordinator.async_refresh()
    assert room.is_on is home.is_on is True
    await cloud_push(coordinator, 1, {"p": False})
    assert room.is_on is home.is_on is False
    assert [listener.call_count for listener in listeners] == [2, 2]
    await room.async_turn_on()
    assert coordinator.get_device(1)["params"]["p"] is True
    assert room.is_on is home.is_on is True


async def test_bulk_power_reads_project_only_changed_lights(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    from custom_components.yeelight_pro import node_power

    rows = [lamp(i, on=False) for i in range(1, 85)]
    coordinator = await cloud_home(hass, rows, [*rows[:-1], lamp(84, on=True)])
    home = YeelightProNodeLight(coordinator, "house", "5001")
    project = node_power.project_lights
    calls = MagicMock(wraps=project)
    monkeypatch.setattr(node_power, "project_lights", calls)
    assert home.is_on is False
    assert calls.call_count == 84
    calls.reset_mock()
    await cloud_push(coordinator, 84, {"p": True})
    assert home.is_on is True
    assert calls.call_count == 1
    calls.reset_mock()
    await coordinator.async_refresh()
    assert home.is_on is True
    assert calls.call_count == 84
    calls.reset_mock()
    await home.async_turn_off()
    assert home.is_on is False
    assert calls.call_count == 1

    await home.async_turn_on()
    calls.reset_mock()
    await home.async_turn_off()
    assert home.is_on is False
    assert calls.call_count == 84
