"""Yeelight Pro number 平台.

提供灯组亮度和色温的数值控制。
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from homeassistant.components.number import NumberEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .core.coordinator import YeelightProCoordinator
from .core.exceptions import YeelightProError
from .device_display import suggested_entity_object_id
from .dynamic_entities import async_track_dynamic_entities
from .entity_device_id import source_device_id
from .entity_category import ha_entity_category
from .entity_errors import raise_service_error
from .house_metadata import house_device_info
from .identity import device_entity_unique_id, entity_unique_id
from .projector.property_controls import (
    HANumberControlProjection,
    project_number_controls,
)
from .utils import unapply_property_scale

_LOGGER = logging.getLogger(__name__)

# 数值范围常量
BRIGHTNESS_MIN = 0
BRIGHTNESS_MAX = 100
BRIGHTNESS_STEP = 1

COLOR_TEMP_MIN = 2700   # 暖白
COLOR_TEMP_MAX = 6500   # 冷白
COLOR_TEMP_STEP = 100

DEVICE_NUMBER_FALLBACK_MIN = 0
DEVICE_NUMBER_FALLBACK_MAX = 100


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """设置 Yeelight Pro number 平台."""
    coordinator: YeelightProCoordinator = hass.data[DOMAIN][config_entry.entry_id]["coordinator"]

    async_track_dynamic_entities(
        config_entry,
        coordinator,
        async_add_entities,
        _iter_number_entities,
        logger=_LOGGER,
        platform_name="number",
    )


def _iter_number_entities(coordinator: YeelightProCoordinator) -> list[NumberEntity]:
    """按当前拓扑生成 number 实体候选."""
    entities: list[NumberEntity] = []

    for device_key, device_data in coordinator.data.items():
        device_id = source_device_id(device_key, device_data)
        for projection in project_number_controls(device_data, domain=DOMAIN):
            entities.append(
                YeelightProDeviceNumber(
                    coordinator,
                    device_id,
                    component_id=projection.component_id,
                )
            )

    for group in coordinator.groups:
        group_id = _group_row_id(group)
        if group_id is None:
            continue
        group_name = _group_row_name(group, group_id)
        entities.append(
            YeelightProGroupBrightness(coordinator, group_id, group_name)
        )
        entities.append(
            YeelightProGroupColorTemp(coordinator, group_id, group_name)
        )

    return entities


class YeelightProDeviceNumber(CoordinatorEntity[YeelightProCoordinator], NumberEntity):
    """设备级可写数值属性实体."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        device_id: int | str,
        *,
        component_id: str,
    ) -> None:
        """初始化设备数值属性实体."""
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._device_id = device_id
        self._component_id = component_id
        projection = self._projection
        self._attr_unique_id = (
            projection.unique_id
            if projection is not None
            else device_entity_unique_id(coordinator, device_id, component_id)
        )

    @property
    def _projection(self) -> HANumberControlProjection | None:
        """返回最新设备数值投影."""
        device = self._coordinator.get_device(self._device_id)
        if not device:
            return None
        return next(
            (
                item
                for item in project_number_controls(device, domain=DOMAIN)
                if item.component_id == self._component_id
            ),
            None,
        )

    @property
    def name(self) -> str | None:
        """返回数值实体名称."""
        projection = self._projection
        return projection.name if projection is not None else None

    @property
    def suggested_object_id(self) -> str | None:
        """返回 HA 首次注册时使用的友好实体 ID 建议."""
        return suggested_entity_object_id(
            self._coordinator.get_device(self._device_id),
            entity_name=self.name,
            fallback_id=self._device_id,
        )

    @property
    def available(self) -> bool:
        """返回实体是否可用."""
        projection = self._projection
        return projection.available if projection is not None else False

    @property
    def icon(self) -> str | None:
        """返回前端图标."""
        projection = self._projection
        return projection.icon if projection is not None else "mdi:numeric"

    @property
    def device_info(self) -> DeviceInfo:
        """返回设备信息."""
        projection = self._projection
        if projection is not None and projection.device_info is not None:
            return projection.device_info
        return DeviceInfo()

    @property
    def entity_category(self):
        """返回实体分类."""
        projection = self._projection
        if projection is None:
            return None
        return ha_entity_category(projection.entity_category)

    @property
    def native_min_value(self) -> float:
        """返回最小值."""
        projection = self._projection
        if projection is None or projection.native_range.min is None:
            return DEVICE_NUMBER_FALLBACK_MIN
        return float(projection.native_range.min)

    @property
    def native_max_value(self) -> float:
        """返回最大值."""
        projection = self._projection
        if projection is None or projection.native_range.max is None:
            return DEVICE_NUMBER_FALLBACK_MAX
        return float(projection.native_range.max)

    @property
    def native_step(self) -> float | None:
        """返回步进值."""
        projection = self._projection
        return projection.native_range.step if projection is not None else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        """返回单位."""
        projection = self._projection
        return projection.unit if projection is not None else None

    @property
    def native_value(self) -> float | None:
        """返回当前数值."""
        projection = self._projection
        return projection.value if projection is not None else None

    async def async_set_native_value(self, value: float) -> None:
        """设置设备级数值属性."""
        projection = self._projection
        if projection is None:
            raise_service_error("number.set_device_property", YeelightProError("projection unavailable"))
        wire_value = unapply_property_scale(
            value,
            zoom=projection.zoom,
            scale=projection.scale,
            raw_format=projection.value_format,
        )
        try:
            await self._coordinator.async_control_device(
                self._device_id,
                {projection.control_key: wire_value},
            )
        except YeelightProError as err:
            raise_service_error("number.set_device_property", err)


class _YeelightProGroupNumber(CoordinatorEntity[YeelightProCoordinator], NumberEntity):
    """Yeelight Pro 灯组数值实体共享基类."""

    _attr_has_entity_name = True
    _entity_suffix: str
    _unique_kind: str
    _fallback_suffix: str

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        group_id: str,
        group_name: str,
    ) -> None:
        """初始化灯组数值实体."""
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._group_id = group_id
        self._group_name = group_name
        self._attr_unique_id = entity_unique_id(
            coordinator,
            self._unique_kind,
            group_id,
        )

    @property
    def _group(self) -> dict[str, Any] | None:
        """返回当前灯组的最新快照."""
        return _find_group(self._coordinator, self._group_id)

    @property
    def name(self) -> str:
        """返回灯组最新名称与控制后缀."""
        group = self._group
        base_name = (
            _group_row_name(group, self._group_id)
            if group is not None
            else self._group_name
        )
        return f"{base_name} {self._entity_suffix}"

    @property
    def available(self) -> bool:
        """返回灯组数值实体是否可用."""
        if not super().available:
            return False
        group = self._group
        return bool(group.get("online", True)) if group is not None else False

    @property
    def device_info(self) -> DeviceInfo:
        """返回关联的家庭设备信息."""
        return house_device_info(self._coordinator, name_suffix="灯组")

    @property
    def suggested_object_id(self) -> str | None:
        """返回 HA 首次注册时使用的友好实体 ID 建议."""
        return suggested_entity_object_id(
            self.device_info,
            entity_name=self.name,
            fallback_id=f"group_{self._group_id}_{self._fallback_suffix}",
        )


class YeelightProGroupBrightness(_YeelightProGroupNumber):
    """Yeelight Pro 灯组亮度调节实体."""

    _attr_native_min_value = 1
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_icon = "mdi:brightness-6"
    _entity_suffix = "亮度"
    _unique_kind = "group_brightness"
    _fallback_suffix = "brightness"

    @property
    def native_value(self) -> float | None:
        """返回灯组当前亮度百分比."""
        value = _group_param(self._coordinator, self._group_id, "l")
        return float(value) if isinstance(value, int | float) else None

    async def async_set_native_value(self, value: float) -> None:
        """设置灯组亮度."""
        brightness = int(value)
        try:
            await self._coordinator.async_control_group(
                self._group_id,
                {"l": brightness},
            )
            _LOGGER.debug("灯组 %s 亮度已设置为 %s%%", self._group_id, brightness)
        except YeelightProError as err:
            raise_service_error("number.set_group_brightness", err)


class YeelightProGroupColorTemp(_YeelightProGroupNumber):
    """Yeelight Pro 灯组色温调节实体."""

    _attr_native_min_value = 2700
    _attr_native_max_value = 6500
    _attr_native_step = 100
    _attr_native_unit_of_measurement = "K"
    _attr_icon = "mdi:thermometer"
    _entity_suffix = "色温"
    _unique_kind = "group_color_temp"
    _fallback_suffix = "color_temp"

    @property
    def native_value(self) -> float | None:
        """返回灯组当前色温."""
        value = _group_param(self._coordinator, self._group_id, "ct")
        return float(value) if isinstance(value, int | float) else None

    async def async_set_native_value(self, value: float) -> None:
        """设置灯组色温."""
        color_temp = int(value)
        try:
            await self._coordinator.async_control_group(
                self._group_id,
                {"ct": color_temp},
            )
            _LOGGER.debug("灯组 %s 色温已设置为 %sK", self._group_id, color_temp)
        except YeelightProError as err:
            raise_service_error("number.set_group_color_temp", err)

def _group_row_id(group: Mapping[str, Any]) -> str | None:
    """从灯组载荷提取标准化 ID（兼容 id / groupId / group_id）."""
    for key in ("id", "groupId", "group_id"):
        if (value := group.get(key)) is not None and (text := str(value).strip()):
            return text
    return None


def _group_row_name(group: Mapping[str, Any], group_id: str) -> str:
    """从灯组载荷提取最新展示名称."""
    for key in ("name", "groupName", "group_name"):
        if isinstance(value := group.get(key), str) and value.strip():
            return value.strip()
    return f"灯组 {group_id}"


def _find_group(coordinator: YeelightProCoordinator, group_id: str) -> dict[str, Any] | None:
    """从最新灯组缓存中查找指定灯组."""
    return next(
        (g for g in coordinator.groups if isinstance(g, dict) and _group_row_id(g) == group_id),
        None,
    )


def _group_param(coordinator: YeelightProCoordinator, group_id: str, key: str) -> Any:
    """从最新灯组缓存读取指定参数."""
    group = _find_group(coordinator, group_id)
    params = group.get("params") if group is not None else None
    return params.get(key) if isinstance(params, dict) else None