"""Wait for what a gateway sends right after it accepts a connection."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from .lan_methods import METHOD_DEVICE_POST_PROP, METHOD_POST_PROP
from .lan_payload import lan_room_snapshot, lan_topology_update
from .lan_runtime_endpoints import LAN_ENDPOINT_GATEWAY

_LOGGER = logging.getLogger(__name__)

TOPOLOGY_READY_TIMEOUT = 10.0
STATE_READY_TIMEOUT = 1.0
ROOMS_READY_TIMEOUT = 2.0

LanPayloadHandler = Callable[[Mapping[str, Any]], Awaitable[Any]]


class LanFirstFrames:
    """Pass gateway frames on and note when the first of each kind was handled."""

    def __init__(self, handler: LanPayloadHandler) -> None:
        """Forward every frame to ``handler``."""
        self._handler = handler
        self._topology = asyncio.Event()
        self._state = asyncio.Event()
        self._rooms = asyncio.Event()

    async def async_handle(self, payload: Mapping[str, Any]) -> Any:
        """Handle one frame, then record its kind."""
        result = await self._handler(payload)
        if lan_room_snapshot(payload) is not None:
            self._rooms.set()
        if lan_topology_update(payload) is not None:
            self._topology.set()
        if payload.get("method") in {METHOD_DEVICE_POST_PROP, METHOD_POST_PROP}:
            self._state.set()
        return result

    async def async_wait(self, endpoint_kind: str) -> bool:
        """Return whether a topology came; then allow the states and rooms a moment."""
        if not await _arrived(self._topology, TOPOLOGY_READY_TIMEOUT):
            return False
        if not await _arrived(self._state, STATE_READY_TIMEOUT):
            _LOGGER.debug("Yeelight Pro LAN initial state sync not received in time")
        # 只有网关会在拓扑后请求房间；WiFi 全面屏协议没有房间请求
        if endpoint_kind == LAN_ENDPOINT_GATEWAY and not await _arrived(
            self._rooms, ROOMS_READY_TIMEOUT
        ):
            _LOGGER.debug("Yeelight Pro LAN rooms not received in time")
        return True


async def _arrived(event: asyncio.Event, timeout: float) -> bool:
    """Return whether the event was set within ``timeout`` seconds."""
    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        return False
    return True


__all__ = ["LanFirstFrames"]
