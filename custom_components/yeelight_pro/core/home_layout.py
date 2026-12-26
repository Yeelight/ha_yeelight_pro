"""Which lights and groups each room, area and the whole home contain.

Callers ask by node kind and id. The room-id spellings and the rows a transport
leaves out are handled here, so nobody else has to know them.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from ..entity_device_id import source_device_id
from ..utils import to_str
from .device_metadata import _room_ids, _room_name
from .light_eligibility import light_power_keys
from .runtime_bridge_types import RuntimeUpdateContext

NODE_COLLECTIONS = {
    "room": "rooms",
    "area": "areas",
    "house": "houses",
    "group": "groups",
}
NODE_ID_KEYS = {
    "room": ("id", "roomId", "room_id", "roomid"),
    "area": ("id", "areaId", "area_id", "groupId", "group_id"),
    "house": ("id", "houseId", "house_id", "projectId", "project_id"),
    "group": ("id", "groupId", "group_id"),
}


def lights_in(coordinator: Any, kind: str, node_id: str) -> list[int | str]:
    """Return the ids of the devices with a light in one room, area or house.

    A light the gateway lists without a room is only in the house.
    """
    return list(light_members(coordinator, kind, node_id))


def light_members(coordinator: Any, kind: str, node_id: str) -> dict[int | str, tuple[str, ...]]:
    """Return each member's power keys without building full HA projections."""
    rooms = _member_rooms(coordinator, kind, node_id)
    members: dict[int | str, tuple[str, ...]] = {}
    for key, payload in _device_rows(coordinator):
        if _in_rooms(payload, rooms) and (keys := _power_keys(coordinator, key, payload)):
            members[source_device_id(key, payload)] = keys
    return members


def groups_in(coordinator: Any, kind: str, node_id: str) -> list[str]:
    """Return the ids of the groups in one room, area or house."""
    rooms = _member_rooms(coordinator, kind, node_id)
    return [
        group_id
        for row in rows(coordinator, "group")
        if (group_id := row_id(row, "group")) is not None and _in_rooms(row, rooms)
    ]


def containing_contexts(
    coordinator: Any,
    context: RuntimeUpdateContext,
) -> set[RuntimeUpdateContext]:
    """Return the room, area and house contexts that contain one light or group.

    A device without a light is in no container, because no container shows it.
    """
    member = _member_row(coordinator, *context)
    if member is None:
        return set()
    rooms = set(_room_ids(member))
    contexts = {("house", house_id) for house_id in _row_ids(coordinator, "house")}
    contexts.update(("room", room) for room in _row_ids(coordinator, "room") if room in rooms)
    contexts.update(
        ("area", area_id)
        for area in rows(coordinator, "area")
        if (area_id := row_id(area, "area")) is not None and rooms.intersection(_room_ids(area))
    )
    return contexts


def room_name(coordinator: Any, kind: str, node_id: str) -> str | None:
    """Return the name of a group's room, or of a room itself."""
    row = find_row(coordinator, kind, node_id)
    if row is None:
        return None
    if kind == "room":
        row = {"roomId": node_id}
    name = _room_name(row, [dict(room) for room in rows(coordinator, "room")], [])
    return None if name and is_generated_node_name(name) else name


def is_generated_node_name(value: str) -> bool:
    """Recognize numeric placeholders used when the gateway has no room name."""
    return value.strip().isdecimal()


def row_id(row: Mapping[str, Any], kind: str) -> str | None:
    """Return the stable source id of a room, area, house or group row."""
    for key in NODE_ID_KEYS.get(kind, ("id",)):
        if (value := to_str(row.get(key))) is not None:
            return value
    return None


def find_row(coordinator: Any, kind: str, node_id: str) -> Mapping[str, Any] | None:
    """Return the current row of one room, area, house or group."""
    return next(
        (row for row in rows(coordinator, kind) if row_id(row, kind) == node_id),
        None,
    )


def _member_rooms(coordinator: Any, kind: str, node_id: str) -> set[str] | None:
    """Return the room ids a node spans; None means the whole home, with or without a room."""
    row = find_row(coordinator, kind, node_id)
    if row is None:
        return set()
    if kind == "house":
        return None
    return {node_id} if kind == "room" else set(_room_ids(row))


def _in_rooms(row: Mapping[str, Any], rooms: set[str] | None) -> bool:
    return rooms is None or not rooms.isdisjoint(_room_ids(row))


def _member_row(coordinator: Any, kind: str, member_id: str) -> Mapping[str, Any] | None:
    if kind == "group":
        return find_row(coordinator, kind, member_id)
    if kind != "device":
        return None
    return next(
        (
            payload
            for key, payload in _device_rows(coordinator)
            if member_id in (str(key), str(source_device_id(key, payload)))
            and _power_keys(coordinator, key, payload)
        ),
        None,
    )


def _power_keys(
    coordinator: Any, key: Any, payload: Mapping[str, Any]
) -> tuple[str, ...]:
    cache = getattr(coordinator, "light_membership", None)
    if not isinstance(cache, dict):
        return light_power_keys(payload)
    device_id = str(source_device_id(key, payload))
    if device_id not in cache:
        cache[device_id] = light_power_keys(payload)
    return cache[device_id]


def _row_ids(coordinator: Any, kind: str) -> set[str]:
    return {
        node_id for row in rows(coordinator, kind) if (node_id := row_id(row, kind)) is not None
    }


def rows(coordinator: Any, kind: str) -> Iterator[Mapping[str, Any]]:
    """Yield the current room, area, house or group rows."""
    current = getattr(coordinator, NODE_COLLECTIONS.get(kind, ""), None)
    for row in current if isinstance(current, list) else ():
        if isinstance(row, Mapping):
            yield row


def _device_rows(coordinator: Any) -> Iterator[tuple[Any, Mapping[str, Any]]]:
    devices = getattr(coordinator, "devices", None)
    if not isinstance(devices, Mapping):
        return iter(())
    return ((key, row) for key, row in devices.items() if isinstance(row, Mapping))


__all__ = [
    "containing_contexts",
    "find_row",
    "groups_in",
    "light_members",
    "lights_in",
    "room_name",
    "row_id",
    "rows",
]
