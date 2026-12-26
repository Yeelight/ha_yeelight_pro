"""Coordinators with rooms, lights and groups for the room and home light tests."""

from __future__ import annotations

from copy import deepcopy
from typing import Any
from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator

from .coordinator_helpers import _client_with_payloads
from .localization_helpers import CHINESE_LOCALIZER

ROOMS = [{"id": 201, "name": "Dining"}, {"id": 202, "name": "Study"}]
HOUSE = {"id": 5001, "name": "Test home"}


def lamp(
    device_id: int, *, on: bool, room: int | None = 201, online: bool = True
) -> dict[str, Any]:
    """Build one cloud lamp row."""
    row: dict[str, Any] = {
        "id": device_id,
        "name": f"Lamp {device_id}",
        "category": "light",
        "pid": 100,
        "online": online,
        "properties": [{"propId": "p", "value": on}, {"propId": "l", "value": 20}],
    }
    return row if room is None else {**row, "roomId": room}


def two_channel_lamp(device_id: int, *, first: bool, second: bool, room: int = 201) -> dict[str, Any]:
    """Build one cloud row of a lamp with two separately switched channels."""
    return {
        "id": device_id,
        "name": f"Lamp {device_id}",
        "category": "light",
        "roomId": room,
        "online": True,
        "subDeviceList": [
            {
                "index": index,
                "category": "light",
                "properties": [
                    {"propId": "p", "value": on, "operators": ["set"]},
                    {"propId": "l", "value": 20, "operators": ["set"]},
                ],
            }
            for index, on in ((1, first), (2, second))
        ],
    }


def motion_sensor(device_id: int, *, room: int = 201) -> dict[str, Any]:
    """Build one cloud sensor row, which has no light."""
    return {
        "id": device_id,
        "name": f"Sensor {device_id}",
        "category": "human_sensor",
        "roomId": room,
        "online": True,
        "properties": [{"propId": "mv", "value": False}],
    }


def group_row(group_id: int, *, on: bool, room: int = 201) -> dict[str, Any]:
    """Build one cloud group row."""
    return {"id": group_id, "name": f"Group {group_id}", "roomId": room, "params": {"p": on}}


async def cloud_home(
    hass: HomeAssistant,
    *polls: list[dict[str, Any]],
    product_schemas: dict[int, dict] | None = None,
    rooms: list[dict[str, Any]] | None = None,
    areas: list[dict[str, Any]] | None = None,
    groups: list[dict[str, Any]] | None = None,
) -> YeelightProCoordinator:
    """Return a cloud coordinator after its first poll; later polls are queued."""
    client: AsyncMock = _client_with_payloads(
        devices=list(polls),
        product_schemas=product_schemas,
        rooms=rooms if rooms is not None else deepcopy(ROOMS),
        areas=[areas or []] * len(polls),
        groups=groups,
        houses=[deepcopy(HOUSE)],
    )
    coordinator = YeelightProCoordinator(hass, client, house_id=5001, localizer=CHINESE_LOCALIZER)
    coordinator.update_interval = None
    await coordinator.async_refresh()
    return coordinator


async def gateway_home(
    hass: HomeAssistant,
    *,
    lamps: dict[int, tuple[bool, int | None]],
    groups: dict[int, tuple[bool, int]],
) -> YeelightProCoordinator:
    """Return a gateway coordinator; a lamp without a room is one the gateway does not place."""
    coordinator = YeelightProCoordinator(hass, None, house_id=0, localizer=CHINESE_LOCALIZER)
    placed = [
        {"id": lamp_id, "nt": 2, "type": 3, "n": f"Lamp {lamp_id}", "roomid": room}
        for lamp_id, (_, room) in lamps.items()
        if room is not None
    ]
    group_nodes = [
        {"id": group_id, "nt": 4, "type": 1, "n": f"Group {group_id}", "roomid": room}
        for group_id, (_, room) in groups.items()
    ]
    room_ids = {node["roomid"] for node in (*placed, *group_nodes)}
    await coordinator.async_handle_lan_payload(
        {"id": 1, "method": "gateway_post.topology", "nodes": [*placed, *group_nodes]}
    )
    await coordinator.async_handle_lan_payload(
        {"id": 2, "rooms": [{"id": room, "n": f"Room {room}"} for room in sorted(room_ids)]}
    )
    await coordinator.async_handle_lan_payload(
        {
            "id": 3,
            "method": "gateway_post.prop",
            "nodes": [
                *(
                    {"id": lamp_id, "nt": 2, "pt": 3, "n": f"Lamp {lamp_id}", "params": {"p": on}}
                    for lamp_id, (on, _) in lamps.items()
                ),
                *(
                    {"id": group_id, "nt": 4, "params": {"p": on}}
                    for group_id, (on, _) in groups.items()
                ),
            ],
        }
    )
    return coordinator


async def lan_push(coordinator: YeelightProCoordinator, node_id: int, *, on: bool, nt: int = 2) -> None:
    """Deliver one power report from the gateway."""
    await coordinator.async_handle_lan_payload(
        {
            "id": 9,
            "method": "gateway_post.prop",
            "nodes": [{"id": node_id, "nt": nt, "params": {"p": on}}],
        }
    )


async def cloud_push(coordinator: YeelightProCoordinator, node_id: int, params: dict[str, Any]) -> None:
    """Deliver one property report from the cloud."""
    await coordinator.async_handle_push_payload(
        {"type": "prop", "nodes": [{"id": node_id, "nt": 2, "params": params}]}
    )
