"""Shared steps for the English entity-ID tests.

Entities are added through a real entity platform and registry, and the
startup registry maintenance runs against that registry.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockEntityPlatform,
)

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.entity_lifecycle import (
    async_reconcile_entity_registry,
)
from custom_components.yeelight_pro.localization import Localizer

from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER

SYSTEMS = pytest.mark.parametrize(
    ("system_language", "localizer"),
    [("en", ENGLISH_LOCALIZER), ("zh-Hans", CHINESE_LOCALIZER)],
    ids=["en", "zh-Hans"],
)
TAG = {DOMAIN: {"english_entity_id": True}}


def use_devices(
    hass: HomeAssistant,
    coordinator: Any,
    system_language: str,
    localizer: Localizer,
    devices: Iterable[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Point the coordinator at ``devices`` on a system set to ``system_language``."""
    hass.config.language = system_language
    by_id = {str(device["device_id"]): device for device in devices}
    coordinator.localizer = localizer
    coordinator.data = by_id
    coordinator.options = {}
    coordinator.entry_data = {}
    coordinator.hide_unknown_entities = False
    coordinator.get_device.side_effect = lambda device_id: by_id.get(str(device_id))
    return by_id


def new_config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return the config entry every test entity belongs to."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="entry_1")
    entry.add_to_hass(hass)
    return entry


async def add_entities(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    domain: str,
    entities: list[Any],
) -> MockEntityPlatform:
    """Add entities through a real platform, the way Home Assistant starts them."""
    platform = MockEntityPlatform(hass, domain=domain, platform_name=DOMAIN)
    platform.config_entry = entry
    await platform.async_add_entities(entities)
    await hass.async_block_till_done()
    return platform


def registered_entry(hass: HomeAssistant, domain: str, entity: Any) -> er.RegistryEntry:
    """Return the registry entry Home Assistant holds for ``entity``."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(domain, DOMAIN, entity.unique_id)
    assert entity_id is not None
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    return registry_entry


async def maintain_twice(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    coordinator: Any,
    domain: str,
    entity: Any,
) -> list[str]:
    """Run startup registry maintenance twice; return the entity_id after each run."""
    entity_ids = []
    for _ in range(2):
        await async_reconcile_entity_registry(hass, entry, coordinator)
        entity_ids.append(registered_entry(hass, domain, entity).entity_id)
    return entity_ids
