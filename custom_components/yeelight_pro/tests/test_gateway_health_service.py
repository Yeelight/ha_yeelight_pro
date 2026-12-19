"""Gateway health service tests."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.gateway_health_service import (
    SERVICE_GET_GATEWAY_HEALTH,
    async_register_gateway_health_service,
)
from custom_components.yeelight_pro.lan_runtime import LanGatewayRuntime
from custom_components.yeelight_pro.lan_runtime_endpoints import LAN_ENDPOINT_GATEWAY
from custom_components.yeelight_pro.refresh_service import ERROR_ENTRY_NOT_LOADED


def _entry(entry_id: str, title: str) -> MagicMock:
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = entry_id
    entry.title = title
    return entry


@pytest.mark.asyncio
async def test_gateway_health_reports_requested_entry(hass: HomeAssistant) -> None:
    """The service answers with the runtime state of the requested entry."""
    runtime = LanGatewayRuntime(
        "192.168.1.20", port=65444, availability_grace=30.0
    )
    runtime.health.running = True
    runtime._set_connected(True)
    hass.data[DOMAIN] = {
        "entry-1": {"entry": _entry("entry-1", "Home"), "lan_runtime": runtime},
        "entry-2": {"entry": _entry("entry-2", "Other")},
    }
    async_register_gateway_health_service(hass)

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_GET_GATEWAY_HEALTH,
        {"entry_id": "entry-1"},
        blocking=True,
        return_response=True,
    )

    assert response == {
        "entry-1": {
            "entry_title": "Home",
            "host": "192.168.1.20",
            "port": 65444,
            "endpoint": LAN_ENDPOINT_GATEWAY,
            "availability_grace": 30.0,
            "lan_control": True,
            "available": True,
            "disconnected_for": None,
            **runtime.health.as_dict(),
        }
    }


@pytest.mark.asyncio
async def test_gateway_health_covers_every_entry_without_response(
    hass: HomeAssistant,
) -> None:
    """Without entry_id every loaded entry is reported, and a plain call stays silent."""
    hass.data[DOMAIN] = {"entry-2": {"entry": _entry("entry-2", "Other")}}
    async_register_gateway_health_service(hass)

    assert (
        await hass.services.async_call(
            DOMAIN, SERVICE_GET_GATEWAY_HEALTH, {}, blocking=True
        )
        is None
    )

    response = await hass.services.async_call(
        DOMAIN, SERVICE_GET_GATEWAY_HEALTH, {}, blocking=True, return_response=True
    )
    assert response == {
        "entry-2": {
            "entry_title": "Other",
            "host": "",
            "port": 0,
            "endpoint": "",
            "availability_grace": 0.0,
            "lan_control": False,
            "available": False,
            "disconnected_for": None,
        }
    }


@pytest.mark.asyncio
async def test_gateway_health_rejects_unknown_entry(hass: HomeAssistant) -> None:
    """An unknown entry is an error instead of an empty report."""
    hass.data[DOMAIN] = {}
    async_register_gateway_health_service(hass)

    with pytest.raises(ServiceValidationError) as excinfo:
        await hass.services.async_call(
            DOMAIN, SERVICE_GET_GATEWAY_HEALTH, {"entry_id": "missing"}, blocking=True
        )

    assert str(excinfo.value) == ERROR_ENTRY_NOT_LOADED
