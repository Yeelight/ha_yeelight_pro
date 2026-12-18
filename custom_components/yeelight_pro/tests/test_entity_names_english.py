"""Entity names follow the Home Assistant system language.

On Simplified Chinese, Yeelight's own text comes first, then ``zh-Hans.json``.
On every other language the names come from ``en.json`` and Yeelight's
Chinese text is never shown. Names people typed stay as typed.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockEntityPlatform,
)

from custom_components.yeelight_pro.canonical.models import PropertyModel
from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.entity_candidates import (
    iter_device_entity_candidates,
    iter_entity_candidates,
)
from custom_components.yeelight_pro.entity_lifecycle import (
    async_reconcile_entity_registry,
)
from custom_components.yeelight_pro.localization import Localizer
from custom_components.yeelight_pro.number import (
    YeelightProDeviceNumber,
    YeelightProGroupBrightness,
)
from custom_components.yeelight_pro.projector.property_control_names import property_label
from custom_components.yeelight_pro.sensor import YeelightProSensor

from .entity_candidate_test_helpers import EntityCandidateTestCoordinator
from .entity_lifecycle_helpers import (
    FakeEntityRegistry,
    lifecycle_coordinator,
    patch_entity_registry,
    registry_entry,
)
from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER
from .projection_helpers import projection_payload


def _named(payload: dict[str, Any], name: str) -> dict[str, Any]:
    payload["name"] = name
    payload["ha_device_instance"]["name"] = name
    payload["ha_device_instance"]["device_info"]["name"] = name
    return payload


def _presence_sensor() -> dict[str, Any]:
    """Return a presence sensor with a battery reading."""
    return _named(
        projection_payload(
            device_id="401",
            category="human_sensor",
            component_id="motion",
            component_category="human body infrared sensor",
            state={"mv": True, "bl": 80},
            properties=("mv", "bl"),
        ),
        "MBR presence",
    )


def _living_room_light(*, transition_name: str | None = None) -> dict[str, Any]:
    """Return the 客厅灯 color light with a default-transition helper."""
    payload = _named(
        projection_payload(
            device_id="501",
            category="light",
            component_id="light",
            component_category="color light",
            state={"p": True, "dd": 300},
            params={"dd": 300},
        ),
        "客厅灯",
    )
    transition: dict[str, Any] = {
        "prop_id": "dd",
        "access": "read_write",
        "property_type": "config",
        "format": "int",
        "value_range": {"min": 0, "max": 10000, "step": 100},
        "unit": "ms",
    }
    if transition_name is not None:
        transition["name"] = transition_name
    payload["ha_product_model"]["components"][0]["properties"] = [
        {"prop_id": "p", "access": "read_write", "property_type": "bool"},
        transition,
    ]
    return payload


def _four_key_switch() -> dict[str, Any]:
    return {
        "device_id": "four-key-1",
        "name": "四键",
        "category": "relay_switch",
        "type": "switch",
        "online": True,
        "params": {"1-sp": True, "2-sp": False, "3-sp": True, "4-sp": False},
    }


def _candidate_names(payload: dict[str, Any], localizer: Localizer) -> dict[str, str | None]:
    return {
        candidate.unique_id: candidate.name
        for candidate in iter_device_entity_candidates(payload, localizer=localizer)
    }


async def _register(hass: HomeAssistant, domain: str, entity: Any) -> er.RegistryEntry:
    """Add one entity through a real EntityPlatform and return its registry entry."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id=f"entry-{domain}")
    entry.add_to_hass(hass)
    platform = MockEntityPlatform(hass, domain=domain, platform_name=DOMAIN)
    platform.config_entry = entry
    await platform.async_add_entities([entity])
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(domain, DOMAIN, entity.unique_id)
    assert entity_id is not None
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    return registry_entry


async def _friendly_name(hass: HomeAssistant, domain: str, entity: Any) -> str:
    """Add one enabled entity and return the friendly name Home Assistant shows."""
    registry_entry = await _register(hass, domain, entity)
    return hass.states.get(registry_entry.entity_id).attributes["friendly_name"]


@pytest.mark.parametrize(
    ("localizer", "expected"),
    [(ENGLISH_LOCALIZER, "MBR presence Battery"), (CHINESE_LOCALIZER, "MBR presence 电量")],
    ids=["en", "zh-Hans"],
)
async def test_battery_sensor_shows_device_name_then_battery_label(
    hass: HomeAssistant,
    mock_coordinator,
    localizer: Localizer,
    expected: str,
) -> None:
    """Home Assistant puts the device name in front of the translated label."""
    mock_coordinator.localizer = localizer
    mock_coordinator.hide_unknown_entities = True
    mock_coordinator.get_device.return_value = _presence_sensor()
    sensor = YeelightProSensor(mock_coordinator, 401, component_id="battery")

    assert await _friendly_name(hass, "sensor", sensor) == expected


@pytest.mark.parametrize(
    ("localizer", "expected"),
    [(ENGLISH_LOCALIZER, "Xyz"), (CHINESE_LOCALIZER, "神秘模式")],
    ids=["en", "zh-Hans"],
)
def test_uncatalogued_property_uses_yeelight_text_only_on_chinese(
    localizer: Localizer,
    expected: str,
) -> None:
    """A property no translation file knows falls back to its identifier on English."""
    prop = PropertyModel(prop_id="xyz", name="神秘模式", desc="神秘模式")

    assert property_label(prop, localizer) == expected


async def test_chinese_device_name_stays_with_english_suffix(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """The device name the user gave in Yeelight is kept; only the suffix is English."""
    mock_coordinator.localizer = ENGLISH_LOCALIZER
    mock_coordinator.get_device.return_value = _living_room_light()
    transition = YeelightProDeviceNumber(mock_coordinator, 501, component_id="light_dd_number")

    registry_entry = await _register(hass, "number", transition)
    device = dr.async_get(hass).async_get(registry_entry.device_id)

    assert device is not None
    assert (device.name, registry_entry.original_name, registry_entry.has_entity_name) == (
        "客厅灯",
        "Default transition time",
        True,
    )


@pytest.mark.parametrize(
    ("localizer", "expected"),
    [(CHINESE_LOCALIZER, "渐变时间"), (ENGLISH_LOCALIZER, "Default transition time")],
    ids=["zh-Hans", "en"],
)
def test_cloud_description_shows_on_chinese_when_it_differs_from_catalog(
    localizer: Localizer,
    expected: str,
) -> None:
    """Chinese systems keep the cloud's wording; English systems use en.json."""
    payload = _living_room_light(transition_name="渐变时间")

    names = _candidate_names(payload, localizer)

    assert names["yeelight_pro_501_light_dd_number"] == expected


def test_switch_channels_render_english_button_labels() -> None:
    """Wireless switch channels read Button N on English."""
    names = _candidate_names(_four_key_switch(), ENGLISH_LOCALIZER)

    assert sorted(name or "" for name in names.values()) == [
        "Button 1",
        "Button 2",
        "Button 3",
        "Button 4",
    ]


def test_group_controls_render_group_name_then_english_control() -> None:
    """A group helper keeps the user's group name and adds the English control name."""
    coordinator = EntityCandidateTestCoordinator(
        data={},
        groups=[{"id": "group_1", "name": "Dining Lights"}],
        house_id=12345,
        localizer=ENGLISH_LOCALIZER,
    )

    names = {
        candidate.name
        for candidate in iter_entity_candidates(coordinator, localizer=ENGLISH_LOCALIZER)
        if candidate.platform == "number"
    }
    brightness = YeelightProGroupBrightness(coordinator, "group_1", "Dining Lights")

    assert names == {"Dining Lights Brightness", "Dining Lights Color temperature"}
    assert brightness.name == "Dining Lights Brightness"


async def test_english_reconcile_rewrites_default_names_and_keeps_user_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On English the stored default name turns English; a name the user typed stays."""
    registry = FakeEntityRegistry([
        registry_entry(
            unique_id="yeelight_pro_401_battery",
            entity_id="sensor.mbr_presence_dian_liang",
            domain="sensor",
            original_name="电量",
        ),
        registry_entry(
            unique_id="yeelight_pro_401_motion",
            entity_id="binary_sensor.mbr_presence_ren_ti_yi_dong",
            domain="binary_sensor",
            original_name="人体移动",
            name="走廊有人",
        ),
    ])
    patch_entity_registry(monkeypatch, registry)
    coordinator = lifecycle_coordinator(
        data={401: _presence_sensor()},
        localizer=ENGLISH_LOCALIZER,
    )

    await async_reconcile_entity_registry(
        SimpleNamespace(),
        SimpleNamespace(entry_id="entry_1"),
        coordinator,
    )

    battery, motion = registry.entries
    assert (battery.entity_id, battery.original_name, battery.name) == (
        "sensor.mbr_presence_dian_liang",
        "Battery",
        None,
    )
    assert (motion.entity_id, motion.original_name, motion.name) == (
        "binary_sensor.mbr_presence_ren_ti_yi_dong",
        "Motion",
        "走廊有人",
    )
