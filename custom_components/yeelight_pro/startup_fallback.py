"""Start a cloud entry from its gateway when the cloud is unavailable.

A cloud or private entry needs the cloud to start: without it, setup raises
``ConfigEntryNotReady`` and nothing loads, even with a gateway on the LAN.
When the user has turned local gateway control on, the entry starts from the
gateway topology instead, and a background check reloads it once the cloud is
ready again.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .core.exceptions import AuthenticationError, is_cloud_unavailable, safe_error_summary
from .core.lan_control import lan_runtime_connected
from .core.update_errors import CloudUnavailableUpdate
from .lan_runtime import LanGatewayRuntime
from .lan_runtime_start import async_start_lan_runtime, lan_runtime_options
from .oauth_refresh import async_refresh_entry_token

_LOGGER = logging.getLogger(__name__)

CLOUD_RECOVERY_POLL_SECONDS = 60.0


def lan_fallback_configured(entry: ConfigEntry) -> bool:
    """Return whether the user explicitly opted in to LAN gateway control."""
    enabled, _host, _port = lan_runtime_options(entry)
    return enabled


async def _async_check_cloud(hass: HomeAssistant, entry: ConfigEntry, client: Any) -> None:
    """Raise unless the cloud accepts the sign-in, refreshed when it is due."""
    await async_refresh_entry_token(hass, entry, client)
    await client.check_health()


async def async_cloud_accepts_entry(
    hass: HomeAssistant, entry: ConfigEntry, client: Any
) -> bool:
    """Return False when the entry must start from its gateway instead of the cloud."""
    try:
        await _async_check_cloud(hass, entry, client)
    except AuthenticationError:
        raise ConfigEntryAuthFailed("Yeelight Pro authentication failed") from None
    except Exception as err:
        if not is_cloud_unavailable(err):
            raise
        if not lan_fallback_configured(entry):
            raise ConfigEntryNotReady(
                f"Connection failed: {safe_error_summary(err)}"
            ) from None
        return False
    return True


async def async_first_refresh_from_cloud(entry: ConfigEntry, coordinator: Any) -> bool:
    """Return False when the first fetch shows the entry must start from its gateway."""
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady as err:
        # Home Assistant raises its own error and keeps the update error as the cause.
        if isinstance(err.__cause__, CloudUnavailableUpdate) and lan_fallback_configured(entry):
            return False
        raise
    return True


def mark_coordinator_lan_only(coordinator: Any) -> None:
    """Stop the coordinator from polling the cloud while it is unreachable.

    ``client=None`` is the contract the LAN-only entry already uses: the
    coordinator returns its LAN-populated devices instead of hitting the API
    every scan interval and logging a coordinator error each time. The cloud
    client stays reachable through ``runtime_data`` for the recovery check.

    The polling timer stops too: gateway pushes drive the state and the
    recovery check reloads the entry, so a timer tick would only make every
    entity recalculate its unchanged state.
    """
    coordinator.cloud_degraded = True
    coordinator.client = None
    coordinator.update_interval = None
    coordinator.last_update_success = True
    coordinator.last_exception = None


async def async_start_degraded_gateway(
    entry: ConfigEntry, coordinator: Any
) -> LanGatewayRuntime:
    """Return a connected gateway that delivered devices, or raise ``ConfigEntryNotReady``."""
    try:
        runtime = await async_start_lan_runtime(entry, coordinator, wait_for_devices=True)
    except Exception as err:
        raise ConfigEntryNotReady(
            "Yeelight Pro cloud is unavailable and the local gateway did not start: "
            f"{safe_error_summary(err)}"
        ) from None
    if runtime is None or not coordinator.devices or not lan_runtime_connected(runtime):
        if runtime is not None:
            await runtime.async_stop()
        raise ConfigEntryNotReady(
            "Yeelight Pro cloud is unavailable and the local gateway delivered no devices"
        )
    return runtime


async def async_wait_for_cloud_recovery(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: Any,
    house_id: int,
) -> None:
    """Schedule a reload once the cloud can start the entry.

    The check runs what a start runs, so it cannot reload into a failure. The
    reload runs outside this task, because unloading the entry cancels it. No
    check runs while the user is asked to sign in, so a reload cannot close
    that prompt; the checks go on after the prompt is dismissed.
    """
    while True:
        await asyncio.sleep(CLOUD_RECOVERY_POLL_SECONDS)
        if _sign_in_prompt_open(hass, entry):
            continue
        try:
            await _async_check_cloud(hass, entry, client)
            await client.get_devices(house_id)
        except AuthenticationError:
            entry.async_start_reauth(hass)
            continue
        except Exception as err:  # noqa: BLE001 - any failure means still offline
            _LOGGER.debug(
                "Yeelight Pro cloud still unavailable, keeping LAN control: %s",
                safe_error_summary(err),
            )
            continue
        if _sign_in_prompt_open(hass, entry):
            continue
        _LOGGER.info("Yeelight Pro cloud available again; reloading entry")
        hass.config_entries.async_schedule_reload(entry.entry_id)
        return


def _sign_in_prompt_open(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Return whether the user has an unfinished sign-in prompt for this entry."""
    return any(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))


__all__ = [
    "CLOUD_RECOVERY_POLL_SECONDS",
    "async_cloud_accepts_entry",
    "async_first_refresh_from_cloud",
    "async_start_degraded_gateway",
    "async_wait_for_cloud_recovery",
    "lan_fallback_configured",
    "mark_coordinator_lan_only",
]
