"""Cloud-unavailable startup fallback to the LAN control plane.

A cloud/private entry treats the cloud as a hard startup precondition: the
health check and the first full refresh both raise ``ConfigEntryNotReady``
when the WAN is down, so nothing loads even though the gateway is on the LAN.
When the user has explicitly enabled LAN gateway control, the cloud is only a
metadata source: the entry starts from LAN topology instead and a background
probe reloads it once the cloud answers again.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .core.exceptions import AuthenticationError, safe_error_summary
from .lan_runtime_start import lan_runtime_options

_LOGGER = logging.getLogger(__name__)

CLOUD_RECOVERY_POLL_SECONDS = 60.0


def lan_fallback_configured(entry: ConfigEntry) -> bool:
    """Return whether the user explicitly opted in to LAN gateway control."""
    enabled, _host, _port = lan_runtime_options(entry)
    return enabled


def cloud_unavailable_to_not_ready(
    entry: ConfigEntry,
    err: Exception,
) -> ConfigEntryNotReady:
    """Wrap a connectivity failure for entries that have no LAN fallback."""
    return ConfigEntryNotReady(f"Connection failed: {safe_error_summary(err)}")


def mark_coordinator_lan_only(coordinator: Any) -> None:
    """Stop the coordinator from polling the cloud while it is unreachable.

    ``client=None`` is the contract the LAN-only entry already uses: the
    coordinator returns its LAN-populated devices instead of hitting the API
    every scan interval and logging a coordinator error each time. The cloud
    client stays reachable through ``runtime_data`` for the recovery probe.

    The polling timer stops too: gateway pushes drive the state and the
    recovery probe reloads the entry, so a timer tick would only make every
    entity recalculate its unchanged state.
    """
    coordinator.client = None
    coordinator.update_interval = None
    coordinator.last_update_success = True
    coordinator.last_exception = None


async def async_wait_for_cloud_recovery(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: Any,
) -> None:
    """Reload the entry once the cloud answers again.

    A reload re-runs the normal cloud setup path, which re-enables polling,
    live updates and analytics. The task is owned by the entry so unload and
    reload cancel it.
    """
    while True:
        await asyncio.sleep(CLOUD_RECOVERY_POLL_SECONDS)
        if hass.is_stopping:
            return
        try:
            await client.check_health()
        except AuthenticationError:
            # Token really expired while offline: let the user re-authenticate
            # instead of retrying forever with a dead credential.
            raise ConfigEntryAuthFailed("Yeelight Pro authentication failed") from None
        except Exception as err:  # noqa: BLE001 - any failure means still offline
            _LOGGER.debug(
                "Yeelight Pro cloud still unreachable, keeping LAN control: %s",
                safe_error_summary(err),
            )
            continue
        _LOGGER.info("Yeelight Pro cloud reachable again; reloading entry")
        await hass.config_entries.async_reload(entry.entry_id)
        return


def async_schedule_cloud_recovery(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: Any,
) -> None:
    """Start the cloud recovery probe as an entry-owned background task."""
    task = hass.async_create_task(
        async_wait_for_cloud_recovery(hass, entry, client),
        eager_start=False,
    )
    # async_on_unload 的回调类型是 Callable[[], Coroutine | None]，
    # 不能直接传 task.cancel（返回 bool）。
    entry.async_on_unload(functools.partial(_cancel_recovery_task, task))


def _cancel_recovery_task(task: asyncio.Task[None]) -> None:
    """Cancel the recovery probe when the entry unloads."""
    task.cancel()


__all__ = [
    "CLOUD_RECOVERY_POLL_SECONDS",
    "async_schedule_cloud_recovery",
    "async_wait_for_cloud_recovery",
    "cloud_unavailable_to_not_ready",
    "lan_fallback_configured",
    "mark_coordinator_lan_only",
]
