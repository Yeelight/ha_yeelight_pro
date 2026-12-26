"""Cloud light group rows: state and specs from the properties list, and HA write holds."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from time import monotonic
from typing import Any

from ..utils import to_bool, to_int
from .home_layout import row_id

GROUP_PROPERTY_SPECS_KEY = "property_specs"
# 实测云端约 4–10 秒才反映灯组开关（多于单设备），留出轮询自身耗时的余量。
GROUP_WRITE_GRACE_SECONDS = 15.0
GroupRowsApplier = Callable[[list[dict[str, Any]]], list[dict[str, Any]]]


def cloud_group_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """Return a group row whose params and specs are read from its cloud properties list.

    Specs are the properties items without their value, keyed by propId. Params already
    on the row are newer than the properties snapshot, so they win.
    """
    group = dict(row)
    if group.get("id") in (None, "") and (group_id := row_id(row, "group")) is not None:
        group["id"] = group_id
    params: dict[str, Any] = {}
    specs: dict[str, dict[str, Any]] = {}
    properties = row.get("properties")
    for item in properties if isinstance(properties, list) else []:
        if not isinstance(item, Mapping) or not isinstance(prop_id := item.get("propId"), str):
            continue
        specs[prop_id] = {key: value for key, value in item.items() if key != "value"}
        if "value" in item:
            params[prop_id] = item["value"]
    if specs:
        group[GROUP_PROPERTY_SPECS_KEY] = specs
    current = row.get("params")
    if params:
        group["params"] = {**params, **(current if isinstance(current, Mapping) else {})}
    if "online" not in group and "o" in params:
        group["online"] = to_bool(params["o"], default=True)
    return group


def group_capability_keys(group: Mapping[str, Any] | None) -> set[str]:
    """Return the property ids a group supports: those with a value or a cloud spec."""
    if group is None:
        return set()
    params, specs = group.get("params"), group.get(GROUP_PROPERTY_SPECS_KEY)
    return {
        str(key)
        for source in (params, specs)
        if isinstance(source, Mapping)
        for key in source
    }


def group_value_range(group: Mapping[str, Any] | None, prop_id: str) -> tuple[int, int] | None:
    """Return a group property's cloud value range as (min, max), when it is valid."""
    specs = group.get(GROUP_PROPERTY_SPECS_KEY) if group is not None else None
    spec = specs.get(prop_id) if isinstance(specs, Mapping) else None
    value_range = spec.get("valueRange") if isinstance(spec, Mapping) else None
    if not isinstance(value_range, Mapping):
        return None
    low, high = to_int(value_range.get("min")), to_int(value_range.get("max"))
    if low is None or high is None or low >= high:
        return None
    return low, high


class GroupWriteHold:
    """Keep values HA just sent to a group until the cloud has had time to reflect them."""

    def __init__(self) -> None:
        """Start with no held values."""
        self._held: dict[int, dict[str, tuple[Any, float]]] = {}

    def remember(self, group_id: int, params: Mapping[str, Any]) -> None:
        """Hold the values HA sent to one group."""
        written_at = monotonic()
        held = self._held.setdefault(group_id, {})
        held.update({str(key): (value, written_at) for key, value in params.items()})

    def poll_applier(self) -> GroupRowsApplier:
        """Return this poll's hold applier; call it when the poll starts."""
        settled_before = monotonic() - GROUP_WRITE_GRACE_SECONDS

        def _apply(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            """Drop holds older than the grace window and apply the rest."""
            for row in rows:
                group_id = to_int(row.get("id"))
                if group_id is None or not (held := self._held.get(group_id)):
                    continue
                for key in [key for key, (_, at) in held.items() if at < settled_before]:
                    del held[key]
                if not held:
                    del self._held[group_id]
                    continue
                polled = row.get("params")
                polled = dict(polled) if isinstance(polled, Mapping) else {}
                row["params"] = {**polled, **{key: value for key, (value, _) in held.items()}}
            return rows

        return _apply
