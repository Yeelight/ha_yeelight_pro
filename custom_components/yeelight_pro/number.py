"""Yeelight Pro number 平台.

提供灯组亮度和色温的数值控制。
"""
from __future__ import annotations

import logging

from homeassistant.components.number import NumberEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN
from .core.coordinator import YeelightProCoordinator
from .core.exceptions import YeelightProError
from .dynamic_entities import async_track_dynamic_entities
from .entity import YeelightProEntity
from .entity_device_id import source_device_id
from .entity_candidate_topology import group_row_name
from .entity_category import device_entity_enabled_by_default, ha_entity_category
from .entity_english_id import DeviceEnglishEntityId
from .entity_errors import raise_service_error
from .identity import device_entity_unique_id
from .number_group import (
    YeelightProGroupBrightness,
    YeelightProGroupColorTemp,
    group_row_id,
)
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
        for projection in project_number_controls(
            device_data, domain=DOMAIN, localizer=coordinator.localizer
        ):
            entities.append(
                YeelightProDeviceNumber(
                    coordinator,
                    device_id,
                    component_id=projection.component_id,
                )
            )

    for group in coordinator.groups:
        group_id = group_row_id(group)
        if group_id is None:
            continue
        group_name = group_row_name(group, group_id, localizer=coordinator.localizer)
        entities.append(
            YeelightProGroupBrightness(coordinator, group_id, group_name)
        )
        entities.append(
            YeelightProGroupColorTemp(coordinator, group_id, group_name)
        )

    return entities


class YeelightProDeviceNumber(
    DeviceEnglishEntityId, YeelightProEntity, NumberEntity
):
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
                for item in project_number_controls(
                    device, domain=DOMAIN, localizer=self._coordinator.localizer
                )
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
    def available(self) -> bool:
        """返回实体是否可用."""
        if not super().available:
            return False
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
    def entity_registry_enabled_default(self) -> bool:
        """配置项和诊断项默认禁用，用户可在实体设置中启用."""
        return device_entity_enabled_by_default("number", self._projection)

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
