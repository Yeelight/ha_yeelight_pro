"""House-level analytics diagnostic sensors for Yeelight Pro."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfEnergy
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .core.analytics_coordinator import AnalyticsSnapshot, YeelightProAnalyticsCoordinator
from .entity_english_id import EnglishEntityId, house_english_object_id
from .house_metadata import house_device_info
from .identity import entity_unique_id
from .localization import Localizer, analytics_key

_VALUE_EXTRACTOR = Callable[[AnalyticsSnapshot], Any]
_ATTRIBUTES_EXTRACTOR = Callable[[AnalyticsSnapshot], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class AnalyticsSensorDescription(SensorEntityDescription):
    """Metadata for one house-level analytics sensor.

    The name is the translation of ``analytics_<key>``.
    """

    value: _VALUE_EXTRACTOR = lambda snapshot: None
    attributes: _ATTRIBUTES_EXTRACTOR = lambda snapshot: {}


ANALYTICS_SENSOR_DESCRIPTIONS: tuple[AnalyticsSensorDescription, ...] = (
    AnalyticsSensorDescription(
        key="endpoint_success_count",
        icon="mdi:api",
        value=lambda snapshot: snapshot.successful_endpoint_count,
        attributes=lambda snapshot: {
            "date_code": snapshot.date_code,
            "day_code": snapshot.day_code,
            "trend_start_date": snapshot.trend_start_date,
            "trend_end_date": snapshot.trend_end_date,
            "failed_endpoint_count": max(
                0,
                snapshot.endpoint_count - snapshot.successful_endpoint_count,
            ),
            **_endpoint_attributes(snapshot),
        },
    ),
    AnalyticsSensorDescription(
        key="alarm_total",
        icon="mdi:alarm-light",
        value=lambda snapshot: _number(
            _nested(snapshot.alarm_analysis, "statInfo", "alarmNum")
        ),
        attributes=lambda snapshot: {
            "date_code": snapshot.date_code,
            "stat_info": snapshot.alarm_analysis.get("statInfo"),
            "device_info": snapshot.alarm_analysis.get("deviceInfo"),
            "trend": _sanitized_points(snapshot.alarm_trend),
            **_endpoint_attributes(snapshot),
        },
    ),
    AnalyticsSensorDescription(
        key="alarm_high_risk_count",
        icon="mdi:alert-circle",
        value=lambda snapshot: _list_count_or_none(
            snapshot,
            "alarm_top",
            snapshot.alarm_top,
        ),
        attributes=lambda snapshot: {
            "date_code": snapshot.date_code,
            "top_devices": _sanitized_points(snapshot.alarm_top),
            **_endpoint_attributes(snapshot),
        },
    ),
    AnalyticsSensorDescription(
        key="energy_total",
        icon="mdi:lightning-bolt",
        value=lambda snapshot: _number(
            _nested(snapshot.energy_analysis, "used", "usedCnt")
        ),
        attributes=lambda snapshot: {
            "date_code": snapshot.date_code,
            "used": snapshot.energy_analysis.get("used"),
            "saved": snapshot.energy_analysis.get("saved"),
            "carbon_emission_saved": snapshot.energy_analysis.get("carbonEmissionSaved"),
            "saved_rate": snapshot.energy_analysis.get("savedRate"),
            "trend": _sanitized_points(snapshot.energy_trend),
            **_endpoint_attributes(snapshot),
        },
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    ),
    AnalyticsSensorDescription(
        key="user_action_count",
        icon="mdi:gesture-tap-button",
        value=lambda snapshot: _action_total(snapshot.user_actions.get("summary")),
        attributes=lambda snapshot: {
            "date_code": snapshot.day_code,
            "summary": snapshot.user_actions.get("summary"),
            "details": _sanitized_points(_list_value(snapshot.user_actions.get("details"))),
            "monthly": _sanitized_action_stats(snapshot.monthly_user_actions),
            "yearly": _sanitized_action_stats(snapshot.yearly_user_actions),
            **_endpoint_attributes(snapshot),
        },
    ),
)


class YeelightProAnalyticsSensor(
    EnglishEntityId,
    CoordinatorEntity[YeelightProAnalyticsCoordinator],
    SensorEntity,
):
    """Yeelight Pro 房屋级数据分析诊断传感器。"""

    entity_description: AnalyticsSensorDescription
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: YeelightProAnalyticsCoordinator,
        description: AnalyticsSensorDescription,
        *,
        localizer: Localizer,
    ) -> None:
        """初始化 analytics sensor。"""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = entity_unique_id(
            coordinator,
            "analytics",
            description.key,
        )
        self._attr_translation_key = f"analytics_{description.key}"
        self._attr_name = localizer.text(analytics_key(description.key))
        self._localizer = localizer
        self._english = localizer.english
        self._attr_icon = description.icon
        self._attr_device_class = description.device_class
        self._attr_native_unit_of_measurement = description.native_unit_of_measurement
        self._attr_state_class = description.state_class

    def english_object_id(self, domain: str) -> str | None:
        """Return the English object id this entity registers under the first time."""
        name = self._english.text(analytics_key(self.entity_description.key))
        return house_english_object_id(self.coordinator, name, english=self._english)

    @property
    def device_info(self) -> DeviceInfo:
        """返回关联的家庭设备信息。"""
        return house_device_info(self.coordinator, localizer=self._localizer)

    @property
    def available(self) -> bool:
        """Analytics 端点全失败时也保留诊断快照供用户定位原因。"""
        return self.coordinator.data is not None

    @property
    def native_value(self) -> Any:
        """返回聚合诊断值。"""
        snapshot = self.coordinator.data
        return self.entity_description.value(snapshot) if snapshot is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """返回趋势和明细，避免把每个趋势点展开成实体。"""
        snapshot = self.coordinator.data
        if snapshot is None:
            return {}
        return {
            key: sanitized
            for key, value in self.entity_description.attributes(snapshot).items()
            if (sanitized := _sanitize_attribute_value(value)) not in (None, [], {})
        }


async def async_setup_analytics_sensors(
    analytics_coordinator: YeelightProAnalyticsCoordinator | None,
    *,
    localizer: Localizer,
) -> list[YeelightProAnalyticsSensor]:
    """Build analytics sensors when cloud analytics is available."""
    if analytics_coordinator is None:
        return []
    return [
        YeelightProAnalyticsSensor(analytics_coordinator, description, localizer=localizer)
        for description in ANALYTICS_SENSOR_DESCRIPTIONS
    ]


def _sanitize_attribute_value(value: Any) -> Any:
    """Strip raw identifiers from analytics attributes recursively."""
    if isinstance(value, list):
        return [_sanitize_attribute_value(item) for item in value]
    if isinstance(value, dict):
        return {
            key: _sanitize_attribute_value(item)
            for key, item in value.items()
            if isinstance(key, str) and _is_safe_attribute_key(key)
        }
    return value


def _sanitized_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return analytics points without raw device/location identifiers."""
    return [
        {
            key: value
            for key, value in point.items()
            if _is_safe_attribute_key(key)
        }
        for point in points
    ]


def _list_value(value: Any) -> list[dict[str, Any]]:
    """Return a list of dicts for optional analytics details."""
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _sanitized_action_stats(value: Any) -> dict[str, Any]:
    """Return monthly/yearly user-action summaries and trends without identifiers."""
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    summary = _sanitize_attribute_value(value.get("summary"))
    if isinstance(summary, dict) and summary:
        result["summary"] = summary
    details = _sanitized_points(_list_value(value.get("details")))
    if details:
        result["details"] = details
    return result


def _endpoint_attributes(snapshot: AnalyticsSnapshot) -> dict[str, Any]:
    """Return common endpoint diagnostics for every analytics sensor."""
    return {
        "endpoint_count": snapshot.endpoint_count,
        "successful_endpoint_count": snapshot.successful_endpoint_count,
        "endpoint_errors": snapshot.endpoint_errors,
    }


def _list_count_or_none(
    snapshot: AnalyticsSnapshot,
    endpoint: str,
    values: list[dict[str, Any]],
) -> int | None:
    """Return a count only when the endpoint actually returned a list."""
    if endpoint in snapshot.endpoint_errors and not values:
        return None
    return len(values)


def _is_safe_attribute_key(key: str) -> bool:
    """Return false for raw identifiers that should not be exposed as attributes."""
    normalized = key.replace("_", "").lower()
    return not (
        normalized.endswith("id")
        or normalized.endswith("ids")
        or normalized in {
            "deviceid",
            "deviceids",
            "roomid",
            "roomids",
            "areaid",
            "areaids",
            "houseid",
            "houseids",
            "gatewayid",
            "gatewayids",
        }
    )


def _nested(data: dict[str, Any], *keys: str) -> Any:
    """Read a nested analytics value."""
    value: Any = data
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _number(value: Any) -> int | float | None:
    """Normalize Open API numeric strings for HA sensor states."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, int | float):
        return value
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def _action_total(summary: Any) -> int | None:
    """Sum documented user action counters from one summary object."""
    if not isinstance(summary, dict):
        return None
    total = 0
    for key in ("cNum", "ctNum", "lNum", "sceneNum", "pOnNum", "pOffNum"):
        value = _number(summary.get(key))
        if isinstance(value, int | float):
            total += int(value)
    return total
