"""The Home Assistant device each group, room, area and home control sits on.

A group and a room are each their own device, placed in the area named like
the Yeelight room. Area and whole-home controls stay on the shared house device,
because neither belongs to one room.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN
from .core.device_metadata import _room_name
from .entity_candidate_topology import group_row_name
from .house_metadata import house_device_fields
from .identity import coordinator_identity_scope, scoped_node_identifier
from .localization import Localizer
from .node_metadata import (
    _is_generated_node_name,
    iter_topology_node_rows,
    topology_node_id,
    topology_node_name,
)

_MODEL_KEYS = {"group": "model_light_group", "room": "model_room"}


def node_device_fields(
    coordinator: Any, kind: str, node_id: str, *, localizer: Localizer
) -> dict[str, Any]:
    """Return the identity and labels of the device a node's controls sit on."""
    if kind not in _MODEL_KEYS:
        return house_device_fields(coordinator, localizer=localizer)
    row = next(
        (
            row
            for row in iter_topology_node_rows(coordinator, kind)
            if topology_node_id(row, kind) == node_id
        ),
        {},
    )
    fields: dict[str, Any] = {
        "identifiers": {_identifier(coordinator, kind, node_id)},
        "manufacturer": "Yeelight",
        "model": localizer.text(_MODEL_KEYS[kind]),
        "name": _node_name(row, kind, node_id, localizer),
    }
    if area := _suggested_area(coordinator, kind, node_id, row):
        fields["suggested_area"] = area
    return fields


def node_device_info(
    coordinator: Any,
    kind: str,
    node_id: str,
    *,
    localizer: Localizer,
) -> DeviceInfo:
    """Return the device a node control belongs to."""
    fields = node_device_fields(coordinator, kind, node_id, localizer=localizer)
    return DeviceInfo(
        identifiers=fields["identifiers"],
        name=fields["name"],
        model=fields["model"],
        manufacturer=fields["manufacturer"],
        suggested_area=fields.get("suggested_area"),
    )


def _node_name(row: Mapping[str, Any], kind: str, node_id: str, localizer: Localizer) -> str:
    if kind == "group":
        return group_row_name(row, node_id, localizer=localizer)
    return topology_node_name(row, kind, node_id, localizer=localizer)


def _suggested_area(
    coordinator: Any, kind: str, node_id: str, row: Mapping[str, Any]
) -> str | None:
    """Resolve Yeelight room aliases and ignore numeric gateway placeholders."""
    if not row:
        return None
    rooms = [dict(room) for room in iter_topology_node_rows(coordinator, "room")]
    name = _room_name({"roomId": node_id} if kind == "room" else row, rooms, [])
    return None if name and _is_generated_node_name(name) else name


def active_node_device_identifiers(coordinator: Any) -> set[tuple[str, str]]:
    """Return the identifiers of every current group and room device."""
    return {
        _identifier(coordinator, kind, node_id) for kind, node_id, _ in _device_nodes(coordinator)
    }


def sync_node_device_names(
    device_registry: dr.DeviceRegistry, entry: ConfigEntry, coordinator: Any
) -> None:
    """Give registered group and room devices the names their nodes have now.

    Entities create these devices, so a node without one is left alone, and so
    is the device's area.
    """
    names = {
        _identifier(coordinator, kind, node_id): _node_name(row, kind, node_id, coordinator.localizer)
        for kind, node_id, row in _device_nodes(coordinator)
    }
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        name = next((names[item] for item in device.identifiers if item in names), None)
        if name is not None and device.name != name:
            device_registry.async_update_device(device.id, name=name)


def _device_nodes(coordinator: Any) -> Iterator[tuple[str, str, Mapping[str, Any]]]:
    """Yield the kind, id and row of every current group and room."""
    for kind in _MODEL_KEYS:
        for row in iter_topology_node_rows(coordinator, kind):
            if (node_id := topology_node_id(row, kind)) is not None:
                yield kind, node_id, row


def _identifier(coordinator: Any, kind: str, node_id: str) -> tuple[str, str]:
    scope = coordinator_identity_scope(coordinator)
    return (DOMAIN, scoped_node_identifier(scope, kind, node_id))


__all__ = [
    "active_node_device_identifiers",
    "node_device_fields",
    "node_device_info",
    "sync_node_device_names",
]
