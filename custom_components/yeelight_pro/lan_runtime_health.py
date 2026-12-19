"""Diagnostics-safe health counters for the LAN gateway runtime."""
from __future__ import annotations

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
