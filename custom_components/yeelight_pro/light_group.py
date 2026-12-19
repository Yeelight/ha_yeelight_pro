"""Yeelight Pro group light entity."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.helpers.device_registry import DeviceInfo

from .core.coordinator import YeelightProCoordinator
from .core.exceptions import YeelightProError
from .core.group_rows import group_capability_keys, group_value_range
from .entity import YeelightProEntity
from .entity_english_id import EnglishEntityId, house_english_object_id
from .entity_errors import raise_service_error
from .house_metadata import house_device_info
from .identity import entity_unique_id
from .light_control_helpers import transition_duration_ms
from .localization import Localizer
from .projector.light_helpers import (
    DEFAULT_MAX_COLOR_TEMP_KELVIN,
    DEFAULT_MIN_COLOR_TEMP_KELVIN,
)
from .utils import to_int

try:
    from homeassistant.components.light import ATTR_COLOR_TEMP_KELVIN
except ImportError:  # pragma: no cover - 兼容旧版 HA
    from homeassistant.components.light import ATTR_COLOR_TEMP as ATTR_COLOR_TEMP_KELVIN


class YeelightProGroupLight(
    EnglishEntityId, YeelightProEntity, LightEntity
):
    """Yeelight Pro 灯组灯光实体。"""

    _attr_has_entity_name = True
    _attr_icon = "mdi:lightbulb-group"
    _attr_supported_features = LightEntityFeature.TRANSITION

    def __init__(
        self,
        coordinator: YeelightProCoordinator,
        group_id: str,
    ) -> None:
        """初始化灯组灯光实体。"""
        super().__init__(coordinator)
        self._group_id = group_id
        self._attr_unique_id = entity_unique_id(
            coordinator,
            "group",
            self._group_id,
            "light",
        )

    @property
    def _group(self) -> dict[str, Any] | None:
        """返回当前灯组缓存。"""
        for group in self.coordinator.groups:
            if str(group.get("id") or group.get("groupId")) == self._group_id:
                return group
        return None

    def english_object_id(self, domain: str) -> str | None:
        """Return the English object id this entity registers under the first time."""
        english = self.coordinator.localizer.english
        name = self._name_in(english)
        if name is None:
            return None
        return house_english_object_id(self.coordinator, name, english=english)

    @property
    def name(self) -> str | None:
        """返回灯组名称。"""
        return self._name_in(self.coordinator.localizer)

    def _name_in(self, localizer: Localizer) -> str | None:
        group = self._group
        if group is None:
            return None
        return str(
            group.get("name")
            or group.get("groupName")
            or localizer.text("placeholder_group", id=self._group_id)
        )

    @property
    def device_info(self) -> DeviceInfo:
        """返回关联的家庭设备信息。"""
        return house_device_info(self.coordinator, localizer=self.coordinator.localizer)

    @property
    def available(self) -> bool:
        """返回灯组是否可用。"""
        if not super().available:
            return False
        group = self._group
        if group is None:
            return False
        return bool(group.get("online", True))

    @property
    def is_on(self) -> bool:
        """返回灯组是否开启。"""
        return bool(self._group_params.get("p", False))

    @property
    def brightness(self) -> int | None:
        """返回灯组亮度（0..255）。"""
        value = self._group_params.get("l")
        if not isinstance(value, int | float):
            return None
        return int(round(max(0, min(100, value)) * 255 / 100))

    @property
    def color_temp_kelvin(self) -> int | None:
        """返回灯组色温。"""
        value = self._group_params.get("ct")
        return int(value) if isinstance(value, int | float) and value > 0 else None

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """返回灯组 RGB 颜色。"""
        return _rgb_color_from_params(self._group_params)

    @property
    def supported_color_modes(self) -> set[ColorMode]:
        """返回 HA 允许的灯组颜色模式集合。"""
        return _supported_color_modes_from_params(group_capability_keys(self._group))

    @property
    def color_mode(self) -> ColorMode:
        """返回当前灯组颜色模式。"""
        return _color_mode_from_params(self._group_params, group_capability_keys(self._group))

    @property
    def min_color_temp_kelvin(self) -> int:
        """返回灯组色温下限，云端给出规格范围时以其为准。"""
        return self._color_temp_range[0]

    @property
    def max_color_temp_kelvin(self) -> int:
        """返回灯组色温上限，云端给出规格范围时以其为准。"""
        return self._color_temp_range[1]

    @property
    def _color_temp_range(self) -> tuple[int, int]:
        """返回灯组色温范围，缺少云端规格时使用默认范围。"""
        return group_value_range(self._group, "ct") or (
            DEFAULT_MIN_COLOR_TEMP_KELVIN,
            DEFAULT_MAX_COLOR_TEMP_KELVIN,
        )

    @property
    def _group_params(self) -> dict[str, Any]:
        """返回灯组 params，缺失时给出空字典。"""
        group = self._group
        params = group.get("params") if group is not None else None
        return dict(params) if isinstance(params, dict) else {}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """开启灯组。"""
        params: dict[str, Any] = {"p": True}
        if ATTR_BRIGHTNESS in kwargs:
            brightness = max(0, min(255, kwargs[ATTR_BRIGHTNESS]))
            params["l"] = int(round(brightness * 100 / 255))
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            params["ct"] = int(kwargs[ATTR_COLOR_TEMP_KELVIN])
        if ATTR_RGB_COLOR in kwargs and "c" in group_capability_keys(self._group):
            r, g, b = kwargs[ATTR_RGB_COLOR]
            params["c"] = (r << 16) | (g << 8) | b
        try:
            await self.coordinator.async_control_group(
                self._group_id,
                params,
                duration=transition_duration_ms(kwargs),
            )
        except YeelightProError as err:
            raise_service_error("light.turn_on", err)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """关闭灯组。"""
        try:
            await self.coordinator.async_control_group(
                self._group_id,
                {"p": False},
                duration=transition_duration_ms(kwargs),
            )
        except YeelightProError as err:
            raise_service_error("light.turn_off", err)


def _supported_color_modes_from_params(params: Collection[str]) -> set[ColorMode]:
    """根据灯组/节点支持的属性 ID（当前参数或规格）推断 HA 颜色模式。"""
    modes: set[ColorMode] = set()
    if "ct" in params:
        modes.add(ColorMode.COLOR_TEMP)
    if "c" in params:
        modes.add(ColorMode.RGB)
    if modes:
        return modes
    if "l" in params:
        return {ColorMode.BRIGHTNESS}
    return {ColorMode.ONOFF}


def _color_mode_from_params(
    params: dict[str, Any],
    capability_keys: Collection[str] | None = None,
) -> ColorMode:
    """解析当前灯光模式，优先使用易来 m 模式字段；能力集默认取自当前参数。"""
    supported = _supported_color_modes_from_params(
        params if capability_keys is None else capability_keys
    )
    mode = to_int(params.get("m"))
    if mode == 1 and ColorMode.RGB in supported:
        return ColorMode.RGB
    if mode == 2 and ColorMode.COLOR_TEMP in supported:
        return ColorMode.COLOR_TEMP
    if _color_temp_from_params(params) is not None and ColorMode.COLOR_TEMP in supported:
        return ColorMode.COLOR_TEMP
    if _rgb_color_from_params(params) is not None and ColorMode.RGB in supported:
        return ColorMode.RGB
    if ColorMode.BRIGHTNESS in supported:
        return ColorMode.BRIGHTNESS
    return ColorMode.ONOFF


def _color_temp_from_params(params: dict[str, Any]) -> int | None:
    """读取 params 中的开尔文色温。"""
    value = params.get("ct")
    return int(value) if isinstance(value, int | float) and value > 0 else None


def _rgb_color_from_params(params: dict[str, Any]) -> tuple[int, int, int] | None:
    """读取 params 中的 RGB 整数色彩。"""
    color = to_int(params.get("c"))
    if color is None:
        return None
    return ((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)


__all__ = ["YeelightProGroupLight"]