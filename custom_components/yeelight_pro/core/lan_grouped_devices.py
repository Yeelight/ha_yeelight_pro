"""Grouped LAN lights, which the gateway lists only in prop pushes.

``gateway_post.topology`` lists ungrouped devices plus groups. A device inside
a light group appears only in ``gateway_post.prop`` nodes, which carry ``n``,
``pid`` and ``pt`` but no ``roomid``; no LAN request links it to a group or
room. The gateway sends its full prop sync right after topology; later prop
frames are deltas that can carry any subset of nodes.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..lan_methods import METHOD_POST_PROP
from ..utils import to_int, to_str
from .lan_topology_specs import NODE_TYPE_DEVICE, NODE_TYPE_GROUP

GroupedNodes = dict[int, dict[str, Any]]

_INVENTORY_NODE_TYPES = frozenset({NODE_TYPE_DEVICE, NODE_TYPE_GROUP})


class LanGroupedDevices:
    def __init__(self) -> None:
        self.nodes: GroupedNodes = {}
        self._full_sync_expected = False

    def topology_received(self, topology_nodes: Any) -> None:
        topology_ids = _inventory_ids(topology_nodes)
        self.nodes = {
            node_id: node
            for node_id, node in self.nodes.items()
            if node_id not in topology_ids
        }
        self._full_sync_expected = True

    def apply_prop(self, payload: Mapping[str, Any], topology_nodes: list[Any]) -> bool:
        nodes = payload.get("nodes")
        if payload.get("method") != METHOD_POST_PROP or not isinstance(nodes, list):
            return False
        full_sync_expected, self._full_sync_expected = self._full_sync_expected, False
        rows = [node for node in nodes if isinstance(node, Mapping)]
        topology_ids = _inventory_ids(topology_nodes)
        seen: GroupedNodes = {}
        for node in rows:
            node_id = to_int(node.get("id"))
            if (
                node_id is None
                or node_id in topology_ids
                or to_int(node.get("nt")) != NODE_TYPE_DEVICE
            ):
                continue
            if (grouped := _topology_node(node_id, node)) is not None:
                seen[node_id] = {**self.nodes.get(node_id, {}), **grouped}
        full_sync = (
            full_sync_expected
            and bool(topology_ids)
            and topology_ids <= _inventory_ids(rows)
        )
        if not full_sync and not seen:
            return False
        updated = seen if full_sync else {**self.nodes, **seen}
        if updated == self.nodes:
            return False
        self.nodes = updated
        return True

    def with_topology(self, topology_nodes: list[Any]) -> list[Any]:
        topology_ids = _inventory_ids(topology_nodes)
        return [
            *topology_nodes,
            *(
                node
                for node_id, node in self.nodes.items()
                if node_id not in topology_ids
            ),
        ]


def _topology_node(node_id: int, node: Mapping[str, Any]) -> dict[str, Any] | None:
    lan_type = to_int(node.get("pt"))
    pid = to_int(node.get("pid"))
    if lan_type is None and pid is None:
        return None
    result: dict[str, Any] = {"nt": NODE_TYPE_DEVICE, "id": node_id, "type": lan_type}
    if pid is not None:
        result["pid"] = pid
    if name := to_str(node.get("n")):
        result["n"] = name
    return result


def _inventory_ids(nodes: Any) -> set[int]:
    if not isinstance(nodes, list):
        return set()
    return {
        node_id
        for node in nodes
        if isinstance(node, Mapping)
        and to_int(node.get("nt")) in _INVENTORY_NODE_TYPES
        and (node_id := to_int(node.get("id"))) is not None
    }
