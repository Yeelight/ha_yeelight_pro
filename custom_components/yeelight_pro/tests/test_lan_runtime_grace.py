"""LAN availability grace: entities ride out short gateway drops."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.config_entries import ConfigEntry, ConfigEntryState

from custom_components.yeelight_pro import lan_runtime as lan_runtime_module
from custom_components.yeelight_pro.const import (
    CONF_CONNECTION_MODE,
    CONF_LAN_AVAILABILITY_GRACE,
    CONF_LAN_GATEWAY_IP,
    CONF_LAN_GATEWAY_PORT,
    DEFAULT_LAN_AVAILABILITY_GRACE,
    MAX_LAN_AVAILABILITY_GRACE,
    CONNECTION_MODE_LAN,
    DOMAIN,
)
from custom_components.yeelight_pro.core.lan_control import (
    lan_runtime_available,
    lan_runtime_connected,
)
from custom_components.yeelight_pro.lan_runtime import LanGatewayRuntime
from custom_components.yeelight_pro.lan_runtime_start import lan_availability_grace
from custom_components.yeelight_pro.light_group import YeelightProGroupLight

from .config_entry_lifecycle_helpers import make_config_entry, register_config_entry
from .test_transport_availability import _Gateway, _coordinator, _until

GRACE = 0.2


def test_availability_grace_option_defaults_and_clamps() -> None:
    """Missing, invalid, and out-of-range values resolve to a bounded window."""
    entry = make_config_entry()

    entry.options = {}
    assert lan_availability_grace(entry) == float(DEFAULT_LAN_AVAILABILITY_GRACE)

    entry.options = {CONF_LAN_AVAILABILITY_GRACE: "45"}
    assert lan_availability_grace(entry) == 45.0

    entry.options = {CONF_LAN_AVAILABILITY_GRACE: "soon"}
    assert lan_availability_grace(entry) == float(DEFAULT_LAN_AVAILABILITY_GRACE)

    entry.options = {CONF_LAN_AVAILABILITY_GRACE: 99999}
    assert lan_availability_grace(entry) == float(MAX_LAN_AVAILABILITY_GRACE)

    entry.options = {CONF_LAN_AVAILABILITY_GRACE: -5}
    assert lan_availability_grace(entry) == 0.0


def test_runtime_without_grace_drops_immediately() -> None:
    """A runtime built without a grace window keeps the strict availability rule."""
    runtime = LanGatewayRuntime("gateway")
    assert runtime.available is False

    runtime.health.running = True
    runtime._set_connected(True)
    assert runtime.available is True
    assert runtime.disconnected_for is None

    runtime._set_connected(False)
    assert runtime.available is False
    assert runtime.disconnected_for is not None


@pytest.mark.asyncio
async def test_entities_stay_available_until_grace_expires(hass, monkeypatch) -> None:
    """A dropped socket keeps entities available until the window ends once."""
    monkeypatch.setattr(lan_runtime_module, "_LAN_RECONNECT_DELAY_MIN", 0.02)
    coordinator = _coordinator(hass, cloud=False)
    light = YeelightProGroupLight(coordinator, "g1")
    wakeups: list[bool] = []
    remove_listener = coordinator.async_add_listener(
        lambda: wakeups.append(light.available)
    )
    gateway = _Gateway()
    runtime = LanGatewayRuntime(
        "gateway", open_connection=gateway.open_connection, availability_grace=GRACE
    )
    await runtime.async_start(coordinator.async_handle_lan_payload)
    coordinator.set_lan_runtime(runtime)
    try:
        assert light.available is True

        gateway.refuse = True
        gateway.drop()
        await _until(lambda: runtime.health.connected is False)
        assert light.available is True
        assert runtime.disconnected_for is not None
        # 指令发送仍然以真实连接为准，宽限只影响实体可用性。
        assert lan_runtime_connected(runtime) is False
        assert lan_runtime_available(runtime) is True

        await _until(lambda: wakeups and wakeups[-1] is False)
        assert light.available is False
        assert wakeups.count(False) == 1
    finally:
        remove_listener()
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_reconnect_inside_grace_never_flips_entities(hass, monkeypatch) -> None:
    """A gateway that comes back inside the window produces no unavailable flip."""
    monkeypatch.setattr(lan_runtime_module, "_LAN_RECONNECT_DELAY_MIN", 0.01)
    coordinator = _coordinator(hass, cloud=False)
    light = YeelightProGroupLight(coordinator, "g1")
    wakeups: list[bool] = []
    remove_listener = coordinator.async_add_listener(
        lambda: wakeups.append(light.available)
    )
    gateway = _Gateway()
    runtime = LanGatewayRuntime(
        "gateway", open_connection=gateway.open_connection, availability_grace=GRACE
    )
    await runtime.async_start(coordinator.async_handle_lan_payload)
    coordinator.set_lan_runtime(runtime)
    try:
        gateway.drop()
        await _until(lambda: runtime.health.connected is False)
        assert light.available is True

        await _until(lambda: runtime.health.connected is True)
        assert runtime.disconnected_for is None
        await asyncio.sleep(GRACE + 0.05)
        assert light.available is True
        assert False not in wakeups
    finally:
        remove_listener()
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_stop_during_grace_leaves_no_pending_expiry() -> None:
    """Stopping the runtime cancels the window and never wakes listeners later."""
    runtime = LanGatewayRuntime("gateway", availability_grace=GRACE)
    notified: list[bool] = []
    runtime.on_connection_change = lambda: notified.append(runtime.available)
    runtime.health.running = True
    runtime._set_connected(True)
    runtime._set_connected(False)
    assert runtime.available is True

    await runtime.async_stop()
    assert runtime.available is False
    await asyncio.sleep(GRACE + 0.05)
    assert notified == [True, True]


class _FakeRuntime:
    """Record what the LAN-only setup passes to the runtime constructor."""

    holder: dict[str, Any] = {}

    def __init__(
        self,
        *,
        host: str,
        port: int,
        endpoint_kind: str,
        availability_grace: float = 0.0,
        **_extra: Any,
    ) -> None:
        self.host = host
        self.port = port
        self.endpoint_kind = endpoint_kind
        self.availability_grace = availability_grace
        self.callback = None
        _FakeRuntime.holder["runtime"] = self

    async def async_start(self, callback) -> None:
        self.callback = callback

    async def async_get_topology(self) -> None:
        await self.callback(
            {
                "method": "gateway_post.topology",
                "nodes": [{"id": 67890, "nt": 2, "type": 3, "name": "客厅灯"}],
            }
        )
        await self.callback(
            {
                "method": "gateway_post.prop",
                "nodes": [{"id": 67890, "nt": 2, "params": {"p": True}}],
            }
        )


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, float(DEFAULT_LAN_AVAILABILITY_GRACE)),
        ({CONF_LAN_AVAILABILITY_GRACE: 45}, 45.0),
        ({CONF_LAN_AVAILABILITY_GRACE: 0}, 0.0),
    ],
    ids=["default", "option", "disabled"],
)
@pytest.mark.asyncio
async def test_lan_only_entry_passes_grace_to_runtime(
    hass, enable_custom_integrations, options, expected
) -> None:
    """A LAN-only entry honours the grace option, like the cloud entry's runtime."""
    hass.data.setdefault(DOMAIN, {})
    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "lan_entry"
    entry.domain = DOMAIN
    entry.data = {
        CONF_CONNECTION_MODE: CONNECTION_MODE_LAN,
        CONF_LAN_GATEWAY_IP: "192.168.1.20",
        CONF_LAN_GATEWAY_PORT: 65443,
    }
    entry.options = dict(options)
    entry.async_on_unload = MagicMock()
    entry.add_update_listener = MagicMock(return_value=MagicMock())
    register_config_entry(hass, entry).mock_state(
        hass, ConfigEntryState.SETUP_IN_PROGRESS
    )

    with patch(
        "custom_components.yeelight_pro.lan_runtime.LanGatewayRuntime", _FakeRuntime
    ), patch(
        "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
        new_callable=AsyncMock,
    ), patch(
        "custom_components.yeelight_pro.entry_setup.async_sync_gateway_devices",
        AsyncMock(),
    ), patch(
        "custom_components.yeelight_pro.entry_setup.async_reconcile_entity_registry",
        AsyncMock(return_value=set()),
    ):
        from custom_components.yeelight_pro import async_setup_entry

        assert await async_setup_entry(hass, entry) is True

    runtime = hass.data[DOMAIN][entry.entry_id]["lan_runtime"]
    assert runtime is _FakeRuntime.holder["runtime"]
    assert runtime.availability_grace == expected
    await hass.data[DOMAIN][entry.entry_id]["coordinator"].async_shutdown()
