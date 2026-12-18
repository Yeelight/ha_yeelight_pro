"""Yeelight Pro button 平台.

提供场景执行按钮，支持快速执行云端情景。
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .core.coordinator import YeelightProCoordinator
from .core.exceptions import YeelightProError
from .dynamic_entities import async_track_dynamic_entities
from .entity_english_id import EnglishEntityId, house_english_object_id
from .entity_errors import raise_service_error
from .house_metadata import house_device_info
from .identity import entity_unique_id
from .scene_helpers import scene_row_id, scene_row_name

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """设置 Yeelight Pro button 平台."""
    coordinator: YeelightProCoordinator = hass.data[DOMAIN][config_entry.entry_id]["coordinator"]

    async_track_dynamic_entities(
        config_entry,
        coordinator,
        async_add_entities,
        _iter_button_entities,
        logger=_LOGGER,
        platform_name="button",
    )


def _iter_button_entities(coordinator: YeelightProCoordinator) -> list[ButtonEntity]:
    """按当前拓扑生成 button 实体候选."""
    buttons: list[ButtonEntity] = []

    for scene in coordinator.scenes:
        if scene_row_id(scene) is not None:
            buttons.append(YeelightProSceneButton(coordinator, scene))

    return buttons


class YeelightProSceneButton(
    EnglishEntityId, CoordinatorEntity[YeelightProCoordinator], ButtonEntity
):
    """Yeelight Pro 场景快速执行按钮."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:palette"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        scene: dict[str, Any],
    ) -> None:
        """初始化场景按钮."""
        super().__init__(coordinator)
        self._coordinator = coordinator
        scene_id = scene_row_id(scene)
        if scene_id is None:
            raise ValueError("scene row missing id")
        self._scene_id = scene_id
        self._fallback_name = scene_row_name(
            scene, self._scene_id, localizer=coordinator.localizer
        )
        self._attr_unique_id = entity_unique_id(coordinator, "scene", self._scene_id)

    @property
    def _scene(self) -> dict[str, Any] | None:
        """返回最新场景缓存."""
        for item in self._coordinator.scenes:
            if isinstance(item, dict) and scene_row_id(item) == self._scene_id:
                return item
        return None

    def english_object_id(self, domain: str) -> str | None:
        """Return the English object id this entity registers under the first time."""
        scene = self._scene
        if scene is None:
            return None
        english = self._coordinator.localizer.english
        name = scene_row_name(scene, self._scene_id, localizer=english)
        return house_english_object_id(self._coordinator, name, english=english)

    @property
    def name(self) -> str:
        """动态返回最新场景名称."""
        scene = self._scene
        if scene is None:
            return self._fallback_name
        return scene_row_name(scene, self._scene_id, localizer=self._coordinator.localizer)

    @property
    def available(self) -> bool:
        """返回场景按钮是否可用."""
        if not super().available:
            return False
        scene = self._scene
        if scene is None:
            return False
        return bool(scene.get("online", True))

    @property
    def device_info(self) -> DeviceInfo | None:
        """返回关联的家庭设备信息."""
        return house_device_info(self._coordinator, localizer=self._coordinator.localizer)

    async def async_press(self) -> None:
        """执行场景."""
        try:
            await self._coordinator.async_execute_scene(self._scene_id)
            _LOGGER.info("场景执行成功: %s", self.name)
        except YeelightProError as err:
            raise_service_error("button.execute_scene", err)