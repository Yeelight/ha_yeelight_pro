"""Structural whole-device model keys for Yeelight runtime payloads.

The tables below map Yeelight component ids, aliases and screen words (input
that may be Chinese) to language-neutral ``model_*`` keys.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..utils import to_str
from .device_runtime_capabilities import normalize_iot_category

_STRUCTURAL_COMPONENT_MODEL_KEYS = {
    "air_conditioner": "model_ac_controller",
    "air conditioner": "model_ac_controller",
    "空调": "model_ac_controller",
    "curtain": "model_curtain",
    "zebra_blinds": "model_curtain",
    "zebra blinds": "model_curtain",
    "梦幻帘": "model_curtain",
    "temp_control": "model_thermostat",
    "temp control": "model_thermostat",
    "温控器组件": "model_thermostat",
    "fresh_air": "model_fresh_air_controller",
    "fresh air": "model_fresh_air_controller",
    "新风": "model_fresh_air_controller",
    "floor_heating": "model_floor_heating_controller",
    "floor heating": "model_floor_heating_controller",
    "地暖": "model_floor_heating_controller",
    "hvac_gateway": "model_hvac_gateway",
    "hvac gateway": "model_hvac_gateway",
    "HVAC网关": "model_hvac_gateway",
    "wifi_screen": "model_full_screen_panel",
    "wifi screen": "model_full_screen_panel",
    "wifi屏组件": "model_full_screen_panel",
    "mesh_screen": "model_full_screen_panel",
    "mesh screen": "model_full_screen_panel",
    "mesh屏组件": "model_full_screen_panel",
    "panorama_screen": "model_panoramic_screen",
    "panorama screen": "model_panoramic_screen",
    "全景屏组件": "model_panoramic_screen",
    "smart_screen": "model_smart_screen",
    "smart screen": "model_smart_screen",
    "智慧屏组件": "model_smart_screen",
    "knob_screen": "model_knob_screen",
    "knob screen": "model_knob_screen",
    "旋钮屏组件": "model_knob_screen",
}

_DISPLAY_COMPONENT_KEYS = {
    "human_sensor": "model_motion_sensor",
    "human sensor": "model_motion_sensor",
    "human_detection_sensor": "model_motion_sensor",
    "human detection sensor": "model_motion_sensor",
    "human_illuminance_sensor": "model_motion_sensor",
    "human illuminance sensor": "model_motion_sensor",
    "light_sensor": "model_light_sensor",
    "light sensor": "model_light_sensor",
    "illuminance": "model_light_sensor",
    "contact_sensor": "model_door_sensor",
    "contact sensor": "model_door_sensor",
}

_STRUCTURAL_COMPONENT_IDS = {
    19: "model_ac_controller",
    42: "model_fresh_air_controller",
    43: "model_floor_heating_controller",
    55: "model_hvac_gateway",
    56: "model_full_screen_panel",
    57: "model_full_screen_panel",
    61: "model_knob_screen",
    62: "model_panoramic_screen",
    63: "model_thermostat",
    75: "model_smart_screen",
}

_COMPOSITE_CONTROL_CATEGORIES = {
    "human_sensor",
    "light_sensor",
    "contact_sensor",
    "scene_panel",
    "knob_switch",
}

_DISPLAY_NAME_MODEL_KEYS = (
    ("旋钮屏", "model_knob_screen"),
    ("全景屏", "model_panoramic_screen"),
    ("智慧屏", "model_smart_screen"),
    ("全面屏", "model_full_screen_panel"),
    ("knob screen", "model_knob_screen"),
    ("panorama screen", "model_panoramic_screen"),
    ("smart screen", "model_smart_screen"),
    ("wifi screen", "model_full_screen_panel"),
    ("mesh screen", "model_full_screen_panel"),
)

_DISPLAY_NAME_KEYS = ("name", "deviceName", "device_name", "n")

# Chinese entries match Yeelight input and models stored by earlier versions.
_WEAK_DISPLAY_MODEL_LABELS = {
    "",
    "model_on_off_light",
    "model_switch_controller",
    "model_dimmable_light",
    "model_color_temperature_light",
    "model_color_light",
    "model_light",
    "model_relay_switch",
    "model_yeelight_device",
    "light",
    "relay_switch",
    "switch",
    "开关",
    "开关灯",
    "开关控制器",
    "亮度灯",
    "色温灯",
    "彩光灯",
    "灯具",
    "继电器开关",
    "控制",
    "设备",
    "易来设备",
    "智能设备",
}


def structural_model_label(payload: Mapping[str, Any]) -> str | None:
    """Return a whole-device model key when component structure proves it."""
    return _structural_component_model_label(payload) or _composite_component_model_label(
        payload
    )


def structural_component_label(component: Mapping[str, Any]) -> str | None:
    """Return the model key of a documented structural component."""
    return _structural_component_label(component) or _display_component_label(component)


def display_structural_model_label(payload: Mapping[str, Any]) -> str | None:
    """Return a structure model key, also from official screen words in the name."""
    return structural_model_label(payload) or _name_structural_model_label(payload)


def is_weak_display_model_label(value: Any) -> bool:
    """Return true for model labels inferred only from simple control capability."""
    text = _text(value)
    if text is None:
        return True
    normalized = text.strip().casefold()
    canonical = normalized.replace("-", "_").replace(" ", "_")
    return normalized in _WEAK_DISPLAY_MODEL_LABELS or canonical in _WEAK_DISPLAY_MODEL_LABELS


def component_categories(payload: Mapping[str, Any]) -> Iterable[str]:
    """Yield normalized component categories from runtime/schema payloads."""
    for component in _all_components(payload):
        category = _category_text(component.get("category"))
        if category:
            yield category


def _structural_component_model_label(payload: Mapping[str, Any]) -> str | None:
    """Return a whole-device label from documented global screen components."""
    for component in _all_components(payload):
        if label := _structural_component_label(component):
            return label
    return None


def _structural_component_label(component: Mapping[str, Any]) -> str | None:
    cid = _component_numeric_id(component)
    if cid in _STRUCTURAL_COMPONENT_IDS:
        return _STRUCTURAL_COMPONENT_IDS[cid]
    for key in (
        "component_id",
        "componentId",
        "alias",
        "name",
        "desc",
        "category",
        "component_type",
        "componentType",
        "component",
        "componentName",
    ):
        text = _text(component.get(key))
        if not text:
            continue
        normalized = text.strip().lower().replace("-", "_")
        label = _STRUCTURAL_COMPONENT_MODEL_KEYS.get(normalized)
        if label is not None:
            return label
        label = _STRUCTURAL_COMPONENT_MODEL_KEYS.get(text.strip())
        if label is not None:
            return label
    return None


def _display_component_label(component: Mapping[str, Any]) -> str | None:
    """Return a component-only display label that must not imply whole-device type."""
    for key in (
        "component_id",
        "componentId",
        "alias",
        "name",
        "desc",
        "category",
        "component_type",
        "componentType",
        "component",
        "componentName",
    ):
        text = _text(component.get(key))
        if not text:
            continue
        normalized = text.strip().lower().replace("-", "_")
        label = _DISPLAY_COMPONENT_KEYS.get(normalized)
        if label is not None:
            return label
        label = _DISPLAY_COMPONENT_KEYS.get(text.strip())
        if label is not None:
            return label
    return None


def _composite_component_model_label(payload: Mapping[str, Any]) -> str | None:
    """Return a conservative label for documented mixed sensor/control devices."""
    categories = {
        category
        for category in component_categories(payload)
        if category and category not in {"other", "gateway"}
    }
    if "relay_switch" in categories and categories & _COMPOSITE_CONTROL_CATEGORIES:
        return "model_combo_controller"
    return None


def _name_structural_model_label(payload: Mapping[str, Any]) -> str | None:
    for key in _DISPLAY_NAME_KEYS:
        text = _text(payload.get(key))
        if not text:
            continue
        normalized = text.casefold()
        for marker, label in _DISPLAY_NAME_MODEL_KEYS:
            if marker.casefold() in normalized:
                return label
    return None


def _component_numeric_id(component: Mapping[str, Any]) -> int | None:
    for key in ("cid", "componentId", "component_id"):
        value = component.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().isdecimal():
            return int(value.strip())
    return None


def _all_components(payload: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    for subdevice in _property_rows(payload.get("subDeviceList")):
        yield subdevice
    schema = payload.get("product_schema")
    if isinstance(schema, Mapping):
        for component in _schema_components(schema):
            yield component
    product_model = payload.get("ha_product_model")
    if isinstance(product_model, Mapping):
        for component in _property_rows(product_model.get("components")):
            yield component


def _schema_components(schema: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    components: list[Mapping[str, Any]] = []
    for key in ("components", "customComponents"):
        components.extend(_property_rows(schema.get(key)))
    return components


def _property_rows(value: Any) -> list[Mapping[str, Any]]:
    return [item for item in value or [] if isinstance(item, Mapping)]


def _text(value: Any) -> str | None:
    return to_str(value)


def _category_text(value: Any) -> str | None:
    return normalize_iot_category(value)


__all__ = [
    "component_categories",
    "display_structural_model_label",
    "is_weak_display_model_label",
    "structural_component_label",
    "structural_model_label",
]
