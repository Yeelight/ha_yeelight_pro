"""Light component naming helpers for Yeelight Pro projections."""

from __future__ import annotations

from ..canonical.models import ComponentInstanceModel
from ..device_channel_generated_names import looks_like_generated_channel_name
from ..device_display import channel_name_label
from ..localization import Localizer
from ..utils import to_int, to_str
from .common import component_index, humanize_component_id

LIGHT_TECHNICAL_NAME_KEYS = {
    "color temperature light": "model_color_temperature_light",
    "color light": "model_color_light",
    "brightness light": "model_dimmable_light",
    "dimming light": "model_dimmable_light",
}


def _project_light_name(
    component: ComponentInstanceModel, *, total: int = 1, localizer: Localizer
) -> str | None:
    """从组件 ID 推断灯光显示名称。"""
    friendly_name = _friendly_component_name(component, localizer)
    if friendly_name and total > 1:
        return friendly_name

    index = component_index(component.component_id)
    if index is not None:
        return _indexed_channel_name(index, total=total, localizer=localizer)

    lowered = component.component_id.lower()
    if lowered in {"light", "main", "main_light"}:
        return None
    if lowered.startswith("light_"):
        suffix = lowered.removeprefix("light_").strip("_")
        if suffix.isdigit():
            return _indexed_channel_name(to_int(suffix), total=total, localizer=localizer)
        return humanize_component_id(suffix, localizer=localizer)
    if lowered.startswith("light"):
        suffix = lowered.removeprefix("light")
        if suffix.isdigit():
            return _indexed_channel_name(to_int(suffix), total=total, localizer=localizer)
        return None
    return humanize_component_id(component.component_id, localizer=localizer)


def _indexed_channel_name(
    index: int | None, *, total: int, localizer: Localizer
) -> str | None:
    """为多路灯光生成稳定的通道名，单路主实体交给设备名承载。"""
    if index is None or total <= 1:
        return None
    return channel_name_label(index=index, component={"io": "output"}, localizer=localizer)


def _friendly_component_name(
    component: ComponentInstanceModel, localizer: Localizer
) -> str | None:
    """返回来自产品 schema 的组件友好名称，过滤技术占位名。

    Yeelight's own Chinese name is shown only on Simplified Chinese systems.
    """
    index = component_index(component.component_id)
    for value in (getattr(component, "desc", None), getattr(component, "name", None)):
        text = to_str(value)
        if not text:
            continue
        friendly = text.removesuffix("组件").strip()
        if not friendly:
            continue
        if friendly.lower() in {"light", "main", "main_light"}:
            continue
        if looks_like_generated_channel_name(friendly, index):
            continue
        if key := _technical_light_name_key(friendly):
            return localizer.text(key)
        if localizer.is_chinese:
            return friendly
    return None


def _technical_light_name_key(value: str) -> str | None:
    """Return the translation key of a technical English light component name."""
    normalized = value.strip().lower().replace("-", " ").replace("_", " ")
    normalized = " ".join(normalized.split())
    return LIGHT_TECHNICAL_NAME_KEYS.get(normalized)
