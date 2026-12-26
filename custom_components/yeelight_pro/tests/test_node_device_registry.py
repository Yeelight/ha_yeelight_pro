"""Group and room devices in a real registry, through setup and both registry passes."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.entity_component import DATA_INSTANCES

from custom_components.yeelight_pro import async_remove_config_entry_device
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.entity_lifecycle import async_preview_stale_registry_cleanup
from custom_components.yeelight_pro.ha_device_registry import async_sync_gateway_devices

from .node_device_helpers import (
    GROUP,
    ROOM,
    add_house_device,
    make_cloud_entry,
    make_home_client,
    node_device,
    registered,
    set_up,
    unique_id,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

ENTITIES = [
    ("light", ("group", 3001, "light"), "maple_house_track_lights", ("group", 3001)),
    ("number", ("group_brightness", 3001), "maple_house_track_lights_brightness", ("group", 3001)),
    ("light", ("room", 201, "light"), "maple_house_dining", ("room", 201)),
]


def _identity(row: er.RegistryEntry) -> tuple[Any, ...]:
    return (row.entity_id, row.unique_id, row.name, row.area_id, row.disabled_by)


@pytest.mark.parametrize("state", ["plain", "user name", "entity area", "fixed entity_id"])
async def test_registered_entities_move_and_keep_their_identity(
    hass: HomeAssistant, state: str
) -> None:
    entry = make_cloud_entry(hass)
    house = add_house_device(hass, entry)
    registry = er.async_get(hass)
    office = ar.async_get(hass).async_create("Office")
    before = {}
    for domain, parts, object_id, _ in ENTITIES:
        row = registry.async_get_or_create(
            domain,
            DOMAIN,
            unique_id(entry, *parts),
            config_entry=entry,
            device_id=house.id,
            suggested_object_id=object_id,
            original_name="Old name",
            has_entity_name=True,
        )
        if state == "user name":
            row = registry.async_update_entity(row.entity_id, name="My lights")
        elif state == "entity area":
            row = registry.async_update_entity(row.entity_id, area_id=office.id)
        elif state == "fixed entity_id":
            row = registry.async_update_entity(
                row.entity_id, new_entity_id=f"{domain}.ye_lee_home_{object_id}"
            )
        before[(domain, parts)] = _identity(row)

    await set_up(hass, entry, make_home_client())

    for domain, parts, _, (kind, node_id) in ENTITIES:
        row = registered(hass, domain, unique_id(entry, *parts))
        assert _identity(row) == before[(domain, parts)]
        assert row.device_id == node_device(hass, entry, kind, node_id).id


async def test_entity_the_user_disabled_stays_on_the_house_device(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    house = add_house_device(hass, entry)
    before = er.async_get(hass).async_get_or_create(
        "light",
        DOMAIN,
        unique_id(entry, "group", 3001, "light"),
        config_entry=entry,
        device_id=house.id,
        suggested_object_id="maple_house_track_lights",
        disabled_by=er.RegistryEntryDisabler.USER,
    )

    await set_up(hass, entry, make_home_client())

    row = registered(hass, "light", before.unique_id)
    assert _identity(row) == _identity(before)
    assert row.device_id == house.id


async def test_new_devices_are_created_in_the_area_named_like_the_room(
    hass: HomeAssistant,
) -> None:
    entry = make_cloud_entry(hass)
    areas = ar.async_get(hass)
    assert areas.async_get_area_by_name("Dining") is None

    await set_up(hass, entry, make_home_client())

    dining = areas.async_get_area_by_name("Dining")
    assert dining is not None
    assert node_device(hass, entry, "group", 3001).area_id == dining.id
    assert node_device(hass, entry, "room", 201).area_id == dining.id


@pytest.mark.skipif(
    (MAJOR_VERSION, MINOR_VERSION) < (2026, 2),
    reason="older Home Assistant refills an empty device area from suggested_area",
)
async def test_area_the_user_cleared_stays_empty_after_a_reload(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    client = make_home_client()
    await set_up(hass, entry, client)
    device = node_device(hass, entry, "group", 3001)
    dr.async_get(hass).async_update_device(device.id, area_id=None)

    await hass.config_entries.async_unload(entry.entry_id)
    await set_up(hass, entry, client)

    assert node_device(hass, entry, "group", 3001).area_id is None


async def test_migrated_devices_keep_house_area_for_area_and_entity_targets(
    hass: HomeAssistant,
) -> None:
    entry = make_cloud_entry(hass)
    house = add_house_device(hass, entry)
    areas = ar.async_get(hass)
    office = areas.async_create("Office")
    dr.async_get(hass).async_update_device(house.id, area_id=office.id)
    registry = er.async_get(hass)
    tracked: list[str] = []
    for domain, parts, object_id, _ in ENTITIES:
        row = registry.async_get_or_create(
            domain,
            DOMAIN,
            unique_id(entry, *parts),
            config_entry=entry,
            device_id=house.id,
            suggested_object_id=object_id,
        )
        tracked.append(row.entity_id)

    await set_up(hass, entry, make_home_client())

    group_row = registered(hass, "light", unique_id(entry, "group", 3001, "light"))
    room_row = registered(hass, "light", unique_id(entry, "room", 201, "light"))
    assert node_device(hass, entry, "group", 3001).area_id == office.id
    assert node_device(hass, entry, "room", 201).area_id == office.id
    assert group_row.area_id is None
    assert room_row.area_id is None

    component = hass.data[DATA_INSTANCES]["light"]
    group_light = component.get_entity(group_row.entity_id)
    room_light = component.get_entity(room_row.entity_id)
    assert group_light is not None and room_light is not None
    with (
        patch.object(group_light, "async_turn_off", new=AsyncMock()) as group_off,
        patch.object(room_light, "async_turn_off", new=AsyncMock()) as room_off,
    ):
        await hass.services.async_call(
            "light", "turn_off", {"area_id": office.id}, blocking=True
        )
        assert group_off.await_count == 1
        assert room_off.await_count == 1

        group_off.reset_mock()
        room_off.reset_mock()
        await hass.services.async_call(
            "light",
            "turn_off",
            {"entity_id": [group_row.entity_id, room_row.entity_id]},
            blocking=True,
        )
        assert group_off.await_count == 1
        assert room_off.await_count == 1


async def test_fresh_install_registers_the_same_entity_ids(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)

    await set_up(hass, entry, make_home_client())

    assert [
        registered(hass, domain, unique_id(entry, *parts)).entity_id
        for domain, parts, _, _ in ENTITIES
    ] == [f"{domain}.{object_id}" for domain, _, object_id, _ in ENTITIES]


async def test_group_light_shows_the_group_name_once(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)

    await set_up(hass, entry, make_home_client())

    row = registered(hass, "light", unique_id(entry, "group", 3001, "light"))
    state = hass.states.get(row.entity_id)
    assert not row.original_name
    assert state is not None
    assert state.attributes["friendly_name"] == GROUP["name"]


async def test_only_devices_of_missing_nodes_can_be_deleted(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    await set_up(hass, entry, make_home_client())
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    group, room = (
        node_device(hass, entry, "group", 3001),
        node_device(hass, entry, "room", 201),
    )

    assert await async_remove_config_entry_device(hass, entry, group) is False
    assert await async_remove_config_entry_device(hass, entry, room) is False
    preview = await async_preview_stale_registry_cleanup(hass, entry, coordinator)
    assert preview.stale_device_count == 0

    coordinator.groups = []
    assert await async_remove_config_entry_device(hass, entry, group) is True
    assert await async_remove_config_entry_device(hass, entry, room) is False
    assert ROOM["name"] == room.name


async def _rename_and_poll(hass: HomeAssistant, entry: Any, client: Any) -> None:
    """Rename the group and the room in the Yeelight app and poll once."""
    client.get_groups.return_value = [{**GROUP, "name": "Ceiling lights"}]
    client.get_rooms.return_value = [{**ROOM, "name": "Dining hall"}]
    await hass.data[DOMAIN][entry.entry_id]["coordinator"].async_refresh()
    await hass.async_block_till_done()


async def test_renamed_group_and_room_rename_their_devices(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    client = make_home_client()
    await set_up(hass, entry, client)
    area_id = node_device(hass, entry, "group", 3001).area_id

    await _rename_and_poll(hass, entry, client)

    group = node_device(hass, entry, "group", 3001)
    assert group.name == "Ceiling lights"
    assert group.area_id == area_id
    assert node_device(hass, entry, "room", 201).name == "Dining hall"


async def test_device_the_user_renamed_keeps_that_name(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    client = make_home_client()
    await set_up(hass, entry, client)
    device = node_device(hass, entry, "group", 3001)
    dr.async_get(hass).async_update_device(device.id, name_by_user="My lights")

    await _rename_and_poll(hass, entry, client)

    assert node_device(hass, entry, "group", 3001).name_by_user == "My lights"


async def test_sync_creates_no_device_for_an_unregistered_group(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    await set_up(hass, entry, make_home_client())
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    coordinator.groups = [*coordinator.groups, {"id": 3009, "name": "New group"}]

    await async_sync_gateway_devices(hass, entry, coordinator)

    assert node_device(hass, entry, "group", 3009) is None
