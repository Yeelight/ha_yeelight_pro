"""Entities go unavailable while no transport can carry live state.

Cloud-only entries depend on cloud polling, LAN-only entries on the gateway
socket, and hybrid entries stay available while either one works.
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import pkgutil
import socket
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest

import custom_components.yeelight_pro as integration
from custom_components.yeelight_pro import lan_runtime as lan_runtime_module
from custom_components.yeelight_pro.analytics_sensor import YeelightProAnalyticsSensor
from custom_components.yeelight_pro.binary_sensor import YeelightProBinarySensor
from custom_components.yeelight_pro.button import YeelightProSceneButton
from custom_components.yeelight_pro.climate import YeelightProClimate
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.cover import YeelightProCover
from custom_components.yeelight_pro.device_select import YeelightProDeviceSelect
from custom_components.yeelight_pro.entity import YeelightProEntity
from custom_components.yeelight_pro.event import YeelightProEventEntity
from custom_components.yeelight_pro.fan import YeelightProFan
from custom_components.yeelight_pro.lan_runtime import LanGatewayRuntime
from custom_components.yeelight_pro.light import YeelightProLight
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.node_light import YeelightProNodeLight
from custom_components.yeelight_pro.number import YeelightProDeviceNumber
from custom_components.yeelight_pro.number_group import (
    YeelightProGroupBrightness,
    YeelightProGroupColorTemp,
)
from custom_components.yeelight_pro.select import (
    YeelightProGroupSelect,
    YeelightProRoomSelect,
    YeelightProSceneSelect,
)
from custom_components.yeelight_pro.sensor import YeelightProSensor
from custom_components.yeelight_pro.switch import YeelightProSwitch
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .localization_helpers import CHINESE_LOCALIZER
from .projection_helpers import projection_payload
from .test_event_entity import _event_device
from .test_property_control_entities import _official_two_key_property_control_payload

GROUP = {"id": "g1", "name": "客厅灯组", "online": True, "params": {"p": True, "l": 50}}
ROOM = {"id": "r1", "name": "客厅", "online": True, "params": {"p": True}}
SCENE = {"id": "s1", "name": "回家", "online": True}


def _device(device_id: str, category: str, component_id: str, component_category: str,
            state: dict[str, Any], properties: tuple[str, ...]) -> dict[str, Any]:
    return projection_payload(
        device_id=device_id,
        category=category,
        component_id=component_id,
        component_category=component_category,
        state=state,
        properties=properties,
    )


DEVICES: dict[str, dict[str, Any]] = {
    "light": _device("light", "light", "main_light", "color temperature light",
                     {"p": True}, ("p", "l", "ct")),
    "switch": _device("switch", "relay_switch", "switch_1", "switch control",
                      {"p": True}, ("p",)),
    "binary": _device("binary", "human_sensor", "human_sensor", "human detection sensor",
                      {"mv": True}, ("mv",)),
    "sensor": _device("sensor", "other", "power_meter", "power meter",
                      {"curp": 12}, ("curp",)),
    "cover": _device("cover", "curtain", "curtain", "curtain", {"cp": 10}, ("cp",)),
    "climate": _device("climate", "temp_control", "air_conditioner", "air_conditioner",
                       {"aco": True}, ("aco", "actt", "acct")),
    "fan": _device("fan", "temp_control", "fan_1", "fresh air",
                   {"vmcp": True}, ("vmcp", "vmcf")),
    "controls": _official_two_key_property_control_payload(),
    "panel": _event_device([{"event_id": 1, "name": "click"}]),
}

# Every concrete entity class bound to the main coordinator, built in a state
# where the device/group/scene itself is online.
ENTITY_FACTORIES: dict[type, Callable[[Any], Any]] = {
    YeelightProLight: lambda c: YeelightProLight(c, "light"),
    YeelightProSwitch: lambda c: YeelightProSwitch(c, "switch", component_id="switch_1"),
    YeelightProBinarySensor: lambda c: YeelightProBinarySensor(
        c, "binary", component_id="motion"
    ),
    YeelightProSensor: lambda c: YeelightProSensor(c, "sensor", component_id="current_power"),
    YeelightProCover: lambda c: YeelightProCover(c, "cover"),
    YeelightProClimate: lambda c: YeelightProClimate(c, "climate"),
    YeelightProFan: lambda c: YeelightProFan(c, "fan", component_id="fan_1"),
    YeelightProDeviceNumber: lambda c: YeelightProDeviceNumber(
        c, "controls", component_id="switch_1_rg_number"
    ),
    YeelightProDeviceSelect: lambda c: YeelightProDeviceSelect(
        c, "controls", component_id="switch_1_rd_select"
    ),
    YeelightProEventEntity: lambda c: YeelightProEventEntity(
        c, "panel", component_id="scene_panel"
    ),
    YeelightProGroupLight: lambda c: YeelightProGroupLight(c, "g1"),
    YeelightProNodeLight: lambda c: YeelightProNodeLight(c, "room", "r1"),
    YeelightProGroupBrightness: lambda c: YeelightProGroupBrightness(c, "g1", "客厅灯组"),
    YeelightProGroupColorTemp: lambda c: YeelightProGroupColorTemp(c, "g1", "客厅灯组"),
    YeelightProSceneButton: lambda c: YeelightProSceneButton(c, SCENE),
    YeelightProRoomSelect: lambda c: YeelightProRoomSelect(c, [ROOM]),
    YeelightProGroupSelect: lambda c: YeelightProGroupSelect(c, [GROUP]),
    YeelightProSceneSelect: lambda c: YeelightProSceneSelect(c, [SCENE]),
}


def _online_home(coordinator: Any) -> Any:
    coordinator.get_device.side_effect = lambda device_id: DEVICES.get(str(device_id))
    coordinator.groups = [dict(GROUP)]
    coordinator.rooms = [dict(ROOM)]
    coordinator.scenes = [dict(SCENE)]
    return coordinator


@pytest.mark.parametrize("entity_class", list(ENTITY_FACTORIES), ids=lambda cls: cls.__name__)
def test_entity_follows_transport_availability(mock_coordinator, entity_class) -> None:
    """An online device is available only while a transport is live."""
    entity = ENTITY_FACTORIES[entity_class](_online_home(mock_coordinator))

    mock_coordinator.transport_available = True
    assert entity.available is True

    mock_coordinator.transport_available = False
    assert entity.available is False


def test_every_main_coordinator_entity_is_covered() -> None:
    """A new platform cannot skip the shared transport check unnoticed."""
    discovered = set()
    for module_info in pkgutil.iter_modules(integration.__path__):
        module = importlib.import_module(f"{integration.__name__}.{module_info.name}")
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if (
                cls.__module__ == module.__name__
                and issubclass(cls, CoordinatorEntity)
                and not cls.__name__.startswith("_")
                and cls not in (YeelightProEntity, YeelightProAnalyticsSensor)
            ):
                discovered.add(cls)

    assert discovered == set(ENTITY_FACTORIES)
    assert all(issubclass(cls, YeelightProEntity) for cls in discovered)


def _coordinator(hass, *, cloud: bool) -> YeelightProCoordinator:
    coordinator = YeelightProCoordinator(
        hass, client=MagicMock() if cloud else None, localizer=CHINESE_LOCALIZER
    )
    coordinator.groups = [dict(GROUP)]
    return coordinator


class _Gateway:
    """Fake gateway whose current socket the test can drop."""

    def __init__(self) -> None:
        self.peers: list[Any] = []
        self.refuse = False

    async def open_connection(self, host: str, port: int) -> tuple[Any, Any]:
        if self.refuse:
            raise ConnectionRefusedError
        client, server = socket.socketpair()
        reader, writer = await asyncio.open_connection(sock=client)
        _, peer_writer = await asyncio.open_connection(sock=server)
        self.peers.append(peer_writer)
        return reader, writer

    def drop(self) -> None:
        self.peers[-1].close()


async def _until(predicate: Callable[[], bool]) -> None:
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_lan_drop_and_reconnect_flip_entities(hass, monkeypatch) -> None:
    """A LAN-only entry follows the gateway socket and wakes its entities."""
    monkeypatch.setattr(lan_runtime_module, "_LAN_RECONNECT_DELAY_MIN", 0.01)
    coordinator = _coordinator(hass, cloud=False)
    light = YeelightProGroupLight(coordinator, "g1")
    wakeups: list[bool] = []
    remove_listener = coordinator.async_add_listener(
        lambda: wakeups.append(light.available)
    )
    gateway = _Gateway()
    runtime = LanGatewayRuntime("gateway", open_connection=gateway.open_connection)
    await runtime.async_start(coordinator.async_handle_lan_payload)
    coordinator.set_lan_runtime(runtime)
    try:
        assert light.available is True

        gateway.refuse = True
        gateway.drop()
        await _until(lambda: wakeups == [False])
        assert light.available is False

        gateway.refuse = False
        await _until(lambda: wakeups == [False, True])
        assert light.available is True
    finally:
        remove_listener()
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_hybrid_stays_available_while_either_transport_works(hass) -> None:
    """Cloud polling and the LAN socket each keep a hybrid entry available."""
    coordinator = _coordinator(hass, cloud=True)
    light = YeelightProGroupLight(coordinator, "g1")
    wakeups: list[bool] = []
    remove_listener = coordinator.async_add_listener(
        lambda: wakeups.append(light.available)
    )
    gateway = _Gateway()
    runtime = LanGatewayRuntime("gateway", open_connection=gateway.open_connection)
    await runtime.async_start(coordinator.async_handle_lan_payload)
    coordinator.set_lan_runtime(runtime)
    try:
        coordinator.last_update_success = False
        assert light.available is True  # LAN still carries live state

        coordinator.last_update_success = True
        gateway.refuse = True
        gateway.drop()
        await _until(lambda: not runtime.health.connected)
        assert light.available is True  # cloud polling still works
        assert wakeups == []  # availability did not change, so nothing re-renders

        coordinator.last_update_success = False
        assert light.available is False  # both transports down
    finally:
        remove_listener()
        await runtime.async_stop()


def test_cloud_only_entry_follows_cloud_polling(hass) -> None:
    coordinator = _coordinator(hass, cloud=True)
    light = YeelightProGroupLight(coordinator, "g1")

    assert light.available is True
    coordinator.last_update_success = False
    assert light.available is False
