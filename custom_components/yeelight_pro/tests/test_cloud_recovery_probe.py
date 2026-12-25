"""How an entry that runs from its gateway only returns to the cloud."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.const import CONF_ACCESS_TOKEN, DOMAIN
from custom_components.yeelight_pro.core.exceptions import (
    ConnectionError as CloudUnavailable,
    ServerError,
    TokenExpiredError,
)

from .degraded_helpers import (
    FakeGateway,
    cloud_client,
    fast_background_checks,
    gateway_runtime,
    make_cloud_entry,
    make_private_entry,
    make_whole_home_client,
    turn_control_on,
    until,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


@asynccontextmanager
async def _degraded(
    hass: HomeAssistant, entry: Any, client: AsyncMock
) -> AsyncIterator[FakeGateway]:
    """Start the entry while the cloud is down, with fast checks for the block."""
    turn_control_on(hass, entry)
    client.check_health.side_effect = CloudUnavailable("down")
    gateway = FakeGateway()
    with cloud_client(client), gateway_runtime(gateway), fast_background_checks():
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert _cloud_client_in_use(hass, entry) is None
        yield gateway
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)


def _cloud_client_in_use(hass: HomeAssistant, entry: Any) -> Any:
    loaded = hass.data[DOMAIN].get(entry.entry_id)
    return loaded["coordinator"].client if loaded else None


def _reauth_flows(hass: HomeAssistant, entry: Any) -> list[Any]:
    return list(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))


@pytest.fixture
def schedule_reload(hass: HomeAssistant) -> Iterator[MagicMock]:
    """Record scheduled reloads instead of running them."""
    with patch.object(hass.config_entries, "async_schedule_reload") as scheduled:
        yield scheduled


async def _checks(probe: AsyncMock, count: int) -> None:
    """Wait for ``count`` more calls of one cloud request."""
    target = probe.await_count + count
    await until(lambda: probe.await_count >= target)


async def test_cloud_return_reloads_the_entry(hass: HomeAssistant) -> None:
    entry, client = make_cloud_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client) as gateway:
        gateway.nodes = None  # a topology would start a delayed cloud refresh
        client.check_health.side_effect = None
        await until(lambda: _cloud_client_in_use(hass, entry) is client)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize("error", [CloudUnavailable("down"), ServerError("HTTP 502")])
async def test_no_reload_while_the_device_list_still_fails(
    hass: HomeAssistant, schedule_reload: MagicMock, error: Exception
) -> None:
    entry, client = make_cloud_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client):
        client.check_health.side_effect = None
        client.get_devices.side_effect = error
        await _checks(client.get_devices, 3)

        schedule_reload.assert_not_called()


async def test_no_reload_while_a_due_sign_in_refresh_fails(
    hass: HomeAssistant, schedule_reload: MagicMock
) -> None:
    entry, client = make_cloud_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client):
        with patch(
            "custom_components.yeelight_pro.startup_fallback.async_refresh_entry_token",
            AsyncMock(side_effect=CloudUnavailable("down")),
        ) as refresh:
            client.check_health.side_effect = None
            await _checks(refresh, 3)

        schedule_reload.assert_not_called()


async def test_expired_sign_in_asks_once_and_keeps_the_gateway(hass: HomeAssistant) -> None:
    entry, client = make_private_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client):
        client.check_health.side_effect = TokenExpiredError("expired")
        await until(lambda: bool(_reauth_flows(hass, entry)))
        await asyncio.sleep(0.05)

        assert len(_reauth_flows(hass, entry)) == 1
        assert entry.state is ConfigEntryState.LOADED
        assert hass.data[DOMAIN][entry.entry_id]["lan_runtime"].health.connected


async def test_open_prompt_is_not_closed_by_a_reload(
    hass: HomeAssistant, schedule_reload: MagicMock
) -> None:
    """The reload waits for the prompt, and a dismissed prompt does not stop the checks."""
    entry, client = make_private_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client):
        client.check_health.side_effect = TokenExpiredError("expired")
        await until(lambda: bool(_reauth_flows(hass, entry)))
        client.check_health.side_effect = None
        await asyncio.sleep(0.05)
        schedule_reload.assert_not_called()

        hass.config_entries.flow.async_abort(_reauth_flows(hass, entry)[0]["flow_id"])
        await until(lambda: schedule_reload.called)

        schedule_reload.assert_called_once_with(entry.entry_id)


async def test_signing_in_again_reloads_even_with_the_same_token(hass: HomeAssistant) -> None:
    entry, client = make_private_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client):
        client.check_health.side_effect = TokenExpiredError("expired")
        await until(lambda: bool(_reauth_flows(hass, entry)))
        client.check_health.side_effect = None
        with (
            patch(
                "custom_components.yeelight_pro.config_flow_reauth.async_validate_private_auth"
            ),
            patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload,
        ):
            result = await hass.config_entries.flow.async_configure(
                _reauth_flows(hass, entry)[0]["flow_id"],
                {CONF_ACCESS_TOKEN: entry.data[CONF_ACCESS_TOKEN]},
            )

        assert result["reason"] == "reauth_successful"
        schedule_reload.assert_any_call(entry.entry_id)


async def test_unloading_stops_the_check(hass: HomeAssistant) -> None:
    entry, client = make_cloud_entry(hass), make_whole_home_client()

    async with _degraded(hass, entry, client):
        await _checks(client.check_health, 2)
        assert await hass.config_entries.async_unload(entry.entry_id)
        seen = client.check_health.await_count
        await asyncio.sleep(0.05)

        assert client.check_health.await_count == seen
        assert entry.state is ConfigEntryState.NOT_LOADED
