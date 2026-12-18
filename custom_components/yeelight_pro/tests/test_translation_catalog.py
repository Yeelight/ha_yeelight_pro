"""The translation files carry a label for every Yeelight IoT catalog entry."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from functools import cache
import json
from pathlib import Path
import re
from typing import Any

import pytest

from custom_components.yeelight_pro.capabilities import iot_registry
from custom_components.yeelight_pro.capabilities.models import IoTComponentSpec
from custom_components.yeelight_pro.capabilities.product_catalog_data import (
    IOT_MD_ONLY_COMPONENT_SPECS,
    IOT_MD_ONLY_PRODUCT_SPECS,
    IOT_PRODUCT_SPECS,
)
from custom_components.yeelight_pro.analytics_sensor import ANALYTICS_SENSOR_DESCRIPTIONS
from custom_components.yeelight_pro.converter.runtime_templates import (
    RUNTIME_PROPERTY_TEMPLATES,
)
from custom_components.yeelight_pro.localization import (
    analytics_key,
    binary_sensor_key,
    node_key,
    property_key,
    runtime_property_key,
    sensor_key,
)
from custom_components.yeelight_pro.projector.binary_sensor import BINARY_SENSOR_SPECS
from custom_components.yeelight_pro.projector.light_name_helpers import (
    LIGHT_TECHNICAL_NAME_KEYS,
)
from custom_components.yeelight_pro.projector.sensor_metadata import SENSOR_COMPONENT_IDS

TRANSLATIONS = Path(__file__).resolve().parents[1] / "translations"
LANGUAGES = ("en", "zh-Hans")
# Home Assistant's rule for entity state translation keys.
STATE_KEY = re.compile(r"^(?!.+[_-]{2})(?![_-])[a-z0-9-_]+(?<![_-])$")
PLACEHOLDER = re.compile(r"{([^{}]+)}")


@cache
def _translations(language: str) -> dict[str, Any]:
    return json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))


def _catalog_props() -> list[str]:
    return [spec.prop for spec in iot_registry().properties]


def _catalog_enum_codes() -> list[tuple[str, str]]:
    return [
        (spec.prop, str(code))
        for spec in iot_registry().properties
        for code in spec.value_list
    ]


def test_property_keys_follow_the_lowercase_slug_rule() -> None:
    """Keys are lowercase snake_case, because hassfest rejects uppercase."""
    assert property_key("bp") == "property_bp"
    assert property_key("nightMode") == "property_night_mode"
    assert property_key("3rdPartySyncBitmask") == "property_3rd_party_sync_bitmask"
    assert property_key("run_speed_rdy") == "property_run_speed_rdy"


def test_no_two_catalog_properties_share_a_key() -> None:
    """Every catalog property ID normalizes to its own translation key."""
    props_by_key: dict[str, list[str]] = defaultdict(list)
    for prop in _catalog_props():
        props_by_key[property_key(prop)].append(prop)

    assert {key: props for key, props in props_by_key.items() if len(props) > 1} == {}


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_catalog_property_has_a_label(language: str) -> None:
    """Every catalog property ID has a name in both translation files."""
    common = _translations(language)["common"]

    missing = [prop for prop in _catalog_props() if not common.get(property_key(prop))]

    assert missing == []


def _fixed_entity_label_keys() -> list[str]:
    """Return every key the integration reads with ``Localizer.text``."""
    return [
        *(
            runtime_property_key(prop)
            for templates in RUNTIME_PROPERTY_TEMPLATES.values()
            for prop in templates
        ),
        *(sensor_key(sensor_id) for sensor_id in SENSOR_COMPONENT_IDS.values()),
        *(
            binary_sensor_key(str(spec["component_id"]))
            for spec in BINARY_SENSOR_SPECS.values()
        ),
        *(analytics_key(item.key) for item in ANALYTICS_SENSOR_DESCRIPTIONS),
        *(node_key(kind) for kind in ("room", "area", "house")),
        *LIGHT_TECHNICAL_NAME_KEYS.values(),
    ]


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_fixed_entity_label_has_text(language: str) -> None:
    """Sensors, runtime controls, analytics and nodes have a name in both files."""
    common = _translations(language)["common"]

    missing = sorted({key for key in _fixed_entity_label_keys() if not common.get(key)})

    assert missing == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_catalog_option_code_has_a_state_name(language: str) -> None:
    """Every catalogued option code that can be a state key has a state entry."""
    selects = _translations(language).get("entity", {}).get("select", {})
    codes = [item for item in _catalog_enum_codes() if STATE_KEY.match(item[1])]
    assert codes, "the catalog lists option codes"

    missing = [
        (prop, code)
        for prop, code in codes
        if not selects.get(property_key(prop), {}).get("state", {}).get(code)
    ]

    assert missing == []


def _select_translation_keys() -> list[str]:
    """Return every select translation key, each of which can show the empty state."""
    return [
        "active_room",
        "active_group",
        "active_scene",
        "device_property",
        *(property_key(spec.prop) for spec in iot_registry().properties if spec.value_list),
    ]


@pytest.mark.parametrize(
    ("language", "text"),
    [("en", "No options available"), ("zh-Hans", "无可用选项")],
)
def test_every_select_names_its_empty_state(language: str, text: str) -> None:
    """The empty-state code shows as text in the user's language on every select."""
    selects = _translations(language).get("entity", {}).get("select", {})

    names = {
        key: selects.get(key, {}).get("state", {}).get("no_options_available")
        for key in _select_translation_keys()
    }

    assert names == dict.fromkeys(_select_translation_keys(), text)


def test_common_labels_keep_the_same_placeholders_in_both_languages() -> None:
    """Home Assistant drops a translation whose placeholders differ from English."""
    english = _translations("en")["common"]
    chinese = _translations("zh-Hans")["common"]

    mismatched = {
        key: (text, chinese.get(key))
        for key, text in english.items()
        if set(PLACEHOLDER.findall(text)) != set(PLACEHOLDER.findall(chinese.get(key, "")))
    }

    assert mismatched == {}


def test_english_property_labels_are_unique_on_one_device() -> None:
    """Two properties that can appear on one device never share an English label.

    A device is a catalogued product (its global and normal components), and
    each component on its own covers components no catalogued product lists.
    """
    english = _translations("en")["common"]
    collisions: dict[str, dict[str, list[str]]] = {}
    for device, props in _device_property_sets():
        props_by_label: dict[str, list[str]] = defaultdict(list)
        for prop in sorted(props):
            props_by_label[english[property_key(prop)].casefold()].append(prop)
        repeated = {label: items for label, items in props_by_label.items() if len(items) > 1}
        if repeated:
            collisions[device] = repeated

    assert collisions == {}


def _device_property_sets() -> Iterable[tuple[str, set[str]]]:
    registry = iot_registry()
    components = (*registry.components, *IOT_MD_ONLY_COMPONENT_SPECS)
    by_name = {component.name: component for component in components}
    for component in components:
        yield f"component {component.alias}", _component_props(component)
    for product in (*IOT_PRODUCT_SPECS, *IOT_MD_ONLY_PRODUCT_SPECS):
        names = (*product.global_components, *product.normal_components)
        props: set[str] = set()
        for name in names:
            props |= _component_props(by_name[name])
        yield f"product {product.pid}", props


def _component_props(component: IoTComponentSpec) -> set[str]:
    listed = {
        spec.prop
        for spec in iot_registry().properties
        if component.alias in spec.components
    }
    catalogued = {prop for prop in component.properties if iot_registry().property_spec(prop)}
    return listed | catalogued
