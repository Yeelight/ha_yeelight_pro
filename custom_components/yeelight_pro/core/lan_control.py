"""Coordinator helpers for Yeelight Pro LAN gateway control."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .exceptions import CommandError, YeelightProError, safe_error_summary

_LAN_NODE_TYPES = {
    "room": 1,
    "device": 2,
    "area": 3,
    "group": 4,
    "house": 5,
}


async def async_try_lan_control_device(
    lan_runtime: Any,
    *,
    device_id: int,
    params: Mapping[str, Any],
    duration: int | None = 500,
    delay: int | None = None,
    delayoff: int | None = None,
) -> bool:
    """Send a device property command through an active LAN runtime if possible."""
    node = _lan_set_node(device_id, 2, params, duration, lan_runtime=lan_runtime)
    if delay is not None:
        node["delay"] = delay
    if delayoff is not None:
        node["delayoff"] = delayoff
    return await _async_try_send_lan_properties(
        lan_runtime,
        nodes=[node],
        action="control device",
    )


async def async_try_lan_adjust_device(
    lan_runtime: Any,
    *,
    device_id: int,
    adjust: Mapping[str, Any],
) -> bool:
    """Send a device adjust command (relative value change) over LAN.

    adjust 格式: {"l": "-10/100", "ct": "-1/5"}
    分母 = 预设档位总数，分子 = 增减档位数（带正负号）
    """
    if not adjust:
        return False
    return await _async_try_send_lan_properties(
        lan_runtime,
        nodes=[{"id": device_id, "nt": 2, "adjust": dict(adjust)}],
        action="adjust device",
    )


async def async_try_lan_action_device(
    lan_runtime: Any,
    *,
    device_id: int,
    action: Mapping[str, Any],
) -> bool:
    """Send a device action command (blink, motorAdjust, delayCancel) over LAN.

    action 格式: {"blink": {"repeat": 4, "type": "urgent"}}
                  {"motorAdjust": {"type": "pause"}}
                  {"delayCancel": {"type": "off", "addr": 1}}
    """
    if not action:
        return False
    return await _async_try_send_lan_properties(
        lan_runtime,
        nodes=[{"id": device_id, "nt": 2, "action": dict(action)}],
        action="device action",
    )


def _lan_set_node(
    node_id: int,
    node_type: int,
    params: Mapping[str, Any],
    duration: int | None,
    *,
    lan_runtime: Any = None,
) -> dict[str, Any]:
    """Without duration, the device uses the fade saved in the Yeelight app."""
    node: dict[str, Any] = {"id": node_id, "nt": node_type, "set": dict(params)}
    _omit_redundant_power_for_brightness(
        node["set"],
        node_type,
        endpoint_kind=getattr(lan_runtime, "endpoint_kind", "gateway"),
    )
    if duration is not None:
        node["duration"] = duration
    return node


def _omit_redundant_power_for_brightness(
    set_params: dict[str, Any],
    node_type: int,
    *,
    endpoint_kind: str = "gateway",
) -> None:
    """Omit redundant `p: True` on gateway device/group writes with `l > 0`.

    BLE-Mesh gateways split `{"p": true, "l": ...}` into OnOff plus Lightness/CTL
    commands, causing a mid-ramp hitch when waking from a dimmer state.
    """
    if (
        endpoint_kind != "gateway"
        or node_type not in (2, 4)
        or set_params.get("p") is not True
    ):
        return
    brightness = set_params.get("l")
    if (
        isinstance(brightness, (int, float))
        and not isinstance(brightness, bool)
        and brightness > 0
    ):
        set_params.pop("p", None)

def lan_runtime_connected(lan_runtime: Any) -> bool:
    """Return whether an injected LAN runtime can currently send commands."""
    return _lan_runtime_connected(lan_runtime)

def lan_runtime_available(lan_runtime: Any) -> bool:
    """Return whether an injected LAN runtime still carries live state for availability.

    A runtime with an availability grace window keeps entities available for a
    bounded time after the gateway connection drops. Runtimes without that
    window fall back to the strict connection check, and command sending never
    uses the grace window.
    """
    try:
        available = getattr(lan_runtime, "available", None)
    except Exception:
        available = None
    if isinstance(available, bool):
        return available
    return _lan_runtime_connected(lan_runtime)


async def async_try_lan_toggle_device(
    lan_runtime: Any,
    *,
    device_id: int,
    properties: list[str],
) -> bool:
    """Send a device toggle command through an active LAN runtime if possible."""
    if not properties:
        return False
    return await _async_try_send_lan_properties(
        lan_runtime,
        nodes=[{"id": device_id, "nt": 2, "toggle": list(properties)}],
        action="toggle device",
    )


async def async_try_lan_control_group(
    lan_runtime: Any,
    *,
    group_id: str,
    params: Mapping[str, Any],
    duration: int | None = 500,
) -> bool:
    """Send a group property command through an active LAN runtime if possible."""
    return await async_try_lan_control_node(
        lan_runtime,
        node_kind="group",
        resource_id=group_id,
        params=params,
        duration=duration,
    )


async def async_try_lan_control_node(
    lan_runtime: Any,
    *,
    node_kind: str,
    resource_id: int | str,
    params: Mapping[str, Any],
    duration: int | None = 500,
) -> bool:
    """Send a topology-node property command through LAN when possible."""
    node_id = _lan_uint_id(resource_id)
    node_type = _LAN_NODE_TYPES.get(node_kind)
    if node_id is None or node_type is None:
        return False
    return await _async_try_send_lan_properties(
        lan_runtime,
        nodes=[_lan_set_node(node_id, node_type, params, duration, lan_runtime=lan_runtime)],
        action=f"control {node_kind}",
    )


async def async_try_lan_execute_scene(
    lan_runtime: Any,
    *,
    scene_id: str,
    duration: int = 500,
) -> bool:
    """Send a scene execution command through an active LAN runtime if possible."""
    node_id = _lan_uint_id(scene_id)
    if node_id is None:
        return False
    return await _async_try_send_lan_properties(
        lan_runtime,
        nodes=[],
        scenes=[{"id": node_id, "duration": duration}],
        action="execute scene",
    )


async def async_try_lan_simulate_event(
    lan_runtime: Any,
    *,
    device_id: int,
    event_type: str,
    params: Mapping[str, Any] | None = None,
) -> bool:
    """Send a virtual sensor event simulation over LAN.

    协议规范：gateway_set.event 用于模拟传感器事件触发。
    event_type 示例: "panel.click", "motion.true", "contact.open"
    params 示例: {"key": 3, "count": 1}
    """
    node: dict[str, Any] = {
        "id": device_id,
        "nt": 2,
        "value": event_type,
    }
    if params:
        node["params"] = dict(params)
    if not _lan_runtime_connected(lan_runtime):
        return False
    send = getattr(lan_runtime, "async_send_and_wait", None)
    if not callable(send):
        return False
    builder = getattr(lan_runtime, "_builder", None)
    if builder is None:
        return False
    message = builder.set_event(nodes=[node])
    try:
        ack = await send(message)
    except YeelightProError:
        raise
    except Exception as err:
        raise CommandError(
            f"Failed to simulate event over LAN: {safe_error_summary(err)}"
        ) from None
    if ack is None:
        raise CommandError("LAN simulate event timed out waiting for ACK")
    if isinstance(ack, Mapping) and ack.get("result") == "error":
        error_data = ack.get("data", {})
        raise CommandError(f"LAN simulate event rejected: {error_data}")
    return True


async def _async_try_send_lan_properties(
    lan_runtime: Any,
    *,
    nodes: list[Mapping[str, Any]],
    action: str,
    scenes: list[Mapping[str, Any]] | None = None,
) -> bool:
    """Send one gateway_set.prop frame when the LAN runtime is connected.

    等待网关 ACK 响应，若 result 为 error 则抛出 CommandError。
    """
    if not _lan_runtime_connected(lan_runtime):
        return False
    send = getattr(lan_runtime, "async_set_properties", None)
    if not callable(send):
        return False
    try:
        ack = await send(nodes, scenes=scenes) if scenes is not None else await send(nodes)
    except YeelightProError:
        raise
    except Exception as err:
        raise CommandError(
            f"Failed to {action} over LAN: {safe_error_summary(err)}"
        ) from None
    # 检查 ACK 结果
    if ack is None:
        raise CommandError(f"LAN {action} timed out waiting for ACK")
    if isinstance(ack, Mapping) and ack.get("result") == "error":
        error_data = ack.get("data", {})
        raise CommandError(
            f"LAN {action} rejected: {error_data}"
        )
    return True


def _lan_runtime_connected(lan_runtime: Any) -> bool:
    """Return whether the runtime reports an active TCP connection."""
    health = getattr(lan_runtime, "health", None)
    as_dict = getattr(health, "as_dict", None)
    if not callable(as_dict):
        return False
    try:
        data = as_dict()
    except Exception:
        return False
    return bool(
        isinstance(data, Mapping)
        and data.get("running") is True
        and data.get("connected") is True
    )


def _lan_uint_id(value: Any) -> int | None:
    """Return an unsigned LAN node id or None when a cloud id is not LAN-safe."""
    if isinstance(value, bool):
        return None
    try:
        node_id = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return node_id if node_id >= 0 else None


__all__ = [
    "async_try_lan_action_device",
    "async_try_lan_adjust_device",
    "async_try_lan_control_device",
    "async_try_lan_control_group",
    "async_try_lan_control_node",
    "async_try_lan_execute_scene",
    "async_try_lan_simulate_event",
    "async_try_lan_toggle_device",
    "lan_runtime_connected",
]
