"""``yeelight_pro.get_gateway_health`` service: LAN gateway runtime health."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .refresh_service import ATTR_ENTRY_ID, ERROR_ENTRY_NOT_LOADED, loaded_entries

_LOGGER = logging.getLogger(__name__)

SERVICE_GET_GATEWAY_HEALTH = "get_gateway_health"

SERVICE_GET_GATEWAY_HEALTH_SCHEMA = vol.Schema({
    vol.Optional(ATTR_ENTRY_ID): cv.string,
})

__all__ = ["SERVICE_GET_GATEWAY_HEALTH", "async_register_gateway_health_service"]


def async_register_gateway_health_service(hass: HomeAssistant) -> None:
    """Register a service that reports LAN gateway runtime health for loaded entries."""

    async def handle_get_gateway_health(call: ServiceCall) -> dict[str, Any] | None:
        requested_entry_id = call.data.get(ATTR_ENTRY_ID)
        entries = loaded_entries(hass, requested_entry_id)
        if requested_entry_id is not None and not entries:
            raise ServiceValidationError(ERROR_ENTRY_NOT_LOADED)

        report = {
            entry_id: _entry_health(entry_data) for entry_id, entry_data in entries.items()
        }
        _LOGGER.info(
            "Yeelight Pro gateway health reported for %d config entries", len(report)
        )
        if not call.return_response:
            return None
        return report

    # 2024.3 的 async_register_admin_service 不支持服务响应，因此使用普通注册。
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_GATEWAY_HEALTH,
        handle_get_gateway_health,
        schema=SERVICE_GET_GATEWAY_HEALTH_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )


def _entry_health(entry_data: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe health snapshot for one config entry."""
    runtime = entry_data.get("lan_runtime")
    entry = entry_data.get("entry")
    health = getattr(runtime, "health", None)
    as_dict = getattr(health, "as_dict", None)
    counters = as_dict() if callable(as_dict) else {}
    available = getattr(runtime, "available", None)
    disconnected_for = getattr(runtime, "disconnected_for", None)
    return {
        "entry_title": getattr(entry, "title", "") or "",
        "host": getattr(runtime, "host", "") or "",
        "port": getattr(runtime, "port", 0),
        "endpoint": getattr(runtime, "endpoint_kind", "") or "",
        "availability_grace": getattr(runtime, "availability_grace", 0.0),
        "lan_control": runtime is not None,
        "available": available if isinstance(available, bool) else False,
        "disconnected_for": None if disconnected_for is None else round(float(disconnected_for), 1),
        **counters,
    }
