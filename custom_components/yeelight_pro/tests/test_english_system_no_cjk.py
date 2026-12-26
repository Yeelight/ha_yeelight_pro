"""On an English system, the integration writes no Chinese of its own.

A fixture house is set up through Home Assistant with the system language set
to English. Every device and area name, model, entity id, entity name and
option is then read back from the registries and the state machine. Chinese
may appear only inside names the user typed in the Yeelight app, and no entity
name shows a raw identifier such as ``scene_panel_3``.
"""

from __future__ import annotations

from collections.abc import Iterator
import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .lan_fixture_house import (
    FIXTURE_DEVICE_COUNT,
    USER_TYPED_NAMES,
    async_setup_fixture_house,
)

CJK = re.compile(r"[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")
OPTION_ATTRIBUTES = (
    "options",
    "hvac_modes",
    "fan_modes",
    "preset_modes",
    "swing_modes",
    "event_types",
    "effect_list",
)


def _without_user_names(text: str) -> str:
    for name in sorted(USER_TYPED_NAMES, key=len, reverse=True):
        text = text.replace(name, "")
    return text


def _shown_texts(hass: HomeAssistant, entry: ConfigEntry) -> Iterator[tuple[str, str]]:
    """Yield (where, text) for everything the house shows the user."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    areas = ar.async_get(hass)
    for device in devices:
        for field in ("name", "model", "manufacturer"):
            if value := getattr(device, field):
                yield f"device {device.name} {field}", value
        if device.area_id and (area := areas.async_get_area(device.area_id)):
            yield f"device {device.name} area", area.name
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        yield f"{entity.entity_id} id", entity.entity_id
        if entity.original_name:
            yield f"{entity.entity_id} name", entity.original_name
        for attribute in OPTION_ATTRIBUTES:
            for option in (entity.capabilities or {}).get(attribute) or ():
                yield f"{entity.entity_id} {attribute}", str(option)
        if (state := hass.states.get(entity.entity_id)) is None:
            continue
        yield f"{entity.entity_id} state", state.state
        if friendly_name := state.attributes.get("friendly_name"):
            yield f"{entity.entity_id} friendly_name", str(friendly_name)
        for attribute in OPTION_ATTRIBUTES:
            for option in state.attributes.get(attribute) or ():
                yield f"{entity.entity_id} {attribute}", str(option)


def _leftover_chinese(texts: list[tuple[str, str]]) -> dict[str, str]:
    leftovers: dict[str, str] = {}
    for where, text in texts:
        if CJK.search(_without_user_names(text)):
            leftovers[where] = text
    return leftovers


async def test_english_house_shows_no_integration_chinese(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Names, models and options are English apart from user-typed names."""
    hass.config.language = "en"
    entry = await async_setup_fixture_house(hass)

    texts = list(_shown_texts(hass, entry))
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    models = {device.name: device.model for device in devices}
    entity_names = [
        item.original_name
        for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if item.original_name
    ]

    # The house, plus one device per group and per room.
    assert len(devices) == FIXTURE_DEVICE_COUNT + 3
    assert _leftover_chinese(texts) == {}
    assert [name for name in entity_names if "_" in name] == []
    assert models["Color light 12"] == "Color light"
    assert models["Door sensor 17"] == "Door sensor"
    assert models["玄关灯"] == "On/off light"
    assert models["Yeelight device 27"] == "Other device"

    await hass.config_entries.async_unload(entry.entry_id)


def test_leak_check_flags_chinese_outside_user_names() -> None:
    """The check reports integration Chinese next to a user name, not the name."""
    texts = [
        ("user name", "玄关灯"),
        ("user name with English", "玄关灯 Brightness"),
        ("integration text", "玄关灯 亮度"),
    ]

    assert _leftover_chinese(texts) == {"integration text": "玄关灯 亮度"}
