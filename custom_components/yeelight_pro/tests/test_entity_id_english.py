"""Entities registering for the first time get English entity IDs.

The ID is the device name (as typed in the Yeelight app) plus the English
entity name, in every system language, and the registry entry is tagged when
Home Assistant creates it.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.const import DOMAIN
from custom_components.yeelight_pro.core.device_payload import DevicePayloadBuilder
from custom_components.yeelight_pro.localization import Localizer, async_load_localizer
from custom_components.yeelight_pro.light import YeelightProLight
from custom_components.yeelight_pro.number import YeelightProDeviceNumber
from custom_components.yeelight_pro.sensor import YeelightProSensor

from .entity_id_english_helpers import (
    SYSTEMS,
    TAG,
    add_entities,
    new_config_entry,
    registered_entry,
    use_devices,
)
from .projection_helpers import projection_payload
from .test_entity_lifecycle_entity_id_languages import _presence_sensor
from .test_entity_names_english import _living_room_light


def _door_sensor_without_name(localizer: Localizer) -> dict[str, Any]:
    """Return a door sensor the user never named, enriched the way setup does."""
    payload: dict[str, Any] = {
        "device_id": "contact-1",
        "category": "sensor",
        "type": "sensor",
        "pid": 123,
        "params": {"dc": False, "bl": 88},
        "online": True,
    }
    DevicePayloadBuilder(localizer=localizer).attach_canonical_models_if_available(payload)
    # Home Assistant 2024.3 device entries have no model_id field.
    payload["device_info"].pop("model_id", None)
    payload["ha_device_instance"]["device_info"].pop("model_id", None)
    return payload


def _lounge_cove() -> dict[str, Any]:
    payload = projection_payload(
        device_id="304784333",
        category="light",
        component_id="main_light",
        component_category="color temperature light",
        state={"p": True, "l": 80, "ct": 4000},
    )
    payload["name"] = "Lounge Cove"
    payload["ha_device_instance"]["name"] = "Lounge Cove"
    payload["ha_device_instance"]["device_info"]["name"] = "Lounge Cove"
    return payload


@SYSTEMS
async def test_new_battery_sensor_gets_english_entity_id(
    hass: HomeAssistant,
    mock_coordinator,
    system_language: str,
    localizer: Localizer,
) -> None:
    """A new presence-sensor battery is sensor.mbr_presence_battery on every system."""
    use_devices(hass, mock_coordinator, system_language, localizer, [_presence_sensor()])
    sensor = YeelightProSensor(mock_coordinator, 401, component_id="battery")

    await add_entities(hass, new_config_entry(hass), "sensor", [sensor])

    registry_entry = registered_entry(hass, "sensor", sensor)
    assert (registry_entry.entity_id, registry_entry.options) == (
        "sensor.mbr_presence_battery",
        TAG,
    )


async def test_new_entity_on_german_system_gets_english_entity_id(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    mock_coordinator,
) -> None:
    """German systems show English integration text and get the tagged English ID."""
    hass.config.language = "de"
    localizer = await async_load_localizer(hass)
    use_devices(hass, mock_coordinator, "de", localizer, [_presence_sensor()])
    sensor = YeelightProSensor(mock_coordinator, 401, component_id="battery")

    await add_entities(hass, new_config_entry(hass), "sensor", [sensor])

    registry_entry = registered_entry(hass, "sensor", sensor)
    assert (
        registry_entry.entity_id,
        registry_entry.original_name,
        registry_entry.options,
    ) == ("sensor.mbr_presence_battery", "Battery", TAG)


@SYSTEMS
async def test_chinese_device_name_is_transliterated_in_entity_id(
    hass: HomeAssistant,
    mock_coordinator,
    system_language: str,
    localizer: Localizer,
) -> None:
    """The device part keeps the user's Chinese name; the entity part is English."""
    use_devices(hass, mock_coordinator, system_language, localizer, [_living_room_light()])
    transition = YeelightProDeviceNumber(mock_coordinator, 501, component_id="light_dd_number")

    await add_entities(hass, new_config_entry(hass), "number", [transition])

    assert registered_entry(hass, "number", transition).entity_id == (
        "number.ke_ting_deng_default_transition_time"
    )


@SYSTEMS
async def test_primary_light_entity_id_is_the_device_part_alone(
    hass: HomeAssistant,
    mock_coordinator,
    system_language: str,
    localizer: Localizer,
) -> None:
    """A device's primary light is light.<device name>, tagged like every new entity."""
    use_devices(hass, mock_coordinator, system_language, localizer, [_lounge_cove()])
    light = YeelightProLight(mock_coordinator, 304784333)

    await add_entities(hass, new_config_entry(hass), "light", [light])

    registry_entry = registered_entry(hass, "light", light)
    assert (registry_entry.entity_id, registry_entry.options) == ("light.lounge_cove", TAG)


@SYSTEMS
async def test_same_english_entity_id_gets_a_numbered_suffix(
    hass: HomeAssistant,
    mock_coordinator,
    system_language: str,
    localizer: Localizer,
) -> None:
    """Two devices with the same name: the second battery gets _2."""
    second = _presence_sensor()
    second["device_id"] = second["id"] = "402"
    second["ha_device_instance"]["device_id"] = "402"
    second["ha_device_instance"]["device_info"]["identifiers"] = [[DOMAIN, "402"]]
    use_devices(
        hass, mock_coordinator, system_language, localizer, [_presence_sensor(), second]
    )
    first_sensor = YeelightProSensor(mock_coordinator, 401, component_id="battery")
    second_sensor = YeelightProSensor(mock_coordinator, 402, component_id="battery")

    await add_entities(hass, new_config_entry(hass), "sensor", [first_sensor, second_sensor])

    assert [
        registered_entry(hass, "sensor", sensor).entity_id for sensor in (first_sensor, second_sensor)
    ] == ["sensor.mbr_presence_battery", "sensor.mbr_presence_battery_2"]


@SYSTEMS
async def test_unnamed_device_uses_english_model_text(
    hass: HomeAssistant,
    mock_coordinator,
    system_language: str,
    localizer: Localizer,
) -> None:
    """A device without a Yeelight name uses its English model text, on zh-Hans too."""
    use_devices(
        hass,
        mock_coordinator,
        system_language,
        localizer,
        [_door_sensor_without_name(localizer)],
    )
    battery = YeelightProSensor(mock_coordinator, "contact-1", component_id="battery")

    await add_entities(hass, new_config_entry(hass), "sensor", [battery])

    assert registered_entry(hass, "sensor", battery).entity_id == "sensor.door_sensor_battery"
