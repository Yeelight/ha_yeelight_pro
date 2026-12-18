"""Every translation key the runtime code uses exists in English and zh-Hans.

``test_translation_catalog`` covers the catalogued properties, option codes
and fixed entity labels. This file covers the rest: LAN device types, model
and channel keys, literal keys handed to the localizer, event names, raised
error keys and config-flow selectors.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
import copy
from functools import cache
import json
import re
from typing import Any

import pytest
import voluptuous as vol

from homeassistant.helpers import selector

from custom_components.yeelight_pro import config_flow_helpers
from custom_components.yeelight_pro.capabilities import iot_registry
from custom_components.yeelight_pro.core.lan_topology_specs import LAN_TYPE_SPECS
from custom_components.yeelight_pro.device_filter_options import filter_dimension_schema
from custom_components.yeelight_pro.localization import property_key
from custom_components.yeelight_pro.projector import event_helpers

from .cjk_literal_scan import COMPONENT_ROOT, runtime_sources

LANGUAGES = ("en", "zh-Hans")
NON_KEY_IDENTIFIERS = frozenset({
    "channel_count",
    "channel_exceeds_product_hint",
    "channel_name_label",
    "model_id",
    "model_name",
})
KEY_SHAPED_LITERAL = re.compile(r"^(?:model|channel|placeholder)_[a-z0-9_]+$")
LOCALIZER_METHODS = frozenset({"text", "get", "label"})

Path = tuple[str, ...]


@cache
def _shipped(language: str) -> dict[str, Any]:
    text = (COMPONENT_ROOT / "translations" / f"{language}.json").read_text(encoding="utf-8")
    return json.loads(text)


def missing_paths(payload: Mapping[str, Any], paths: Iterable[Path]) -> list[str]:
    """Return the dotted paths that hold no text or section in ``payload``."""
    missing: list[str] = []
    for path in paths:
        node: Any = payload
        for part in path:
            node = node.get(part) if isinstance(node, Mapping) else None
        if not node:
            missing.append(".".join(path))
    return sorted(set(missing))


@cache
def _trees() -> tuple[ast.Module, ...]:
    return tuple(ast.parse(source) for source in runtime_sources().values())


def _is_localizer(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id.endswith("localizer")
    return isinstance(node, ast.Attribute) and node.attr.endswith("localizer")


def _first_string_arg(call: ast.Call) -> str | None:
    if call.args and isinstance(call.args[0], ast.Constant):
        value = call.args[0].value
        return value if isinstance(value, str) else None
    return None


def _keyword_string(call: ast.Call, name: str) -> str | None:
    for keyword in call.keywords:
        if keyword.arg == name and isinstance(keyword.value, ast.Constant):
            value = keyword.value.value
            return value if isinstance(value, str) else None
    return None


def _call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    return call.func.attr if isinstance(call.func, ast.Attribute) else None


def literal_common_keys() -> set[str]:
    """Return ``common`` keys written as literals in runtime code.

    That is every literal handed to a localizer, plus every model, channel
    and placeholder key, which model and channel tables hold before lookup.
    """
    keys: set[str] = set()
    for tree in _trees():
        fstring_parts = {
            id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr)
            for part in node.values
        }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in LOCALIZER_METHODS
                and _is_localizer(node.func.value)
                and (key := _first_string_arg(node))
            ):
                keys.add(key)
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in fstring_parts
                and KEY_SHAPED_LITERAL.match(node.value)
            ):
                keys.add(node.value)
    return keys - NON_KEY_IDENTIFIERS


def raised_exception_keys() -> set[str]:
    """Return the translation keys of every error the runtime code raises."""
    keys: set[str] = set()
    for tree in _trees():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if _call_name(node) == "translated_error" and (key := _first_string_arg(node)):
                keys.add(key)
        for raise_node in (node for node in ast.walk(tree) if isinstance(node, ast.Raise)):
            for call in ast.walk(raise_node):
                if isinstance(call, ast.Call) and (key := _keyword_string(call, "translation_key")):
                    keys.add(key)
    return keys


def selector_keys_in_code() -> set[str]:
    """Return the selector translation keys named in runtime code."""
    keys: set[str] = set()
    for tree in _trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _call_name(node) == "SelectSelectorConfig":
                if key := _keyword_string(node, "translation_key"):
                    keys.add(key)
            if isinstance(node, ast.Dict):
                for dict_key, value in zip(node.keys, node.values):
                    if (
                        isinstance(dict_key, ast.Constant)
                        and dict_key.value == "translation_key"
                        and isinstance(value, ast.Constant)
                    ):
                        keys.add(str(value.value))
    return keys


def _schema_selectors(schema: vol.Schema) -> dict[str, list[str]]:
    """Return each select selector's translation key and fixed option values."""
    found: dict[str, list[str]] = {}
    for value in schema.schema.values():
        if not isinstance(value, selector.SelectSelector):
            continue
        config = value.config
        options = [
            option["value"] if isinstance(option, Mapping) else str(option)
            for option in config["options"]
        ]
        found[config["translation_key"]] = options
    return found


def flow_selectors() -> dict[str, list[str]]:
    """Return the selectors the config and options flows show, with fixed choices."""
    selectors: dict[str, list[str]] = {}
    for schema in (
        config_flow_helpers.user_schema(),
        config_flow_helpers.cloud_auth_method_schema(),
        config_flow_helpers.cloud_region_schema(),
        config_flow_helpers.lan_config_schema(),
        config_flow_helpers.lan_discovered_schema([]),
    ):
        selectors.update(_schema_selectors(schema))
    # Category choices come from the house's devices, so none is fixed here.
    categories = _schema_selectors(filter_dimension_schema([], dimension="categories"))
    selectors.update(dict.fromkeys(categories, []))
    return selectors


def selector_paths() -> list[Path]:
    """Return the selector and choice paths the flows need."""
    return [
        path
        for key, options in flow_selectors().items()
        for path in (("selector", key), *(("selector", key, "options", value) for value in options))
    ]


class _RecordingLocalizer:
    """Stands in for a localizer and records the keys it is asked for."""

    def __init__(self) -> None:
        self.keys: list[str] = []

    def text(self, key: str, **placeholders: object) -> str:
        self.keys.append(key)
        return key


def event_channel_keys() -> set[str]:
    """Return the keys event names use for plain and knob channels."""
    recorder = _RecordingLocalizer()
    for kind in ("", "knob"):
        for channel in ("Left button", "Button 2"):
            event_helpers._channel_event_name(channel, localizer=recorder, kind=kind)  # type: ignore[arg-type]
    return set(recorder.keys)


def test_collectors_find_the_keys_the_code_uses() -> None:
    """The scans see literal keys, raised errors and selectors."""
    assert {"channel_left", "channel_button", "model_home", "placeholder_scene"} <= (
        literal_common_keys()
    )
    assert {"service_failed", "select_no_options"} <= raised_exception_keys()
    assert {"connection_mode", "device_filter_category"} <= selector_keys_in_code()
    assert event_channel_keys() == {
        "event_channel",
        "event_channel_numbered",
        "event_channel_knob",
        "event_channel_knob_numbered",
    }


def test_flow_builders_cover_every_selector_in_code() -> None:
    """A selector added to the code must be reachable by the selector check."""
    assert set(flow_selectors()) == selector_keys_in_code()


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_lan_type_names_a_translated_model(language: str) -> None:
    """Each documented LAN device type has a model name in both files."""
    common = _shipped(language)["common"]

    missing = {
        lan_type: spec["model"]
        for lan_type, spec in LAN_TYPE_SPECS.items()
        if not common.get(spec["model"])
    }

    assert missing == {}


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_literal_text_key_is_translated(language: str) -> None:
    """Model, channel and placeholder keys and localizer literals have text."""
    keys = literal_common_keys() | event_channel_keys()

    assert missing_paths(_shipped(language), (("common", key) for key in keys)) == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_raised_error_has_a_message(language: str) -> None:
    """Each error the integration raises has a message in both files."""
    paths = (("exceptions", key, "message") for key in raised_exception_keys())

    assert missing_paths(_shipped(language), paths) == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_flow_selector_and_choice_is_translated(language: str) -> None:
    """Config and options flow selectors, and their fixed choices, have text."""
    assert missing_paths(_shipped(language), selector_paths()) == []


def test_a_removed_english_name_is_reported() -> None:
    """Deleting a name from a copy of en.json makes the coverage check fail."""
    payload = copy.deepcopy(_shipped("en"))
    lan_model = LAN_TYPE_SPECS[2052]["model"]
    error_key = sorted(raised_exception_keys())[0]
    property_name = property_key(iot_registry().properties[0].prop)
    del payload["common"][lan_model]
    del payload["common"][property_name]
    del payload["exceptions"][error_key]
    del payload["selector"]["cloud_region"]["options"]["de"]

    paths: list[Path] = [
        *(("common", key) for key in literal_common_keys()),
        ("common", property_name),
        *(("exceptions", key, "message") for key in raised_exception_keys()),
        *selector_paths(),
    ]

    assert missing_paths(payload, paths) == sorted([
        f"common.{lan_model}",
        f"common.{property_name}",
        f"exceptions.{error_key}.message",
        "selector.cloud_region.options.de",
    ])
    assert missing_paths(_shipped("en"), paths) == []
