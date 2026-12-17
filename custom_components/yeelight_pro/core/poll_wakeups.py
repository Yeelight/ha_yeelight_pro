"""Decide which coordinator listeners a cloud poll needs to wake."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..entity_device_id import source_device_id
from .runtime_bridge_types import RuntimeUpdateContext

DYNAMIC_ENTITY_CONTEXT: RuntimeUpdateContext = ("entities", "dynamic")


@dataclass(frozen=True)
class PollNodes:
    """References to the payloads entities read, taken at one moment."""

    topology_generation: int
    devices: dict[Any, Any]
    groups: list[Any]
    shared: tuple[Any, ...]

    @classmethod
    def capture(cls, coordinator: Any) -> PollNodes:
        """Capture the coordinator's current payloads without copying them.

        Pushes mutate payloads in place, so a reference always holds what
        entities show right now; a poll replaces payload objects instead.
        """
        return cls(
            topology_generation=coordinator.topology_generation,
            devices=dict(coordinator.devices),
            groups=list(coordinator.groups),
            shared=(
                dict(coordinator.gateways),
                list(coordinator.areas),
                list(coordinator.rooms),
                list(coordinator.houses),
                list(coordinator.scenes),
            ),
        )


def poll_wake_contexts(
    previous: PollNodes,
    current: PollNodes,
) -> frozenset[RuntimeUpdateContext] | None:
    """Return the contexts whose payloads changed, or None to wake every listener."""
    if (
        current.topology_generation != previous.topology_generation
        or current.shared != previous.shared
        or current.devices.keys() != previous.devices.keys()
    ):
        return None
    group_contexts = _changed_group_contexts(previous.groups, current.groups)
    if group_contexts is None:
        return None
    device_contexts = {
        context
        for key, payload in current.devices.items()
        if payload != previous.devices[key]
        for context in _device_contexts(key, payload)
    }
    if device_contexts:
        device_contexts.add(DYNAMIC_ENTITY_CONTEXT)
    return frozenset(device_contexts | group_contexts)


def _device_contexts(key: Any, payload: Any) -> set[RuntimeUpdateContext]:
    """Return the contexts device-bound entities may have registered with."""
    contexts = {("device", str(key))}
    if isinstance(payload, Mapping):
        contexts.add(("device", str(source_device_id(key, payload))))
    return contexts


def _changed_group_contexts(
    previous: list[Any],
    current: list[Any],
) -> set[RuntimeUpdateContext] | None:
    """Return contexts of changed groups, or None when groups cannot be matched by id."""
    previous_by_id = _groups_by_id(previous)
    current_by_id = _groups_by_id(current)
    if previous_by_id is None or current_by_id is None or previous_by_id.keys() != current_by_id.keys():
        return None
    return {
        ("group", group_id)
        for group_id, group in current_by_id.items()
        if group != previous_by_id[group_id]
    }


def _groups_by_id(groups: list[Any]) -> dict[str, Any] | None:
    """Index group rows by id; None when a row has no usable or unique id."""
    by_id: dict[str, Any] = {}
    for group in groups:
        group_id = group.get("id") if isinstance(group, Mapping) else None
        if group_id in (None, "") or str(group_id) in by_id:
            return None
        by_id[str(group_id)] = group
    return by_id
