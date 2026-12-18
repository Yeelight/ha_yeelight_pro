"""Device-registry calls that work on the oldest and the newest supported Home Assistant.

Newer Home Assistant releases deprecate several registry APIs this integration
used (``devices`` as a mapping, ``DeviceEntry.config_entries``,
``async_get_device``, ``merge_identifiers`` and ``merge_connections``), while the
replacements do not all exist on the oldest supported release. The helpers
here pick a call that works on both.
"""

from __future__ import annotations

from collections.abc import Iterable
import inspect
from typing import Any

from homeassistant.helpers import device_registry as dr


def method_supports(method: Any, parameter_name: str) -> bool:
    """Return whether a HA registry method accepts a keyword parameter."""
    try:
        return parameter_name in inspect.signature(method).parameters
    except (TypeError, ValueError):
        return False


def device_config_entry_ids(device_entry: Any) -> frozenset[str]:
    """Return the config entries a device belongs to.

    Current Home Assistant gives each device exactly one ``config_entry_id``
    and deprecates the ``config_entries`` set, which older releases only have.
    """
    entry_id = getattr(device_entry, "config_entry_id", None)
    if entry_id:
        return frozenset({entry_id})
    return frozenset(getattr(device_entry, "config_entries", ()) or ())


def added_identity_kwargs(
    device_registry: dr.DeviceRegistry,
    device_entry: dr.DeviceEntry,
    *,
    identifiers: Iterable[tuple[str, str]],
    connections: Iterable[tuple[str, str]],
) -> dict[str, Any]:
    """Return ``async_update_device`` kwargs that add missing identifiers and connections.

    ``new_identifiers`` and ``new_connections`` replace the whole set, so the
    device's existing values are always passed along with the missing ones.
    ``new_connections`` is missing on older Home Assistant, which still accepts
    ``merge_connections`` without a deprecation.
    """
    kwargs: dict[str, Any] = {}
    current_identifiers = set(device_entry.identifiers)
    if missing_identifiers := set(identifiers) - current_identifiers:
        kwargs["new_identifiers"] = current_identifiers | missing_identifiers

    current_connections = set(device_entry.connections)
    if missing_connections := set(connections) - current_connections:
        if method_supports(device_registry.async_update_device, "new_connections"):
            kwargs["new_connections"] = current_connections | missing_connections
        else:
            kwargs["merge_connections"] = missing_connections
    return kwargs


__all__ = [
    "added_identity_kwargs",
    "device_config_entry_ids",
    "method_supports",
]
