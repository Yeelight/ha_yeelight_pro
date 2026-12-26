"""The Home Assistant device each group, room, area and home control sits on.

A group and a room are each their own device, placed in the area named like
the Yeelight room. Area and whole-home controls stay on the shared house device,
because neither belongs to one room.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN
from .core.device_metadata import _room_name
from .core.home_layout import find_row, is_generated_node_name, row_id, rows
from .entity_candidate_topology import group_row_name
from .house_metadata import house_device_fields, house_device_identifiers
from .identity import coordinator_identity_scope, scoped_node_identifier
from .localization import Localizer
from .node_metadata import topology_node_name

_MODEL_KEYS = {"group": "model_light_group", "room": "model_room"}


def node_device_fields(
    coordinator: Any, kind: str, node_id: str, *, localizer: Localizer
) -> dict[str, Any]:
    """Return the identity and labels of the device a node's controls sit on."""
    if kind not in _MODEL_KEYS:
        return house_device_fields(coordinator, localizer=localizer)
    row = find_row(coordinator, kind, node_id) or {}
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
    """Keep new node devices in the house device's area, else suggest the room.

    Before these devices existed, group and room controls lived on the house
    device and inherited its area. Inheriting that area on creation keeps
    existing area-targeted automations working after the upgrade.
    """
    if area_name := _house_area_name(coordinator):
        return area_name
    if not row:
        return None
    rooms = [dict(room) for room in rows(coordinator, "room")]
    name = _room_name({"roomId": node_id} if kind == "room" else row, rooms, [])
    return None if name and is_generated_node_name(name) else name


def _house_area_name(coordinator: Any) -> str | None:
    hass = getattr(coordinator, "hass", None)
    if hass is None:
        return None
    house = _house_device(dr.async_get(hass), coordinator)
    if not isinstance(house, dr.DeviceEntry) or house.area_id is None:
        return None
    area = ar.async_get(hass).async_get_area(house.area_id)
    return area.name if isinstance(area, ar.AreaEntry) else None


def _house_device(
    registry: dr.DeviceRegistry, coordinator: Any
) -> dr.DeviceEntry | None:
    """Look up the house device without the deprecated cross-entry lookup."""
    identifiers = house_device_identifiers(coordinator)
    config_entry = getattr(coordinator, "config_entry", None)
    entry_id = getattr(config_entry, "entry_id", None) or getattr(
        coordinator, "entry_id", None
    )
    if isinstance(entry_id, str) and hasattr(registry, "async_get_device_by_identifier"):
        return registry.async_get_device_by_identifier(next(iter(identifiers)), entry_id)
    if hasattr(registry, "async_get_devices"):
        devices = registry.async_get_devices(identifiers=identifiers)
        return devices[0] if devices else None
    return registry.async_get_device(identifiers=identifiers)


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
        for row in rows(coordinator, kind):
            if (node_id := row_id(row, kind)) is not None:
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
