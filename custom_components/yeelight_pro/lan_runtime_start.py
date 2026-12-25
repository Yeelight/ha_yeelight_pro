"""Start the LAN gateway runtime from config entry options."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_LAN_AVAILABILITY_GRACE,
    CONF_LOCAL_GATEWAY_CONTROL,
    CONF_LOCAL_GATEWAY_HOST,
    CONF_LOCAL_GATEWAY_PORT,
    CONF_LOCAL_GATEWAY_PRODUCT_ID,
    DEFAULT_LAN_AVAILABILITY_GRACE,
    DEFAULT_LOCAL_GATEWAY_PORT,
    MAX_LAN_AVAILABILITY_GRACE,
)
from .lan_discovery import async_discover_lan_gateway
from .lan_first_frames import LanFirstFrames
from .lan_runtime import LanGatewayRuntime
from .lan_runtime_endpoints import endpoint_kind_from_product_id


def lan_runtime_options(entry: ConfigEntry) -> tuple[bool, str, int]:
    """Return normalized LAN runtime option values."""
    options = getattr(entry, "options", None)
    if not isinstance(options, Mapping):
        return False, "", DEFAULT_LOCAL_GATEWAY_PORT
    enabled = bool(options.get(CONF_LOCAL_GATEWAY_CONTROL, False))
    host = str(options.get(CONF_LOCAL_GATEWAY_HOST, "")).strip()
    port = int(options.get(CONF_LOCAL_GATEWAY_PORT, DEFAULT_LOCAL_GATEWAY_PORT))
    return enabled, host, port


async def async_start_lan_runtime(
    entry: ConfigEntry,
    coordinator: Any,
    *,
    wait_for_devices: bool = False,
) -> LanGatewayRuntime | None:
    """Start LAN gateway runtime when explicitly configured.

    A start that fails or is cancelled leaves no connection open.
    ``wait_for_devices`` also waits, within limits, for the first topology,
    states and rooms.
    """
    enabled, host, port = lan_runtime_options(entry)
    if not enabled:
        return None
    endpoint_kind = endpoint_kind_from_product_id(
        entry.options.get(CONF_LOCAL_GATEWAY_PRODUCT_ID)
        if isinstance(entry.options, Mapping)
        else None
    )
    if not host:
        discovered = await async_discover_lan_gateway()
        if discovered is None:
            raise HomeAssistantError("Yeelight Pro LAN gateway host is required")
        host = discovered.ip
        endpoint_kind = endpoint_kind_from_product_id(discovered.product_id)
    runtime = LanGatewayRuntime(
        host=host,
        port=port,
        endpoint_kind=endpoint_kind,
        availability_grace=lan_availability_grace(entry),
    )
    first_frames = LanFirstFrames(coordinator.async_handle_lan_payload)
    try:
        await runtime.async_start(
            first_frames.async_handle
            if wait_for_devices
            else coordinator.async_handle_lan_payload
        )
        await runtime.async_get_topology()
        if wait_for_devices:
            await first_frames.async_wait(endpoint_kind)
    except BaseException:
        await runtime.async_stop()
        raise
    return runtime


def lan_availability_grace(entry: ConfigEntry) -> float:
    """Return how many seconds entities stay available after the LAN socket drops."""
    default = float(DEFAULT_LAN_AVAILABILITY_GRACE)
    options = getattr(entry, "options", None)
    if not isinstance(options, Mapping):
        return default
    try:
        grace = float(
            options.get(CONF_LAN_AVAILABILITY_GRACE, DEFAULT_LAN_AVAILABILITY_GRACE)
        )
    except (TypeError, ValueError):
        return default
    if not math.isfinite(grace):
        return default
    return min(max(grace, 0.0), float(MAX_LAN_AVAILABILITY_GRACE))

__all__ = [
    "async_start_lan_runtime",
    "lan_availability_grace",
    "lan_runtime_options",
]
