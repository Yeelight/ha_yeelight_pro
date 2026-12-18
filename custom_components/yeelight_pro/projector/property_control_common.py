"""Shared helpers for writable property control projections."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..canonical.models import (
    ComponentInstanceModel,
    HADeviceInstanceModel,
    PropertyModel,
    ValueItemModel,
    ValueRangeModel,
)
from ..capabilities.registry import property_spec
from ..entity_category import entity_category_for_property
from .common import (
    component_state_key,
    load_product_model,
    payload_available,
    product_component,
    schema_backed_component_available,
)
from .property_control_ownership import is_main_entity_property
BOOL_FORMATS = frozenset({"bool", "boolean"})
NON_BOOL_FORMATS = frozenset({
    "enum",
    "float",
    "int",
    "int64",
    "integer",
    "jsonarray",
    "jsonobj",
    "str",
    "string",
    "uint8",
    "uint16",
    "uint32",
})
AUXILIARY_BOOL_CONFIG_PROPS = frozenset({
    "acrc",
    "blp",
    "keys_visible",
    "lc",
    "li",
    "ntOn",
    "temp_hidden",
    "time_hidden",
    "weather_hidden",
})
READ_ONLY_ENUM_CODES_BY_PROP = {
    "bhm": frozenset({"5"}),
}


def schema_properties(
    device_payload: Mapping[str, Any],
    component: ComponentInstanceModel,
) -> list[PropertyModel]:
    """Return schema properties for a component."""
    product_model = load_product_model(device_payload)
    product = product_component(product_model, component.component_id)
    return list(product.properties) if product is not None else []


def is_writable_auxiliary_property(
    prop: PropertyModel,
    component: ComponentInstanceModel | None = None,
) -> bool:
    """Return true for writable range/enum properties owned by helper entities."""
    return auxiliary_property_skip_reason(prop, component) is None


def auxiliary_property_skip_reason(
    prop: PropertyModel,
    component: ComponentInstanceModel | None = None,
) -> str | None:
    """Return why a range/enum property cannot become a helper entity."""
    spec = property_spec(prop.prop_id)
    if spec is None or not spec.writable:
        return "undocumented_or_registry_read_only_property"
    if is_main_entity_property(prop.prop_id, component):
        return "owned_by_main_entity"
    if looks_bool(prop):
        return "boolean_property"
    if not _access_allows_write(prop.access):
        return "schema_read_only"
    return None


def is_writable_auxiliary_bool_property(
    prop: PropertyModel,
    component: ComponentInstanceModel | None = None,
) -> bool:
    """Return true for documented writable bool helper properties."""
    return auxiliary_bool_property_skip_reason(prop, component) is None


def auxiliary_bool_property_skip_reason(
    prop: PropertyModel,
    component: ComponentInstanceModel | None = None,
) -> str | None:
    """Return why a bool property cannot become a helper switch entity."""
    spec = property_spec(prop.prop_id)
    if spec is None or not spec.writable:
        return "undocumented_or_registry_read_only_property"
    if is_main_entity_property(prop.prop_id, component):
        return "owned_by_main_entity"
    if not looks_bool(prop):
        return "not_boolean_property"
    if not _access_allows_write(prop.access):
        return "schema_read_only"
    return None


def control_available(
    device_payload: Mapping[str, Any],
    instance: HADeviceInstanceModel,
    component: ComponentInstanceModel,
) -> bool:
    """Keep schema-backed controls available when current read state is sparse."""
    product_model = load_product_model(device_payload)
    return schema_backed_component_available(
        payload_available(device_payload, instance),
        component,
        schema_component=product_component(product_model, component.component_id),
    )


def looks_bool(prop: PropertyModel) -> bool:
    """Return whether a property has boolean semantics."""
    if prop.prop_id in AUXILIARY_BOOL_CONFIG_PROPS:
        return True
    for item in (prop.format, prop.property_type):
        normalized = (item or "").lower()
        if normalized in BOOL_FORMATS:
            return True
        if normalized in NON_BOOL_FORMATS:
            return False
    if prop.value_range is not None or prop.value_list:
        return False
    spec = property_spec(prop.prop_id)
    return bool(spec is not None and spec.data_type.lower() in BOOL_FORMATS)


def control_value_range(prop: PropertyModel) -> ValueRangeModel | None:
    """Return schema or registry-backed numeric range metadata."""
    if prop.value_range is not None:
        return prop.value_range
    spec = property_spec(prop.prop_id)
    if spec is None or spec.value_range is None:
        return None
    minimum, maximum, step = spec.value_range
    return ValueRangeModel(
        min=_range_value(minimum),
        max=_range_value(maximum),
        step=_range_value(step),
    )


def complete_control_value_range(prop: PropertyModel) -> ValueRangeModel | None:
    """Return numeric range metadata only when HA can safely expose a number."""
    value_range = control_value_range(prop)
    if value_range is None or value_range.min is None or value_range.max is None:
        return None
    return value_range


def control_value_list(prop: PropertyModel) -> list[ValueItemModel]:
    """Return schema or registry-backed enum metadata."""
    if prop.value_list:
        return prop.value_list
    spec = property_spec(prop.prop_id)
    if spec is None or not spec.value_list:
        return []
    return [ValueItemModel(code=code) for code in spec.value_list]


def writable_control_value_list(prop: PropertyModel) -> list[ValueItemModel]:
    """Return enum values that are valid write targets for helper selects."""
    items = control_value_list(prop)
    read_only_codes = READ_ONLY_ENUM_CODES_BY_PROP.get(prop.prop_id)
    if not read_only_codes:
        return items
    return [item for item in items if str(item.code) not in read_only_codes]


def control_unit(prop: PropertyModel) -> str | None:
    """Return schema or registry-backed unit metadata."""
    if prop.unit:
        return prop.unit
    spec = property_spec(prop.prop_id)
    return spec.unit if spec is not None else None


def switch_command_values(prop: PropertyModel) -> tuple[Any, Any]:
    """Return raw on/off values matching the Yeelight property type."""
    spec = property_spec(prop.prop_id)
    data_type = prop.property_type or (spec.data_type if spec is not None else "") or ""
    if data_type.lower() in {"int", "integer", "uint8", "uint16", "uint32"}:
        return 1, 0
    return True, False


def _range_value(value: Any) -> int | None:
    """Return the integer range value supported by canonical ValueRangeModel."""
    return None if value is None else int(value)


def _access_allows_write(value: str | None) -> bool:
    """Return true for normalized or documented writable access text."""
    return False if value is None else "write" in value.lower() or "写" in value


def control_key(
    instance: HADeviceInstanceModel,
    component_id: str,
    prop_id: str,
) -> str:
    """Return the runtime control key for a component property."""
    return component_state_key(instance, component_id, prop_id)


def number_icon(prop: PropertyModel) -> str | None:
    """Return an icon for numeric helper controls."""
    if prop.unit == "%":
        return "mdi:tune-variant"
    return "mdi:numeric"


def select_icon(prop: PropertyModel) -> str | None:
    """Return an icon for enum helper controls."""
    if prop.prop_id in {"rd", "dir"}:
        return "mdi:swap-horizontal"
    return "mdi:form-dropdown"


def switch_icon(prop: PropertyModel) -> str | None:
    """Return an icon for bool helper controls."""
    if prop.prop_id == "acrc":
        return "mdi:remote"
    return "mdi:toggle-switch"


__all__ = (
    "control_available",
    "control_key",
    "control_unit",
    "control_value_list",
    "control_value_range",
    "entity_category_for_property",
    "auxiliary_bool_property_skip_reason",
    "auxiliary_property_skip_reason",
    "complete_control_value_range",
    "is_writable_auxiliary_bool_property",
    "is_writable_auxiliary_property",
    "number_icon",
    "schema_properties",
    "select_icon",
    "switch_command_values",
    "switch_icon",
    "writable_control_value_list",
)
