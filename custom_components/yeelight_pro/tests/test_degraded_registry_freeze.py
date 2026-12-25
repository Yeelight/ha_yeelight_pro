"""An entry that runs from its gateway alone changes no registry of its own."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from custom_components.yeelight_pro import async_remove_config_entry_device
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.registry_cleanup_service import ERROR_ENTRY_DEGRADED
from custom_components.yeelight_pro.registry_freeze import is_cloud_degraded

from .degraded_helpers import (
    FakeGateway,
    GATEWAY_NODES,
    LAMP_ID,
    add_house_device,
    gateway_lamp,
    make_cloud_entry,
    make_whole_home_client,
    registered,
    set_up,
    start_degraded,
    unique_id,
)
from .lan_fixture_house import async_setup_fixture_house
from .registry_cleanup_service_helpers import admin_context, call_cleanup_registry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def _registries(hass: HomeAssistant, entry: Any) -> tuple[Any, ...]:
    """Return what the integration may not change, and leave out what HA refreshes."""
    entities = {
        row.entity_id: (row.unique_id, row.device_id, row.name, row.area_id, row.disabled_by)
        for row in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }
    devices = {
        device.id: (device.identifiers, device.area_id, device.name_by_user, device.disabled_by)
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    areas = {area.name for area in ar.async_get(hass).async_list_areas()}
    return entities, devices, areas


async def _healthy_then_degraded(
    hass: HomeAssistant, gateway: FakeGateway
) -> tuple[Any, tuple[Any, ...]]:
    """Register the home from the cloud, restart without it, return the first registries."""
    entry = make_cloud_entry(hass)
    await set_up(hass, entry, make_whole_home_client())
    before = _registries(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    await start_degraded(hass, entry, gateway)
    return entry, before


def _coordinator(hass: HomeAssistant, entry: Any) -> Any:
    return hass.data[DOMAIN][entry.entry_id]["coordinator"]


async def test_degraded_start_leaves_both_registries_alone(hass: HomeAssistant) -> None:
    """The gateway lists a lamp the cloud never did and lacks one the cloud had."""
    entry, before = await _healthy_then_degraded(hass, FakeGateway())

    assert is_cloud_degraded(_coordinator(hass, entry))
    assert _registries(hass, entry) == before


async def test_registered_group_light_works_from_the_gateway(
    hass: HomeAssistant,
) -> None:
    gateway = FakeGateway()
    entry, _ = await _healthy_then_degraded(hass, gateway)
    group = registered(hass, "light", unique_id(entry, "group", 3001, "light"))
    state = hass.states.get(group.entity_id)
    assert state is not None and state.state == "on"

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": group.entity_id}, blocking=True
    )

    assert [(node["id"], node["set"]) for node in gateway.sent] == [(3001, {"p": False})]


async def test_registered_lamp_works_from_the_gateway(hass: HomeAssistant) -> None:
    gateway = FakeGateway()
    entry, _ = await _healthy_then_degraded(hass, gateway)
    lamp_id = next(
        row.entity_id
        for row in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if row.domain == "light" and f"_device_{LAMP_ID}_" in row.unique_id
    )
    state = hass.states.get(lamp_id)
    assert state is not None and state.state == "on"

    await hass.services.async_call("light", "turn_off", {"entity_id": lamp_id}, blocking=True)

    assert [node["id"] for node in gateway.sent] == [LAMP_ID]


async def test_row_the_integration_disabled_stays_disabled(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    row = er.async_get(hass).async_get_or_create(
        "light",
        DOMAIN,
        unique_id(entry, "group", 3001, "light"),
        config_entry=entry,
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )

    await start_degraded(hass, entry, FakeGateway())

    after = er.async_get(hass).async_get(row.entity_id)
    assert after is not None
    assert after.disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_empty_registry_stays_empty(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)

    await start_degraded(hass, entry, FakeGateway())

    assert _registries(hass, entry) == ({}, {}, set())


@pytest.mark.parametrize("parts", [("house", 12345, "light"), ("area", 301, "light")])
async def test_home_and_area_lights_show_unavailable(
    hass: HomeAssistant, parts: tuple[Any, ...]
) -> None:
    entry, _ = await _healthy_then_degraded(hass, FakeGateway())

    row = registered(hass, "light", unique_id(entry, *parts))
    state = hass.states.get(row.entity_id)

    assert state is not None and state.state == "unavailable"


async def test_devices_cannot_be_deleted_or_cleaned_up(hass: HomeAssistant) -> None:
    entry, before = await _healthy_then_degraded(hass, FakeGateway())

    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id):
        assert await async_remove_config_entry_device(hass, entry, device) is False
    with pytest.raises(ServiceValidationError, match=ERROR_ENTRY_DEGRADED):
        await call_cleanup_registry(
            hass, {"entry_id": entry.entry_id}, context=await admin_context(hass)
        )

    assert _registries(hass, entry) == before


async def test_area_auto_assign_skips_the_entry(hass: HomeAssistant) -> None:
    entry, _ = await _healthy_then_degraded(hass, FakeGateway())
    registry = dr.async_get(hass)
    device = dr.async_entries_for_config_entry(registry, entry.entry_id)[0]
    registry.async_update_device(device.id, name="客厅灯", area_id=None)

    await hass.services.async_call(DOMAIN, "auto_assign_areas", {}, blocking=True)

    after = registry.async_get(device.id)
    assert after is not None and after.area_id is None


async def test_topology_change_and_manual_refresh_raise_no_repair(hass: HomeAssistant) -> None:
    gateway = FakeGateway()
    entry, before = await _healthy_then_degraded(hass, gateway)

    await gateway.deliver({
        "method": "gateway_post.topology",
        "nodes": [*GATEWAY_NODES, gateway_lamp(9)],
    })
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)

    assert 9 in _coordinator(hass, entry).devices
    assert not [key for key in ir.async_get(hass).issues if key[0] == DOMAIN]
    assert _registries(hass, entry) == before


async def test_lan_entry_still_maintains_its_registries(hass: HomeAssistant) -> None:
    """A LAN entry has no cloud client either, and is not degraded."""
    entry = await async_setup_fixture_house(hass)
    stale = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "gone")}
    )

    assert not is_cloud_degraded(_coordinator(hass, entry))
    assert er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert await async_remove_config_entry_device(hass, entry, stale) is True


def test_a_coordinator_without_the_flag_is_not_degraded() -> None:
    assert not is_cloud_degraded(MagicMock())
    assert not is_cloud_degraded(None)


async def test_reenabled_room_keeps_house_device_during_outage(hass: HomeAssistant) -> None:
    entry = make_cloud_entry(hass)
    house = add_house_device(hass, entry)
    registry = er.async_get(hass)
    room = registry.async_get_or_create(
        "light", DOMAIN, unique_id(entry, "room", 201, "light"),
        config_entry=entry, device_id=house.id, disabled_by=er.RegistryEntryDisabler.USER,
    )
    await set_up(hass, entry, make_whole_home_client())
    assert registered(hass, "light", room.unique_id).device_id == house.id
    await hass.config_entries.async_unload(entry.entry_id)
    registry.async_update_entity(room.entity_id, disabled_by=None)
    before = _registries(hass, entry)

    await start_degraded(hass, entry, FakeGateway())

    assert hass.states.get(room.entity_id) is not None
    assert _registries(hass, entry) == before
    assert registered(hass, "light", room.unique_id).device_id == house.id
