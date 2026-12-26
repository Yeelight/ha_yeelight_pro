"""Yeelight Pro light-group brightness and color temperature numbers."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from homeassistant.components.number import NumberEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .core.coordinator import YeelightProCoordinator
from .core.exceptions import YeelightProError
from .core.group_rows import group_value_range
from .entity import YeelightProEntity
from .entity_candidate_topology import group_row_name
from .entity_english_id import EnglishEntityId, house_english_object_id
from .entity_errors import raise_service_error
from .identity import entity_unique_id
from .localization import Localizer
from .node_device import node_device_info

_LOGGER = logging.getLogger(__name__)


class _YeelightProGroupNumber(
    EnglishEntityId, YeelightProEntity, NumberEntity
):
    """Yeelight Pro 灯组数值实体共享基类."""

    _attr_has_entity_name = True
    _suffix_key: str
    _unique_kind: str
    _fallback_suffix: str
    _param_key: str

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

    def english_object_id(self, domain: str) -> str | None:
        """Return the English object id this entity registers under the first time."""
        english = self._coordinator.localizer.english
        return house_english_object_id(
            self._coordinator, self._name_with_group(english), english=english
        )

    @property
    def name(self) -> str:
        """返回控制项名称；灯组名称由设备显示."""
        return self._coordinator.localizer.text(self._suffix_key)

    def _name_with_group(self, localizer: Localizer) -> str:
        group = self._group
        base_name = (
            group_row_name(group, self._group_id, localizer=localizer)
            if group is not None
            else self._group_name
        )
        return f"{base_name} {localizer.text(self._suffix_key)}"

    @property
    def native_value(self) -> float | None:
        """返回灯组当前数值."""
        value = _group_param(self._coordinator, self._group_id, self._param_key)
        return float(value) if isinstance(value, int | float) else None

    @property
    def native_min_value(self) -> float:
        """返回下限，云端给出规格范围时以其为准."""
        value_range = group_value_range(self._group, self._param_key)
        return float(value_range[0]) if value_range else self._attr_native_min_value

    @property
    def native_max_value(self) -> float:
        """返回上限，云端给出规格范围时以其为准."""
        value_range = group_value_range(self._group, self._param_key)
        return float(value_range[1]) if value_range else self._attr_native_max_value

    @property
    def available(self) -> bool:
        """返回灯组数值实体是否可用."""
        if not super().available:
            return False
        group = self._group
        return bool(group.get("online", True)) if group is not None else False

    @property
    def device_info(self) -> DeviceInfo:
        """返回灯组自己的设备信息."""
        return node_device_info(
            self._coordinator,
            "group",
            self._group_id,
            localizer=self._coordinator.localizer,
        )


class YeelightProGroupBrightness(_YeelightProGroupNumber):
    """Yeelight Pro 灯组亮度调节实体."""

    _attr_native_min_value = 1
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_icon = "mdi:brightness-6"
    _suffix_key = "group_brightness"
    _unique_kind = "group_brightness"
    _param_key = "l"
    _fallback_suffix = "brightness"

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
    _suffix_key = "group_color_temperature"
    _unique_kind = "group_color_temp"
    _param_key = "ct"
    _fallback_suffix = "color_temp"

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

def group_row_id(group: Mapping[str, Any]) -> str | None:
    """从灯组载荷提取标准化 ID（兼容 id / groupId / group_id）."""
    for key in ("id", "groupId", "group_id"):
        if (value := group.get(key)) is not None and (text := str(value).strip()):
            return text
    return None


def _find_group(coordinator: YeelightProCoordinator, group_id: str) -> dict[str, Any] | None:
    """从最新灯组缓存中查找指定灯组."""
    return next(
        (g for g in coordinator.groups if isinstance(g, dict) and group_row_id(g) == group_id),
        None,
    )


def _group_param(coordinator: YeelightProCoordinator, group_id: str, key: str) -> Any:
    """从最新灯组缓存读取指定参数."""
    group = _find_group(coordinator, group_id)
    params = group.get("params") if group is not None else None
    return params.get(key) if isinstance(params, dict) else None