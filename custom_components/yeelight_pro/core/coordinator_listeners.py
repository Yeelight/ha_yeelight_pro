"""Coordinator base that wakes only the listeners an update concerns."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection
from typing import Any, Dict

from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .home_layout import containing_contexts
from .poll_wakeups import PollNodes, poll_wake_contexts
from .runtime_bridge_types import RuntimeUpdateContext

_LOGGER = logging.getLogger(__name__)


class ScopedListenerCoordinator(DataUpdateCoordinator[Dict[int, Any]]):
    """Route notifications to listeners by Yeelight node context."""

    light_membership: dict[str, tuple[str, ...]]
    light_power: dict[str, bool | None]
    last_listener_notification_count = 0
    last_listener_context_count = 0
    _poll_wake_scope: frozenset[RuntimeUpdateContext] | None = None

    @callback
    def async_add_listener(
        self,
        update_callback: Callable[[], None],
        context: Any = None,
    ) -> Callable[[], None]:
        """Register a coordinator listener with an inferred runtime context."""
        return super().async_add_listener(
            update_callback,
            context if context is not None else _runtime_listener_context(update_callback),
        )

    @callback
    def async_update_listeners(
        self,
        contexts: Collection[RuntimeUpdateContext] | None = None,
    ) -> None:
        """Notify all listeners, or only listeners matching runtime contexts."""
        # Invalidate before expanding member contexts or notifying any entity.
        if not contexts:
            self.light_membership.clear()
            self.light_power.clear()
        else:
            for kind, device_id in contexts:
                if _normalize_context_kind(kind) == "device":
                    self.light_membership.pop(str(device_id), None)
                    self.light_power.pop(str(device_id), None)
        if contexts is None and self._poll_wake_scope is not None:
            contexts, self._poll_wake_scope = self._poll_wake_scope, None
            _LOGGER.debug("Cloud poll changed %s listener contexts", len(contexts))
            if not contexts:
                self.last_listener_context_count = 0
                self.last_listener_notification_count = 0
                return
        elif not contexts:
            self.last_listener_context_count = 0
            self.last_listener_notification_count = len(self._listeners)
            super().async_update_listeners()
            return
        wanted = {(_normalize_context_kind(kind), str(value)) for kind, value in contexts}
        # 房间、区域和整屋的状态取自其中的灯，灯变化时一并唤醒。
        for member_context in tuple(wanted):
            wanted |= containing_contexts(self, member_context)
        notified = 0
        for update_callback, context in list(self._listeners.values()):
            if _runtime_context_matches(context, wanted):
                notified += 1
                update_callback()
        self.last_listener_context_count = len(wanted)
        self.last_listener_notification_count = notified

    async def _async_refresh(
        self,
        log_failures: bool = True,
        raise_on_auth_failed: bool = False,
        scheduled: bool = False,
        raise_on_entry_error: bool = False,
    ) -> None:
        """Refresh data; a poll's wake scope never outlives its own refresh."""
        try:
            await super()._async_refresh(
                log_failures,
                raise_on_auth_failed,
                scheduled,
                raise_on_entry_error,
            )
        finally:
            self._poll_wake_scope = None

    def _scope_poll_wakeups(self, previous: PollNodes) -> None:
        """Limit this refresh's notification to nodes whose payloads changed.

        The first poll and a poll that recovers from a failure wake everything:
        entities have no state yet, or their availability flips.
        """
        if self.data is None or not self.last_update_success:
            return
        self._poll_wake_scope = poll_wake_contexts(previous, PollNodes.capture(self))


def _runtime_listener_context(update_callback: Callable[[], None]) -> RuntimeUpdateContext | None:
    """Infer the Yeelight runtime node context from a bound HA entity callback."""
    entity = getattr(update_callback, "__self__", None)
    return _runtime_entity_context(entity)


def _runtime_entity_context(entity: Any) -> RuntimeUpdateContext | None:
    """Infer the Yeelight runtime node context from an entity-like object."""
    if entity is None:
        return None
    source_device_id = getattr(entity, "_source_device_id", None)
    if source_device_id not in (None, ""):
        return ("device", str(source_device_id))
    device_id = getattr(entity, "_device_id", None)
    if device_id not in (None, ""):
        return ("device", str(device_id))
    group_id = getattr(entity, "_group_id", None)
    if group_id not in (None, ""):
        return ("group", str(group_id))
    node_kind = getattr(entity, "_node_kind", None)
    node_id = getattr(entity, "_node_id", None)
    if node_kind not in (None, "") and node_id not in (None, ""):
        return (_normalize_context_kind(str(node_kind)), str(node_id))
    return None


def _runtime_context_matches(
    context: Any,
    wanted: set[RuntimeUpdateContext],
) -> bool:
    """Return whether one stored listener context is affected by a runtime update."""
    runtime_context = (
        context if isinstance(context, tuple) and len(context) == 2
        else _runtime_entity_context(context)
    )
    if runtime_context is None:
        return False
    kind, value = runtime_context
    return (_normalize_context_kind(str(kind)), str(value)) in wanted


def _normalize_context_kind(kind: str) -> str:
    """Normalize equivalent runtime listener context names."""
    return "device" if kind in {"gateway", "data"} else kind
