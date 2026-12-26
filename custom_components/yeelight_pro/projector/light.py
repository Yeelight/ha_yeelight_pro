"""Yeelight Pro 灯光投影模块：将设备运行时数据投影为 Home Assistant 灯光实体视图。"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Mapping

from homeassistant.components.light import ColorMode
from homeassistant.helpers.device_registry import DeviceInfo

from ..canonical.models import ComponentInstanceModel, HADeviceInstanceModel
from ..core.light_eligibility import (
    component_skip_reason,
    infer_features_from_payload,
    light_control_key,
    payload_skip_reason,
    resolve_light_features,
)
from ..identity import payload_entity_unique_id_prefix
from ..localization import Localizer
from ..utils import to_bool
from .common import (
    load_instance,
    load_product_model,
    product_component,
    NumericRange,
    component_state_view,
    payload_available,
    schema_backed_component_available,
)
from .device import project_payload_device_info
from .light_helpers import (
    DEFAULT_BRIGHTNESS_RANGE,
    DEFAULT_COLOR_TEMP_RANGE_KELVIN,
    LIGHT_COLOR_MODE_HINT_KEY as _LIGHT_COLOR_MODE_HINT_KEY,
    _constraint,
    _has_brightness_capability,
    _has_color_temp_capability,
    _project_brightness,
    _project_color_temp,
    _project_color_temp_kelvin,
    _project_icon,
    _project_max_mireds,
    _project_min_mireds,
    _project_rgb_color,
    _resolve_color_mode,
    _resolve_range,
    _resolve_supported_color_modes,
)
from .light_name_helpers import _project_light_name

LIGHT_COLOR_MODE_HINT_KEY = _LIGHT_COLOR_MODE_HINT_KEY
_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class HALightProjection:
    """设备运行时数据投影后的 Home Assistant 灯光视图。"""

    component_id: str
    unique_id: str
    name: str | None
    available: bool
    is_on: bool
    brightness: int | None
    color_temp: int | None
    color_temp_kelvin: int | None
    rgb_color: tuple[int, int, int] | None
    supported_color_modes: set[ColorMode]
    color_mode: ColorMode
    min_mireds: int | None
    max_mireds: int | None
    brightness_range: NumericRange | None
    color_temp_range_kelvin: NumericRange | None
    device_info: DeviceInfo | None
    icon: str | None = None
    power_key: str = "p"
    brightness_key: str = "l"
    color_temp_key: str = "ct"
    rgb_key: str = "c"


def project_light(
    device_payload: Mapping[str, Any], *, domain: str, localizer: Localizer
) -> HALightProjection | None:
    """将协调器设备载荷投影为 Home Assistant 灯光视图。"""
    lights = project_lights(device_payload, domain=domain, localizer=localizer)
    return lights[0] if lights else None


def project_lights(
    device_payload: Mapping[str, Any], *, domain: str, localizer: Localizer
) -> list[HALightProjection]:
    """将协调器设备载荷投影为一个或多个 Home Assistant 灯光视图。"""
    instance = load_instance(device_payload)
    if instance is None:
        legacy = _project_legacy_light(device_payload, domain=domain)
        return [legacy] if legacy is not None else []

    components = _light_components(instance, device_payload)
    total = len(components)
    return [
        _project_instance_light(
            device_payload, instance, component, total=total, domain=domain, localizer=localizer
        )
        for component in components
    ]


def _project_legacy_light(
    device_payload: Mapping[str, Any], *, domain: str
) -> HALightProjection | None:
    """兼容旧版扁平载荷格式的灯光投影。"""
    state = dict(device_payload.get("params") or {})
    if reason := payload_skip_reason(device_payload, state):
        _LOGGER.debug(
            "Skipping legacy light projection: device_id=%s category=%s type=%s "
            "props=%s reason=%s",
            device_payload.get("device_id"),
            device_payload.get("category"),
            device_payload.get("type"),
            sorted(str(key) for key in state),
            reason,
        )
        return None

    features = infer_features_from_payload(device_payload, state)
    supported_color_modes = _resolve_supported_color_modes(features)
    color_mode = _resolve_color_mode(
        supported_color_modes,
        state=state,
        device_payload=device_payload,
    )
    brightness_range = _resolve_range(
        None,
        default=(
            DEFAULT_BRIGHTNESS_RANGE
            if _has_brightness_capability(features, state)
            else None
        ),
    )
    color_temp_range = _resolve_range(
        None,
        default=(
            DEFAULT_COLOR_TEMP_RANGE_KELVIN
            if _has_color_temp_capability(features, state)
            else None
        ),
    )
    is_on = to_bool(state.get("p"))
    device_id = str(device_payload.get("device_id", "unknown"))
    unique_id_prefix = payload_entity_unique_id_prefix(device_payload, domain=domain)

    return HALightProjection(
        component_id="light",
        unique_id=f"{unique_id_prefix}_{device_id}_light",
        name=None,
        available=to_bool(device_payload.get("online"), default=True),
        is_on=is_on,
        brightness=_project_brightness(state, brightness_range, is_on=is_on),
        color_temp=_project_color_temp(state),
        color_temp_kelvin=_project_color_temp_kelvin(state),
        rgb_color=_project_rgb_color(state),
        supported_color_modes=supported_color_modes,
        color_mode=color_mode,
        min_mireds=_project_min_mireds(color_temp_range),
        max_mireds=_project_max_mireds(color_temp_range),
        brightness_range=brightness_range,
        color_temp_range_kelvin=color_temp_range,
        device_info=project_payload_device_info(device_payload),
        icon=_project_icon(device_payload, supported_color_modes),
    )


def _project_instance_light(
    device_payload: Mapping[str, Any],
    instance: HADeviceInstanceModel,
    component: ComponentInstanceModel,
    *,
    total: int,
    domain: str,
    localizer: Localizer,
) -> HALightProjection:
    """投影单个 canonical light component。"""
    product_model = load_product_model(device_payload)
    state = component_state_view(
        dict(device_payload.get("params") or {}),
        instance,
        component,
        ("p", "l", "ct", "c"),
    )
    product = product_component(product_model, component.component_id)
    features = resolve_light_features(component, device_payload, product)
    supported_color_modes = _resolve_supported_color_modes(features)
    color_mode = _resolve_color_mode(
        supported_color_modes,
        state=state,
        device_payload=device_payload,
    )
    brightness_range = _resolve_range(
        _constraint(component, "brightness", product),
        default=(
            DEFAULT_BRIGHTNESS_RANGE
            if _has_brightness_capability(features, state)
            else None
        ),
    )
    color_temp_range = _resolve_range(
        _constraint(component, "color_temp_kelvin", product),
        default=(
            DEFAULT_COLOR_TEMP_RANGE_KELVIN
            if _has_color_temp_capability(features, state)
            else None
        ),
    )
    is_on = to_bool(state.get("p"))
    unique_id_prefix = payload_entity_unique_id_prefix(device_payload, domain=domain)

    return HALightProjection(
        component_id=component.component_id,
        unique_id=f"{unique_id_prefix}_{instance.device_id}_{component.component_id}",
        name=_project_light_name(component, total=total, localizer=localizer),
        available=schema_backed_component_available(
            payload_available(device_payload, instance),
            component,
            schema_component=product,
        ),
        is_on=is_on,
        brightness=_project_brightness(state, brightness_range, is_on=is_on),
        color_temp=_project_color_temp(state),
        color_temp_kelvin=_project_color_temp_kelvin(state),
        rgb_color=_project_rgb_color(state),
        supported_color_modes=supported_color_modes,
        color_mode=color_mode,
        min_mireds=_project_min_mireds(color_temp_range),
        max_mireds=_project_max_mireds(color_temp_range),
        brightness_range=brightness_range,
        color_temp_range_kelvin=color_temp_range,
        device_info=project_payload_device_info(device_payload, instance),
        icon=_project_icon(device_payload, supported_color_modes),
        power_key=light_control_key(component, "p"),
        brightness_key=light_control_key(component, "l"),
        color_temp_key=light_control_key(component, "ct"),
        rgb_key=light_control_key(component, "c"),
    )


def _light_components(
    instance: HADeviceInstanceModel,
    device_payload: Mapping[str, Any],
) -> list[ComponentInstanceModel]:
    """返回所有应投影为 light 的组件，按原始组件顺序稳定排序。"""
    product_model = load_product_model(device_payload)
    components: list[ComponentInstanceModel] = []
    for component in instance.components:
        product = product_component(product_model, component.component_id)
        reason = component_skip_reason(component, device_payload, product)
        if reason is None:
            components.append(component)
            continue
        _LOGGER.debug(
            "Skipping light component projection: device_id=%s component_id=%s "
            "category=%s product_category=%s props=%s reason=%s",
            instance.device_id,
            component.component_id,
            component.category,
            None if product is None else product.category,
            sorted(str(key) for key in component.state),
            reason,
        )
    return components


__all__ = ["HALightProjection", "LIGHT_COLOR_MODE_HINT_KEY", "project_light", "project_lights"]