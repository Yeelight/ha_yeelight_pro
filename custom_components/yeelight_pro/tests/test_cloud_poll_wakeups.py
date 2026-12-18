"""A cloud poll must wake only the entities whose data it changed."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core import coordinator_runtime
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.exceptions import ConnectionError
from custom_components.yeelight_pro.core.poll_wakeups import DYNAMIC_ENTITY_CONTEXT

from .coordinator_helpers import _client_with_payloads
from .localization_helpers import CHINESE_LOCALIZER


def _lamp(device_id: int, *, power: bool = False, name: str | None = None) -> dict[str, Any]:
    """Build one cloud device row for a lamp."""
    return {
        "id": device_id,
        "name": name or f"Lamp {device_id}",
        "category": "light",
        "pid": 100,
        "properties": [{"propId": "p", "value": power}, {"propId": "l", "value": 20}],
    }


def _group(*, power: bool) -> dict[str, Any]:
    """Build one cloud light group row."""
    return {"id": 3001, "name": "Living group", "params": {"p": power}}


class _Listeners:
    """One listener per node, plus one with no node like house-level selects."""

    def __init__(self, coordinator: YeelightProCoordinator) -> None:
        """Register the listeners on the coordinator."""
        self.lamp_1 = MagicMock()
        self.lamp_2 = MagicMock()
        self.group = MagicMock()
        self.dynamic = MagicMock()
        self.unbound = MagicMock()
        self._removers = [
            coordinator.async_add_listener(self.lamp_1, ("device", "1")),
            coordinator.async_add_listener(self.lamp_2, ("device", "2")),
            coordinator.async_add_listener(self.group, ("group", "3001")),
            coordinator.async_add_listener(self.dynamic, DYNAMIC_ENTITY_CONTEXT),
            coordinator.async_add_listener(self.unbound),
        ]

    @property
    def all(self) -> list[MagicMock]:
        """Return every registered listener."""
        return [self.lamp_1, self.lamp_2, self.group, self.dynamic, self.unbound]

    @property
    def woken(self) -> list[MagicMock]:
        """Return the listeners called since the last reset."""
        return [listener for listener in self.all if listener.called]

    def reset(self) -> None:
        """Forget earlier calls."""
        for listener in self.all:
            listener.reset_mock()

    def remove(self) -> None:
        """Unregister every listener."""
        for remove in self._removers:
            remove()


async def _polled(
    hass: HomeAssistant,
    client: MagicMock,
) -> tuple[YeelightProCoordinator, _Listeners]:
    """Return a cloud coordinator after its first poll, with listeners attached."""
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    await coordinator.async_refresh()
    listeners = _Listeners(coordinator)
    return coordinator, listeners


async def _finish(coordinator: YeelightProCoordinator, listeners: _Listeners) -> None:
    """Detach listeners and stop the coordinator."""
    listeners.remove()
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_idle_poll_wakes_no_listener(hass: HomeAssistant) -> None:
    """A poll that returns the same data as the previous one wakes nothing."""
    client = _client_with_payloads(devices=[[_lamp(1), _lamp(2)]] * 3)
    coordinator, listeners = await _polled(hass, client)

    await coordinator.async_refresh()
    await coordinator.async_refresh()

    assert listeners.woken == []
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_poll_wakes_only_the_changed_device(hass: HomeAssistant) -> None:
    """A lamp switched outside HA wakes that lamp and the entity scan, nothing else."""
    client = _client_with_payloads(
        devices=[[_lamp(1), _lamp(2)], [_lamp(1, power=True), _lamp(2)]]
    )
    coordinator, listeners = await _polled(hass, client)

    await coordinator.async_refresh()

    assert listeners.woken == [listeners.lamp_1, listeners.dynamic]
    assert coordinator.get_device(1)["params"]["p"] is True
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_poll_wakes_only_the_changed_group(hass: HomeAssistant) -> None:
    """A light group switched outside HA wakes that group's entities only."""
    client = _client_with_payloads(devices=[[_lamp(1), _lamp(2)]] * 2)
    client.get_groups.side_effect = [[_group(power=False)], [_group(power=True)]]
    coordinator, listeners = await _polled(hass, client)

    await coordinator.async_refresh()

    assert listeners.woken == [listeners.group]
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_poll_wakes_everything_when_scenes_change(hass: HomeAssistant) -> None:
    """Scene, room and house rows have listeners without a node, so wake all."""
    client = _client_with_payloads(
        devices=[[_lamp(1), _lamp(2)]] * 2,
        scenes=[[{"id": 9, "name": "Movie", "state": 0}], [{"id": 9, "name": "Movie", "state": 1}]],
    )
    coordinator, listeners = await _polled(hass, client)

    await coordinator.async_refresh()

    assert listeners.woken == listeners.all
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_poll_wakes_everything_on_topology_change(hass: HomeAssistant) -> None:
    """A renamed device changes topology; registry sync and every entity must run."""
    client = _client_with_payloads(
        devices=[[_lamp(1), _lamp(2)], [_lamp(1, name="Desk"), _lamp(2)]]
    )
    coordinator, listeners = await _polled(hass, client)
    generation = coordinator.topology_generation

    await coordinator.async_refresh()

    assert coordinator.topology_generation == generation + 1
    assert listeners.woken == listeners.all
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_failed_and_recovered_polls_wake_everything(hass: HomeAssistant) -> None:
    """Availability follows poll success, so both transitions wake every entity."""
    client = _client_with_payloads(devices=[[_lamp(1), _lamp(2)]] * 3)
    client.get_devices.side_effect = [
        [_lamp(1), _lamp(2)],
        ConnectionError("offline"),
        [_lamp(1), _lamp(2)],
    ]
    coordinator, listeners = await _polled(hass, client)

    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert listeners.woken == listeners.all

    listeners.reset()
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert listeners.woken == listeners.all
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_poll_scope_does_not_narrow_later_notifications(hass: HomeAssistant) -> None:
    """After a poll, a plain notification from another path still wakes all."""
    client = _client_with_payloads(devices=[[_lamp(1), _lamp(2)]] * 2)
    coordinator, listeners = await _polled(hass, client)
    await coordinator.async_refresh()

    coordinator.async_update_listeners()

    assert listeners.woken == listeners.all
    await _finish(coordinator, listeners)


@pytest.mark.asyncio
async def test_repeated_lan_topology_does_not_refresh_cloud_again(
    hass: HomeAssistant,
) -> None:
    """A cloud entry with LAN control refreshes once per distinct gateway topology."""
    topology = {
        "id": 1,
        "method": "gateway_post.topology",
        "nodes": [{"id": 1001, "nt": 2, "type": 3, "n": "Local Light"}],
    }
    coordinator = YeelightProCoordinator(hass=hass, client=MagicMock(), house_id=1, localizer=CHINESE_LOCALIZER)
    refreshes: list[None] = []

    async def _refresh() -> None:
        """Record one scheduled cloud refresh."""
        refreshes.append(None)

    coordinator.async_refresh_from_lan_topology = _refresh  # type: ignore[method-assign]

    await coordinator.async_handle_lan_payload(topology)
    await coordinator.async_handle_lan_payload({**topology, "id": 2})
    await hass.async_block_till_done()
    assert len(refreshes) == 1

    renamed = {**topology, "id": 3, "nodes": [{**topology["nodes"][0], "n": "Desk Light"}]}
    await coordinator.async_handle_lan_payload(renamed)
    await hass.async_block_till_done()
    assert len(refreshes) == 2
    await coordinator.async_shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize(("refresh_succeeds", "expected_refreshes"), [(True, 1), (False, 2)])
async def test_same_lan_topology_retries_only_after_a_failed_cloud_refresh(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    refresh_succeeds: bool,
    expected_refreshes: int,
) -> None:
    """A repeated gateway topology is skipped only when its cloud refresh succeeded."""
    topology = {
        "id": 1,
        "method": "gateway_post.topology",
        "nodes": [{"id": 1001, "nt": 2, "type": 3, "n": "Local Light"}],
    }
    coordinator = YeelightProCoordinator(hass=hass, client=MagicMock(), house_id=1, localizer=CHINESE_LOCALIZER)
    refreshes: list[None] = []
    real_sleep = asyncio.sleep

    async def _no_coalescing_delay(_delay: float) -> None:
        """Skip the coalescing delay while still yielding to the loop."""
        await real_sleep(0)

    async def _cloud_refresh() -> None:
        """Record one cloud refresh and report its outcome."""
        refreshes.append(None)
        coordinator.last_update_success = refresh_succeeds

    monkeypatch.setattr(coordinator_runtime.asyncio, "sleep", _no_coalescing_delay)
    coordinator._async_refresh_coordinator_data = _cloud_refresh  # type: ignore[method-assign]

    await coordinator.async_handle_lan_payload(topology)
    await hass.async_block_till_done()
    await coordinator.async_handle_lan_payload({**topology, "id": 2})
    await hass.async_block_till_done()

    assert len(refreshes) == expected_refreshes
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_control_finished_after_a_poll_wakes_the_device(hass: HomeAssistant) -> None:
    """A poll that lands while a cloud control is in flight must not leave the old state shown."""
    client = _client_with_payloads(devices=[[_lamp(1), _lamp(2)]] * 3)
    coordinator, listeners = await _polled(hass, client)
    shown: list[Any] = []
    listeners.lamp_1.side_effect = lambda: shown.append(coordinator.get_device(1)["params"]["p"])

    async def _control_while_polling(*_: Any) -> None:
        """The cloud reports the old state to a poll that runs during the control call."""
        await coordinator.async_refresh()

    client.control_device.side_effect = _control_while_polling
    await coordinator.async_control_device(1, {"p": True})
    await coordinator.async_refresh()

    assert shown[-1] is True
    await _finish(coordinator, listeners)
