"""Which device each group, room, area and home control sits on."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.yeelight_pro.entity_candidate_topology import (
    iter_topology_entity_candidates,
)
from custom_components.yeelight_pro.house_metadata import house_device_identifiers
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.node_device import node_device_fields
from custom_components.yeelight_pro.node_light import YeelightProNodeLight
from custom_components.yeelight_pro.number_group import (
    YeelightProGroupBrightness,
    YeelightProGroupColorTemp,
)

from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER


@pytest.fixture
def home(mock_coordinator: Any) -> Any:
    """Return a coordinator with one area, one room and two groups."""
    mock_coordinator.entry_data = {}
    mock_coordinator.houses = [{"id": 5001, "name": "Maple House"}]
    mock_coordinator.areas = [{"id": 301, "name": "Ground floor", "roomIds": [201]}]
    mock_coordinator.rooms = [{"id": 201, "name": "Dining"}]
    mock_coordinator.groups = [
        {"id": 3001, "name": "Track lights", "roomId": 201},
        {"id": 3002, "name": "Loose lights"},
    ]
    return mock_coordinator


def _group_entities(coordinator: Any, group_id: str) -> list[Any]:
    return [
        YeelightProGroupLight(coordinator, group_id),
        YeelightProGroupBrightness(coordinator, group_id, "Track lights"),
        YeelightProGroupColorTemp(coordinator, group_id, "Track lights"),
    ]


def test_group_controls_share_one_device_in_the_groups_room(home: Any) -> None:
    infos = [entity.device_info for entity in _group_entities(home, "3001")]

    assert infos[0] == infos[1] == infos[2]
    fields = node_device_fields(home, "group", "3001", localizer=CHINESE_LOCALIZER)
    assert fields["name"] == "Track lights"
    assert fields["suggested_area"] == "Dining"
    assert fields["model"] == "灯组"
    assert fields["identifiers"].isdisjoint(house_device_identifiers(home))
    assert not {"via_device", "entry_type"} & set(fields)


def test_group_controls_are_named_by_what_they_control(home: Any) -> None:
    home.localizer = ENGLISH_LOCALIZER

    names = [entity.name for entity in _group_entities(home, "3001")]

    assert names == [None, "Brightness", "Color temperature"]


def test_room_light_sits_on_a_device_named_after_the_room(home: Any) -> None:
    light = YeelightProNodeLight(home, "room", "201")

    assert light.name is None
    fields = node_device_fields(home, "room", "201", localizer=CHINESE_LOCALIZER)
    assert fields["name"] == "Dining"
    assert fields["suggested_area"] == "Dining"
    assert fields["model"] == "房间"


@pytest.mark.parametrize(("kind", "node_id"), [("house", "5001"), ("area", "301")])
def test_home_and_area_lights_stay_on_the_house_device(
    home: Any, kind: str, node_id: str
) -> None:
    device_info = node_device_fields(home, kind, node_id, localizer=CHINESE_LOCALIZER)

    assert device_info["identifiers"] == house_device_identifiers(home)
    assert "suggested_area" not in device_info


def test_group_without_a_known_room_suggests_no_area(home: Any) -> None:
    fields = node_device_fields(home, "group", "3002", localizer=CHINESE_LOCALIZER)
    assert "suggested_area" not in fields


@pytest.mark.parametrize("key", ["roomid", "roomId", "room_id", "roomIds", "room_ids", "roomids"])
def test_group_resolves_room_id_aliases(home: Any, key: str) -> None:
    home.groups = [{"group_id": 3001, key: [201] if key.endswith("s") else 201}]
    fields = node_device_fields(home, "group", "3001", localizer=CHINESE_LOCALIZER)
    assert fields["suggested_area"] == "Dining"


@pytest.mark.parametrize("kind", ["group", "room"])
def test_candidate_name_equals_entity_name(home: Any, kind: str) -> None:
    """The registry pass writes the candidate's name over the entity's."""
    entity = (
        YeelightProGroupLight(home, "3001")
        if kind == "group"
        else YeelightProNodeLight(home, "room", "201")
    )
    candidate = next(
        item
        for item in iter_topology_entity_candidates(
            home, analytics_enabled=False, localizer=CHINESE_LOCALIZER
        )
        if item.unique_id == entity.unique_id
    )

    assert candidate.name == entity.name


def test_numeric_lan_room_suggests_no_area(home: Any) -> None:
    home.rooms = [{"id": 201, "name": "201"}]
    for kind, node_id in (("room", "201"), ("group", "3001")):
        fields = node_device_fields(home, kind, node_id, localizer=CHINESE_LOCALIZER)
        assert "suggested_area" not in fields
