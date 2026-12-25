"""Light eligibility shared by physical projections and room membership."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..canonical.models import ComponentInstanceModel, ComponentModel
from ..utils import to_category, to_int
from .device_runtime_capabilities import state_blocks_light_projection
from .platform_evidence import (
    component_has_light_evidence,
    payload_category,
    payload_has_light_evidence,
)
from .projection_models import component_index, load_instance, load_product_model, product_component

LEGACY_LIGHT_PRODUCT_TYPES = frozenset({2, 3, 4, 14, 30})


def resolve_light_features(
    component: ComponentInstanceModel,
    device_payload: Mapping[str, Any],
    product_component: ComponentModel | None,
) -> set[str]:
    """解析组件的灯光特征集合，优先使用实例能力，回退到产品定义和载荷推断。"""
    features = {
        str(item).strip().lower()
        for item in (component.instance_capabilities.features if component.instance_capabilities else [])
        if str(item).strip()
    }
    if features:
        return features
    schema_features = _infer_features_from_product_component(product_component)
    if schema_features:
        return schema_features
    return infer_features_from_payload(device_payload, component.state)


def infer_features_from_payload(
    device_payload: Mapping[str, Any],
    state: Mapping[str, Any],
) -> set[str]:
    """从载荷和状态中推断灯光特征。"""
    features: set[str] = set()

    if "p" in state:
        features.add("onoff")
    if "l" in state:
        features.add("brightness")
    if "ct" in state:
        features.add("color_temp")
    if "c" in state:
        features.add("rgb")
    if not features and _payload_is_light(device_payload):
        features.update(_legacy_product_type_features(device_payload.get("product_type")))

    return features


def _payload_is_light(device_payload: Mapping[str, Any]) -> bool:
    """Return true when payload identity is explicitly light-like."""
    if to_category(device_payload.get("ha_platform")) == "light":
        return True
    return payload_category(device_payload) == "light"


def _infer_features_from_product_component(product_component: ComponentModel | None) -> set[str]:
    """从产品组件属性定义中推断灯光特征。"""
    if product_component is None:
        return set()

    prop_ids = {prop.prop_id for prop in product_component.properties}
    features: set[str] = set()
    if "p" in prop_ids or "sp" in prop_ids:
        features.add("onoff")
    if "l" in prop_ids:
        features.add("brightness")
    if "ct" in prop_ids:
        features.add("color_temp")
    if "c" in prop_ids:
        features.add("rgb")
    return features


def _legacy_product_type_features(product_type: Any) -> set[str]:
    """仅在无 schema/state 能力时兼容旧 product_type 灯型提示。"""
    normalized = to_int(product_type)
    if normalized not in LEGACY_LIGHT_PRODUCT_TYPES:
        return set()
    features = {"onoff", "brightness"}
    if normalized == 3:
        features.add("color_temp")
    if normalized == 4:
        features.add("rgb")
    return features


def light_control_key(component: ComponentInstanceModel, prop: str) -> str:
    """返回组件控制键；带 index 的 OpenAPI 子设备使用 N-prop。"""
    index = component_index(component.component_id)
    if index is None:
        return prop
    return f"{index}-{prop}"


def light_power_keys(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Return the power controls of exactly the lights the platform will project."""
    instance = load_instance(payload)
    if instance is None:
        reason = payload_skip_reason(payload, dict(payload.get("params") or {}))
        return ("p",) if reason is None else ()
    model = load_product_model(payload)
    keys = []
    for component in instance.components:
        product = product_component(model, component.component_id)
        if component_skip_reason(component, payload, product) is None:
            keys.append(light_control_key(component, "p"))
    return tuple(keys)


def component_skip_reason(
    component: ComponentInstanceModel, payload: Mapping[str, Any], product: ComponentModel | None,
) -> str | None:
    """Explain why a component cannot be projected, or return None for a light."""
    state = component.state
    if not component_has_light_evidence(component, product) and payload_skip_reason(payload, state):
        return "missing_light_capability_evidence"
    if not resolve_light_features(component, payload, product):
        if state_blocks_light_projection(payload, state):
            return "state_blocks_light_projection"
        if not {"p", "l", "ct", "c"} & set(state):
            return "missing_light_state_property"
    return None


def payload_skip_reason(
    device_payload: Mapping[str, Any],
    state: Mapping[str, Any],
) -> str | None:
    """Return why a flat payload cannot be projected as a light."""
    if state_blocks_light_projection(device_payload, state):
        return "state_blocks_light_projection"
    if not {"p", "l", "ct", "c"} & set(state):
        return "missing_light_properties"

    if payload_has_light_evidence(device_payload, state):
        return None

    if _legacy_type_light_has_controls(device_payload, state):
        return None
    return "missing_light_capability_evidence"


def _legacy_type_light_has_controls(
    device_payload: Mapping[str, Any],
    state: Mapping[str, Any],
) -> bool:
    """Keep old light rows only when their state exposes real light controls."""
    if to_category(device_payload.get("type")) != "light":
        return False
    if to_category(device_payload.get("category")):
        return False
    return bool({"l", "ct", "c"} & set(state))
