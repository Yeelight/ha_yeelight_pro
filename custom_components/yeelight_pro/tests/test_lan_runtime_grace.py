"""LAN availability grace: entities ride out short gateway drops."""

from __future__ import annotations

import asyncio

import pytest

from custom_components.yeelight_pro import lan_runtime as lan_runtime_module
from custom_components.yeelight_pro.const import (
    CONF_LAN_AVAILABILITY_GRACE,
    DEFAULT_LAN_AVAILABILITY_GRACE,
    MAX_LAN_AVAILABILITY_GRACE,
)
from custom_components.yeelight_pro.core.lan_control import (
    lan_runtime_available,
    lan_runtime_connected,
)
from custom_components.yeelight_pro.lan_runtime import LanGatewayRuntime
from custom_components.yeelight_pro.lan_runtime_start import lan_availability_grace
from custom_components.yeelight_pro.light_group import YeelightProGroupLight

from .config_entry_lifecycle_helpers import make_config_entry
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
