"""Cloud polls must give light groups their state, colour mode and kelvin range from the cloud row."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from homeassistant.components.light import ColorMode
from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.core import group_rows
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.group_rows import GROUP_WRITE_GRACE_SECONDS
from custom_components.yeelight_pro.core.runtime_state import carry_runtime_state_into_nodes
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.number import (
    YeelightProGroupBrightness,
    YeelightProGroupColorTemp,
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
    """Drive the group write hold's clock from the test."""
    fake = _Clock()
    monkeypatch.setattr(group_rows, "monotonic", fake)
    return fake


def _cloud_group(*, power: bool = False, online: bool = True) -> dict[str, Any]:
    """Build one cloud group row shaped like the real group list response."""
    return {
        "id": "7001",
        "name": "Bed Spotlights",
        "category": "light",
        "nodeType": 4,
        "properties": [
            {"propId": "p", "format": "boolean", "operators": ["set", "toggle"], "value": power},
            {
                "propId": "l",
                "format": "uint8",
                "unit": "%",
                "valueRange": {"min": 1, "max": 100, "step": 1},
                "value": 18,
            },
            {
                "propId": "ct",
                "format": "uint8",
                "unit": "k",
                "valueRange": {"min": 3000, "max": 5700, "step": 1},
                "value": 3016,
            },
            {"propId": "o", "format": "boolean", "operators": [], "value": online},
        ],
    }


async def _polled(hass: HomeAssistant, *rows: dict[str, Any]) -> YeelightProCoordinator:
    """Return a coordinator after one cloud poll that returned the given group rows."""
    client = _client_with_payloads(devices=[[], [], []])
    coordinator = YeelightProCoordinator(hass, client, house_id=1, localizer=CHINESE_LOCALIZER)
    _set_cloud_groups(coordinator, *rows)
    await coordinator.async_refresh()
    return coordinator


def _set_cloud_groups(coordinator: YeelightProCoordinator, *rows: dict[str, Any]) -> None:
    """Make each later cloud poll return fresh copies of the given group rows."""

    async def _get_groups(_house_id: int) -> list[dict[str, Any]]:
        """Return new row objects, as a real response would."""
        return deepcopy(list(rows))

    assert coordinator.client is not None
    coordinator.client.get_groups.side_effect = _get_groups  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_poll_reads_group_state_from_properties(hass: HomeAssistant) -> None:
    """The group light and numbers show the cloud's power, brightness and colour temperature."""
    coordinator = await _polled(hass, _cloud_group(power=True))

    light = YeelightProGroupLight(coordinator, "7001")
    assert light.is_on is True
    assert light.brightness == round(18 * 255 / 100)
    assert light.color_temp_kelvin == 3016
    assert YeelightProGroupBrightness(coordinator, "7001", "g").native_value == 18
    assert YeelightProGroupColorTemp(coordinator, "7001", "g").native_value == 3016
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_group_colour_mode_and_kelvin_range_come_from_cloud_specs(
    hass: HomeAssistant,
) -> None:
    """A colour-temperature group offers colour temperature, bounded by the cloud's range."""
    coordinator = await _polled(hass, _cloud_group())

    light = YeelightProGroupLight(coordinator, "7001")
    assert light.supported_color_modes == {ColorMode.COLOR_TEMP}
    assert light.color_mode == ColorMode.COLOR_TEMP
    assert (light.min_color_temp_kelvin, light.max_color_temp_kelvin) == (3000, 5700)
    color_temp = YeelightProGroupColorTemp(coordinator, "7001", "g")
    assert (color_temp.native_min_value, color_temp.native_max_value) == (3000, 5700)
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_group_offline_in_cloud_is_unavailable(hass: HomeAssistant) -> None:
    """A group the cloud reports offline is unavailable in HA."""
    coordinator = await _polled(hass, _cloud_group(online=False))

    assert YeelightProGroupLight(coordinator, "7001").available is False
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_within_grace_keeps_fresh_ha_group_control(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """A poll landing before the cloud reflects HA's command must not flip the group back."""
    coordinator = await _polled(hass, _cloud_group(power=False))
    await coordinator.async_control_group("7001", {"p": True})

    clock.now += GROUP_WRITE_GRACE_SECONDS - 1
    await coordinator.async_refresh()

    assert YeelightProGroupLight(coordinator, "7001").is_on is True
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_after_grace_shows_outside_group_change(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """HA turns the group on, something outside HA turns it off; the settled poll shows off."""
    coordinator = await _polled(hass, _cloud_group(power=False))
    await coordinator.async_control_group("7001", {"p": True})
    _set_cloud_groups(coordinator, _cloud_group(power=False))

    clock.now += GROUP_WRITE_GRACE_SECONDS + 1
    await coordinator.async_refresh()

    assert YeelightProGroupLight(coordinator, "7001").is_on is False
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_held_value_the_cloud_does_not_report_expires(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """A value HA sent that the cloud row never carries is not shown forever."""
    row = _cloud_group()
    row["properties"] = [item for item in row["properties"] if item["propId"] != "ct"]
    coordinator = await _polled(hass, row)
    await coordinator.async_control_group("7001", {"ct": 4000})
    color_temp = YeelightProGroupColorTemp(coordinator, "7001", "g")
    assert color_temp.native_value == 4000

    clock.now += GROUP_WRITE_GRACE_SECONDS + 1
    await coordinator.async_refresh()

    assert color_temp.native_value is None
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_shows_group_change_made_outside_ha(hass: HomeAssistant) -> None:
    """With no HA write pending, each poll shows the cloud's current group power."""
    coordinator = await _polled(hass, _cloud_group(power=False))
    _set_cloud_groups(coordinator, _cloud_group(power=True))

    await coordinator.async_refresh()

    assert YeelightProGroupLight(coordinator, "7001").is_on is True
    await coordinator.async_shutdown()


def test_lan_topology_rebuild_keeps_cloud_group_specs() -> None:
    """A gateway topology row has values but no specs; it keeps the cloud's colour mode and range."""
    cloud_row = group_rows.cloud_group_row(_cloud_group())
    lan_row: dict[str, Any] = {"id": 7001, "name": "Bed Spotlights", "params": {"p": True}}

    carry_runtime_state_into_nodes([lan_row], [cloud_row])

    coordinator = type("C", (), {"groups": [lan_row]})()
    light = YeelightProGroupLight(coordinator, "7001")  # type: ignore[arg-type]
    assert light.supported_color_modes == {ColorMode.COLOR_TEMP}
    assert light.max_color_temp_kelvin == 5700


def _rgb_cloud_group(*, mode: int) -> dict[str, Any]:
    """Build an RGB group row, using the property shape the cloud sends for an RGB bulb."""
    row = _cloud_group(power=True)
    row["properties"] = [
        item for item in row["properties"] if item["propId"] != "ct"
    ] + [
        {
            "propId": "c",
            "format": "uint8",
            "unit": "rgb",
            "valueRange": {"min": 0, "max": 16777215, "step": 1},
            "value": 0xFF2248,
        },
        {
            "propId": "m",
            "format": "enum",
            "valueList": [{"code": "1"}, {"code": "2"}],
            "value": mode,
        },
        {
            "propId": "ct",
            "format": "uint8",
            "unit": "k",
            "valueRange": {"min": 1700, "max": 6500, "step": 1},
            "value": 3253,
        },
    ]
    return row


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "color_mode"), [(1, ColorMode.RGB), (2, ColorMode.COLOR_TEMP)])
async def test_rgb_group_offers_colour_and_follows_cloud_mode(
    hass: HomeAssistant,
    mode: int,
    color_mode: ColorMode,
) -> None:
    """An RGB group offers colour and colour temperature, and shows the mode the cloud reports."""
    coordinator = await _polled(hass, _rgb_cloud_group(mode=mode))

    light = YeelightProGroupLight(coordinator, "7001")
    assert light.supported_color_modes == {ColorMode.RGB, ColorMode.COLOR_TEMP}
    assert light.color_mode == color_mode
    assert light.rgb_color == (0xFF, 0x22, 0x48)
    assert (light.min_color_temp_kelvin, light.max_color_temp_kelvin) == (1700, 6500)
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_rgb_group_turn_on_sends_colour(hass: HomeAssistant) -> None:
    """Setting a colour on an RGB group sends it as the cloud's packed c value."""
    coordinator = await _polled(hass, _rgb_cloud_group(mode=2))
    assert coordinator.client is not None
    light = YeelightProGroupLight(coordinator, "7001")

    await light.async_turn_on(rgb_color=(0, 128, 255))

    _house_id, _group_id, params, _duration = coordinator.client.control_group.await_args.args  # type: ignore[attr-defined]
    assert params == {"p": True, "c": 0x0080FF}
    await coordinator.async_shutdown()


async def _push_group_power(coordinator: YeelightProCoordinator, power: bool) -> None:
    """Apply one gateway or cloud push that sets the group's power."""
    await coordinator.async_handle_push_payload(
        {"type": "prop", "nodes": [{"id": 7001, "nt": 4, "params": {"p": power}}]}
    )


@pytest.mark.asyncio
async def test_poll_within_grace_keeps_push_newer_than_ha_write(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """HA turns the group on, a wall switch turns it off; a lagging poll must not show on again."""
    coordinator = await _polled(hass, _cloud_group(power=False))
    await coordinator.async_control_group("7001", {"p": True})
    _set_cloud_groups(coordinator, _cloud_group(power=True))
    clock.now += 3
    await _push_group_power(coordinator, False)

    clock.now += 3
    await coordinator.async_refresh()

    assert YeelightProGroupLight(coordinator, "7001").is_on is False
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_poll_within_grace_keeps_pushed_group_change(
    hass: HomeAssistant,
    clock: _Clock,
) -> None:
    """A pushed group change survives a poll that lands before the cloud reflects it."""
    coordinator = await _polled(hass, _cloud_group(power=False))
    await _push_group_power(coordinator, True)

    clock.now += GROUP_WRITE_GRACE_SECONDS - 1
    await coordinator.async_refresh()

    assert YeelightProGroupLight(coordinator, "7001").is_on is True
    await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_rgb_group_listing_colour_without_a_value_still_sends_colour(
    hass: HomeAssistant,
) -> None:
    """A colour the cloud lists only as a spec still counts as supported when sending."""
    row = _rgb_cloud_group(mode=2)
    for item in row["properties"]:
        if item["propId"] == "c":
            del item["value"]
    coordinator = await _polled(hass, row)
    assert coordinator.client is not None

    await YeelightProGroupLight(coordinator, "7001").async_turn_on(rgb_color=(0, 128, 255))

    _house_id, _group_id, params, _duration = coordinator.client.control_group.await_args.args  # type: ignore[attr-defined]
    assert params["c"] == 0x0080FF
    await coordinator.async_shutdown()


@pytest.mark.parametrize(
    "value_range",
    [
        {"min": 5000, "max": 5000},
        {"min": 6500, "max": 2700},
        {"min": "warm", "max": 6500},
        {"max": 6500},
    ],
)
def test_invalid_cloud_range_falls_back_to_default_kelvin(value_range: dict[str, Any]) -> None:
    """A colour temperature range the cloud sends that is empty, reversed or unreadable is ignored."""
    row = _cloud_group()
    next(item for item in row["properties"] if item["propId"] == "ct")["valueRange"] = value_range
    coordinator = type("C", (), {"groups": [group_rows.cloud_group_row(row)]})()

    light = YeelightProGroupLight(coordinator, "7001")  # type: ignore[arg-type]

    assert (light.min_color_temp_kelvin, light.max_color_temp_kelvin) == (2700, 6500)
