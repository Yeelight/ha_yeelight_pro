"""Yeelight Pro 选择器平台.

提供房间选择器、灯组选择器和场景选择器实体。
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN
from .core.coordinator import YeelightProCoordinator
from .core.exceptions import YeelightProError
from .device_select import EMPTY_OPTION, iter_device_select_entities
from .dynamic_entities import async_track_dynamic_entities
from .entity import YeelightProEntity
from .entity_english_id import EnglishEntityId, house_english_object_id
from .entity_errors import raise_service_error, translated_error
from .house_metadata import house_device_info
from .identity import entity_unique_id
from .registry_freeze import addable_entities
from .localization import Localizer, entity_name_key
from .scene_helpers import scene_row_id, scene_row_name

_LOGGER = logging.getLogger(__name__)

# 选择器图标
ICON_ROOM = "mdi:floor-plan"
ICON_GROUP = "mdi:lightbulb-group"
ICON_SCENE = "mdi:palette"


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """设置 Yeelight Pro 选择器平台."""
    coordinator: YeelightProCoordinator = hass.data[DOMAIN][config_entry.entry_id]["coordinator"]

    entities: list[SelectEntity] = [
        YeelightProRoomSelect(coordinator, coordinator.rooms),
        YeelightProGroupSelect(coordinator, coordinator.groups),
        YeelightProSceneSelect(coordinator, coordinator.scenes),
    ]

    entities = addable_entities(hass, config_entry, coordinator, "select", entities)
    async_add_entities(entities)
    _LOGGER.info("已添加 %s 个 select 实体", len(entities))

    async_track_dynamic_entities(
        config_entry,
        coordinator,
        async_add_entities,
        iter_device_select_entities,
        logger=_LOGGER,
        platform_name="select",
    )


def _extract_options(
    items: list[dict[str, Any]],
    *,
    id_key: str = "id",
    name_key: str = "name",
) -> tuple[list[str], dict[str, str]]:
    """从 API 数据中提取选项名称列表和名称到 ID 的映射.

    返回:
        (选项名称列表, {名称: id 映射})
    """
    name_to_id: dict[str, str] = {}
    options: list[str] = []
    for item in items:
        item_id = item.get(id_key)
        name = item.get(name_key)
        if item_id is not None and name:
            name_str = str(name)
            options.append(name_str)
            name_to_id[name_str] = str(item_id)
    return options, name_to_id


def _extract_scene_options(
    items: list[dict[str, Any]], *, localizer: Localizer
) -> tuple[list[str], dict[str, str]]:
    """从场景 API 数据中提取选项，兼容 id/sceneId 字段."""
    name_to_id: dict[str, str] = {}
    options: list[str] = []
    for item in items:
        item_id = scene_row_id(item)
        if item_id is None:
            continue
        name = scene_row_name(item, item_id, localizer=localizer)
        options.append(name)
        name_to_id[name] = item_id
    return options, name_to_id


class _HouseSelect(EnglishEntityId, YeelightProEntity, SelectEntity):
    """House-level selector named by its translation key."""

    def english_object_id(self, domain: str) -> str | None:
        """Return the English object id this entity registers under the first time."""
        english = self.coordinator.localizer.english
        name = english.get(entity_name_key(domain, self.translation_key))
        if name is None:
            return None
        return house_english_object_id(self.coordinator, name, english=english)


class YeelightProRoomSelect(_HouseSelect):
    """Yeelight Pro 房间选择器."""

    _attr_has_entity_name = True
    _attr_icon = ICON_ROOM
    _attr_translation_key = "active_room"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        rooms: list[dict[str, Any]],
    ) -> None:
        """初始化房间选择器."""
        super().__init__(coordinator)
        self._attr_unique_id = entity_unique_id(coordinator, "select", "room")
        self._selected: str | None = None

        # 设置默认选中第一个房间
        options, _ = _extract_options(rooms)
        if options:
            self._selected = options[0]

    @property
    def device_info(self) -> DeviceInfo:
        """关联到家庭设备."""
        return house_device_info(self.coordinator, localizer=self.coordinator.localizer)

    @property
    def options(self) -> list[str]:
        """返回可选房间列表."""
        options, _ = _extract_options(self.coordinator.rooms)
        return options if options else [EMPTY_OPTION]

    @property
    def current_option(self) -> str | None:
        """返回当前选中的房间."""
        options, _ = _extract_options(self.coordinator.rooms)
        if not options or self._selected not in options:
            return None
        return self._selected

    async def async_select_option(self, option: str) -> None:
        """选择房间."""
        if option == EMPTY_OPTION:
            raise translated_error("select_no_options")
        _, name_to_id = _extract_options(self.coordinator.rooms)
        if option not in name_to_id:
            raise translated_error("select_unknown_room_option")
        self._selected = option
        self.async_write_ha_state()
        _LOGGER.debug("已选择房间: %s (ID: %s)", option, name_to_id[option])


class YeelightProGroupSelect(_HouseSelect):
    """Yeelight Pro 灯组选择器."""

    _attr_has_entity_name = True
    _attr_icon = ICON_GROUP
    _attr_translation_key = "active_group"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        groups: list[dict[str, Any]],
    ) -> None:
        """初始化灯组选择器."""
        super().__init__(coordinator)
        self._attr_unique_id = entity_unique_id(coordinator, "select", "group")
        self._selected: str | None = None

        # 设置默认选中第一个灯组
        options, _ = _extract_options(groups)
        if options:
            self._selected = options[0]

    @property
    def device_info(self) -> DeviceInfo:
        """关联到家庭设备."""
        return house_device_info(self.coordinator, localizer=self.coordinator.localizer)

    @property
    def options(self) -> list[str]:
        """返回可选灯组列表."""
        options, _ = _extract_options(self.coordinator.groups)
        return options if options else [EMPTY_OPTION]

    @property
    def current_option(self) -> str | None:
        """返回当前选中的灯组."""
        options, _ = _extract_options(self.coordinator.groups)
        if not options or self._selected not in options:
            return None
        return self._selected

    async def async_select_option(self, option: str) -> None:
        """选择灯组."""
        if option == EMPTY_OPTION:
            raise translated_error("select_no_options")
        _, name_to_id = _extract_options(self.coordinator.groups)
        if option not in name_to_id:
            raise translated_error("select_unknown_group_option")
        self._selected = option
        self.async_write_ha_state()
        _LOGGER.debug("已选择灯组: %s (ID: %s)", option, name_to_id[option])


class YeelightProSceneSelect(_HouseSelect):
    """Yeelight Pro 场景选择器."""

    _attr_has_entity_name = True
    _attr_icon = ICON_SCENE
    _attr_translation_key = "active_scene"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        scenes: list[dict[str, Any]],
    ) -> None:
        """初始化场景选择器."""
        super().__init__(coordinator)
        self._attr_unique_id = entity_unique_id(coordinator, "select", "scene")
        self._last_executed: str | None = None

    @property
    def device_info(self) -> DeviceInfo:
        """关联到家庭设备."""
        return house_device_info(self.coordinator, localizer=self.coordinator.localizer)

    @property
    def options(self) -> list[str]:
        """返回可选场景列表."""
        options, _ = _extract_scene_options(
            self.coordinator.scenes, localizer=self.coordinator.localizer
        )
        return options if options else [EMPTY_OPTION]

    @property
    def current_option(self) -> str | None:
        """返回最后执行的场景."""
        options, _ = _extract_scene_options(
            self.coordinator.scenes, localizer=self.coordinator.localizer
        )
        if not options or self._last_executed not in options:
            return None
        return self._last_executed

    async def async_select_option(self, option: str) -> None:
        """选择并执行场景."""
        if option == EMPTY_OPTION:
            raise translated_error("select_no_options")
        _, name_to_id = _extract_scene_options(
            self.coordinator.scenes, localizer=self.coordinator.localizer
        )
        scene_id = name_to_id.get(option)
        if scene_id is None:
            raise translated_error("select_unknown_scene_option")

        try:
            await self.coordinator.async_execute_scene(scene_id)
            self._last_executed = option
            self.async_write_ha_state()
            _LOGGER.debug("已执行场景: %s (ID: %s)", option, scene_id)
        except YeelightProError as err:
            raise_service_error("select.execute_scene", err)