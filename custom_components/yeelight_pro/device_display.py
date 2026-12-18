"""User-facing display helpers for Yeelight Pro devices and channels."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from .core.device_classification import (
    friendly_specific_model_name,
    infer_iot_category,
    is_generic_model_label,
)
from .core.device_structural_models import (
    display_structural_model_label,
    is_weak_display_model_label,
)
from .core.model_keys import CATEGORY_MODEL_KEYS, SCREEN_MODEL_KEYS, is_model_key
from . import device_channels
from .localization import Localizer
from .utils import to_str

_CATEGORY_MODEL_KEYS = {**CATEGORY_MODEL_KEYS, "other": "model_other_device"}
_CATEGORY_MODEL_KEY_SET = frozenset(_CATEGORY_MODEL_KEYS.values())
_PRODUCT_ID_KEYS = ("pid", "productId", "product_id")
DEVICE_NAME_KEYS = ("name", "deviceName", "device_name", "n")
_DEVICE_ID_KEYS = ("device_id", "id", "did")
_MODEL_PART_SEPARATOR = " / "
_CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
_MODEL_NAME_KEYS = (
    "productName",
    "product_name",
    "modelName",
    "model_name",
    "model",
)
_OFFICIAL_PRODUCT_NAME_PREFIXES = (
    "yeelight ",
    "yeelight pro ",
)


def device_name_label(payload: Mapping[str, Any], fallback_id: str) -> str:
    """Return a stable device label for forms without exposing raw payloads."""
    return _first_text(payload, DEVICE_NAME_KEYS) or f"Device {fallback_id}"


def unnamed_device_name(
    payload: Mapping[str, Any],
    model: str | None,
    *,
    localizer: Localizer,
) -> str:
    """Return the name a device the user never named shows: its model."""
    choice = _unnamed_model_choice(payload, model)
    return render_model(choice, payload, localizer=localizer) or localizer.text(
        "placeholder_device"
    )


def entity_id_device_label(payload: Mapping[str, Any], *, localizer: Localizer) -> str:
    """Return the device part of a new entity's English entity ID.

    The name the user typed in the Yeelight app comes first. A device without
    one is named by its model in the system language (``localizer``), so its
    ID uses the English model text instead, then the device id.
    """
    device_info = payload.get("device_info")
    model = to_str(device_info.get("model")) if isinstance(device_info, Mapping) else None
    name = _first_text(payload, DEVICE_NAME_KEYS)
    if name is not None and name != unnamed_device_name(payload, model, localizer=localizer):
        return name
    english = localizer.english
    choice = _unnamed_model_choice(payload, model)
    return (
        render_model(choice, payload, localizer=english)
        or _first_text(payload, _DEVICE_ID_KEYS)
        or english.text("placeholder_device")
    )


def device_type_label(payload: Mapping[str, Any]) -> str | None:
    """Return the neutral model choice summarising a device for picker details."""
    explicit = _specific_text(payload, _MODEL_NAME_KEYS)
    if explicit is not None:
        return explicit

    model = friendly_specific_model_name(payload)
    if model and not is_generic_model_label(model):
        return model

    return _category_model_value(payload)


def device_model_name(payload: Mapping[str, Any]) -> str:
    """Return a neutral model choice, with category as the final documented fallback."""
    friendly = friendly_specific_model_name(payload)
    if friendly:
        return friendly
    explicit = _specific_text(payload, _MODEL_NAME_KEYS)
    if explicit is not None:
        return explicit
    return _category_model_value(payload) or ""


def registry_model_value(
    device_info: Mapping[str, Any],
    current_model: Any,
) -> str | None:
    """Return the neutral model choice for the registry, replacing broad fallbacks.

    ``device_info["model"]`` holds a neutral choice and ``current_model`` is the
    text the registry already shows; render the result with :func:`render_model`.
    """
    model = device_info.get("model")
    if model is not None:
        model_text = str(model)
        official_name = _official_product_name(device_info)
        if official_name is not None and (
            is_weak_display_model_label(model_text)
            or model_text in SCREEN_MODEL_KEYS
        ):
            return official_name
        structural = display_structural_model_label(device_info)
        if structural is not None and (
            is_weak_display_model_label(model_text)
            or is_generic_model_label(model_text)
            or model_text in _CATEGORY_MODEL_KEY_SET
        ):
            return structural
        if not is_generic_model_label(model) or model_text in _CATEGORY_MODEL_KEY_SET:
            return model_text

    inferred = device_model_name(device_info)
    structural = display_structural_model_label(device_info)
    if structural is not None and (
        is_weak_display_model_label(inferred) or is_generic_model_label(inferred)
    ):
        return structural
    if inferred and not is_generic_model_label(inferred):
        return inferred

    if model is None:
        if current_model is not None and not is_generic_model_label(current_model):
            return str(current_model)
        return None
    if is_generic_model_label(current_model):
        return _category_model_value(device_info)
    return None


def render_model(
    choice: str | None,
    context: Mapping[str, Any],
    *,
    localizer: Localizer,
) -> str | None:
    """Render a neutral model choice in the system language.

    ``model_*`` keys come from the translation files. Yeelight's own product
    text shows as written on Chinese systems; on English systems text with
    Chinese characters becomes the device category plus its product id, read
    from ``context``. Merged LAN choices joined with `` / `` render per part.
    """
    if not choice:
        return None
    parts = choice.split(_MODEL_PART_SEPARATOR)
    if len(parts) > 1 and all(is_model_key(part) for part in parts):
        rendered = [render_model(part, context, localizer=localizer) or part for part in parts]
        return _MODEL_PART_SEPARATOR.join(rendered)
    if is_model_key(choice) and (text := localizer.get(choice)) is not None:
        return text
    if localizer.is_chinese or not _CJK.search(choice):
        return choice
    category = localizer.text(_category_model_value(context) or "model_yeelight_device")
    product_id = _first_text(context, _PRODUCT_ID_KEYS)
    if product_id is None:
        return category
    return localizer.text(
        "placeholder_product_model",
        category=category,
        product_id=product_id,
    )


def channel_name_label(
    *,
    index: int | None,
    component: Any | None = None,
    device_payload: Mapping[str, Any] | None = None,
    localizer: Localizer,
) -> str | None:
    """Return a readable sub-entity label for indexed controls."""
    return device_channels.channel_name_label(
        index=index,
        component=component,
        device_payload=device_payload,
        localizer=localizer,
    )


def suggested_entity_object_id(
    payload: Mapping[str, Any] | None,
    *,
    entity_name: Any = None,
    fallback_id: Any = None,
) -> str | None:
    """返回注册表对账使用的完整 "设备名 实体名" object id.

    An entity without a name is the device's primary entity, which the
    projections mark in every language, so it uses the device name alone.
    """
    if not isinstance(payload, Mapping):
        return None

    fallback_text = _first_text(payload, _DEVICE_ID_KEYS) or _text(fallback_id)
    if fallback_text is None:
        return None

    device_name = device_name_label(payload, fallback_text)
    suffix = _text(entity_name)
    if suffix is None:
        return device_name
    if suffix in device_name:
        return device_name
    if device_name in suffix:
        return suffix
    return f"{device_name} {suffix}"


def switch_channel_count_hint(payload: Mapping[str, Any]) -> int | None:
    """Return channel count from official product/runtime capability evidence."""
    return device_channels.switch_channel_count_hint(payload)


def _specific_text(
    payload: Mapping[str, Any],
    keys: tuple[str, ...],
) -> str | None:
    value = _first_text(payload, keys)
    if (
        value is None
        or is_generic_model_label(value)
        or is_weak_display_model_label(value)
    ):
        return None
    return value


def _first_text(payload: Mapping[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        if value := to_str(payload.get(key)):
            return value
    return None


def _text(value: Any) -> str | None:
    text = to_str(value)
    return text or None


def _unnamed_model_choice(payload: Mapping[str, Any], model: str | None) -> str | None:
    """Return the model choice that names a device the user never named."""
    if not model and _first_text(payload, ("category", "type")) is not None:
        return device_model_name(payload)
    return model


def _category_model_value(device_info: Mapping[str, Any]) -> str | None:
    category = infer_iot_category(device_info)
    return _CATEGORY_MODEL_KEYS.get(category) if category is not None else None


def _official_product_name(device_info: Mapping[str, Any]) -> str | None:
    """Return an official-looking product name without trusting arbitrary aliases."""
    name = _first_text(device_info, DEVICE_NAME_KEYS)
    if name is None:
        return None
    normalized = name.strip().casefold()
    if any(normalized.startswith(prefix) for prefix in _OFFICIAL_PRODUCT_NAME_PREFIXES):
        return name
    return None
