"""将设备信息从 canonical 或运行时载荷投影为 Home Assistant 结构."""

from __future__ import annotations

from typing import Any, Mapping

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from ..core.device_classification import is_generic_model_label
from ..canonical.models import DeviceInfoModel, HADeviceInstanceModel
from ..device_display import device_model_name


def project_device_info(instance: HADeviceInstanceModel) -> DeviceInfo | None:
    """将 canonical 设备信息投影为 Home Assistant `DeviceInfo` 格式."""
    return project_device_info_model(instance.device_info)


def project_payload_device_info(
    device_payload: Mapping[str, Any],
    instance: HADeviceInstanceModel | None = None,
) -> DeviceInfo | None:
    """从 canonical 实例或顶层 fallback 载荷投影 HA device_info."""
    if instance is not None:
        projected = project_device_info(instance)
        if projected is not None:
            return projected

    payload = device_payload.get("device_info")
    if not isinstance(payload, Mapping):
        return None
    return _project_mapping_device_info(payload)


def project_device_info_model(device_info: DeviceInfoModel | None) -> DeviceInfo | None:
    """将 canonical 设备信息模型投影为 Home Assistant 结构."""
    if device_info is None:
        return None

    projected: DeviceInfo = {}

    if device_info.identifiers:
        projected["identifiers"] = {
            (str(domain), str(identifier))
            for domain, identifier in device_info.identifiers
        }

    if device_info.connections:
        projected["connections"] = {
            (str(connection_type), str(connection_value))
            for connection_type, connection_value in device_info.connections
        }

    if device_info.via_device and len(device_info.via_device) == 2:
        projected["via_device"] = (
            str(device_info.via_device[0]),
            str(device_info.via_device[1]),
        )

    _assign_device_info_scalars(
        projected,
        manufacturer=device_info.manufacturer,
        model=device_info.model,
        model_id=device_info.model_id,
        name=device_info.name,
        serial_number=device_info.serial_number,
        sw_version=device_info.sw_version,
        hw_version=device_info.hw_version,
        configuration_url=device_info.configuration_url,
        entry_type=device_info.entry_type,
        suggested_area=device_info.suggested_area,
    )

    source: dict[str, Any] = dict(projected)
    source["name"] = device_info.name
    source["model"] = device_info.model
    source["model_id"] = device_info.model_id
    _normalize_projected_model(projected, source)

    return projected or None


def _project_mapping_device_info(device_info: Mapping[str, Any]) -> DeviceInfo | None:
    """将 JSON 风格 device_info fallback 规范化为 HA DeviceInfo 结构."""
    projected: DeviceInfo = {}

    if identifiers := _project_pair_set(device_info.get("identifiers")):
        projected["identifiers"] = identifiers
    if connections := _project_pair_set(device_info.get("connections")):
        projected["connections"] = connections
    if via_device := _project_pair(device_info.get("via_device")):
        projected["via_device"] = via_device

    _assign_device_info_scalars(
        projected,
        manufacturer=device_info.get("manufacturer"),
        model=device_info.get("model"),
        model_id=device_info.get("model_id"),
        name=device_info.get("name"),
        serial_number=device_info.get("serial_number"),
        sw_version=device_info.get("sw_version"),
        hw_version=device_info.get("hw_version"),
        configuration_url=device_info.get("configuration_url"),
        entry_type=device_info.get("entry_type"),
        suggested_area=device_info.get("suggested_area"),
    )

    _normalize_projected_model(projected, device_info)

    return projected or None


def _assign_device_info_scalars(
    projected: DeviceInfo,
    *,
    manufacturer: Any,
    model: Any,
    model_id: Any,
    name: Any,
    serial_number: Any,
    sw_version: Any,
    hw_version: Any,
    configuration_url: Any,
    entry_type: Any,
    suggested_area: Any,
) -> None:
    """按 DeviceInfo TypedDict 精确字段赋值。"""
    if manufacturer is not None:
        projected["manufacturer"] = manufacturer
    if model is not None:
        projected["model"] = model
    if model_id is not None:
        projected["model_id"] = model_id
    if name is not None:
        projected["name"] = name
    if serial_number is not None:
        projected["serial_number"] = serial_number
    if sw_version is not None:
        projected["sw_version"] = sw_version
    if hw_version is not None:
        projected["hw_version"] = hw_version
    if configuration_url is not None:
        projected["configuration_url"] = configuration_url
    if entry_type is not None:
        if isinstance(entry_type, DeviceEntryType):
            projected["entry_type"] = entry_type
        elif isinstance(entry_type, str):
            try:
                projected["entry_type"] = DeviceEntryType(entry_type)
            except ValueError:
                pass
    if suggested_area is not None:
        projected["suggested_area"] = suggested_area


def _project_pair_set(value: Any) -> set[tuple[str, str]]:
    """将 JSON pair list 转为 HA registry tuple set."""
    pairs: set[tuple[str, str]] = set()
    for item in value or []:
        pair = _project_pair(item)
        if pair is not None:
            pairs.add(pair)
    return pairs


def _project_pair(value: Any) -> tuple[str, str] | None:
    """将 JSON pair 转为 HA registry tuple."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return (str(value[0]), str(value[1]))
    return None


def _normalize_projected_model(
    projected: DeviceInfo,
    source: Mapping[str, Any],
) -> None:
    """Replace broad fallback model labels before they reach device registry."""
    model = projected.get("model")
    if model is None or not is_generic_model_label(model):
        return

    normalized = device_model_name(source)
    if normalized and not is_generic_model_label(normalized):
        projected["model"] = normalized
        return
    projected.pop("model", None)


def flatten_instance_state(instance: HADeviceInstanceModel | None) -> dict[str, Any]:
    """将组件状态展平为简单的运行时状态视图."""
    if instance is None:
        return {}

    merged: dict[str, Any] = {}
    for component in instance.components:
        state = component.state
        if not isinstance(state, Mapping):
            continue
        for key, value in state.items():
            key_text = str(key).strip()
            if not key_text or key_text in merged:
                continue
            merged[key_text] = value
    return merged
