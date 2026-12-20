"""A LAN gateway house set up through Home Assistant's real config-entry path.

The fake gateway answers the topology, property and room requests with one
device of each documented LAN type, catalogued products with official
component names, a group, a scene and a room. Names the user typed in the
Yeelight app are Chinese; several devices have no name, so the integration
names them itself.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.const import (
    CONF_CONNECTION_MODE,
    CONF_LAN_GATEWAY_IP,
    CONF_LAN_GATEWAY_PORT,
    CONNECTION_MODE_LAN,
    DOMAIN,
)

ROOM_ID = 201
FIXTURE_NODES: tuple[dict[str, Any], ...] = (
    {"id": ROOM_ID, "nt": 1, "n": "客厅"},
    {"id": 301, "nt": 4, "type": 4, "n": "全屋灯组"},
    {"id": 401, "nt": 6, "n": "回家模式"},
    {"id": 11, "nt": 2, "type": 1, "n": "玄关灯", "roomid": ROOM_ID},
    {"id": 12, "nt": 2, "type": 4, "roomid": ROOM_ID},
    {"id": 13, "nt": 2, "type": 6, "n": "客厅窗帘"},
    {"id": 14, "nt": 2, "type": 7, "n": "双键开关", "ch_num": 2},
    {"id": 15, "nt": 2, "type": 10, "n": "空调网关"},
    {"id": 16, "nt": 2, "type": 128, "n": "门口面板"},
    {"id": 17, "nt": 2, "type": 130},
    {"id": 18, "nt": 2, "type": 136, "n": "温湿度计"},
    {"id": 19, "nt": 2, "type": 2049, "n": "浴霸"},
    {"id": 20, "nt": 2, "type": 15},
    {"id": 21, "nt": 2, "type": 132},
    {"id": 22, "nt": 2, "type": 138},
    {"id": 23, "nt": 2, "type": 3, "pid": 196608},
    {"id": 24, "nt": 2, "type": 7, "pid": 1050624, "n": "屏开关", "ch_num": 2},
    {"id": 25, "nt": 2, "type": 128, "pid": 1509378},
    {"id": 26, "nt": 2, "type": 6, "pid": 1443840},
    {"id": 27, "nt": 2, "type": 4242},
    {"id": 28, "nt": 2, "type": 132, "pid": 8653058},
    {"id": 29, "nt": 2, "type": 128, "pid": 17000005},
    {"id": 30, "nt": 2, "type": 4, "pid": 17000013},
)
USER_TYPED_NAMES = frozenset(str(node["n"]) for node in FIXTURE_NODES if "n" in node)
FIXTURE_DEVICE_COUNT = sum(1 for node in FIXTURE_NODES if node["nt"] == 2)

LanCallback = Callable[[dict[str, Any]], Awaitable[Any]]


class FakeLanGateway:
    """Answers the integration's LAN requests with the fixture house."""

    def __init__(self, *, host: str, port: int, endpoint_kind: str, **_kw: Any):
        self.host = host
        self.port = port
        self._callback: LanCallback | None = None

    async def async_start(self, callback: LanCallback) -> None:
        self._callback = callback

    async def async_get_topology(self) -> None:
        callback = self._callback
        assert callback is not None
        await callback({"method": "gateway_post.topology", "nodes": list(FIXTURE_NODES)})
        await callback({
            "method": "gateway_post.prop",
            "nodes": [{"id": 11, "nt": 2, "params": {"p": True}}],
        })
        await callback({"id": 2, "rooms": [{"id": ROOM_ID, "n": "客厅"}]})

    async def async_stop(self) -> None:
        self._callback = None


async def async_setup_fixture_house(hass: HomeAssistant) -> ConfigEntry:
    """Set up the fixture house through Home Assistant and wait for it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_CONNECTION_MODE: CONNECTION_MODE_LAN,
            CONF_LAN_GATEWAY_IP: "192.0.2.10",
            CONF_LAN_GATEWAY_PORT: 65443,
        },
    )
    entry.add_to_hass(hass)
    with patch("custom_components.yeelight_pro.lan_runtime.LanGatewayRuntime", FakeLanGateway):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry
