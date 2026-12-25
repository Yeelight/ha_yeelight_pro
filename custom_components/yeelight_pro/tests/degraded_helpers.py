"""A Cloud entry that starts from its gateway because the cloud is unreachable."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yeelight_pro.const import (
    CONF_LIVE_UPDATES,
    CONF_LOCAL_GATEWAY_CONTROL,
    CONF_LOCAL_GATEWAY_HOST,
    DOMAIN,
)
from custom_components.yeelight_pro.core.exceptions import ConnectionError as CloudUnavailable
from custom_components.yeelight_pro.entry_migration import normalize_entry_data
from custom_components.yeelight_pro.identity import (
    entry_identity_scope,
    scoped_entity_unique_id,
    scoped_house_identifier,
)

from custom_components.yeelight_pro.lan_runtime_health import LanRuntimeHealth

from .config_entry_lifecycle_helpers import make_client, make_config_entry

HOUSE_ID = 12345
HOUSE_NAME = "Maple House"
GROUP = {
    "id": 3001,
    "name": "Track lights",
    "roomId": 201,
    "params": {"p": True, "l": 50, "ct": 4000},
}
ROOM = {"id": 201, "name": "Dining"}


def make_home_client(**rows: Any) -> AsyncMock:
    """Return a cloud client that serves one lamp, one group and one room."""
    client = make_client()
    client.get_devices.return_value = rows.get("devices", [lamp(1, on=True)])
    client.get_groups.return_value = rows.get("groups", [dict(GROUP)])
    client.get_rooms.return_value = rows.get("rooms", [dict(ROOM)])
    client.get_areas.return_value = rows.get("areas", [])
    client.get_house_snapshot.return_value = {"data": {"id": HOUSE_ID, "name": HOUSE_NAME}}
    return client


def make_cloud_entry(hass: HomeAssistant, **options: Any) -> MockConfigEntry:
    """Return a Cloud config entry that has not been set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="entry_1",
        data=dict(make_config_entry().data),
        options={CONF_LIVE_UPDATES: False, **options},
    )
    entry.add_to_hass(hass)
    return entry


@contextmanager
def cloud_client(client: AsyncMock) -> Iterator[None]:
    """Serve ``client`` to every setup inside the block."""
    with patch("custom_components.yeelight_pro.YeelightProClient", return_value=client):
        yield


async def set_up(hass: HomeAssistant, entry: MockConfigEntry, client: AsyncMock) -> None:
    """Set the entry up through Home Assistant and wait for its platforms."""
    with cloud_client(client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def scope(entry: MockConfigEntry) -> str:
    """Return the entry's identity scope."""
    return entry_identity_scope(entry.data, HOUSE_ID)


def unique_id(entry: MockConfigEntry, *parts: Any) -> str:
    """Return the unique_id of a house-level entity."""
    return scoped_entity_unique_id(scope(entry), *parts)


def add_house_device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    """Register the shared house device for room and group controls."""
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, scoped_house_identifier(scope(entry), HOUSE_ID))},
        name=HOUSE_NAME,
    )


def registered(hass: HomeAssistant, domain: str, uid: str) -> er.RegistryEntry:
    """Return the registry row of one entity."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(domain, DOMAIN, uid)
    assert entity_id is not None
    row = registry.async_get(entity_id)
    assert row is not None
    return row


def lamp(
    device_id: int, *, on: bool, room: int | None = 201, online: bool = True
) -> dict[str, Any]:
    """Build one cloud lamp row."""
    row: dict[str, Any] = {
        "id": device_id,
        "name": f"Lamp {device_id}",
        "category": "light",
        "pid": 100,
        "online": online,
        "properties": [{"propId": "p", "value": on}, {"propId": "l", "value": 20}],
    }
    return row if room is None else {**row, "roomId": room}


LAMP_ID = 1
CLOUD_ONLY_LAMP_ID = 4
GATEWAY_ONLY_LAMP_ID = 2
AREA = {"id": 301, "name": "Ground floor", "roomIds": [ROOM["id"]]}

LanCallback = Callable[[Mapping[str, Any]], Awaitable[Any]]


def gateway_lamp(lamp_id: int) -> dict[str, Any]:
    """Build one lamp node of a gateway topology."""
    return {"id": lamp_id, "nt": 2, "type": 3, "n": f"Lamp {lamp_id}", "roomid": ROOM["id"]}


GATEWAY_NODES = (
    gateway_lamp(LAMP_ID),
    gateway_lamp(GATEWAY_ONLY_LAMP_ID),
    {"id": GROUP["id"], "nt": 4, "type": 1, "n": GROUP["name"], "roomid": ROOM["id"]},
)


class FakeGateway:
    """Stand-in for ``LanGatewayRuntime`` that answers a topology request at once."""

    def __init__(self, nodes: tuple[dict[str, Any], ...] | None = GATEWAY_NODES) -> None:
        """Serve ``nodes``, or nothing when None."""
        self.nodes = nodes
        self.host = ""
        self.port = 0
        self.endpoint_kind = "gateway"
        self.health = LanRuntimeHealth()
        self.on_connection_change: Callable[[], None] | None = None
        self.start_errors: list[Exception] = []
        self.connecting: asyncio.Event | None = None
        self.starts = 0
        self.stops = 0
        self.sent: list[Mapping[str, Any]] = []
        self.ack: dict[str, Any] | None = {"result": "ok"}
        self._callback: LanCallback | None = None

    def __call__(self, *, host: str, port: int, endpoint_kind: str, **_kw: Any) -> FakeGateway:
        """Act as the runtime class: constructing one returns this gateway."""
        self.host, self.port, self.endpoint_kind = host, port, endpoint_kind
        return self

    @property
    def available(self) -> bool:
        """Return whether the socket is up."""
        return self.health.connected

    async def async_start(self, callback: LanCallback) -> None:
        """Connect, or fail with the next queued error."""
        self.starts += 1
        if self.start_errors:
            raise self.start_errors.pop(0)
        if self.connecting is not None:
            await self.connecting.wait()
        self._callback = callback
        self.health.running = self.health.connected = True

    async def async_get_topology(self) -> None:
        """Deliver the topology, the power sync and the rooms."""
        if self.nodes is None:
            return
        await self.deliver({"method": "gateway_post.topology", "nodes": list(self.nodes)})
        await self.deliver({
            "method": "gateway_post.prop",
            "nodes": [
                {"id": node["id"], "nt": node["nt"], "params": {"p": True}} for node in self.nodes
            ],
        })
        await self.deliver({"id": 2, "rooms": [{"id": ROOM["id"], "n": ROOM["name"]}]})

    async def deliver(self, payload: Mapping[str, Any]) -> None:
        """Hand one frame to the integration."""
        assert self._callback is not None
        await self._callback(payload)

    async def async_set_properties(
        self, nodes: list[Mapping[str, Any]], **_kw: Any
    ) -> dict[str, Any] | None:
        """Record a command and acknowledge it."""
        self.sent.extend(nodes)
        return self.ack

    async def async_stop(self) -> None:
        """Close the connection."""
        self.stops += 1
        self.health.running = self.health.connected = False


def make_whole_home_client() -> AsyncMock:
    """Return a cloud client with two lamps, a group, a room and an area."""
    return make_home_client(
        devices=[lamp(LAMP_ID, on=True), lamp(CLOUD_ONLY_LAMP_ID, on=False)], areas=[AREA]
    )


@contextmanager
def gateway_runtime(gateway: FakeGateway) -> Iterator[None]:
    """Serve ``gateway`` to every setup inside the block."""
    with patch(
        "custom_components.yeelight_pro.lan_runtime_start.LanGatewayRuntime", gateway
    ):
        yield


def turn_control_on(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Store the options of an entry whose user turned local gateway control on."""
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_LIVE_UPDATES: False,
            CONF_LOCAL_GATEWAY_CONTROL: True,
            CONF_LOCAL_GATEWAY_HOST: "192.0.2.10",
        },
    )


def make_private_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a Private entry, whose sign-in prompt asks for a token and needs no network."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="entry_1",
        data=normalize_entry_data({
            "connection_mode": "private",
            "private_domain": "https://192.0.2.20:8080",
            "access_token": "test_token",
            "house_id": HOUSE_ID,
        }),
        options={CONF_LIVE_UPDATES: False},
    )
    entry.add_to_hass(hass)
    return entry


@contextmanager
def fast_background_checks() -> Iterator[None]:
    """Shorten the cloud check, the gateway retry and the waits for its first frames."""
    package = "custom_components.yeelight_pro"
    with (
        patch(f"{package}.startup_fallback.CLOUD_RECOVERY_POLL_SECONDS", 0.01),
        patch(f"{package}.entry_setup.GATEWAY_RETRY_SECONDS", 0.01),
        patch(f"{package}.lan_first_frames.TOPOLOGY_READY_TIMEOUT", 0.05),
        patch(f"{package}.lan_first_frames.STATE_READY_TIMEOUT", 0.05),
        patch(f"{package}.lan_first_frames.ROOMS_READY_TIMEOUT", 0.05),
    ):
        yield


async def until(condition: Callable[[], bool]) -> None:
    """Wait for background work to reach ``condition``."""
    async with asyncio.timeout(3):
        while not condition():
            await asyncio.sleep(0.01)


async def start_degraded(
    hass: HomeAssistant, entry: MockConfigEntry, gateway: FakeGateway
) -> AsyncMock:
    """Start the entry while the cloud is down and return the cloud client."""
    turn_control_on(hass, entry)
    client = make_whole_home_client()
    client.check_health.side_effect = CloudUnavailable("down")
    with cloud_client(client), gateway_runtime(gateway):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return client
