"""楼层与多区域归属映射测试.

云端开放平台 ``/v1/open/node/house/{id}/areas/r/list`` 返回的区域带
``level``（树深度）与 ``parentId``，房间通过 ``roomIds`` 反向归属。
同一房间可被多个区域包含，而 HA 的 ``AreaEntry.floor_id`` 只能指向一个
楼层，因此用 ``labels`` 承载"额外的区域归属"，``floor_id`` 承载唯一楼层。

测试只覆盖纯函数 ``build_floor_plan``，不依赖 Home Assistant 运行时。
"""

from __future__ import annotations

import pytest

from custom_components.yeelight_pro.ha_floor_registry import (
    FloorPlan,
    RoomPlacement,
    build_floor_plan,
)

# 家居两层：一楼包含三个房间，其中一间又被"会客区"细分。
HOME_AREAS = [
    {"id": "17", "level": 1, "name": "一楼", "roomIds": ["11", "12", "13"]},
    {"id": "18", "level": 2, "parentId": "17", "name": "会客区", "roomIds": ["12", "13"]},
]
HOME_ROOMS = [
    {"id": "11", "name": "书房"},
    {"id": "12", "name": "客厅"},
    {"id": "13", "name": "餐厅"},
]

# 商业三层：楼栋 → 一层 → 会客区，楼栋是纯容器（房间全被一层覆盖）。
BUILDING_AREAS = [
    {"id": "1", "level": 1, "name": "A栋", "roomIds": ["11", "12", "13"]},
    {"id": "2", "level": 2, "parentId": "1", "name": "一层", "roomIds": ["11", "12", "13"]},
    {"id": "3", "level": 3, "parentId": "2", "name": "会客区", "roomIds": ["12", "13"]},
]
BUILDING_ROOMS = [
    {"id": "11", "name": "前台"},
    {"id": "12", "name": "洽谈室"},
    {"id": "13", "name": "展示区"},
]


def _placement(plan: FloorPlan, room_id: str) -> RoomPlacement:
    placement = plan.placement_for(room_id)
    assert placement is not None, f"未找到房间 {room_id} 的归属"
    return placement


def test_top_level_area_becomes_floor() -> None:
    """顶层区域应变成一个 HA 楼层."""
    plan = build_floor_plan(HOME_AREAS, HOME_ROOMS)

    assert [floor.name for floor in plan.floors] == ["一楼"]
    assert _placement(plan, "11").floor_name == "一楼"


def test_room_takes_shallowest_non_container_area_as_floor() -> None:
    """房间楼层取最浅的非纯容器区域，而不是最深的叶子."""
    # 家居场景里 12 号房间同时属于"一楼"和"会客区"，楼层必须是一楼。
    plan = build_floor_plan(HOME_AREAS, HOME_ROOMS)

    assert _placement(plan, "12").floor_name == "一楼"


def test_child_area_becomes_label_not_floor() -> None:
    """没有被选为楼层的子区域只作 label，不单独建楼层."""
    plan = build_floor_plan(HOME_AREAS, HOME_ROOMS)

    assert [floor.name for floor in plan.floors] == ["一楼"]
    assert "会客区" in _placement(plan, "12").labels


def test_room_outside_child_area_has_no_extra_label() -> None:
    """只属于楼层的房间不再重复打楼层名 label，也不该带上子区域."""
    plan = build_floor_plan(HOME_AREAS, HOME_ROOMS)

    placement = _placement(plan, "11")
    assert placement.floor_name == "一楼"
    assert placement.labels == frozenset()


def test_pure_container_building_is_skipped_for_floor() -> None:
    """楼栋房间全被直接子区域覆盖时视为纯容器，楼层落到一层."""
    plan = build_floor_plan(BUILDING_AREAS, BUILDING_ROOMS)

    assert [floor.name for floor in plan.floors] == ["一层"]
    assert _placement(plan, "11").floor_name == "一层"


def test_room_in_nested_area_keeps_all_labels() -> None:
    """嵌套子区域内的房间保留整条链路上的区域名（楼层名除外）."""
    plan = build_floor_plan(BUILDING_AREAS, BUILDING_ROOMS)

    placement = _placement(plan, "12")
    assert placement.floor_name == "一层"
    assert placement.labels == frozenset({"A栋", "会客区"})


def test_floor_selection_is_deterministic_across_two_top_levels() -> None:
    """两个顶层区域各自成层，房间按所属关系落到对应楼层."""
    areas = [
        {"id": "1", "level": 1, "name": "一楼", "roomIds": ["11"]},
        {"id": "2", "level": 1, "name": "二楼", "roomIds": ["21"]},
    ]
    rooms = [{"id": "11", "name": "客厅"}, {"id": "21", "name": "主卧"}]

    plan = build_floor_plan(areas, rooms)

    assert [floor.name for floor in plan.floors] == ["一楼", "二楼"]
    assert _placement(plan, "11").floor_name == "一楼"
    assert _placement(plan, "21").floor_name == "二楼"


def test_room_without_area_has_no_floor() -> None:
    """没有任何区域包含的房间不设楼层，也仍然出现在计划里."""
    rooms = [{"id": "99", "name": "阳台"}]

    plan = build_floor_plan(HOME_AREAS, rooms)

    placement = _placement(plan, "99")
    assert placement.floor_name is None
    assert placement.labels == frozenset()


def test_empty_areas_yield_empty_plan() -> None:
    """云端没返回区域时计划为空，不能抛异常."""
    plan = build_floor_plan([], [])

    assert plan.floors == ()
    assert plan.rooms == ()


def test_area_desc_becomes_alias() -> None:
    """区域的 desc 作为楼层别名，方便用户按别称找到楼层."""
    areas = [
        {
            "id": "17",
            "level": 1,
            "name": "一楼",
            "desc": "首层",
            "roomIds": ["11"],
        }
    ]

    plan = build_floor_plan(areas, [{"id": "11", "name": "客厅"}])

    assert plan.floors[0].aliases == frozenset({"首层"})


def test_room_name_missing_falls_back_to_id() -> None:
    """房间缺名字时用 id 兜底，避免建出空名区域."""
    areas = [{"id": "17", "level": 1, "name": "一楼", "roomIds": ["11"]}]
    rooms = [{"id": "11"}]

    plan = build_floor_plan(areas, rooms)

    assert _placement(plan, "11").room_name == "11"


def test_floor_level_is_sequential_not_raw_cloud_level() -> None:
    """楼层排序值按出现顺序递增，直接照搬云端树深度会让排序错乱."""
    # 云端 level 是树深度：一楼=1、二楼=1，但商业里一层=2。
    areas = [
        {"id": "1", "level": 1, "name": "A栋", "roomIds": ["11"]},
        {"id": "2", "level": 2, "parentId": "1", "name": "一层", "roomIds": ["11"]},
        {"id": "3", "level": 2, "parentId": "1", "name": "二层", "roomIds": ["21"]},
        {"id": "4", "level": 3, "parentId": "3", "name": "机房", "roomIds": ["21"]},
    ]
    rooms = [{"id": "11", "name": "前台"}, {"id": "21", "name": "服务器"}]

    plan = build_floor_plan(areas, rooms)

    assert [floor.name for floor in plan.floors] == ["一层", "二层"]
    assert [floor.level for floor in plan.floors] == [1, 2]


def test_malformed_room_ids_do_not_break_other_rooms() -> None:
    """个别区域的 roomIds 脏数据只影响它自己，不能拖垮其他房间."""
    areas = [
        {"id": "17", "level": 1, "name": "一楼", "roomIds": ["11"]},
        {"id": "18", "level": 1, "name": "脏区域", "roomIds": None},
    ]
    rooms = [{"id": "11", "name": "客厅"}]

    plan = build_floor_plan(areas, rooms)

    assert _placement(plan, "11").floor_name == "一楼"


@pytest.mark.parametrize("missing", ["", None, "  "])
def test_blank_area_name_is_skipped(missing: str | None) -> None:
    """区域名为空时跳过该区域，不能建出无名楼层."""
    areas = [{"id": "17", "level": 1, "name": missing, "roomIds": ["11"]}]

    plan = build_floor_plan(areas, [{"id": "11", "name": "客厅"}])

    assert plan.floors == ()
    assert _placement(plan, "11").floor_name is None
