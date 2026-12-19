"""Yeelight Pro sensor 平台."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo

from .analytics_sensor import async_setup_analytics_sensors
from .const import DOMAIN
from .core.coordinator import YeelightProCoordinator
from .dynamic_entities import async_track_dynamic_entities
from .entity import YeelightProEntity
from .entity_device_id import source_device_id
from .entity_category import device_entity_enabled_by_default, ha_entity_category
from .entity_english_id import DeviceEnglishEntityId
from .identity import device_entity_unique_id
from .projector.sensor import HASensorProjection, project_sensors

_LOGGER = logging.getLogger(__name__)

# 传感器设备类映射
SENSOR_DEVICE_CLASS_MAP = {
    "temperature": SensorDeviceClass.TEMPERATURE,
    "humidity": SensorDeviceClass.HUMIDITY,
    "illuminance": SensorDeviceClass.ILLUMINANCE,
    "power": SensorDeviceClass.POWER,
    "energy": SensorDeviceClass.ENERGY,
    "voltage": SensorDeviceClass.VOLTAGE,
}
SENSOR_STATE_CLASS_MAP = {
    "measurement": SensorStateClass.MEASUREMENT,
    "total_increasing": SensorStateClass.TOTAL_INCREASING,
}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """设置 Yeelight Pro sensor 平台."""
    loaded = hass.data[DOMAIN][config_entry.entry_id]
    coordinator: YeelightProCoordinator = loaded["coordinator"]
    analytics_entities = await async_setup_analytics_sensors(
        loaded.get("analytics_coordinator"),
        localizer=coordinator.localizer,
    )
    if analytics_entities:
        async_add_entities(analytics_entities)

    async_track_dynamic_entities(
        config_entry,
        coordinator,
        async_add_entities,
        _iter_sensor_entities,
        logger=_LOGGER,
        platform_name="sensor",
    )


def _iter_sensor_entities(coordinator: YeelightProCoordinator) -> list["YeelightProSensor"]:
    """按当前拓扑生成 sensor 实体候选."""
    sensors: list[YeelightProSensor] = []
    for device_key, device_data in coordinator.data.items():
        device_id = source_device_id(device_key, device_data)
        projections = project_sensors(
            device_data,
            domain=DOMAIN,
            localizer=coordinator.localizer,
            hide_unknown_entities=coordinator.hide_unknown_entities,
        )
        for projection in projections:
            sensors.append(
                YeelightProSensor(
                    coordinator,
                    device_id,
                    component_id=projection.component_id,
                )
            )
    return sensors


class YeelightProSensor(
    DeviceEnglishEntityId, YeelightProEntity, SensorEntity
):
    """Yeelight Pro 传感器实体."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        device_id: int | str,
        *,
        component_id: str,
    ) -> None:
        """初始化传感器实体."""
        super().__init__(coordinator)
        self._device_id = device_id
        self._component_id = component_id
        projection = self._projection
        self._attr_unique_id = (
            projection.unique_id
            if projection is not None
            else device_entity_unique_id(coordinator, device_id, component_id)
        )

    @property
    def _projection(self) -> HASensorProjection | None:
        """返回最新的传感器投影视图."""
        device = self.coordinator.get_device(self._device_id)
        if device is None:
            return None
        projections = project_sensors(
            device,
            domain=DOMAIN,
            localizer=self.coordinator.localizer,
            hide_unknown_entities=self.coordinator.hide_unknown_entities,
        )
        return next(
            (item for item in projections if item.component_id == self._component_id),
            None,
        )

    @property
    def name(self) -> str | None:
        """返回传感器名称."""
        projection = self._projection
        if projection is not None:
            return projection.name
        if self.coordinator.get_device(self._device_id) is not None:
            return None
        return f"Sensor {self._device_id}"

    @property
    def available(self) -> bool:
        """返回传感器是否可用."""
        if not super().available:
            return False
        projection = self._projection
        if projection is not None:
            return projection.available
        return False

    @property
    def device_info(self) -> DeviceInfo | None:
        """返回设备信息."""
        projection = self._projection
        if projection is not None:
            return projection.device_info
        return None

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """返回设备类."""
        projection = self._projection
        if projection is None:
            return None
        if projection.device_class is None:
            return None
        return SENSOR_DEVICE_CLASS_MAP.get(projection.device_class)

    @property
    def native_unit_of_measurement(self) -> str | None:
        """返回原生计量单位."""
        projection = self._projection
        if projection is None:
            return None
        return projection.native_unit_of_measurement

    @property
    def state_class(self) -> SensorStateClass | None:
        """返回长期统计状态类."""
        projection = self._projection
        if projection is None or projection.state_class is None:
            return None
        return SENSOR_STATE_CLASS_MAP.get(projection.state_class)

    @property
    def entity_registry_enabled_default(self) -> bool:
        """配置项和诊断项默认禁用，用户可在实体设置中启用."""
        return device_entity_enabled_by_default("sensor", self._projection)

    @property
    def entity_category(self):
        """返回实体分类，用于 HA 设备页分组."""
        projection = self._projection
        if projection is None:
            return None
        return ha_entity_category(projection.entity_category)

    @property
    def icon(self) -> str | None:
        """返回传感器图标."""
        projection = self._projection
        if projection is None:
            return None
        return projection.icon

    @property
    def native_value(self) -> Any:
        """返回传感器状态值."""
        projection = self._projection
        if projection is None:
            return None
        return projection.native_value