"""One panel press is one event, whether the cloud, the gateway or both report it."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from homeassistant.core import HomeAssistant, callback

from custom_components.yeelight_pro.const import ATTR_COMPONENT_ID, DEVICE_EVENT_TYPE
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.startup_fallback import mark_coordinator_lan_only

from .localization_helpers import CHINESE_LOCALIZER

PANEL_ID = 331915


class _Presses:
    """Deliver panel presses and collect the events they fire."""

    def __init__(self, hass: HomeAssistant, coordinator: YeelightProCoordinator) -> None:
        self._hass = hass
        self.coordinator = coordinator
        self.fired: list[str] = []
        self._message = 0

        @callback
        def _collect(event: Any) -> None:
            self.fired.append(event.data[ATTR_COMPONENT_ID])

        hass.bus.async_listen(DEVICE_EVENT_TYPE, _collect)

    async def gateway(self, key: int = 1) -> None:
        """Report one press through the gateway."""
        self._message += 1
        await self.coordinator.async_handle_lan_payload({
            "id": self._message,
            "method": "gateway_post.event",
            "nodes": [
                {"id": PANEL_ID, "nt": 2, "value": "panel.click", "params": {"key": key, "count": 1}}
            ],
        })
        await self._hass.async_block_till_done()

    async def cloud(self, **node: Any) -> None:
        """Report one press of button 1, or as ``node`` says, through the cloud."""
        self._message += 1
        await self.coordinator.async_handle_push_payload({
            "type": "event",
            "msgId": f"message-{self._message}",
            "nodes": [{"id": PANEL_ID, "nt": 2, "event": 1, "params": {"key": 1}, **node}],
        })
        await self._hass.async_block_till_done()


def _presses(hass: HomeAssistant, client: Any) -> _Presses:
    coordinator = YeelightProCoordinator(
        hass, client, house_id=12345, localizer=CHINESE_LOCALIZER
    )
    coordinator.devices = {
        PANEL_ID: {
            "id": PANEL_ID,
            "device_id": PANEL_ID,
            "ha_product_model": {
                "components": [
                    {"component_id": f"button_{key}", "index": key, "events": [{"name": "click"}]}
                    for key in (1, 2)
                ]
            },
        }
    }
    return _Presses(hass, coordinator)


@pytest.fixture
def presses(hass: HomeAssistant) -> _Presses:
    """Return a cloud entry that also hears its gateway."""
    return _presses(hass, MagicMock())


@pytest.fixture
def clock() -> Iterator[MagicMock]:
    """Control the time between two reports."""
    with patch(
        "custom_components.yeelight_pro.core.event_transports.monotonic", return_value=100.0
    ) as now:
        yield now


@pytest.mark.parametrize("order", [("gateway", "cloud"), ("cloud", "gateway")])
async def test_press_reported_by_both_fires_once(presses: _Presses, order: tuple[str, str]) -> None:
    for transport in order:
        await getattr(presses, transport)()

    assert presses.fired == ["button_1"]


@pytest.mark.parametrize(
    "order",
    [
        ("gateway", "cloud", "gateway", "cloud"),
        ("gateway", "gateway", "cloud", "cloud"),
        ("cloud", "gateway", "gateway", "cloud"),
    ],
)
async def test_two_presses_in_a_row_fire_twice(
    presses: _Presses, order: tuple[str, ...]
) -> None:
    for transport in order:
        await getattr(presses, transport)()

    assert presses.fired == ["button_1", "button_1"]


@pytest.mark.parametrize("transport", ["gateway", "cloud"])
async def test_press_reported_by_one_transport_fires(presses: _Presses, transport: str) -> None:
    await getattr(presses, transport)()

    assert presses.fired == ["button_1"]


async def test_different_buttons_both_fire(presses: _Presses) -> None:
    await presses.gateway(key=2)
    await presses.cloud()

    assert presses.fired == ["button_2", "button_1"]


async def test_cloud_report_that_names_only_the_component_is_recognised(
    presses: _Presses,
) -> None:
    await presses.gateway(key=2)
    await presses.cloud(componentId="button_2", params={})

    assert presses.fired == ["button_2"]


async def test_cloud_report_without_a_button_is_recognised(presses: _Presses) -> None:
    await presses.gateway(key=2)
    await presses.cloud(params={})

    assert presses.fired == ["button_2"]


async def test_later_press_from_the_other_transport_fires(
    presses: _Presses, clock: MagicMock
) -> None:
    await presses.gateway()
    clock.return_value += 60
    await presses.cloud()

    assert presses.fired == ["button_1", "button_1"]


@pytest.mark.parametrize("degraded", [False, True], ids=["LAN entry", "cloud down"])
async def test_entry_that_hears_only_its_gateway_fires_once(
    hass: HomeAssistant, degraded: bool
) -> None:
    presses = _presses(hass, MagicMock() if degraded else None)
    if degraded:
        mark_coordinator_lan_only(presses.coordinator)

    await presses.gateway()

    assert presses.fired == ["button_1"]


async def test_unknown_report_preserves_exact_button_matches(presses: _Presses) -> None:
    await presses.gateway(1)
    await presses.gateway(2)
    await presses.cloud(params={})
    await presses.cloud()

    assert presses.fired == ["button_1", "button_2"]


async def test_unknown_cloud_press_cannot_hide_gateway_button(presses: _Presses) -> None:
    await presses.cloud(params={})
    await presses.gateway(2)

    assert presses.fired == ["node_type_2", "button_2"]
