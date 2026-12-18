"""Cloud polls must correct pushed or HA-written state once the cloud has caught up."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core import runtime_state
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.runtime_state import (
    RUNTIME_OVERRIDE_GRACE_SECONDS,
)

from .coordinator_helpers import _client_with_payloads
from .localization_helpers import CHINESE_LOCALIZER


class _Clock:
    """Monotonic clock the tests advance by hand."""

    def __init__(self) -> None:
        """Start the clock at an arbitrary positive time."""
        self.now = 1000.0

    def __call__(self) -> float:
        """Return the current fake monotonic time."""
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    """Drive the runtime state store's clock from the test."""
    fake = _Clock()
    monkeypatch.setattr(runtime_state, "monotonic", fake)
    return fake


def _lamp(*, power: bool, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build one cloud device row for a lamp."""
    properties = [{"propId": "p", "value": power}, {"propId": "l", "value": 20}]
    properties += [{"propId": key, "value": value} for key, value in (extra or {}).items()]
    return {"id": 1, "name": "Lamp", "category": "light", "pid": 100, "properties": properties}


def _power(coordinator: YeelightProCoordinator) -> Any:
    """Return the lamp's power as the coordinator currently holds it."""
    device = coordinator.get_device(1)
    assert device is not None
    return device["params"]["p"]


async def _push_power(coordinator: YeelightProCoordinator, power: bool) -> None:
    """Apply one cloud WebSocket property push for the lamp."""
    await coordinator.async_handle_push_payload(
        {"type": "prop", "nodes": [{"id": 1, "nt": 2, "params": {"p": power}}]}
    )


@pytest.mark.asyncio
async def test_poll_shows_outside_change_after_ha_control(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """Live updates off: HA turns the lamp on, a wall switch turns it off, the poll must show off."""
    client = _client_with_payloads(devices=[[_lamp(power=False)], [_lamp(power=False)]])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    await coordinator.async_control_device(1, {"p": True})
    assert _power(coordinator) is True

    clock.now += RUNTIME_OVERRIDE_GRACE_SECONDS + 1
    await coordinator.async_refresh()

    assert _power(coordinator) is False
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_corrects_missed_push(hass: HomeAssistant, clock: _Clock) -> None:
    """A push turned the lamp off; the push that turned it back on was missed; the poll must show on."""
    client = _client_with_payloads(devices=[[_lamp(power=True)], [_lamp(power=True)]])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    await _push_power(coordinator, False)

    clock.now += RUNTIME_OVERRIDE_GRACE_SECONDS + 1
    await coordinator.async_refresh()

    assert _power(coordinator) is True
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_within_grace_keeps_fresh_ha_control(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """A poll that may predate the cloud catching up must not flip a just-sent command back."""
    client = _client_with_payloads(devices=[[_lamp(power=False)], [_lamp(power=False)]])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    await coordinator.async_control_device(1, {"p": True})

    clock.now += RUNTIME_OVERRIDE_GRACE_SECONDS - 1
    await coordinator.async_refresh()

    assert _power(coordinator) is True
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_keeps_pushed_property_the_cloud_does_not_return(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """A pushed property the poll does not read has no fresher source, so it stays."""
    client = _client_with_payloads(devices=[[_lamp(power=True)], [_lamp(power=True)]])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    await coordinator.async_handle_push_payload(
        {"type": "prop", "nodes": [{"id": 1, "nt": 2, "params": {"ct": 4000}}]}
    )

    clock.now += RUNTIME_OVERRIDE_GRACE_SECONDS + 1
    await coordinator.async_refresh()

    device = coordinator.get_device(1)
    assert device is not None
    assert device["params"]["ct"] == 4000
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_keeps_push_that_arrives_while_the_poll_is_fetching(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """The grace window counts from when the poll started, so a push during a slow fetch survives."""
    client = _client_with_payloads(devices=[[_lamp(power=False)]])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()

    async def _slow_fetch(_house_id: int) -> list[dict[str, Any]]:
        """Deliver a push mid-fetch, then let the fetch outlast the grace window."""
        await _push_power(coordinator, True)
        clock.now += RUNTIME_OVERRIDE_GRACE_SECONDS + 1
        return [_lamp(power=False)]

    client.get_devices.side_effect = _slow_fetch
    await coordinator.async_refresh()

    assert _power(coordinator) is True
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_shows_device_back_online_after_pushed_offline(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """A push marked the lamp offline; once settled, the poll's online state wins."""
    client = _client_with_payloads(devices=[[_lamp(power=True)], [_lamp(power=True)]])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    await coordinator.async_handle_push_payload(
        {"type": "prop", "nodes": [{"id": 1, "nt": 2, "params": {"o": False}}]}
    )
    device = coordinator.get_device(1)
    assert device is not None and device["online"] is False

    clock.now += RUNTIME_OVERRIDE_GRACE_SECONDS + 1
    await coordinator.async_refresh()

    device = coordinator.get_device(1)
    assert device is not None
    assert device["online"] is True
    await coordinator.async_shutdown()
