"""The startup entity_id migration never moves a tagged English entity_id.

Each entity registers on a fresh registry, then registry maintenance runs
twice, the way it does on setup and again on the next refresh.
"""

from __future__ import annotations

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.yeelight_pro.localization import Localizer
from custom_components.yeelight_pro.number import YeelightProDeviceNumber
from custom_components.yeelight_pro.sensor import YeelightProSensor
from custom_components.yeelight_pro.switch import YeelightProSwitch

from .entity_id_english_helpers import (
    TAG,
    add_entities,
    maintain_twice,
    new_config_entry,
    registered_entry,
    use_devices,
)
from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER
from .test_entity_lifecycle_entity_id_languages import (
    _angle_light,
    _generic_switch,
    _presence_sensor,
)


async def test_new_switch_channel_keeps_english_entity_id_through_maintenance(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """A channel ID ending in a number is not mistaken for a legacy bare-number ID."""
    use_devices(hass, mock_coordinator, "en", ENGLISH_LOCALIZER, [_generic_switch()])
    entry = new_config_entry(hass)
    switch = YeelightProSwitch(mock_coordinator, 711884747, component_id="switch_1")
    await add_entities(hass, entry, "switch", [switch])

    entity_ids = await maintain_twice(hass, entry, mock_coordinator, "switch", switch)

    assert entity_ids == ["switch.m1_circuit_1"] * 2


async def test_new_disabled_config_number_is_tagged_and_keeps_english_entity_id(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """A default-disabled helper is tagged when its entry is created and never moves."""
    use_devices(hass, mock_coordinator, "en", ENGLISH_LOCALIZER, [_angle_light()])
    entry = new_config_entry(hass)
    beam_angle = YeelightProDeviceNumber(mock_coordinator, 402, component_id="light_angle_number")
    await add_entities(hass, entry, "number", [beam_angle])
    registry_entry = registered_entry(hass, "number", beam_angle)

    entity_ids = await maintain_twice(hass, entry, mock_coordinator, "number", beam_angle)

    assert (registry_entry.disabled_by, registry_entry.options) == (
        er.RegistryEntryDisabler.INTEGRATION,
        TAG,
    )
    assert entity_ids == ["number.mbr_cove_beam_angle"] * 2


def _relabelled(localizer: Localizer, key: str, text: str) -> Localizer:
    """Return ``localizer`` with one English label changed, as a later release might."""
    english = {**localizer.catalogs["en"], key: text}
    return Localizer(
        language=localizer.language,
        catalogs={**localizer.catalogs, "en": english},
    )


@pytest.mark.parametrize(
    ("system_language", "localizer", "renamed"),
    [
        ("en", ENGLISH_LOCALIZER, "Guest presence Battery level"),
        ("zh-Hans", CHINESE_LOCALIZER, "Guest presence 电量"),
    ],
    ids=["en", "zh-Hans"],
)
async def test_tagged_entity_keeps_entity_id_after_rename_and_label_change(
    hass: HomeAssistant,
    mock_coordinator,
    system_language: str,
    localizer: Localizer,
    renamed: str,
) -> None:
    """A Yeelight-app rename and a new English label change the name, never the ID."""
    devices = use_devices(
        hass, mock_coordinator, system_language, localizer, [_presence_sensor()]
    )
    entry = new_config_entry(hass)
    platform = await add_entities(
        hass, entry, "sensor", [YeelightProSensor(mock_coordinator, 401, component_id="battery")]
    )
    devices["401"]["name"] = "Guest presence"
    devices["401"]["ha_device_instance"]["name"] = "Guest presence"
    devices["401"]["ha_device_instance"]["device_info"]["name"] = "Guest presence"
    mock_coordinator.localizer = _relabelled(localizer, "sensor_battery", "Battery level")
    await platform.async_reset()

    restarted = YeelightProSensor(mock_coordinator, 401, component_id="battery")
    await add_entities(hass, entry, "sensor", [restarted])
    entity_ids = await maintain_twice(hass, entry, mock_coordinator, "sensor", restarted)

    assert entity_ids == ["sensor.mbr_presence_battery"] * 2
    assert registered_entry(hass, "sensor", restarted).options == TAG
    assert hass.states.get(entity_ids[-1]).attributes["friendly_name"] == renamed
