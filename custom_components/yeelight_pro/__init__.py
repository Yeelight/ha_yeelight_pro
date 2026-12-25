"""Yeelight Pro Integration for Home Assistant.

支持 Yeelight Pro 云端和私有部署两种模式。
"""

from __future__ import annotations

import logging
from typing import Any, Mapping

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import config_validation as cv

from .area_service import async_register_area_services
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CONNECTION_MODE,
    CONF_CLOUD_DOMAIN,
    CONF_HOUSE_ID,
    CONF_OPEN_API_CLIENT_ID,
    CONF_PRIVATE_DOMAIN,
    CONNECTION_MODE_CLOUD,
    CONNECTION_MODE_LAN,
    DOMAIN,
    get_enabled_platforms,
)
from .core.client import YeelightProClient
from .core.analytics_coordinator import YeelightProAnalyticsCoordinator
from .core.coordinator import YeelightProCoordinator
from .core.exceptions import safe_error_summary
from .debug_service import async_register_debug_event_service
from .deployment_urls import deployment_iot_base_url
from .entry_setup import (
    async_post_manual_refresh as _async_post_manual_refresh,
    async_cleanup_failed_setup as _async_cleanup_failed_setup,
    async_run_registry_maintenance as _async_run_registry_maintenance,
    async_setup_lan_entry as _async_setup_lan_entry,
    async_start_optional_lan_runtime as _async_start_optional_lan_runtime,
    attach_lan_runtime as _attach_lan_runtime,
    async_stop_loaded_runtime as _async_stop_loaded_runtime,
    config_entry_context as _config_entry_context,
    setup_topology_listener as _setup_topology_listener,
)
from .entry_migration import (
    async_migrate_config_entry,
    normalize_entry_data,
)
from .gateway_health_service import async_register_gateway_health_service
from .ha_device_registry import (
    active_device_identifiers as _active_device_identifiers,
    async_sync_gateway_devices as _async_sync_gateway_devices,
    device_payload_identifiers as _device_payload_identifiers,
)
from .live_runtime import async_start_live_runtime
from .localization import async_load_localizer
from .oauth_refresh import (
    async_refresh_entry_token,
    release_entry_refresh_lock,
)
from .repair_issues import (
    async_delete_topology_changed_issues,
)
from .registry_freeze import is_cloud_degraded
from .refresh_service import async_register_refresh_service
from .registry_cleanup_service import async_register_registry_cleanup_service
from .runtime_options import entry_options as _entry_options
from .startup_fallback import (
    async_cloud_accepts_entry,
    async_first_refresh_from_cloud,
    async_start_degraded_gateway,
    async_wait_for_cloud_recovery,
    mark_coordinator_lan_only,
)

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

__all__ = [
    "_active_device_identifiers",
    "_async_sync_gateway_devices",
    "_device_payload_identifiers",
    "async_migrate_entry",
    "async_reload_entry",
    "async_remove_config_entry_device",
    "async_remove_entry",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
]


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up the Yeelight Pro integration."""
    hass.data.setdefault(DOMAIN, {})

    async_register_area_services(hass)
    async_register_debug_event_service(hass)
    async_register_refresh_service(hass, _async_post_manual_refresh)
    async_register_registry_cleanup_service(hass)
    async_register_gateway_health_service(hass)

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate a Yeelight Pro config entry."""
    return await async_migrate_config_entry(hass, entry)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Yeelight Pro from a config entry."""
    entry_data = normalize_entry_data(entry.data)
    connection_mode = entry_data[CONF_CONNECTION_MODE]

    # LAN-only 模式：跳过云端客户端，纯局域网控制
    if connection_mode == CONNECTION_MODE_LAN:
        return await _async_setup_lan_entry(hass, entry)

    access_token = entry_data[CONF_ACCESS_TOKEN]
    client_id = entry_data.get(CONF_OPEN_API_CLIENT_ID, "")
    house_id = entry_data[CONF_HOUSE_ID]

    # 确定域名
    if connection_mode == CONNECTION_MODE_CLOUD:
        domain = entry_data[CONF_CLOUD_DOMAIN]
    else:
        domain = deployment_iot_base_url(entry_data[CONF_PRIVATE_DOMAIN])

    # 创建客户端
    session = async_get_clientsession(hass)
    client = YeelightProClient(
        domain=domain,
        access_token=access_token,
        client_id=client_id,
        session=session,
    )
    client.set_token_refresh_handler(
        lambda failed_token=None: _async_refresh_runtime_token(
            hass,
            entry,
            client,
            failed_token=failed_token,
        )
    )
    cloud_degraded = not await async_cloud_accepts_entry(hass, entry, client)
    # The check stores a refreshed sign-in in the entry.
    entry_data = normalize_entry_data(entry.data)

    localizer = await async_load_localizer(hass)
    with _config_entry_context(hass, entry):
        # 创建协调器
        coordinator = YeelightProCoordinator(
            hass=hass,
            client=client,
            house_id=house_id,
            options=_entry_options(entry),
            entry_data=entry_data,
            entry_id=entry.entry_id,
            localizer=localizer,
        )

        # 首次数据更新；云端不可用时跳过云端全量刷新，改由 LAN 拓扑推送填充设备
        if not cloud_degraded:
            cloud_degraded = not await async_first_refresh_from_cloud(entry, coordinator)
        if cloud_degraded:
            _LOGGER.warning(
                "Yeelight Pro cloud unavailable at startup; starting from LAN gateway "
                "topology and retrying the cloud in the background"
            )
            mark_coordinator_lan_only(coordinator)
            coordinator.data = {}
            coordinator.async_set_updated_data({})
    await _async_run_registry_maintenance(hass, entry, coordinator)

    with _config_entry_context(hass, entry):
        analytics_coordinator = YeelightProAnalyticsCoordinator(
            hass,
            client,
            house_id,
            entry_data=coordinator.entry_data,
        )
        if cloud_degraded:
            # Eight requests to a cloud that does not answer would delay the start.
            analytics_coordinator.update_interval = None
        else:
            try:
                await analytics_coordinator.async_soft_initial_refresh()
            except Exception as err:
                _LOGGER.warning(
                    "Yeelight Pro analytics setup degraded, exposing unavailable sensors: %s",
                    safe_error_summary(err),
                )
    coordinator.analytics_enabled = True
    coordinator.analytics_data = analytics_coordinator.data
    analytics_coordinator.bind_runtime_coordinator(coordinator, entry=entry)

    # 存储到 hass.data
    platforms = get_enabled_platforms(_entry_options(entry))
    runtime_data = {
        "client": client,
        "coordinator": coordinator,
        "entry": entry,
        "entry_data": dict(entry_data),
        "platforms": platforms,
        "analytics_coordinator": analytics_coordinator,
    }
    hass.data[DOMAIN][entry.entry_id] = runtime_data

    try:
        if cloud_degraded:
            _attach_lan_runtime(
                coordinator, runtime_data, await async_start_degraded_gateway(entry, coordinator)
            )
        else:
            push_manager = await async_start_live_runtime(hass, entry, coordinator)
            if push_manager is not None:
                runtime_data["push_manager"] = push_manager
            await _async_start_optional_lan_runtime(hass, entry, coordinator, runtime_data)
        # 拓扑变更监听
        _setup_topology_listener(hass, entry, coordinator)

        # 设置平台
        await hass.config_entries.async_forward_entry_setups(entry, platforms)
        await _async_run_registry_maintenance(hass, entry, coordinator)
        if cloud_degraded:
            entry.async_create_background_task(
                hass,
                async_wait_for_cloud_recovery(hass, entry, client, house_id),
                "yeelight_pro cloud recovery",
            )
    except BaseException:
        await _async_cleanup_failed_setup(hass, entry, runtime_data)
        raise

    _LOGGER.info(
        "Yeelight Pro integration setup complete for house %s (%s mode)",
        house_id,
        connection_mode,
    )

    return True


async def _async_refresh_runtime_token(
    hass: HomeAssistant,
    entry: ConfigEntry,
    client: YeelightProClient,
    *,
    failed_token: str | None = None,
) -> None:
    """Refresh an expired runtime token or preserve auth failure semantics."""
    await async_refresh_entry_token(
        hass,
        entry,
        client,
        force=True,
        failed_token=failed_token,
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    loaded = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    platforms = loaded.get("platforms", get_enabled_platforms(_entry_options(entry)))
    unload_ok = await hass.config_entries.async_unload_platforms(entry, platforms)

    if unload_ok:
        data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
        await _async_stop_loaded_runtime(data)
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        release_entry_refresh_lock(hass, entry.entry_id)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Remove local artifacts for a config entry."""
    async_delete_topology_changed_issues(hass, entry)
    release_entry_refresh_lock(hass, entry.entry_id)
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow local removal only for stale Yeelight Pro device entries."""
    yeelight_identifiers = {
        identifier for identifier in device_entry.identifiers if identifier[0] == DOMAIN
    }
    if not yeelight_identifiers:
        return False

    loaded = hass.data.get(DOMAIN, {}).get(config_entry.entry_id)
    coordinator = loaded.get("coordinator") if isinstance(loaded, Mapping) else None
    if not isinstance(coordinator, YeelightProCoordinator) or is_cloud_degraded(coordinator):
        return False

    active_identifiers = _active_device_identifiers(coordinator)
    if yeelight_identifiers & active_identifiers:
        _LOGGER.info(
            "Rejected local removal for active Yeelight Pro device %s",
            device_entry.id,
        )
        return False
    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Reload config entry."""
    unload_ok = await async_unload_entry(hass, entry)
    if not unload_ok:
        return False
    return await async_setup_entry(hass, entry)
