"""楼层与多区域归属映射.

云端开放平台 ``/v1/open/node/house/{id}/areas/r/list`` 返回的区域带
``level``（树深度，1 为顶层）与 ``parentId``，房间通过 ``roomIds`` 反向归属。
同一个房间可能被多个区域包含，而 HA 的 ``AreaEntry.floor_id`` 只能指向一个
楼层，因此楼层只承载"唯一归属"，多出来的区域归属用 ``labels`` 承载。

映射规则：

* 顶层区域（无 ``parentId``）若是**纯容器**，它的直接子区域才是楼层；
  否则顶层区域本身就是楼层。只展开这一层——开放平台里稳定存在的容器层
  只有楼栋/园区这一级，再往下展开会把"二层"误判成"机房"。
* 纯容器：该区域的 ``roomIds`` 全部被其直接子区域的 ``roomIds`` 覆盖。
* 房间的楼层：包含它的区域里最浅的那个已选为楼层的区域。
* 房间的 labels：包含它的区域名去掉楼层名（楼层已有 ``floor_id`` 承载）。
* ``level`` 是树深度而非楼层序号，HA 的 ``FloorEntry.level`` 是排序值，
  按楼层出现顺序递增赋值。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

__all__ = ["FloorPlan", "FloorSpec", "RoomPlacement", "build_floor_plan"]


@dataclass(frozen=True, slots=True)
class FloorSpec:
    """计划中的一个 HA 楼层."""

    name: str
    level: int
    aliases: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class RoomPlacement:
    """计划中一个房间的区域归属."""

    room_id: str
    room_name: str
    floor_name: str | None
    labels: frozenset[str]


@dataclass(frozen=True, slots=True)
class FloorPlan:
    """一次同步用的楼层与房间归属计划."""

    floors: tuple[FloorSpec, ...]
    rooms: tuple[RoomPlacement, ...]

    def placement_for(self, room_id: Any) -> RoomPlacement | None:
        """按云端房间 id 查归属，找不到返回 None."""
        key = _identifier(room_id)
        if key is None:
            return None
        for placement in self.rooms:
            if placement.room_id == key:
                return placement
        return None

    def placement_for_name(self, room_name: Any) -> RoomPlacement | None:
        """按房间名查归属.

        HA 的区域按名字唯一（``async_create`` 重名直接抛错），设备侧同步
        持有的也只有房间名，所以按名字反查与区域的真实键一致。
        """
        name = _text(room_name)
        if not name:
            return None
        for placement in self.rooms:
            if placement.room_name == name:
                return placement
        return None


@dataclass(frozen=True, slots=True)
class _Area:
    area_id: str
    name: str
    level: int | None
    parent_id: str | None
    room_ids: frozenset[str]
    aliases: frozenset[str]


def _identifier(value: Any) -> str | None:
    """把云端数字或字符串 id 统一成非空字符串."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _level_of(area: Mapping[str, Any]) -> int | None:
    value = area.get("level")
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _room_id_set(value: Any) -> frozenset[str]:
    """把 ``roomIds`` 归一成 id 集合，脏数据退化为空集合."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        return frozenset()
    ids = {_identifier(item) for item in value}
    return frozenset(item for item in ids if item)


def _sort_key(area: _Area) -> tuple[int, str]:
    return (area.level if area.level is not None else 0, area.area_id)


def _parse_areas(areas: Sequence[Mapping[str, Any]] | None) -> dict[str, _Area]:
    parsed: dict[str, _Area] = {}
    for area in areas or ():
        if not isinstance(area, Mapping):
            continue
        area_id = _identifier(area.get("id"))
        name = _text(area.get("name"))
        if area_id is None or not name:
            continue
        if area_id in parsed:
            continue
        desc = _text(area.get("desc"))
        parsed[area_id] = _Area(
            area_id=area_id,
            name=name,
            level=_level_of(area),
            parent_id=_identifier(area.get("parentId")),
            room_ids=_room_id_set(area.get("roomIds")),
            aliases=frozenset({desc}) if desc else frozenset(),
        )
    return parsed


def _children_map(areas: Mapping[str, _Area]) -> dict[str, list[_Area]]:
    children: dict[str, list[_Area]] = {}
    for area in areas.values():
        parent_id = area.parent_id
        if parent_id is None or parent_id not in areas:
            continue
        children.setdefault(parent_id, []).append(area)
    for siblings in children.values():
        siblings.sort(key=_sort_key)
    return children


def _is_pure_container(
    area: _Area,
    children: Mapping[str, list[_Area]],
) -> bool:
    """区域的房间是否全部被直接子区域覆盖（楼栋/园区这一级）."""
    if not area.room_ids:
        return False
    covered: set[str] = set()
    for child in children.get(area.area_id, ()):
        covered |= child.room_ids
    return area.room_ids <= covered


def _floor_areas(
    areas: Mapping[str, _Area],
    children: Mapping[str, list[_Area]],
) -> list[_Area]:
    """按树根顺序挑出作为楼层的区域."""
    roots = sorted(
        (
            area
            for area in areas.values()
            if area.parent_id is None or area.parent_id not in areas
        ),
        key=_sort_key,
    )
    floors: list[_Area] = []
    seen: set[str] = set()
    for root in roots:
        candidates = children.get(root.area_id, ()) if _is_pure_container(root, children) else (root,)
        for candidate in candidates:
            # HA 楼层按名字匹配，重名会让第二次创建抛 ValueError。
            if candidate.name in seen:
                continue
            seen.add(candidate.name)
            floors.append(candidate)
    return floors


def _parse_rooms(rooms: Sequence[Mapping[str, Any]] | None) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for room in rooms or ():
        if not isinstance(room, Mapping):
            continue
        room_id = _identifier(room.get("id"))
        if room_id is None or room_id in seen:
            continue
        seen.add(room_id)
        parsed.append((room_id, _text(room.get("name")) or room_id))
    return parsed


def build_floor_plan(
    areas: Sequence[Mapping[str, Any]] | None,
    rooms: Sequence[Mapping[str, Any]] | None,
) -> FloorPlan:
    """把云端区域/房间列表换算成楼层与区域归属计划."""
    parsed_areas = _parse_areas(areas)
    children = _children_map(parsed_areas)
    floor_areas = _floor_areas(parsed_areas, children)

    floor_names: dict[str, str] = {
        area.area_id: area.name for area in floor_areas
    }
    floors = tuple(
        FloorSpec(name=area.name, level=index, aliases=area.aliases)
        for index, area in enumerate(floor_areas, start=1)
    )

    placements: list[RoomPlacement] = []
    for room_id, room_name in _parse_rooms(rooms):
        containing = sorted(
            (area for area in parsed_areas.values() if room_id in area.room_ids),
            key=_sort_key,
        )
        floor_name: str | None = None
        for area in containing:
            if area.area_id in floor_names:
                floor_name = floor_names[area.area_id]
                break
        labels = frozenset(
            area.name for area in containing if area.name != floor_name
        )
        placements.append(
            RoomPlacement(
                room_id=room_id,
                room_name=room_name,
                floor_name=floor_name,
                labels=labels,
            )
        )

    return FloorPlan(floors=floors, rooms=tuple(placements))
