"""Tests for omitting redundant LAN power flag on positive-brightness light writes."""

from __future__ import annotations

import pytest

from homeassistant.core import HomeAssistant

from .lan_control_helpers import _connected_lan_runtime, _coordinator_with_device


@pytest.mark.asyncio
async def test_lan_group_turn_on_with_brightness_omits_power_and_keeps_optimistic_on(
    hass: HomeAssistant,
) -> None:
    """Group LAN writes with positive `l` omit `p: True` while keeping HA optimistic on."""
    coordinator, mock_client = _coordinator_with_device(hass)
    coordinator.groups = [
        {"id": 146, "name": "Test Group", "params": {"p": False, "l": 15, "ct": 2700}}
    ]
    lan_runtime = _connected_lan_runtime()
    coordinator.set_lan_runtime(lan_runtime)

    await coordinator.async_control_group(
        group_id="146",
        params={"p": True, "l": 100, "ct": 4000},
        duration=500,
    )

    lan_runtime.async_set_properties.assert_awaited_once_with(
        [{"id": 146, "nt": 4, "duration": 500, "set": {"l": 100, "ct": 4000}}]
    )
    assert coordinator.groups[0]["params"] == {"p": True, "l": 100, "ct": 4000}
    mock_client.control_group.assert_not_awaited()


@pytest.mark.asyncio
async def test_lan_device_power_omission_respects_positive_brightness_boundary(
    hass: HomeAssistant,
) -> None:
    """Device LAN writes omit `p: True` only when `l > 0`, never for bare/zero/ct-only."""
    coordinator, _mock_client = _coordinator_with_device(hass)
    lan_runtime = _connected_lan_runtime()
    coordinator.set_lan_runtime(lan_runtime)

    await coordinator.async_control_device(67890, {"p": True}, duration=500)
    await coordinator.async_control_device(67890, {"p": True, "l": 0}, duration=500)
    await coordinator.async_control_device(67890, {"p": True, "ct": 3000}, duration=500)
    await coordinator.async_control_device(67890, {"p": True, "l": 50}, duration=500)
    await coordinator.async_control_device(67890, {"p": False}, duration=500)

    sent_sets = [
        call.args[0][0]["set"]
        for call in lan_runtime.async_set_properties.await_args_list
    ]
    assert sent_sets == [
        {"p": True},
        {"p": True, "l": 0},
        {"p": True, "ct": 3000},
        {"l": 50},
        {"p": False},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("node_kind", "collection_name", "node_id", "node_type"),
    [
        ("room", "rooms", "201", 1),
        ("area", "areas", "301", 3),
        ("house", "houses", "5001", 5),
    ],
)
async def test_lan_spatial_nodes_keep_power_flag_even_with_brightness(
    hass: HomeAssistant,
    node_kind: str,
    collection_name: str,
    node_id: str,
    node_type: int,
) -> None:
    """Room/area/house writes keep `p: True` so non-dimmable members still power on."""
    coordinator, _mock_client = _coordinator_with_device(hass)
    setattr(coordinator, collection_name, [{"id": int(node_id), "params": {"p": False}}])
    lan_runtime = _connected_lan_runtime()
    coordinator.set_lan_runtime(lan_runtime)

    await coordinator.async_control_node(
        node_kind,
        node_id,
        {"p": True, "l": 100, "ct": 4000},
        duration=500,
    )

    lan_runtime.async_set_properties.assert_awaited_once_with(
        [
            {
                "id": int(node_id),
                "nt": node_type,
                "duration": 500,
                "set": {"p": True, "l": 100, "ct": 4000},
            }
        ]
    )


@pytest.mark.asyncio
async def test_cloud_fallback_still_sends_power_flag_with_brightness(
    hass: HomeAssistant,
) -> None:
    """Cloud API path must keep `p: True` unchanged when LAN is disconnected."""
    coordinator, mock_client = _coordinator_with_device(hass)
    lan_runtime = _connected_lan_runtime(connected=False)
    coordinator.set_lan_runtime(lan_runtime)

    await coordinator.async_control_device(
        67890,
        {"p": True, "l": 80, "ct": 3500},
        duration=500,
    )

    mock_client.control_device.assert_awaited_once_with(
        12345,
        67890,
        {"p": True, "l": 80, "ct": 3500},
        500,
    )


@pytest.mark.asyncio
async def test_wifi_panel_endpoint_keeps_power_flag_with_brightness(
    hass: HomeAssistant,
) -> None:
    """WiFi panel `device_set.prop` writes must keep `p: True` alongside `l`."""
    coordinator, _mock_client = _coordinator_with_device(hass)
    lan_runtime = _connected_lan_runtime()
    lan_runtime.endpoint_kind = "wifi_panel"
    coordinator.set_lan_runtime(lan_runtime)

    await coordinator.async_control_device(
        67890,
        {"p": True, "l": 50},
        duration=500,
    )

    lan_runtime.async_set_properties.assert_awaited_once_with(
        [{"id": 67890, "nt": 2, "duration": 500, "set": {"p": True, "l": 50}}]
    )
