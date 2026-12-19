"""Diagnostics-safe health counters for the LAN gateway runtime."""
from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class LanRuntimeHealth:
    """Diagnostics-safe aggregate health for the LAN runtime."""

    running: bool = False
    connected: bool = False
    sent_count: int = 0
    received_count: int = 0
    ack_count: int = 0
    ack_timeout_count: int = 0
    reconnect_attempts: int = 0
    last_error_type: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return aggregate LAN runtime health."""
        return {
            "running": self.running,
            "connected": self.connected,
            "sent_count": self.sent_count,
            "received_count": self.received_count,
            "ack_count": self.ack_count,
            "ack_timeout_count": self.ack_timeout_count,
            "reconnect_attempts": self.reconnect_attempts,
            "last_error_type": self.last_error_type,
        }


class LanAvailabilityGrace:
    """Keep entities available for a bounded window after the LAN socket drops.

    A drop starts the window instead of reporting the loss at once, because
    drops are routine (gateway reboot, Wi-Fi hiccup, reconnect backoff). The
    window ends with one notification when the gateway is still gone; a
    reconnect inside the window cancels it.
    """

    __slots__ = ("_disconnected_at", "_notify", "_task")

    def __init__(self, notify: Callable[[], None]) -> None:
        self._notify = notify
        self._task: asyncio.Task[None] | None = None
        self._disconnected_at: float | None = None

    def mark_connected(self) -> None:
        """Clear the drop timestamp and cancel a pending expiry."""
        self._disconnected_at = None
        self._cancel()

    def mark_disconnected(self, grace: float) -> None:
        """Record the drop and schedule one notification for the end of the window."""
        if self._disconnected_at is None:
            self._disconnected_at = time.monotonic()
        self._cancel()
        if grace <= 0:
            return
        try:
            self._task = asyncio.create_task(self._expire(grace))
        except RuntimeError:
            # No running loop: availability stays time-based and nothing is scheduled.
            self._task = None

    def cancel(self) -> None:
        """Drop a pending expiry without changing the recorded drop."""
        self._cancel()

    def disconnected_for(self) -> float | None:
        """Return how long the socket has been down, or None while connected."""
        if self._disconnected_at is None:
            return None
        return max(0.0, time.monotonic() - self._disconnected_at)

    def is_within_grace(self, grace: float) -> bool:
        """Return whether the current drop is still younger than the window."""
        down = self.disconnected_for()
        return grace > 0 and down is not None and down < grace

    def _cancel(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()

    async def _expire(self, grace: float) -> None:
        current_task = asyncio.current_task()
        try:
            # 重复的断线通知不延长窗口：窗口始终从首次断线起算。
            remaining = grace - (self.disconnected_for() or 0.0)
            await asyncio.sleep(max(0.0, remaining))
            if self._task is current_task and self._disconnected_at is not None:
                self._notify()
        except asyncio.CancelledError:
            raise
        finally:
            if self._task is current_task:
                self._task = None
