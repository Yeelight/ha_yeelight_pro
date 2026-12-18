"""House helpers get English entity IDs built from the house name."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.analytics_sensor import (
    ANALYTICS_SENSOR_DESCRIPTIONS,
    YeelightProAnalyticsSensor,
)
from custom_components.yeelight_pro.button import YeelightProSceneButton
from custom_components.yeelight_pro.light_group import YeelightProGroupLight
from custom_components.yeelight_pro.number import YeelightProGroupBrightness
from custom_components.yeelight_pro.select import YeelightProRoomSelect

from .entity_id_english_helpers import (
    TAG,
    add_entities,
    new_config_entry,
    registered_entry,
    use_devices,
)
from .localization_helpers import CHINESE_LOCALIZER


def _alarm_total(coordinator: Any) -> YeelightProAnalyticsSensor:
    """Return the alarm-total sensor before its first analytics snapshot arrives."""
    coordinator.data = None
    description = next(
        item for item in ANALYTICS_SENSOR_DESCRIPTIONS if item.key == "alarm_total"
    )
    return YeelightProAnalyticsSensor(coordinator, description, localizer=CHINESE_LOCALIZER)


@pytest.mark.parametrize(
    ("domain", "build", "expected"),
    [
        (
            "number",
            lambda c: YeelightProGroupBrightness(c, "group_1", "Dining Lights"),
            "number.maple_house_dining_lights_brightness",
        ),
        ("button", lambda c: YeelightProSceneButton(c, {"id": "s1"}), "button.maple_house_scene_s1"),
        ("select", lambda c: YeelightProRoomSelect(c, []), "select.maple_house_active_room"),
        ("sensor", _alarm_total, "sensor.maple_house_total_alarms"),
    ],
    ids=["group-number", "unnamed-scene", "house-select", "analytics"],
)
async def test_house_helpers_get_english_entity_ids_on_chinese_systems(
    hass: HomeAssistant,
    mock_coordinator,
    domain: str,
    build: Any,
    expected: str,
) -> None:
    """House helpers use the user's house name plus their English name."""
    use_devices(hass, mock_coordinator, "zh-Hans", CHINESE_LOCALIZER, [])
    mock_coordinator.houses = [{"id": 12345, "name": "Maple House"}]
    mock_coordinator.groups = [{"id": "group_1", "name": "Dining Lights"}]
    mock_coordinator.scenes = [{"id": "s1"}]
    entity = build(mock_coordinator)

    await add_entities(hass, new_config_entry(hass), domain, [entity])

    registry_entry = registered_entry(hass, domain, entity)
    assert (registry_entry.entity_id, registry_entry.options) == (expected, TAG)


async def test_unnamed_house_uses_the_english_placeholder(
    hass: HomeAssistant,
    mock_coordinator,
) -> None:
    """A house without a name uses the English default home name in its helpers' IDs."""
    use_devices(hass, mock_coordinator, "zh-Hans", CHINESE_LOCALIZER, [])
    mock_coordinator.groups = [{"id": "group_1", "name": "Dining Lights"}]
    group_light = YeelightProGroupLight(mock_coordinator, "group_1")

    await add_entities(hass, new_config_entry(hass), "light", [group_light])

    assert registered_entry(hass, "light", group_light).entity_id == "light.yeelight_home_dining_lights"
