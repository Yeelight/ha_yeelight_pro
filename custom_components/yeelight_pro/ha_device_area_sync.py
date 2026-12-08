"""区域归属同步：把云端的房间/区域映射到 HA 的区域、楼层与标签."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
)

from .ha_area_registry import AreaLayouts, apply_floor_plan, sync_area_floor_and_labels

_LOGGER = logging.getLogger(__name__)


class AreaLayoutSource(Protocol):
    """楼层规划只需要 coordinator 上的区域拓扑字段."""

    areas: Any
    rooms: Any


def apply_area_floor_plan(
    hass: HomeAssistant,
    coordinator: AreaLayoutSource,
) -> AreaLayouts | None:
    """把云端区域建成楼层与标签，失败时降级为无楼层."""
    areas = getattr(coordinator, "areas", None)
    rooms = getattr(coordinator, "rooms", None)
    if not areas:
        return None
    try:
        return apply_floor_plan(hass, areas, rooms)
    except Exception:  # noqa: BLE001 - 楼层是增强项，不能阻断设备同步
        _LOGGER.warning("建立楼层与区域标签失败，降级为无楼层同步", exc_info=True)
        return None


def sync_existing_area(
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
    device_entry: dr.DeviceEntry,
    *,
    suggested_area: Any,
    area_layouts: AreaLayouts | None = None,
) -> dr.DeviceEntry:
    """Set area_id from Yeelight room metadata without overriding user choice.

    设备的 ``area_id`` 只在为空时写入，用户手工调整过的归属一律保留。区域的
    楼层与标签则在两条路径上都补齐：存量设备的区域是上一版建的、没有楼层，
    只补设备归属而漏掉区域，老用户的楼层就永远不会出现。区域只按名字查找，
    查不到时不新建，因此不会为没有设备的房间凭空造区域。
    """
    area_name = str(suggested_area).strip() if suggested_area is not None else ""
    if not area_name:
        return device_entry

    area = area_registry.async_get_area_by_name(area_name)

    if area_layouts is not None:
        if area is not None:
            sync_area_floor_and_labels(
                area_registry,
                area,
                floor_id=area_layouts.floor_id_for(area_name),
                label_ids=area_layouts.label_ids_for(area_name),
            )
        elif not getattr(device_entry, "area_id", None):
            # 区域不存在且设备待归属：先建区域，再把布局挂上去。
            area = area_registry.async_create(area_name)
            sync_area_floor_and_labels(
                area_registry,
                area,
                floor_id=area_layouts.floor_id_for(area_name),
                label_ids=area_layouts.label_ids_for(area_name),
            )

    if getattr(device_entry, "area_id", None):
        return device_entry

    if area is None:
        area = area_registry.async_create(area_name)

    updated = device_registry.async_update_device(device_entry.id, area_id=area.id)
    return updated or device_entry
