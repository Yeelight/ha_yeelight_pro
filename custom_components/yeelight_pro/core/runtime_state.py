"""Runtime state merge helpers for Yeelight Pro coordinator payloads."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from time import monotonic
from types import MappingProxyType
from typing import Any

from ..utils import to_bool, to_int
from .group_rows import GROUP_PROPERTY_SPECS_KEY

# 推送/HA 写入的值在此时长内优先于云端轮询；实测云端约 2 秒反映写入，余量覆盖轮询自身耗时。
RUNTIME_OVERRIDE_GRACE_SECONDS = 10.0
ONLINE_PARAM = "o"
CanonicalRebuilder = Callable[[dict[str, Any]], None]
PayloadSnapshot = list[tuple[dict[str, Any], dict[str, Any]]]
SNAPSHOT_PAYLOAD_KEYS = (
    "params",
    "online",
    "ha_device_instance",
    "ha_product_model",
    "model_id",
)


class RuntimeStateStore:
    """保存运行时状态覆盖，并同步 coordinator 当前载荷."""

    def __init__(self) -> None:
        self._overrides: dict[int, dict[str, Any]] = {}
        self._written_at: dict[int, dict[str, float]] = {}

    @property
    def overrides(self) -> Mapping[int, Mapping[str, Any]]:
        """返回只读覆盖视图，供内部测试和诊断读取."""
        return MappingProxyType(self._overrides)

    def write_times(self, device_id: int) -> dict[str, float]:
        """Capture per-property versions before an optimistic command."""
        return self._written_at.get(device_id, {}).copy()

    def writes_since(self, device_id: int, previous: Mapping[str, float]) -> dict[str, Any]:
        """Keep acknowledgements and pushes that arrived while a command was pending."""
        params = self._overrides.get(device_id, {}).get("params", {})
        times = self._written_at.get(device_id, {})
        return {key: params[key] for key in params if times[key] != previous.get(key)}

    def apply_to_device(self, device: dict[str, Any]) -> dict[str, Any]:
        """把已保存的运行时覆盖应用到 normalize 后的设备."""
        device_id = device.get("id")
        if device_id not in self._overrides:
            return device

        overrides = self._overrides[device_id]
        params = overrides.get("params")
        merge_runtime_state_into_payload(
            device,
            params if isinstance(params, Mapping) else {},
            online=overrides.get("online"),
        )
        return device

    def poll_override_applier(self) -> Callable[[dict[str, Any]], dict[str, Any]]:
        """返回本次云端轮询的覆盖应用函数，须在轮询开始时调用."""
        settled_before = monotonic() - RUNTIME_OVERRIDE_GRACE_SECONDS

        def _apply(device: dict[str, Any]) -> dict[str, Any]:
            self._drop_settled(device, settled_before)
            return self.apply_to_device(device)

        return _apply

    def _drop_settled(self, device: Mapping[str, Any], settled_before: float) -> None:
        """丢弃已被本次云端轮询结果取代的覆盖."""
        device_id: Any = device.get("id")
        overrides = self._overrides.get(device_id)
        if not overrides:
            return
        written_at = self._written_at[device_id]
        params, polled = overrides.get("params"), device.get("params")
        if isinstance(params, dict) and isinstance(polled, Mapping):
            settled = [key for key in params if key in polled and written_at[key] < settled_before]
            for key in settled:
                del params[key]
        if "online" in overrides and "online" in device and written_at[ONLINE_PARAM] < settled_before:
            del overrides["online"]

    def store_update(
        self,
        device_id: int,
        params: Mapping[str, Any],
        *,
        devices: Mapping[int, dict[str, Any]],
        gateways: Mapping[int, dict[str, Any]],
        data: Mapping[int, Any],
        rebuild_canonical: CanonicalRebuilder,
        groups: list[dict[str, Any]] | None = None,
    ) -> bool:
        """保存运行时更新，并同步当前已加载的设备、网关和灯组载荷.

        返回已加载载荷的状态是否因此变化；重复的相同更新返回 False，
        调用方据此决定是否需要唤醒实体。
        """
        if not params:
            return False

        overrides = self._overrides.setdefault(device_id, {})
        override_params = overrides.setdefault("params", {})
        if not isinstance(override_params, dict):
            override_params = {}
            overrides["params"] = override_params
        override_params.update(dict(params))
        self._written_at.setdefault(device_id, {}).update(dict.fromkeys(params, monotonic()))

        online = online_from_params(params)
        if online is not None:
            overrides["online"] = online

        return merge_runtime_state_into_loaded_payloads(
            device_id=device_id,
            params=params,
            online=online,
            devices=devices,
            gateways=gateways,
            data=data,
            groups=groups,
            rebuild_canonical=rebuild_canonical,
        )


def merge_runtime_state_into_loaded_payloads(
    *,
    device_id: int,
    params: Mapping[str, Any],
    online: bool | None,
    devices: Mapping[int, dict[str, Any]],
    gateways: Mapping[int, dict[str, Any]],
    data: Mapping[int, Any],
    rebuild_canonical: CanonicalRebuilder,
    groups: list[dict[str, Any]] | None = None,
) -> bool:
    """同步 coordinator 当前持有的设备和灯组快照，返回是否有状态变化."""
    changed = False
    for device in _loaded_device_payloads(
        device_id=device_id,
        devices=devices,
        gateways=gateways,
        data=data,
    ):
        before = _runtime_state_repr(device)
        merge_runtime_state_into_payload(
            device,
            params,
            online=online,
            rebuild_canonical=rebuild_canonical,
        )
        changed = changed or before != _runtime_state_repr(device)

    if groups is None:
        return changed
    return (
        merge_runtime_state_into_group_payloads(
            groups,
            group_id=device_id,
            params=params,
            online=online,
        )
        or changed
    )


def capture_loaded_payload_snapshot(
    *,
    device_id: int,
    devices: Mapping[int, dict[str, Any]],
    gateways: Mapping[int, dict[str, Any]],
    data: Mapping[int, Any],
) -> PayloadSnapshot:
    """Capture loaded payload fields that optimistic writes may change."""
    return [
        (payload, _payload_snapshot(payload))
        for payload in _loaded_device_payloads(
            device_id=device_id,
            devices=devices,
            gateways=gateways,
            data=data,
        )
    ]


def restore_loaded_payload_snapshot(snapshot: PayloadSnapshot) -> None:
    """Restore loaded payloads after a failed optimistic write."""
    for payload, payload_snapshot in snapshot:
        for key in SNAPSHOT_PAYLOAD_KEYS:
            _restore_snapshot_field(payload, payload_snapshot, key)


def merge_runtime_state_into_group_payloads(
    groups: list[dict[str, Any]],
    *,
    group_id: int,
    params: Mapping[str, Any],
    online: bool | None = None,
) -> bool:
    """把运行时属性合并进 LAN 灯组缓存。"""
    return merge_runtime_state_into_node_payloads(
        groups,
        node_id=group_id,
        params=params,
        online=online,
    )


def merge_runtime_state_into_node_payloads(
    nodes: list[dict[str, Any]],
    *,
    node_id: int,
    params: Mapping[str, Any],
    online: bool | None = None,
) -> bool:
    """把运行时属性合并进拓扑节点缓存。"""
    changed = False
    for node in nodes:
        if not isinstance(node, dict) or to_int(node.get("id")) != node_id:
            continue
        before = _runtime_state_repr(node)
        merge_runtime_state_into_payload(node, params, online=online)
        changed = changed or before != _runtime_state_repr(node)
    return changed


def carry_runtime_state_into_nodes(
    nodes: list[dict[str, Any]],
    previous_nodes: list[dict[str, Any]],
) -> None:
    """重建拓扑节点时沿用同 ID 节点已收到的运行时状态。

    灯组、房间、区域、整屋和情景没有运行时覆盖存储；与设备一致，已收到的
    运行时状态优先于拓扑快照里的状态。
    """
    previous_by_id = {
        to_int(node.get("id")): node
        for node in previous_nodes
        if isinstance(node, Mapping)
    }
    for node in nodes:
        previous = previous_by_id.get(to_int(node.get("id")))
        if previous is None or previous is node:
            continue
        previous_params = previous.get("params")
        if isinstance(previous_params, Mapping) and previous_params:
            params = node.get("params")
            node["params"] = {
                **(dict(params) if isinstance(params, Mapping) else {}),
                **previous_params,
            }
        for key in ("online", "state", GROUP_PROPERTY_SPECS_KEY):
            if key in previous:
                node[key] = previous[key]


def _loaded_device_payloads(
    *,
    device_id: int,
    devices: Mapping[int, dict[str, Any]],
    gateways: Mapping[int, dict[str, Any]],
    data: Mapping[int, Any],
) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    seen: set[int] = set()
    for payload in (
        devices.get(device_id),
        gateways.get(device_id),
        data.get(device_id),
    ):
        if not isinstance(payload, dict) or id(payload) in seen:
            continue
        seen.add(id(payload))
        payloads.append(payload)
    return payloads


def _runtime_state_repr(payload: Mapping[str, Any]) -> str:
    """Return a type-strict fingerprint of a payload's runtime state."""
    return repr((payload.get("params"), payload.get("online")))


def _payload_snapshot(payload: Mapping[str, Any]) -> dict[str, Any]:
    present_keys = {key for key in SNAPSHOT_PAYLOAD_KEYS if key in payload}
    return {
        **{key: deepcopy(payload.get(key)) for key in present_keys},
        "_present_keys": present_keys,
    }


def _restore_snapshot_field(
    payload: dict[str, Any],
    snapshot: Mapping[str, Any],
    key: str,
) -> None:
    present_keys = snapshot.get("_present_keys")
    if isinstance(present_keys, set) and key in present_keys:
        payload[key] = deepcopy(snapshot.get(key))
    else:
        payload.pop(key, None)


def merge_runtime_state_into_payload(
    device: dict[str, Any],
    params: Mapping[str, Any],
    *,
    online: Any = None,
    rebuild_canonical: CanonicalRebuilder | None = None,
) -> None:
    """把运行时属性合并进单个设备载荷."""
    if params:
        device_params = device.setdefault("params", {})
        if not isinstance(device_params, dict):
            device_params = {}
            device["params"] = device_params
        device_params.update(dict(params))

    if online is not None:
        device["online"] = to_bool(online, default=True)

    if rebuild_canonical is not None and isinstance(device.get("product_schema"), Mapping):
        rebuild_canonical(device)
        return

    merge_runtime_state_into_canonical_payload(
        device,
        params,
        online=online,
    )


def merge_runtime_state_into_canonical_payload(
    device: Mapping[str, Any],
    params: Mapping[str, Any],
    *,
    online: Any = None,
) -> None:
    """兼容手工构造的 canonical payload，同步组件状态."""
    instance = device.get("ha_device_instance")
    if not isinstance(instance, dict):
        return

    if online is not None:
        instance["online"] = to_bool(online, default=True)

    components = instance.get("components")
    if not isinstance(components, list):
        return

    for component in components:
        if not isinstance(component, dict):
            continue
        if online is not None:
            component["available"] = to_bool(online, default=True)
        state = component.setdefault("state", {})
        if not isinstance(state, dict):
            state = {}
            component["state"] = state
        for raw_key, value in params.items():
            key = str(raw_key)
            component_index, plain_key = split_indexed_runtime_key(key)
            if key in state:
                state[key] = value
            elif component_index is not None:
                if component_matches_index(component, component_index):
                    state[plain_key] = value
            elif plain_key in state or len(components) == 1:
                state[plain_key] = value


def online_from_params(params: Mapping[str, Any]) -> bool | None:
    """从运行时 params 提取在线状态语义."""
    return to_bool(params[ONLINE_PARAM], default=True) if ONLINE_PARAM in params else None


def split_indexed_runtime_key(key: str) -> tuple[str | None, str]:
    """拆分 Yeelight 组件属性 key，兼容 plain key."""
    index, separator, prop_name = key.partition("-")
    if separator and index.isdigit() and prop_name:
        return index, prop_name
    return None, key


def component_matches_index(
    component: Mapping[str, Any],
    component_index: str,
) -> bool:
    """判断手工 canonical 组件是否匹配 indexed runtime key."""
    if str(component.get("index", "")) == component_index:
        return True
    component_id = str(component.get("component_id", component.get("componentId", "")))
    return component_id.endswith(f"_{component_index}")
