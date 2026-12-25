"""Every way a cloud entry can start when local gateway control is on."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro import async_setup_entry
from custom_components.yeelight_pro.const import (
    CONF_OPEN_API_CLIENT_SECRET,
    CONF_REFRESH_TOKEN,
    CONF_TOKEN_EXPIRES_AT,
    DOMAIN,
)
from custom_components.yeelight_pro.core.client_request import request_json
from custom_components.yeelight_pro.core.coordinator import YeelightProCoordinator
from custom_components.yeelight_pro.core.exceptions import (
    ConnectionError as CloudUnavailable,
    ServerError,
)
from custom_components.yeelight_pro.registry_freeze import is_entry_degraded

from .degraded_helpers import (
    FakeGateway,
    cloud_client,
    fast_background_checks,
    gateway_runtime,
    make_cloud_entry,
    make_whole_home_client,
    registered,
    turn_control_on,
    unique_id,
    until,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations", "fast_checks")

ANALYTICS_REQUESTS = ("get_alarm_analysis", "get_energy_analysis", "get_daily_user_actions")


@pytest.fixture
def fast_checks() -> Iterator[None]:
    """Shorten every wait of the start."""
    with fast_background_checks():
        yield


async def _start(
    hass: HomeAssistant,
    client: AsyncMock,
    gateway: FakeGateway,
    *,
    control: bool = True,
    entry: Any = None,
) -> Any:
    """Set the entry up once and return it, whatever state it ends in."""
    entry = entry or make_cloud_entry(hass)
    if control:
        turn_control_on(hass, entry)
    with cloud_client(client), gateway_runtime(gateway):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def _unreachable(stage: str, error: Exception) -> AsyncMock:
    client = make_whole_home_client()
    getattr(client, stage).side_effect = error
    return client


@pytest.mark.parametrize("stage", ["check_health", "get_devices"])
@pytest.mark.parametrize("error", [CloudUnavailable("down"), ServerError("HTTP 502")])
async def test_unavailable_cloud_starts_from_the_gateway(
    hass: HomeAssistant, stage: str, error: Exception
) -> None:
    entry = await _start(hass, _unreachable(stage, error), FakeGateway())

    assert entry.state is ConfigEntryState.LOADED
    assert is_entry_degraded(hass, entry.entry_id)


@pytest.mark.parametrize("stage", ["check_health", "get_devices"])
async def test_unavailable_cloud_without_the_control_retries(
    hass: HomeAssistant, stage: str
) -> None:
    gateway = FakeGateway()

    entry = await _start(
        hass, _unreachable(stage, ServerError("HTTP 502")), gateway, control=False
    )

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert gateway.starts == 0


@pytest.mark.parametrize("control", [True, False])
async def test_sign_in_refresh_that_times_out(hass: HomeAssistant, control: bool) -> None:
    entry = make_cloud_entry(hass)
    hass.config_entries.async_update_entry(
        entry,
        data={
            **entry.data,
            CONF_REFRESH_TOKEN: "refresh",
            CONF_OPEN_API_CLIENT_SECRET: "secret",
            CONF_TOKEN_EXPIRES_AT: int(time.time()),
        },
    )
    client = make_whole_home_client()
    client.session = MagicMock()
    client.session.post.side_effect = TimeoutError

    await _start(hass, client, FakeGateway(), control=control, entry=entry)

    client.session.post.assert_called()
    assert is_entry_degraded(hass, entry.entry_id) is control
    assert entry.state is (
        ConfigEntryState.LOADED if control else ConfigEntryState.SETUP_RETRY
    )


async def test_request_timeout_is_a_connection_error() -> None:
    session = MagicMock()
    session.request.side_effect = TimeoutError

    with pytest.raises(CloudUnavailable):
        await request_json(session, MagicMock(), "GET", "https://192.0.2.1", headers={})


async def test_failure_to_build_devices_retries_as_before(hass: HomeAssistant) -> None:
    gateway = FakeGateway()
    with patch(
        "custom_components.yeelight_pro.core.coordinator.DevicePayloadBuilder"
        ".build_runtime_payloads",
        side_effect=ValueError("bad row"),
    ):
        entry = await _start(hass, make_whole_home_client(), gateway)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert gateway.starts == 0


def _refuse(gateway: FakeGateway) -> None:
    gateway.start_errors = [OSError("refused")]


def _stay_silent(gateway: FakeGateway) -> None:
    gateway.nodes = None


def _list_no_devices(gateway: FakeGateway) -> None:
    gateway.nodes = ()


def _drop_after_first_frame(gateway: FakeGateway) -> None:
    deliver = gateway.deliver

    async def _deliver_and_drop(payload: Any) -> None:
        await deliver(payload)
        gateway.health.connected = False

    gateway.deliver = _deliver_and_drop  # type: ignore[method-assign]


@pytest.mark.parametrize(
    "break_gateway", [_refuse, _stay_silent, _list_no_devices, _drop_after_first_frame]
)
async def test_cloud_and_gateway_both_unusable_retries(
    hass: HomeAssistant, break_gateway: Any
) -> None:
    gateway = FakeGateway()
    break_gateway(gateway)

    entry = await _start(hass, _unreachable("check_health", CloudUnavailable("down")), gateway)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert gateway.stops == 1
    assert not gateway.health.running
    assert not hass.states.async_all()


async def test_degraded_start_asks_for_no_analytics(hass: HomeAssistant) -> None:
    client = _unreachable("check_health", CloudUnavailable("down"))

    entry = await _start(hass, client, FakeGateway())

    for request in ANALYTICS_REQUESTS:
        getattr(client, request).assert_not_awaited()
    loaded = hass.data[DOMAIN][entry.entry_id]
    assert loaded["analytics_coordinator"].update_interval is None


async def test_healthy_start_attaches_a_gateway_that_answers_later(hass: HomeAssistant) -> None:
    gateway = FakeGateway(nodes=None)
    gateway.start_errors = [OSError("refused"), OSError("refused")]
    entry = make_cloud_entry(hass)
    turn_control_on(hass, entry)
    attached: list[Any] = []
    attach = YeelightProCoordinator.set_lan_runtime

    def _record(self: YeelightProCoordinator, runtime: Any) -> None:
        attached.append(runtime)
        attach(self, runtime)

    with (
        patch.object(YeelightProCoordinator, "set_lan_runtime", _record),
        cloud_client(make_whole_home_client()),
        gateway_runtime(gateway),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.LOADED
        await until(lambda: len(attached) == 2)

    assert attached == [None, gateway]
    assert gateway.starts == 3
    assert hass.data[DOMAIN][entry.entry_id]["lan_runtime"] is gateway


async def test_unload_during_a_retry_leaves_no_connection(hass: HomeAssistant) -> None:
    gateway = FakeGateway()
    gateway.start_errors = [OSError("refused")]
    gateway.connecting = asyncio.Event()
    entry = make_cloud_entry(hass)
    turn_control_on(hass, entry)
    with cloud_client(make_whole_home_client()), gateway_runtime(gateway):
        assert await hass.config_entries.async_setup(entry.entry_id)
        coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
        await until(lambda: gateway.starts == 2)

        assert await hass.config_entries.async_unload(entry.entry_id)
        gateway.connecting.set()
        await asyncio.sleep(0.05)

    assert coordinator._lan_runtime is None
    assert gateway.starts == 2
    assert not gateway.health.running


@pytest.mark.parametrize("retry", [False, True])
async def test_cancelled_forwarding_stops_gateway(hass: HomeAssistant, retry: bool) -> None:
    gateway = FakeGateway(nodes=None)
    if retry:
        gateway.start_errors = [OSError("refused")]
        gateway.connecting = asyncio.Event()
    entry = make_cloud_entry(hass)
    turn_control_on(hass, entry)
    entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    hass.data.setdefault(DOMAIN, {})
    forwarding = asyncio.Event()

    async def forward(*args: Any) -> None:
        forwarding.set()
        await asyncio.Event().wait()

    with (
        patch.object(hass.config_entries, "async_forward_entry_setups", forward),
        cloud_client(make_whole_home_client()),
        gateway_runtime(gateway),
    ):
        setup = asyncio.create_task(async_setup_entry(hass, entry))
        await asyncio.wait_for(forwarding.wait(), timeout=3)
        loaded = hass.data[DOMAIN][entry.entry_id]
        if retry:
            await until(lambda: gateway.starts == 2)
        setup.cancel()
        with pytest.raises(asyncio.CancelledError):
            await setup
        if retry:
            assert loaded["gateway_retry"].cancelled()

    assert entry.entry_id not in hass.data[DOMAIN]
    assert not gateway.health.running
    assert gateway.stops == gateway.starts


async def test_retry_restores_availability_without_state_change(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="custom_components.yeelight_pro")
    gateway = FakeGateway(nodes=None)
    gateway.start_errors = [OSError("refused")]
    gateway.connecting = asyncio.Event()
    client = make_whole_home_client()
    with gateway_runtime(gateway):
        entry = await _start(hass, client, gateway)
        loaded = hass.data[DOMAIN][entry.entry_id]
        room = registered(hass, "light", unique_id(entry, "room", 201, "light"))
        initial_state = hass.states.get(room.entity_id).state
        assert initial_state in {"on", "off"}
        client.get_devices.side_effect = CloudUnavailable("down")
        await loaded["coordinator"].async_refresh()
        assert hass.states.get(room.entity_id).state == "unavailable"
        gateway.connecting.set()
        await loaded["gateway_retry"]
        await hass.async_block_till_done()

    assert hass.states.get(room.entity_id).state == initial_state
    assert "Yeelight Pro LAN runtime started" in caplog.text
    assert gateway.host and gateway.host not in caplog.text
    assert str(gateway.port) not in caplog.text


async def test_initial_gateway_topology_uses_cloud_baseline(hass: HomeAssistant) -> None:
    gateway = FakeGateway()
    client = make_whole_home_client()
    with patch("custom_components.yeelight_pro.core.coordinator_runtime.asyncio.sleep", AsyncMock()):
        await _start(hass, client, gateway)
        assert client.get_devices.await_count == 1
        await gateway.deliver({"method": "gateway_post.topology", "nodes": list(gateway.nodes[:1])})
        await hass.async_block_till_done()
        assert client.get_devices.await_count == 2
