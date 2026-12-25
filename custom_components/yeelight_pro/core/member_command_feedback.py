"""Record a room, area or home command on the lights and groups it switched."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..utils import to_int


@dataclass(slots=True)
class MemberPowerWrites:
    """The power properties a command set, per device id and per group id."""

    devices: dict[int | str, dict[str, bool]] = field(default_factory=dict)
    groups: dict[str, dict[str, bool]] = field(default_factory=dict)


def by_numeric_id(writes: Mapping[Any, dict[str, bool]]) -> list[tuple[int, dict[str, bool]]]:
    """Return writes keyed the way the runtime stores key nodes."""
    return [
        (node_id, params)
        for raw_id, params in writes.items()
        if (node_id := to_int(raw_id)) is not None
    ]


__all__ = ["MemberPowerWrites", "by_numeric_id"]
