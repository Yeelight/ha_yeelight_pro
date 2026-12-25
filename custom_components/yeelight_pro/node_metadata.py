"""Topology node metadata helpers for Yeelight Pro house-level entities."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .house_metadata import house_device_fields
from .identity import scoped_entity_unique_id
from .localization import Localizer, node_key
from .utils import to_str

NODE_LIGHT_KINDS = ("room", "area", "house")

_NODE_COLLECTIONS = {
    "group": "groups",
    "room": "rooms",
    "area": "areas",
    "house": "houses",
}
_NODE_ID_KEYS = {
    "group": ("id", "groupId", "group_id"),
    "room": ("id", "roomId", "room_id", "roomid"),
    "area": ("id", "areaId", "area_id", "groupId", "group_id"),
    "house": ("id", "houseId", "house_id", "projectId", "project_id"),
}
_NODE_NAME_KEYS = {
    "room": ("name", "roomName", "room_name", "n"),
    "area": ("name", "areaName", "area_name", "groupName", "group_name", "n"),
    "house": ("name", "houseName", "house_name", "projectName", "project_name", "n"),
}
_NODE_ICONS = {
    "room": "mdi:floor-plan",
    "area": "mdi:select-group",
    "house": "mdi:home-lightbulb",
}


def iter_topology_node_rows(coordinator: Any, node_kind: str) -> Iterable[Mapping[str, Any]]:
    """Return cached topology rows for one supported node kind."""
    collection = _NODE_COLLECTIONS.get(node_kind)
    if collection is None:
        return ()
    rows = getattr(coordinator, collection, None)
    if not isinstance(rows, list):
        return ()
    return (row for row in rows if isinstance(row, Mapping))


def topology_node_id(row: Mapping[str, Any], node_kind: str) -> str | None:
    """Return the stable source id for a topology node row."""
    for key in _NODE_ID_KEYS.get(node_kind, ("id",)):
        value = _text(row.get(key))
        if value is not None:
            return value
    return None


def topology_node_name(
    row: Mapping[str, Any],
    node_kind: str,
    node_id: str,
    *,
    localizer: Localizer,
) -> str:
    """Return a user-facing topology node name."""
    for key in _NODE_NAME_KEYS.get(node_kind, ("name",)):
        value = _text(row.get(key))
        if value is not None and not _is_generated_node_name(value):
            return value
    return f"{node_kind_label(node_kind, localizer=localizer)} {node_id}"


def node_light_entity_name(
    coordinator: Any,
    row: Mapping[str, Any],
    node_kind: str,
    node_id: str,
    *,
    localizer: Localizer,
) -> str | None:
    """返回节点灯实体名；与所在设备同名时返回 None，避免 HA 重复拼接设备名。

    房间灯是房间设备的主实体；区域灯和整屋灯在家庭设备上。
    """
    if node_kind == "room":
        return None
    return node_light_object_name(coordinator, row, node_kind, node_id, localizer=localizer)


def node_light_object_name(
    coordinator: Any,
    row: Mapping[str, Any],
    node_kind: str,
    node_id: str,
    *,
    localizer: Localizer,
) -> str | None:
    """返回 entity_id 中家庭名之后的部分；与家庭同名时返回 None。"""
    name = topology_node_name(row, node_kind, node_id, localizer=localizer)
    if name == house_device_fields(coordinator, localizer=localizer)["name"]:
        return None
    return name


def topology_node_params(row: Mapping[str, Any]) -> dict[str, Any]:
    """Return a compact propName -> value map from node params/properties."""
    params = row.get("params")
    if isinstance(params, Mapping):
        return dict(params)

    properties = row.get("properties")
    if isinstance(properties, Mapping):
        return dict(properties)
    if isinstance(properties, list):
        parsed: dict[str, Any] = {}
        for item in properties:
            if not isinstance(item, Mapping):
                continue
            name = _property_name(item)
            if name is None:
                continue
            parsed[name] = _property_value(item)
        return parsed
    return {}


def node_light_unique_id(scope: str, node_kind: str, node_id: str) -> str:
    """Return the scoped HA unique_id for a topology node light."""
    return scoped_entity_unique_id(scope, node_kind, node_id, "light")


def node_kind_label(node_kind: str, *, localizer: Localizer) -> str:
    """Return the display label for a topology node kind."""
    return localizer.label(node_key(node_kind), identifier=node_kind)


def node_kind_icon(node_kind: str) -> str:
    """Return the icon for a topology node light."""
    return _NODE_ICONS.get(node_kind, "mdi:home-lightbulb")


def _property_name(item: Mapping[str, Any]) -> str | None:
    """Return a property id from OpenAPI property metadata."""
    for key in ("propName", "propId", "prop_id", "name"):
        if value := _text(item.get(key)):
            return value
    return None


def _property_value(item: Mapping[str, Any]) -> Any:
    """Return a property value from OpenAPI property metadata."""
    for key in ("value", "propertyValue", "property_value", "val"):
        if key in item:
            return item[key]
    return None


def _text(value: Any) -> str | None:
    text = to_str(value)
    return text or None


def _is_generated_node_name(value: str) -> bool:
    """Return true for raw ids accidentally exposed as topology names."""
    text = value.strip()
    return text.isdecimal()


__all__ = [
    "NODE_LIGHT_KINDS",
    "iter_topology_node_rows",
    "node_kind_icon",
    "node_kind_label",
    "node_light_entity_name",
    "node_light_object_name",
    "node_light_unique_id",
    "topology_node_id",
    "topology_node_name",
    "topology_node_params",
]
