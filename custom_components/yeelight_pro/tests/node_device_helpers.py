"""A Cloud entry set up through Home Assistant, with one room and one group."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.const import CONF_LIVE_UPDATES, DOMAIN
from custom_components.yeelight_pro.identity import (
    entry_identity_scope,
    scoped_entity_unique_id,
    scoped_house_identifier,
)

from .config_entry_lifecycle_helpers import make_client, make_config_entry
from .ha_device_registry_helpers import registry_device

HOUSE_ID = 12345
HOUSE_NAME = "Maple House"
GROUP = {
    "id": 3001,
    "name": "Track lights",
    "roomId": 201,
    "params": {"p": True, "l": 50, "ct": 4000},
}
ROOM = {"id": 201, "name": "Dining"}


def make_home_client(**rows: Any) -> AsyncMock:
    """Return a cloud client that serves one group and one room."""
    client = make_client()
    client.get_groups.return_value = rows.get("groups", [dict(GROUP)])
    client.get_rooms.return_value = rows.get("rooms", [dict(ROOM)])
    client.get_areas.return_value = rows.get("areas", [])
    client.get_house_snapshot.return_value = {"data": {"id": HOUSE_ID, "name": HOUSE_NAME}}
    return client


def make_cloud_entry(hass: HomeAssistant, **options: Any) -> MockConfigEntry:
    """Return a Cloud config entry that has not been set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="entry_1",
        data=dict(make_config_entry().data),
        options={CONF_LIVE_UPDATES: False, **options},
    )
    entry.add_to_hass(hass)
    return entry


@contextmanager
def cloud_client(client: AsyncMock) -> Iterator[None]:
    """Serve ``client`` to every setup inside the block."""
    with patch("custom_components.yeelight_pro.YeelightProClient", return_value=client):
        yield


async def set_up(hass: HomeAssistant, entry: MockConfigEntry, client: AsyncMock) -> None:
    """Set the entry up through Home Assistant and wait for its platforms."""
    with cloud_client(client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def scope(entry: MockConfigEntry) -> str:
    """Return the entry's identity scope."""
    return entry_identity_scope(entry.data, HOUSE_ID)


def unique_id(entry: MockConfigEntry, *parts: Any) -> str:
    """Return the unique_id of a house-level entity."""
    return scoped_entity_unique_id(scope(entry), *parts)


def node_device(hass: HomeAssistant, entry: MockConfigEntry, kind: str, node_id: int) -> Any:
    """Return the registry device of one group or room."""
    return registry_device(hass, entry.entry_id, (DOMAIN, f"{scope(entry)}:{kind}:{node_id}"))


def add_house_device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    """Register the shared house device an earlier version put every control on."""
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, scoped_house_identifier(scope(entry), HOUSE_ID))},
        name=HOUSE_NAME,
    )


def registered(hass: HomeAssistant, domain: str, uid: str) -> er.RegistryEntry:
    """Return the registry row of one entity."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(domain, DOMAIN, uid)
    assert entity_id is not None
    row = registry.async_get(entity_id)
    assert row is not None
    return row
