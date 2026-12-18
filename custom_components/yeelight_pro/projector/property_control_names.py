"""Names and option labels of writable property helper entities."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from ..canonical.models import ComponentInstanceModel, PropertyModel, ValueItemModel
from ..capabilities.registry import property_spec
from ..device_display import DEVICE_NAME_KEYS, channel_name_label
from ..localization import Localizer, option_key, property_key
from ..utils import to_str
from .common import component_display_label, component_index

GENERIC_COMPONENT_LABELS = frozenset({
    "other",
    "custom",
    "component",
    "device",
    "light",
    "relay switch",
    "relay_switch",
    "switch",
    "temp control",
    "开关",
    "其他",
    "其他组件",
    "自定义",
    "组件",
    "设备",
    "继电器开关",
})
ASCII_WORD_RE = re.compile(r"[A-Za-z]{2,}")
UNCATALOGUED_OPTION_KEY = "placeholder_option"
UNCATALOGUED_SELECT_KEY = "device_property"


def control_name(
    component: ComponentInstanceModel,
    prop: PropertyModel,
    *,
    device_payload: Mapping[str, Any] | None = None,
    localizer: Localizer,
) -> str | None:
    """Return a helper entity name: the component label, then the property label.

    Whether the component label is shown is decided on the Chinese labels, so
    an entity is built from the same parts in every language. A label that
    adds nothing in the display language, such as ``Light`` for a light whose
    Yeelight name is 色温灯, is left out.
    """
    shown = _shows_component_label(
        component,
        prop,
        device_payload,
        localizer.chinese,
    )
    component_name = (
        _component_label(component, device_payload, localizer) if shown else None
    )
    if component_name and _is_generic_component_label(component_name):
        component_name = None
    prop_name = property_label(prop, localizer)
    if component_name and prop_name:
        return f"{component_name} {prop_name}"
    return prop_name or component_name


def property_label(prop: PropertyModel, localizer: Localizer) -> str:
    """Return a property's label in the localizer's language."""
    return localizer.label(
        prop.label_key or property_key(prop.prop_id),
        identifier=prop.prop_id,
        source_text=_yeelight_property_text(prop),
    )


def select_options(
    prop_id: str,
    items: list[ValueItemModel],
    option_cls: Any,
    *,
    localizer: Localizer,
) -> list[Any]:
    """Return one option per Yeelight code, using the projection option class.

    A code the translation files name is stored as the code itself, so Home
    Assistant shows it in each user's profile language. Any other code is
    stored as a readable label in the system language: Yeelight's own label on
    Chinese systems, and a label built from the code otherwise.
    """
    translated = {
        code
        for item in items
        if (code := to_str(item.code)) and localizer.get(option_key(prop_id, code))
    }
    taken = set(translated)
    seen_codes: set[str] = set()
    options: list[Any] = []
    for item in items:
        code = to_str(item.code)
        if code is None or code in seen_codes:
            continue
        seen_codes.add(code)
        option = code if code in translated else _readable_option(
            code, to_str(item.desc), taken, localizer
        )
        taken.add(option)
        options.append(option_cls(option=option, value=item.code))
    return options


def select_translation_key(prop_id: str) -> str:
    """Return a select's translation key: its own when the catalog lists choices."""
    spec = property_spec(prop_id)
    if spec is not None and spec.value_list:
        return property_key(prop_id)
    return UNCATALOGUED_SELECT_KEY


def _readable_option(
    code: str,
    yeelight_label: str | None,
    taken: set[str],
    localizer: Localizer,
) -> str:
    """Return a code's readable label, made unique among the select's options."""
    label = localizer.label(
        UNCATALOGUED_OPTION_KEY,
        identifier=code,
        source_text=yeelight_label,
        value=code,
    )
    return f"{label} ({code})" if label in taken else label


def _component_label(
    component: ComponentInstanceModel,
    device_payload: Mapping[str, Any] | None,
    localizer: Localizer,
) -> str | None:
    """Return the channel label, or the component's own label."""
    channel_name = channel_name_label(
        index=component_index(component.component_id),
        component=component,
        device_payload=device_payload,
        localizer=localizer,
    )
    return channel_name or component_display_label(component, localizer=localizer)


def _shows_component_label(
    component: ComponentInstanceModel,
    prop: PropertyModel,
    device_payload: Mapping[str, Any] | None,
    chinese: Localizer,
) -> bool:
    """Return whether the component label adds meaning to the property label."""
    component_name = _component_label(component, device_payload, chinese)
    if component_name is None:
        return False
    if _same_label(component_name, device_payload):
        return False
    if _is_generic_component_label(component_name):
        return False
    return not _component_label_redundant(component_name, property_label(prop, chinese))


def _yeelight_property_text(prop: PropertyModel) -> str | None:
    """Return Yeelight's own label, unless it is the English or raw identifier."""
    spec = property_spec(prop.prop_id)
    for value in (prop.name, prop.desc):
        if text := to_str(value):
            if spec is not None and (
                text == spec.full_name
                or _looks_like_raw_property_label(text, prop.prop_id)
            ):
                return None
            return text
    return None


def _looks_like_raw_property_label(text: str, prop_id: str) -> bool:
    """Return true for mixed OpenAPI labels that should use the catalog label."""
    normalized = text.strip()
    if normalized == prop_id:
        return True
    if "," in normalized and ASCII_WORD_RE.search(normalized):
        return True
    return False


def _is_generic_component_label(value: str) -> bool:
    """Return true for component labels that add no user-facing meaning."""
    normalized = " ".join(value.strip().lower().replace("_", " ").split())
    return normalized in GENERIC_COMPONENT_LABELS


def _component_label_redundant(component_name: str, prop_name: str) -> bool:
    """Return true when the property label already includes the component label."""
    component_text = _normalize_label(component_name)
    prop_text = _normalize_label(prop_name)
    return bool(component_text and prop_text.startswith(component_text))


def _same_label(value: str, payload: Mapping[str, Any] | None) -> bool:
    """Return whether component label duplicates the device label."""
    if payload is None:
        return False
    normalized = _normalize_label(value)
    return any(
        normalized == _normalize_label(payload.get(key)) for key in DEVICE_NAME_KEYS
    )


def _normalize_label(value: Any) -> str:
    text = to_str(value)
    return "".join((text or "").split())


__all__ = (
    "control_name",
    "property_label",
    "select_options",
    "select_translation_key",
)
