"""A command the gateway took but did not confirm is not sent again through the cloud."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.exceptions import CommandError

from .lan_control_helpers import _connected_lan_runtime, _coordinator_with_device

Command = Callable[[YeelightProCoordinator], Awaitable[None]]

COMMANDS: dict[str, Command] = {
    "device": lambda coordinator: coordinator.async_control_device(67890, {"p": True}),
    "group": lambda coordinator: coordinator.async_control_group("3001", {"p": True}),
    "room": lambda coordinator: coordinator.async_control_room(201, {"p": True}),
}


@pytest.mark.parametrize("command", COMMANDS.values(), ids=COMMANDS)
@pytest.mark.parametrize("answer", [None, {"result": "error"}], ids=["no answer", "error"])
async def test_unconfirmed_gateway_command_raises_without_a_cloud_call(
    hass: HomeAssistant, command: Command, answer: dict[str, Any] | None
) -> None:
    coordinator, client = _coordinator_with_device(hass)
    gateway = _connected_lan_runtime()
    gateway.async_set_properties.return_value = answer
    coordinator.set_lan_runtime(gateway)

    with pytest.raises(CommandError):
        await command(coordinator)

    gateway.async_set_properties.assert_awaited_once()
    assert client.method_calls == []


@pytest.mark.parametrize("command", COMMANDS.values(), ids=COMMANDS)
async def test_command_goes_to_the_cloud_while_the_gateway_is_disconnected(
    hass: HomeAssistant, command: Command
) -> None:
    coordinator, client = _coordinator_with_device(hass)
    gateway = _connected_lan_runtime(connected=False)
    coordinator.set_lan_runtime(gateway)

    await command(coordinator)

    gateway.async_set_properties.assert_not_awaited()
    assert len(client.method_calls) == 1
