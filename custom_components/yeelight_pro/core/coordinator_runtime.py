"""Runtime payload handling for Yeelight Pro coordinators."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Mapping, Protocol

from homeassistant.core import HomeAssistant

from ..event_support import YeelightRuntimeEvent
from ..identity import apply_identity_scope_to_device_maps, coordinator_identity_scope
from ..lan_payload import (
    LanSceneStateUpdate,
    lan_event_payloads,
    lan_property_updates,
    lan_room_snapshot,
    lan_scene_updates,
    lan_topology_update,
)
from ..utils import to_int
from ..push import push_event_payloads, push_property_updates
from .runtime_bridge import (
    RuntimeEventDeduper,
    RuntimePayloadBridge,
    RuntimePropertyUpdateSummary,
    property_updates_from_adapter,
)
from .event_transports import EventTransportMatcher
from .lan_grouped_devices import LanGroupedDevices
from .lan_topology_payload import build_lan_topology_payloads
from .group_rows import GroupWriteHold
from .runtime_state import RuntimeStateStore, carry_runtime_state_into_nodes

_LOGGER = logging.getLogger(__name__)


class _RuntimeCoordinator(Protocol):
    """Runtime bridge attributes provided by YeelightProCoordinator."""

    hass: HomeAssistant
    data: Any
    devices: dict[int, dict[str, Any]]
    gateways: dict[int, dict[str, Any]]
    groups: list[dict[str, Any]]
    houses: list[dict[str, Any]]
    rooms: list[dict[str, Any]]
    areas: list[dict[str, Any]]
    scenes: list[dict[str, Any]]
    _lan_topology_nodes: list[Any]
    expect_initial_lan_topology: bool
    _lan_grouped: LanGroupedDevices
    last_update_success: bool
    _runtime_state: RuntimeStateStore
    _group_write_hold: GroupWriteHold
    _push_event_deduper: RuntimeEventDeduper
    _event_transports: EventTransportMatcher
    last_push_property_summary: RuntimePropertyUpdateSummary
    last_push_event_count: int
    _device_payload_builder: Any

    def get_device(self, device_id: int | str) -> dict[str, Any] | None:
        """Return the current runtime device payload."""

    def async_update_listeners(self, contexts: Any = None) -> None:
        """Notify Home Assistant coordinator listeners."""

    def async_refresh_from_lan_topology(self) -> Any:
        """Schedule or perform a refresh after LAN topology changes."""

    def _update_topology_generation(self) -> None:
        """更新 LAN 拓扑快照后的拓扑代数。"""

    async def _async_refresh_coordinator_data(self) -> None:
        """Refresh coordinator data from the backing API."""


class CoordinatorRuntimeMixin:
    """Handle already received push/LAN/runtime event payloads."""

    async def async_handle_runtime_event(
        self: _RuntimeCoordinator,
        payload: Mapping[str, Any],
    ) -> YeelightRuntimeEvent:
        """规范化运行时事件并转发到 HA 事件总线."""
        return _runtime_bridge(self).dispatch_runtime_event(payload)

    async def async_handle_push_payload(
        self: _RuntimeCoordinator,
        payload: Mapping[str, Any],
    ) -> list[YeelightRuntimeEvent]:
        """处理已接收的 Yeelight 推送消息，不负责建立网络连接."""
        bridge = _runtime_bridge(self)
        changed = bridge.apply_property_updates(
            property_updates_from_adapter(push_property_updates(payload))
        )
        self.last_push_property_summary = bridge.last_apply_summary
        if changed:
            self.async_update_listeners(bridge.last_apply_summary.affected_contexts)

        event_payloads = bridge.resolve_event_payloads(push_event_payloads(payload))
        new_payloads = self._push_event_deduper.filter_new_payloads(event_payloads)
        events = await bridge.dispatch_event_payloads(
            new_payloads, matcher=self._event_transports, transport="cloud"
        )
        self.last_push_event_count = len(events)
        return events

    async def async_handle_lan_payload(
        self: _RuntimeCoordinator,
        payload: Mapping[str, Any],
    ) -> list[YeelightRuntimeEvent]:
        """处理已接收的 LAN 网关推送帧，不负责 UDP/TCP 连接。"""
        rooms = lan_room_snapshot(payload)
        if rooms is not None:
            if getattr(self, "client", None) is None and _room_identities(
                rooms
            ) != _room_identities(self.rooms):
                _apply_lan_rooms_to_coordinator(self, rooms)
                self.async_update_listeners()
            return []

        # 拓扑推送：设备增删、分组变化、改名等
        topology = lan_topology_update(payload)
        if topology is not None:
            self._lan_grouped.topology_received(payload.get("nodes"))
            _LOGGER.info(
                "LAN topology push received (%d nodes), updating coordinator state",
                topology.node_count,
            )
            if _lan_topology_already_applied(self, payload):
                # 每次重连网关都会重发拓扑；内容未变时跳过重建或云端刷新，避免
                # 唤醒全部实体，也避免把灯组等节点的状态重置回拓扑快照。
                _LOGGER.debug("LAN topology unchanged, skipping rebuild")
                return []
            if getattr(self, "client", None) is not None:
                nodes = payload.get("nodes")
                if isinstance(nodes, list):
                    self._lan_topology_nodes = nodes
                    if self.expect_initial_lan_topology:
                        self.expect_initial_lan_topology = False
                        if self.last_update_success:
                            return []
                self.hass.async_create_task(self.async_refresh_from_lan_topology())
                return []
            # 直接从拓扑消息提取设备和场景数据更新 coordinator
            _apply_lan_topology_to_coordinator(self, payload)
            self.async_update_listeners()
            return []

        inventory_changed = _apply_lan_grouped_devices(self, payload)
        bridge = _runtime_bridge(self)
        changed = bridge.apply_property_updates(
            property_updates_from_adapter(lan_property_updates(payload))
        )

        # 场景状态同步；同一帧内的设备/场景变化合并成一次 HA 状态通知。
        scene_updates = lan_scene_updates(payload)
        scene_changed = False
        if scene_updates:
            scene_changed = _apply_lan_scene_updates_to_coordinator(self, scene_updates)
            changed = scene_changed or changed
            for update in scene_updates:
                _LOGGER.debug(
                    "LAN scene state: id=%d state=%s",
                    update.scene_id,
                    update.state,
                )

        if inventory_changed or changed:
            contexts = bridge.last_apply_summary.affected_contexts
            full = inventory_changed or scene_changed
            self.async_update_listeners(None if full else contexts)

        return await bridge.dispatch_event_payloads(
            lan_event_payloads(payload), matcher=self._event_transports, transport="gateway"
        )

    async def async_refresh_from_lan_topology(
        self: _RuntimeCoordinator,
    ) -> None:
        """由 LAN 拓扑推送触发的延迟刷新，避免频繁请求。"""
        await asyncio.sleep(2)  # 合并连续拓扑变更
        await self._async_refresh_coordinator_data()
        if not self.last_update_success:
            # 云端刷新失败时忘记这份拓扑，网关重发同一拓扑时会再次刷新。
            self._lan_topology_nodes = []

    async def _async_refresh_coordinator_data(self: _RuntimeCoordinator) -> None:
        """触发 coordinator 数据刷新（由子类实现）。"""
        # 默认实现：请求一次完整的 coordinator 刷新
        # 子类可以覆盖此方法提供更精确的拓扑增量更新
        pass


def _lan_topology_already_applied(
    coordinator: _RuntimeCoordinator,
    payload: Mapping[str, Any],
) -> bool:
    """Return whether this frame repeats the last topology applied or being refreshed.

    云端条目在刷新前就记录拓扑，以合并延迟期间的重复帧；刷新失败时会清除记录。

    空拓扑不算重复：首个拓扑即使为空也要应用一次。
    """
    nodes = payload.get("nodes")
    return (
        isinstance(nodes, list)
        and bool(nodes)
        and nodes == coordinator._lan_topology_nodes
    )


def _apply_lan_topology_to_coordinator(
    coordinator: _RuntimeCoordinator,
    payload: Mapping[str, Any],
) -> None:
    """从 LAN 拓扑消息直接更新 coordinator 的设备和场景数据。

    LAN-only 模式下 coordinator 没有云端客户端，设备数据完全来自拓扑推送。
    """
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return
    _build_devices_from_lan_topology(coordinator, nodes)
    coordinator._lan_topology_nodes = nodes


def _apply_lan_grouped_devices(
    coordinator: _RuntimeCoordinator,
    payload: Mapping[str, Any],
) -> bool:
    if getattr(coordinator, "client", None) is not None:
        return False
    if not coordinator._lan_grouped.apply_prop(
        payload, coordinator._lan_topology_nodes
    ):
        return False
    _build_devices_from_lan_topology(coordinator, coordinator._lan_topology_nodes)
    return True


def _build_devices_from_lan_topology(
    coordinator: _RuntimeCoordinator,
    nodes: list[Any],
) -> None:
    topology_payloads = build_lan_topology_payloads(
        coordinator._lan_grouped.with_topology(nodes),
        builder=coordinator._device_payload_builder,
        apply_runtime_overrides=coordinator._runtime_state.apply_to_device,
        known_rooms=coordinator.rooms,
    )

    apply_identity_scope_to_device_maps(
        entry_data=getattr(coordinator, "entry_data", None),
        house_id=getattr(coordinator, "house_id", None),
        devices=topology_payloads.devices,
    )

    for rebuilt, current in (
        (topology_payloads.groups, coordinator.groups),
        (topology_payloads.rooms, coordinator.rooms),
        (topology_payloads.areas, coordinator.areas),
        (topology_payloads.houses, coordinator.houses),
        (topology_payloads.scenes, coordinator.scenes),
    ):
        carry_runtime_state_into_nodes(rebuilt, current)

    # LAN topology 是网关当前拓扑快照，空集合也要同步以便 registry cleanup 生效。
    coordinator.devices = topology_payloads.devices  # type: ignore[assignment]
    coordinator.data = topology_payloads.devices  # type: ignore[assignment]
    coordinator.scenes = topology_payloads.scenes  # type: ignore[assignment]
    coordinator.groups = topology_payloads.groups  # type: ignore[assignment]
    coordinator.houses = topology_payloads.houses  # type: ignore[assignment]
    coordinator.rooms = topology_payloads.rooms  # type: ignore[assignment]
    coordinator.areas = topology_payloads.areas  # type: ignore[assignment]
    coordinator._update_topology_generation()

    _LOGGER.info(
        "LAN topology applied: %d devices, %d groups, %d scenes, %d rooms, %d areas, %d houses",
        len(topology_payloads.devices),
        len(topology_payloads.groups),
        len(topology_payloads.scenes),
        len(topology_payloads.rooms),
        len(topology_payloads.areas),
        len(topology_payloads.houses),
    )


def _apply_lan_rooms_to_coordinator(
    coordinator: _RuntimeCoordinator,
    rooms: list[dict[str, Any]],
) -> None:
    carry_runtime_state_into_nodes(rooms, coordinator.rooms)
    coordinator.rooms = rooms  # type: ignore[misc]
    _LOGGER.info("LAN rooms received: %d rooms", len(rooms))
    if coordinator._lan_topology_nodes:
        _build_devices_from_lan_topology(coordinator, coordinator._lan_topology_nodes)
    else:
        coordinator._update_topology_generation()


def _room_identities(rooms: list[dict[str, Any]]) -> list[tuple[Any, Any]]:
    """Return what a room reply can change, ignoring runtime state on rooms."""
    return [(room.get("id"), room.get("name")) for room in rooms]


def _apply_lan_scene_updates_to_coordinator(
    coordinator: _RuntimeCoordinator,
    updates: list[LanSceneStateUpdate],
) -> bool:
    """合并 LAN 场景状态到 coordinator 场景缓存。"""
    if not updates:
        return False

    scenes_by_id: dict[int, dict[str, Any]] = {}
    for scene in coordinator.scenes:
        if not isinstance(scene, Mapping):
            continue
        scene_id = to_int(scene.get("id"))
        if scene_id is None:
            continue
        scenes_by_id[scene_id] = dict(scene)

    changed = False
    for update in updates:
        scene = scenes_by_id.get(update.scene_id, {"id": update.scene_id})
        if update.name and scene.get("name") != update.name:
            scene["name"] = update.name
            changed = True
        params = scene.get("params")
        params = dict(params) if isinstance(params, Mapping) else {}
        if scene.get("state") != update.state:
            scene["state"] = update.state
            changed = True
        if params.get("state") != update.state:
            params["state"] = update.state
            scene["params"] = params
            changed = True
        scenes_by_id[update.scene_id] = scene

    if not changed:
        return False
    coordinator.scenes = list(scenes_by_id.values())  # type: ignore[assignment]
    return True


def _coordinator_entry_id(coordinator: Any) -> str | None:
    """Return the bound ConfigEntry id when available on the coordinator."""
    entry_id = getattr(coordinator, "entry_id", None)
    if isinstance(entry_id, str) and entry_id:
        return entry_id
    config_entry = getattr(coordinator, "config_entry", None)
    config_entry_id = getattr(config_entry, "entry_id", None)
    if isinstance(config_entry_id, str) and config_entry_id:
        return config_entry_id
    return None


def _coordinator_event_scope(
    coordinator: Any,
    *,
    entry_id: str | None,
) -> str | None:
    """Return the identity scope to attach on runtime bus events."""
    entry_data = getattr(coordinator, "entry_data", None)
    has_entry_data = isinstance(entry_data, Mapping) and bool(entry_data)
    if entry_id is None and not has_entry_data:
        return None
    return coordinator_identity_scope(coordinator)


def _runtime_bridge(coordinator: _RuntimeCoordinator) -> RuntimePayloadBridge:
    """构造当前 coordinator 快照对应的运行时 payload bridge."""
    runtime_data = coordinator.data if isinstance(coordinator.data, Mapping) else {}
    entry_id = _coordinator_entry_id(coordinator)
    identity_scope = _coordinator_event_scope(coordinator, entry_id=entry_id)
    return RuntimePayloadBridge(
        hass=coordinator.hass,
        runtime_state=coordinator._runtime_state,
        devices=coordinator.devices,
        gateways=coordinator.gateways,
        data=runtime_data,
        groups=coordinator.groups,
        group_write_hold=coordinator._group_write_hold,
        rooms=coordinator.rooms,
        areas=coordinator.areas,
        houses=coordinator.houses,
        options=getattr(coordinator, "options", {}),
        get_device=coordinator.get_device,
        rebuild_canonical=(
            coordinator._device_payload_builder.attach_canonical_models_if_available
        ),
        entry_id=entry_id,
        identity_scope=identity_scope,
    )
