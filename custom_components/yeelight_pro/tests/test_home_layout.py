"""Membership of rooms, areas and the whole home, on cloud and gateway rows."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.home_layout import (
    containing_contexts,
    groups_in,
    lights_in,
    room_name,
)

from .coordinator_helpers import _client_with_payloads
from .localization_helpers import CHINESE_LOCALIZER


def _light(device_id: int, **room: Any) -> dict[str, Any]:
    return {
        "id": device_id, "device_id": device_id, "category": "light",
        "params": {"p": True, "l": 20}, **room,
    }


def _home(**overrides: Any) -> SimpleNamespace:
    """Two rooms, one area over both, a light with no room and a sensor."""
    rows: dict[str, Any] = {
        "devices": {
            1: _light(1, roomId=201),
            2: _light(2, roomId="201"),
            3: _light(3, roomId=202),
            4: _light(4),
            5: {"id": 5, "device_id": 5, "ha_platform_candidates": ["sensor"], "roomId": 201},
        },
        "groups": [
            {"id": 3001, "name": "Dining group", "roomId": 201},
            {"id": 3002, "name": "Loose group"},
        ],
        "rooms": [{"id": 201, "name": "Dining"}, {"id": 202, "name": "Study"}],
        "areas": [
            {"id": 301, "name": "Ground floor", "roomIds": [201, 202]},
            {"id": 302, "name": "Empty floor"},
        ],
        "houses": [{"id": 5001, "name": "Test home"}],
    }
    return SimpleNamespace(**{**rows, **overrides})


def test_room_holds_its_lights_and_groups_on_cloud_rows() -> None:
    home = _home()

    assert set(lights_in(home, "room", "201")) == {1, 2}
    assert groups_in(home, "room", "201") == ["3001"]


def test_room_on_gateway_rows_leaves_out_lights_the_gateway_does_not_place() -> None:
    home = _home(
        devices={1: _light(1, roomid=201, roomId=201), 2: _light(2), 3: _light(3)},
        groups=[{"id": 3001, "name": "Dining group", "roomid": 201, "roomId": 201}],
    )

    assert lights_in(home, "room", "201") == [1]
    assert groups_in(home, "room", "201") == ["3001"]


def test_whole_home_holds_every_light_and_group() -> None:
    home = _home()

    assert set(lights_in(home, "house", "5001")) == {1, 2, 3, 4}
    assert groups_in(home, "house", "5001") == ["3001", "3002"]


def test_area_holds_the_rooms_its_row_lists() -> None:
    home = _home()

    assert set(lights_in(home, "area", "301")) == {1, 2, 3}
    assert groups_in(home, "area", "301") == ["3001"]
    assert lights_in(home, "area", "302") == []
    assert groups_in(home, "area", "302") == []


def test_unknown_node_holds_nothing() -> None:
    home = _home()

    assert lights_in(home, "room", "999") == []
    assert lights_in(home, "house", "999") == []


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        (("device", "1"), {("room", "201"), ("area", "301"), ("house", "5001")}),
        (("group", "3001"), {("room", "201"), ("area", "301"), ("house", "5001")}),
        (("device", "4"), {("house", "5001")}),
        (("device", "5"), set()),
        (("device", "999"), set()),
        (("room", "201"), set()),
    ],
)
def test_containing_contexts(context: tuple[str, str], expected: set[tuple[str, str]]) -> None:
    assert containing_contexts(_home(), context) == expected


def test_containing_contexts_names_only_rows_that_exist() -> None:
    home = _home(rooms=[], areas=[], houses=[])

    assert containing_contexts(home, ("device", "1")) == set()


def test_room_name_of_groups_and_rooms() -> None:
    home = _home()

    assert room_name(home, "group", "3001") == "Dining"
    assert room_name(home, "group", "3002") is None
    assert room_name(home, "room", "202") == "Study"
    assert room_name(home, "room", "999") is None


async def test_group_that_moves_room_changes_topology_generation(hass: HomeAssistant) -> None:
    client = _client_with_payloads(devices=[[], []])
    client.get_groups.side_effect = [
        [{"id": 3001, "name": "Dining group", "roomId": 201}],
        [{"id": 3001, "name": "Dining group", "roomId": 202}],
    ]
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    generation = coordinator.topology_generation

    await coordinator.async_refresh()

    assert coordinator.topology_generation == generation + 1
    await coordinator.async_shutdown()


async def test_rows_from_gateway_follows_the_cloud_client(hass: HomeAssistant) -> None:
    for client, expected in ((None, True), (_client_with_payloads(devices=[[]]), False)):
        coordinator = YeelightProCoordinator(
            hass, client, house_id=1, localizer=CHINESE_LOCALIZER
        )
        assert coordinator.rows_from_gateway is expected
        await coordinator.async_shutdown()
