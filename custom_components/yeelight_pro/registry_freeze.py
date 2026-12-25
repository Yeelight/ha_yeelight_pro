"""Leave the registries alone while an entry runs from its gateway only.

The gateway knows fewer devices, rooms and names than the cloud. An entry that
started from it because the cloud was unreachable must not treat that partial
view as the home.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, TypeVar

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity

from .const import DOMAIN

_EntityT = TypeVar("_EntityT", bound=Entity)


def is_cloud_degraded(coordinator: Any) -> bool:
    """Return whether a cloud entry started from its gateway only.

    Only a real ``True`` counts, so a coordinator without the flag is healthy.
    """
    return getattr(coordinator, "cloud_degraded", False) is True


def is_entry_degraded(hass: HomeAssistant, entry_id: str) -> bool:
    """Return whether the loaded entry runs from its gateway only."""
    entries = hass.data.get(DOMAIN)
    loaded = entries.get(entry_id) if isinstance(entries, Mapping) else None
    return isinstance(loaded, Mapping) and is_cloud_degraded(loaded.get("coordinator"))


def is_registered_and_enabled(row: er.RegistryEntry | None, entry: ConfigEntry) -> bool:
    """Return whether adding the entity changes nothing the user sees in the registry."""
    return row is not None and row.config_entry_id == entry.entry_id and row.disabled_by is None


def addable_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: Any,
    domain: str,
    entities: Iterable[_EntityT],
) -> list[_EntityT]:
    """Return the entities a platform may add: while degraded, only registered ones."""
    if not is_cloud_degraded(coordinator):
        return list(entities)
    registry = er.async_get(hass)

    def row(entity: Entity) -> er.RegistryEntry | None:
        entity_id = registry.async_get_entity_id(domain, DOMAIN, entity.unique_id or "")
        return registry.async_get(entity_id) if entity_id else None

    return [entity for entity in entities if is_registered_and_enabled(row(entity), entry)]


__all__ = [
    "addable_entities",
    "is_cloud_degraded",
    "is_entry_degraded",
    "is_registered_and_enabled",
]
