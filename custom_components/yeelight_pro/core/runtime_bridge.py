"""Runtime push/LAN payload bridge for Yeelight Pro coordinators."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from hashlib import blake2b
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import (
    ATTR_COMPONENT_ID,
    ATTR_ENTRY_ID,
    ATTR_EVENT_ATTRIBUTES,
    ATTR_EVENT_TYPE,
    ATTR_IDENTITY_SCOPE,
    CONF_DEVICE_IMPORT_FILTER,
    ATTR_SOURCE_DEVICE_ID,
    DEVICE_EVENT_TYPE,
)
from ..device_filter import normalize_device_import_filter
from ..event_support import (
    YeelightRuntimeEvent,
    infer_event_component_id,
    normalize_runtime_event_payload,
    runtime_event_to_bus_payload,
)
from ..push import ATTR_NODE_ID_CANDIDATES
from .event_transports import EventTransportMatcher
from .runtime_bridge_nodes import (
    coerce_device_id,
    runtime_event_node_id_candidates,
    runtime_event_node_type,
)
from .runtime_bridge_properties import (
    RuntimePropertyApplyMixin,
)
from .runtime_bridge_types import (
    MAX_RUNTIME_EVENT_DEDUPE_KEYS,
    MAX_RUNTIME_PROPERTY_SAMPLE_ITEMS,
    RuntimeEventDedupeKey,
    RuntimePropertyUpdate,
    RuntimePropertyUpdateSummary,
)
from .group_rows import GroupWriteHold
from .runtime_state import (
    RuntimeStateStore,
    merge_runtime_state_into_group_payloads,
    online_from_params,
)

CanonicalRebuilder = Callable[[dict[str, Any]], None]
DeviceLookup = Callable[[int], Mapping[str, Any] | None]


class RuntimePayloadBridge(RuntimePropertyApplyMixin):
    """把已收到的云端/LAN payload 接入运行时状态和 HA 事件总线。"""

    def __init__(
        self,
        *,
        hass: HomeAssistant,
        runtime_state: RuntimeStateStore,
        devices: Mapping[int, dict[str, Any]],
        gateways: Mapping[int, dict[str, Any]],
        data: Mapping[int, Any],
        groups: list[dict[str, Any]] | None = None,
        group_write_hold: GroupWriteHold | None = None,
        rooms: list[dict[str, Any]] | None = None,
        areas: list[dict[str, Any]] | None = None,
        houses: list[dict[str, Any]] | None = None,
        options: Mapping[str, Any] | None = None,
        get_device: DeviceLookup,
        rebuild_canonical: CanonicalRebuilder,
        entry_id: str | None = None,
        identity_scope: str | None = None,
    ) -> None:
        self._hass = hass
        self._runtime_state = runtime_state
        self._devices = devices
        self._gateways = gateways
        self._data = data
        self._groups = groups
        self._group_write_hold = group_write_hold
        self._rooms = rooms
        self._areas = areas
        self._houses = houses
        self._device_import_filter_enabled = _device_import_filter_enabled(options)
        self._get_device = get_device
        self._rebuild_canonical = rebuild_canonical
        self._entry_id = _non_empty_str(entry_id)
        self._identity_scope = _non_empty_str(identity_scope)
        self.last_apply_summary = RuntimePropertyUpdateSummary()

    def _merge_group_update(self, group_id: int, params: Mapping[str, Any]) -> bool:
        """Merge a pushed group update, holding it so a lagging cloud poll does not revert it."""
        if self._group_write_hold is not None:
            self._group_write_hold.remember(group_id, params)
        if self._groups is None:
            return False
        return merge_runtime_state_into_group_payloads(
            self._groups,
            group_id=group_id,
            params=params,
            online=online_from_params(params),
        )

    async def dispatch_event_payloads(
        self,
        payloads: Sequence[Mapping[str, Any]],
        *,
        matcher: EventTransportMatcher | None = None,
        transport: str = "",
    ) -> list[YeelightRuntimeEvent]:
        """推断事件组件并转发到 Home Assistant 事件总线。"""
        events: list[YeelightRuntimeEvent] = []
        for payload in payloads:
            device_id = coerce_device_id(payload.get(ATTR_SOURCE_DEVICE_ID))
            device_payload = self._get_device(device_id) if device_id is not None else None
            resolved = infer_event_component_id(payload, device_payload)
            if matcher is None or matcher.is_first_report(transport, resolved):
                events.append(self.dispatch_runtime_event(resolved))
        return events

    def resolve_event_payloads(
        self,
        payloads: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        """Resolve event source aliases before event dedupe and dispatch."""
        return [self._resolve_event_payload(payload) for payload in payloads]

    def _resolve_event_payload(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Return an event payload whose source id matches loaded topology."""
        result = dict(payload)
        result.pop(ATTR_NODE_ID_CANDIDATES, None)
        source_id = coerce_device_id(payload.get(ATTR_SOURCE_DEVICE_ID))
        if source_id is None:
            return result
        candidates = runtime_event_node_id_candidates(payload, source_id)
        if not candidates:
            return result
        resolved = self._resolve_update_node(
            RuntimePropertyUpdate(
                node_id=source_id,
                node_type=runtime_event_node_type(payload),
                params={},
                node_id_candidates=candidates,
            )
        )
        if resolved.node_id != source_id:
            result[ATTR_SOURCE_DEVICE_ID] = str(resolved.node_id)
        return result

    def dispatch_runtime_event(
        self,
        payload: Mapping[str, Any],
    ) -> YeelightRuntimeEvent:
        """规范化运行时事件并发射 HA bus 事件。"""
        event = normalize_runtime_event_payload(payload)
        bus_payload = runtime_event_to_bus_payload(event)
        entry_id = _non_empty_str(payload.get(ATTR_ENTRY_ID)) or self._entry_id
        identity_scope = (
            _non_empty_str(payload.get(ATTR_IDENTITY_SCOPE)) or self._identity_scope
        )
        if entry_id is not None:
            bus_payload[ATTR_ENTRY_ID] = entry_id
        if identity_scope is not None:
            bus_payload[ATTR_IDENTITY_SCOPE] = identity_scope
        self._hass.bus.async_fire(
            DEVICE_EVENT_TYPE,
            bus_payload,
        )
        return event


class RuntimeEventDeduper:
    """Bounded duplicate guard for already sanitized runtime event payloads."""

    def __init__(self, *, max_keys: int = MAX_RUNTIME_EVENT_DEDUPE_KEYS) -> None:
        """Initialize the deduper without storing raw event payloads."""
        if max_keys <= 0:
            raise ValueError("max_keys must be positive")
        self._max_keys = max_keys
        self._seen: OrderedDict[RuntimeEventDedupeKey, None] = OrderedDict()

    def filter_new_payloads(
        self,
        payloads: Iterable[Mapping[str, Any]],
    ) -> list[Mapping[str, Any]]:
        """Return payloads whose message/event key has not been seen before."""
        return [payload for payload in payloads if not self.is_duplicate(payload)]

    def is_duplicate(self, payload: Mapping[str, Any]) -> bool:
        """Return whether payload repeats a bounded message/event key."""
        key = runtime_event_dedupe_key(payload)
        if key is None:
            return False
        if key in self._seen:
            self._seen.move_to_end(key)
            return True
        self._seen[key] = None
        while len(self._seen) > self._max_keys:
            self._seen.popitem(last=False)
        return False


def runtime_event_dedupe_key(
    payload: Mapping[str, Any],
) -> RuntimeEventDedupeKey | None:
    """Build a non-reversible duplicate key for WebSocket message events."""
    attributes = payload.get(ATTR_EVENT_ATTRIBUTES)
    if not isinstance(attributes, Mapping):
        return None
    message_id = attributes.get("message_id")
    if message_id in (None, ""):
        return None

    parts: tuple[Hashable, ...] = (
        str(message_id),
        str(payload.get(ATTR_SOURCE_DEVICE_ID, "")),
        str(payload.get(ATTR_COMPONENT_ID, "")),
        str(payload.get(ATTR_EVENT_TYPE, "")),
        str(attributes.get("raw_event", "")),
    )
    digest = blake2b(digest_size=16)
    for part in parts:
        digest.update(str(part).encode())
        digest.update(b"\0")
    return digest.hexdigest()


def property_updates_from_adapter(
    updates: Sequence[Any],
) -> list[RuntimePropertyUpdate]:
    """把 push/LAN adapter 的更新对象转换为 bridge 输入。"""
    return [
        RuntimePropertyUpdate(
            node_id=update.node_id,
            node_type=getattr(update, "node_type", None),
            params=update.params,
            node_id_candidates=getattr(update, "node_id_candidates", ()),
        )
        for update in updates
    ]


def _device_import_filter_enabled(options: Mapping[str, Any] | None) -> bool:
    """Return whether the loaded entry has a meaningful import filter."""
    if not isinstance(options, Mapping):
        return False
    normalized = normalize_device_import_filter(options.get(CONF_DEVICE_IMPORT_FILTER))
    return normalized.enabled


def _non_empty_str(value: Any) -> str | None:
    """Return stripped non-empty text or None."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


__all__ = [
    "MAX_RUNTIME_EVENT_DEDUPE_KEYS",
    "RuntimeEventDeduper",
    "RuntimeEventDedupeKey",
    "RuntimePayloadBridge",
    "RuntimePropertyUpdate",
    "RuntimePropertyUpdateSummary",
    "MAX_RUNTIME_PROPERTY_SAMPLE_ITEMS",
    "coerce_device_id",
    "property_updates_from_adapter",
    "runtime_event_dedupe_key",
]
