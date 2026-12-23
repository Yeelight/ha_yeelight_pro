"""LAN gateways leave grouped lights out of topology; prop pushes still list them.

Captured from a real S20 Mesh gateway (2026-12-21): ``gateway_get.topology``
and ``gateway_get.node`` return only ungrouped devices plus groups, while the
``gateway_post.prop`` sync that follows lists every device. No LAN request maps
a grouped light to its group or room, so these lights get no area.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.ha_device_registry import async_sync_gateway_devices
from custom_components.yeelight_pro.identity import (
    entry_identity_scope,
    scoped_device_identifier,
)

from .ha_device_registry_helpers import registry_device
from .localization_helpers import CHINESE_LOCALIZER
from .test_lan_topology_coordinator import _lan_only_coordinator

UNGROUPED_ID = 1001
GROUPED_ID = 1002
GROUP_ID = 3001

# Field shapes match the real gateway: topology rows carry ``type`` and
# ``roomid``; prop rows carry ``pt`` and no ``roomid``.
_TOPOLOGY = {
    "id": 1,
    "method": "gateway_post.topology",
    "nodes": [
        {
            "nt": 2,
            "id": UNGROUPED_ID,
            "n": "Hall light",
            "pid": 198666,
            "type": 3,
            "ch_num": 1,
            "cids": [4],
            "roomid": 201,
        },
        {
            "nt": 4,
            "id": GROUP_ID,
            "n": "Dining group",
            "type": 3,
            "ch_num": 1,
            "cids": [4],
            "roomid": 202,
        },
    ],
}
_PROP_SYNC = {
    "id": 2,
    "method": "gateway_post.prop",
    "nodes": [
        {
            "id": UNGROUPED_ID,
            "nt": 2,
            "pid": 198666,
            "pt": 3,
            "n": "Hall light",
            "params": {"p": False, "l": 42, "ct": 3253},
            "o": True,
        },
        {
            "id": GROUPED_ID,
            "nt": 2,
            "pid": 198666,
            "pt": 3,
            "n": "Dining light",
            "params": {"p": True, "l": 79, "ct": 3461},
            "o": True,
        },
        {
            "id": GROUP_ID,
            "nt": 4,
            "pt": 3,
            "n": "Dining group",
            "params": {"p": True, "l": 79, "ct": 3461},
            "o": True,
        },
    ],
}


async def _load(coordinator: YeelightProCoordinator) -> None:
    await coordinator.async_handle_lan_payload(_TOPOLOGY)
    await coordinator.async_handle_lan_payload(_PROP_SYNC)


@pytest.mark.asyncio
async def test_grouped_light_from_prop_sync_becomes_a_light_device(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)

    await _load(coordinator)

    assert set(coordinator.devices) == {UNGROUPED_ID, GROUPED_ID}
    grouped = coordinator.devices[GROUPED_ID]
    ungrouped = coordinator.devices[UNGROUPED_ID]
    assert grouped["name"] == "Dining light"
    assert grouped["type"] == ungrouped["type"] == "light"
    assert grouped["model_id"] == ungrouped["model_id"]
    assert grouped["online"] is True
    assert {key: grouped["params"][key] for key in ("p", "l", "ct")} == {
        "p": True,
        "l": 79,
        "ct": 3461,
    }
    assert [group["id"] for group in coordinator.groups] == [GROUP_ID]
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_grouped_light_registers_a_device_without_an_area(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry-lan-grouped")
    entry.add_to_hass(hass)
    coordinator = _lan_only_coordinator(hass)

    await _load(coordinator)
    await async_sync_gateway_devices(hass, entry, coordinator)

    scope = entry_identity_scope(coordinator.entry_data, 0)
    device = registry_device(
        hass, entry.entry_id, (DOMAIN, scoped_device_identifier(scope, GROUPED_ID))
    )
    assert device is not None
    assert device.name == "Dining light"
    assert device.area_id is None
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_changed_topology_keeps_grouped_light(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)
    await _load(coordinator)
    renamed_ungrouped = dict(_TOPOLOGY["nodes"][0], n="Hall lamp")

    await coordinator.async_handle_lan_payload(
        dict(_TOPOLOGY, id=3, nodes=[renamed_ungrouped, *_TOPOLOGY["nodes"][1:]])
    )

    assert coordinator.devices[UNGROUPED_ID]["name"] == "Hall lamp"
    assert set(coordinator.devices) == {UNGROUPED_ID, GROUPED_ID}
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_partial_prop_update_keeps_grouped_light_and_updates_its_state(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)
    await _load(coordinator)

    await coordinator.async_handle_lan_payload(
        {
            "id": 4,
            "method": "gateway_post.prop",
            "nodes": [{"id": GROUPED_ID, "nt": 2, "params": {"p": False}}],
        }
    )

    assert set(coordinator.devices) == {UNGROUPED_ID, GROUPED_ID}
    assert coordinator.devices[GROUPED_ID]["params"]["p"] is False
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_full_prop_sync_without_grouped_light_removes_it(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)
    await _load(coordinator)

    await coordinator.async_handle_lan_payload(dict(_TOPOLOGY, id=5))
    await coordinator.async_handle_lan_payload(
        {
            "id": 6,
            "method": "gateway_post.prop",
            "nodes": [node for node in _PROP_SYNC["nodes"] if node["id"] != GROUPED_ID],
        }
    )

    assert set(coordinator.devices) == {UNGROUPED_ID}
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_empty_topology_full_sync_removes_stale_grouped_light(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)
    await _load(coordinator)

    await coordinator.async_handle_lan_payload(
        {"id": 7, "method": "gateway_post.topology", "nodes": []}
    )
    await coordinator.async_handle_lan_payload(
        {"id": 8, "method": "gateway_post.prop", "nodes": []}
    )

    assert coordinator.devices == {}
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_delta_covering_a_small_topology_keeps_other_grouped_lights(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)
    group_only_topology = dict(_TOPOLOGY, nodes=[_TOPOLOGY["nodes"][1]])
    other_grouped = dict(_PROP_SYNC["nodes"][1], id=1003, n="Dining light 2")
    await coordinator.async_handle_lan_payload(group_only_topology)
    await coordinator.async_handle_lan_payload(
        dict(_PROP_SYNC, nodes=[*_PROP_SYNC["nodes"][1:], other_grouped])
    )

    await coordinator.async_handle_lan_payload(
        {
            "id": 7,
            "method": "gateway_post.prop",
            "nodes": [_PROP_SYNC["nodes"][1], _PROP_SYNC["nodes"][2]],
        }
    )

    assert set(coordinator.devices) == {GROUPED_ID, 1003}
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_ungrouped_then_deleted_light_does_not_come_back(
    hass: HomeAssistant,
) -> None:
    coordinator = _lan_only_coordinator(hass)
    await _load(coordinator)
    ungrouped_now = {**_TOPOLOGY["nodes"][0], "id": GROUPED_ID, "n": "Dining light"}

    await coordinator.async_handle_lan_payload(
        dict(_TOPOLOGY, id=8, nodes=[*_TOPOLOGY["nodes"], ungrouped_now])
    )
    await coordinator.async_handle_lan_payload(dict(_TOPOLOGY, id=9))

    assert set(coordinator.devices) == {UNGROUPED_ID}
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_cloud_entry_ignores_prop_only_devices(hass: HomeAssistant) -> None:
    coordinator = YeelightProCoordinator(
        hass=hass, client=MagicMock(), house_id=12345, localizer=CHINESE_LOCALIZER
    )

    await coordinator.async_handle_lan_payload(_PROP_SYNC)

    assert coordinator.devices == {}
    await coordinator.async_shutdown()
