"""把 :mod:`ha_floor_registry` 的楼层计划落到 HA 注册表.

职责边界：

* ``ha_floor_registry`` 只做纯函数换算（云端区域/房间 → 楼层 + 归属计划），
  不接触 HA，可以脱离运行时单测。
* 本模块负责注册表副作用：建楼层、建标签、把楼层与标签挂到区域上。

区域本身仍由设备同步流程按房间名 ``async_get_or_create``，本模块只负责
"区域建好之后应该挂什么"，因此 ``apply_floor_plan`` 幂等且可在每轮同步
开始时调用一次——它只写与计划不一致的字段，不碰用户手工改过的东西。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import UNDEFINED, UndefinedType
from homeassistant.helpers import (
    area_registry as ar,
    floor_registry as fr,
    label_registry as lr,
)

from .ha_floor_registry import FloorPlan, RoomPlacement, build_floor_plan

_LOGGER = logging.getLogger(__name__)

__all__ = ["AreaLayout", "build_area_layout", "apply_floor_plan"]


@dataclass(frozen=True, slots=True)
class AreaLayout:
    """区域名对应的楼层与标签，供区域创建/更新时使用."""

    floor_name: str | None
    labels: frozenset[str]


class AreaLayouts:
    """按区域名索引的布局，带 floor_id / label_id 解析缓存."""

    def __init__(
        self,
        plan: FloorPlan,
        *,
        floor_ids: Mapping[str, str],
        label_ids: Mapping[str, str],
    ) -> None:
        self._plan = plan
        self._floor_ids = floor_ids
        self._label_ids = label_ids

    def layout_for(self, area_name: str) -> AreaLayout:
        """返回区域应挂的楼层与标签；无归属时返回空布局."""
        placement = self._plan.placement_for_name(area_name)
        if placement is None:
            return AreaLayout(floor_name=None, labels=frozenset())
        return AreaLayout(
            floor_name=placement.floor_name,
            labels=frozenset(
                label for label in placement.labels if label in self._label_ids
            ),
        )

    def floor_id_for(self, area_name: str) -> str | None:
        """返回区域应挂的 floor_id."""
        placement = self._plan.placement_for_name(area_name)
        if placement is None or placement.floor_name is None:
            return None
        return self._floor_ids.get(placement.floor_name)

    def label_ids_for(self, area_name: str) -> set[str]:
        """返回区域应挂的 label_id 集合."""
        placement = self._plan.placement_for_name(area_name)
        if placement is None:
            return set()
        return {
            label_id
            for label in placement.labels
            if (label_id := self._label_ids.get(label)) is not None
        }

    def placement(self, area_name: str) -> RoomPlacement | None:
        """返回区域名对应的房间归属."""
        return self._plan.placement_for_name(area_name)


def _ensure_floor_ids(hass: HomeAssistant, plan: FloorPlan) -> dict[str, str]:
    """建好计划里的楼层，返回 楼层名 → floor_id."""
    registry = fr.async_get(hass)
    floor_ids: dict[str, str] = {}
    for spec in plan.floors:
        entry = registry.async_get_floor_by_name(spec.name)
        if entry is None:
            try:
                entry = registry.async_create(
                    spec.name,
                    aliases=set(spec.aliases),
                    level=spec.level,
                )
            except ValueError:
                # 并发或同名已存在时回退到查询，不让整轮同步失败。
                entry = registry.async_get_floor_by_name(spec.name)
            if entry is None:
                _LOGGER.warning("无法创建楼层 %s", spec.name)
                continue
        else:
            new_aliases: set[str] | UndefinedType = (
                set(entry.aliases) | set(spec.aliases)
                if spec.aliases and not entry.aliases >= spec.aliases
                else UNDEFINED
            )
            new_level: int | UndefinedType = (
                spec.level if entry.level != spec.level else UNDEFINED
            )
            if new_aliases is not UNDEFINED or new_level is not UNDEFINED:
                entry = registry.async_update(
                    entry.floor_id,
                    aliases=new_aliases,
                    level=new_level,
                )
        floor_ids[spec.name] = entry.floor_id
    return floor_ids


def _ensure_label_ids(hass: HomeAssistant, plan: FloorPlan) -> dict[str, str]:
    """建好计划里用到的区域标签，返回 标签名 → label_id."""
    registry = lr.async_get(hass)
    label_names: set[str] = set()
    for placement in plan.rooms:
        label_names.update(placement.labels)

    label_ids: dict[str, str] = {}
    for name in sorted(label_names):
        entry = registry.async_get_label_by_name(name)
        if entry is None:
            try:
                entry = registry.async_create(name, icon="mdi:home-group")
            except ValueError:
                entry = registry.async_get_label_by_name(name)
            if entry is None:
                _LOGGER.warning("无法创建区域标签 %s", name)
                continue
        label_ids[name] = entry.label_id
    return label_ids


def apply_floor_plan(
    hass: HomeAssistant,
    areas: list[dict] | None,
    rooms: list[dict] | None,
) -> AreaLayouts:
    """按云端区域/房间建立楼层与标签，返回区域名到布局的索引.

    只建楼层与标签这两类"源头"条目；区域本身由设备同步流程创建，
    因此本函数可以在区域还不存在时安全调用。
    """
    plan = build_floor_plan(areas, rooms)
    floor_ids = _ensure_floor_ids(hass, plan)
    label_ids = _ensure_label_ids(hass, plan)
    return AreaLayouts(plan, floor_ids=floor_ids, label_ids=label_ids)


def build_area_layout(
    layout: AreaLayouts | None,
    area_name: str,
) -> AreaLayout:
    """无布局时返回空布局，避免调用点到处判空."""
    if layout is None:
        return AreaLayout(floor_name=None, labels=frozenset())
    return layout.layout_for(area_name)


def sync_area_floor_and_labels(
    area_registry: ar.AreaRegistry,
    area: ar.AreaEntry,
    *,
    floor_id: str | None,
    label_ids: set[str],
) -> ar.AreaEntry:
    """把楼层与标签同步到已存在的区域，只写有变化的部分.

    楼层只在区域还没有楼层时补齐——用户手工指定过的楼层一律保留，
    与设备 ``area_id`` 不被 ``suggested_area`` 覆盖是同一条原则。
    标签是云端归属关系的投影，只做增量并集，从不删除用户已加的标签。
    """
    new_floor_id: str | None | UndefinedType = (
        floor_id if floor_id is not None and area.floor_id is None else UNDEFINED
    )
    missing_labels = label_ids - set(area.labels)
    new_labels: set[str] | UndefinedType = (
        set(area.labels) | missing_labels if missing_labels else UNDEFINED
    )
    if new_floor_id is UNDEFINED and new_labels is UNDEFINED:
        return area
    updated = area_registry.async_update(
        area.id,
        floor_id=new_floor_id,
        labels=new_labels,
    )
    return updated or area
