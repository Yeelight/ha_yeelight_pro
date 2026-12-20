"""Projected device classes reach Home Assistant on the sensor entities.

The projector names a device class as a plain string. The entity must hand
Home Assistant the matching enum, or the sensor loses its unit conversion,
icon and battery grouping without any error.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass

from custom_components.yeelight_pro.binary_sensor import _iter_binary_sensor_entities
from custom_components.yeelight_pro.core.device_payload import DevicePayloadBuilder
from custom_components.yeelight_pro.core.lan_topology_payload import (
    build_lan_topology_payloads,
)
from custom_components.yeelight_pro.projector.binary_sensor import (
    BINARY_SENSOR_SPECS,
)
from custom_components.yeelight_pro.projector.sensor_metadata import (
    REGISTRY_SENSOR_PROPS,
    registry_sensor_spec,
)
from custom_components.yeelight_pro.sensor import _iter_sensor_entities

from .localization_helpers import CHINESE_LOCALIZER
from .openapi_subdevice_helpers import build_openapi_device, openapi_prop
from .projection_helpers import projection_payload

_SCENE_PANEL_PID = 8391427


def _coordinator(devices: dict[Any, dict[str, Any]]) -> MagicMock:
    coordinator = MagicMock()
    coordinator.data = devices
    coordinator.localizer = CHINESE_LOCALIZER
    coordinator.hide_unknown_entities = False
    coordinator.get_device.side_effect = devices.get
    return coordinator


def _sensor_device_classes(device: dict[str, Any]) -> dict[str, Any]:
    coordinator = _coordinator({device["device_id"]: device})
    return {
        entity._component_id: entity.device_class
        for entity in _iter_sensor_entities(coordinator)
    }


def _projected_sensor_device_classes() -> dict[str, str]:
    """Return one property per device class the sensor projector can emit."""
    by_class: dict[str, str] = {}
    for prop in sorted(REGISTRY_SENSOR_PROPS):
        spec = registry_sensor_spec(prop, localizer=CHINESE_LOCALIZER)
        if spec is not None and spec.device_class is not None:
            by_class.setdefault(spec.device_class, prop)
    return by_class


@pytest.mark.parametrize(
    ("device_class", "prop"),
    sorted(_projected_sensor_device_classes().items()),
)
def test_every_projected_sensor_device_class_reaches_the_entity(
    device_class: str, prop: str
) -> None:
    """No projected sensor device class may silently become ``None``."""
    device = projection_payload(
        device_id="sensor-1",
        category="other",
        component_id="probe",
        state={prop: 1},
    )
    spec = registry_sensor_spec(prop, localizer=CHINESE_LOCALIZER)
    assert spec is not None

    assert _sensor_device_classes(device)[spec.component_id] == SensorDeviceClass(
        device_class
    )


def test_projected_sensor_device_classes_include_battery() -> None:
    """Guard the parametrised contract above against an empty registry."""
    assert "battery" in _projected_sensor_device_classes()


@pytest.mark.parametrize(
    ("prop", "spec"),
    sorted(
        (prop, spec)
        for prop, spec in BINARY_SENSOR_SPECS.items()
        if spec["device_class"] is not None
    ),
)
def test_every_projected_binary_sensor_device_class_reaches_the_entity(
    prop: str, spec: dict[str, Any]
) -> None:
    """No projected binary sensor device class may silently become ``None``."""
    device = projection_payload(
        device_id="binary-1",
        category="other",
        component_id="probe",
        state={prop: False},
    )
    coordinator = _coordinator({device["device_id"]: device})
    classes = {
        entity._component_id: entity.device_class
        for entity in _iter_binary_sensor_entities(coordinator)
    }

    assert classes[spec["component_id"]] == BinarySensorDeviceClass(
        spec["device_class"]
    )


def test_lan_scene_panel_battery_sensor_is_a_battery() -> None:
    """A LAN-topology E-Series scene panel's battery sensor is a battery."""
    devices = build_lan_topology_payloads(
        [
            {
                "id": 2001,
                "nt": 2,
                "type": 128,
                "n": "面板",
                "ch_num": 6,
                "pid": _SCENE_PANEL_PID,
            },
        ],
        builder=DevicePayloadBuilder(localizer=CHINESE_LOCALIZER),
        apply_runtime_overrides=lambda payload: payload,
    ).devices

    classes = {
        entity._component_id: entity.device_class
        for entity in _iter_sensor_entities(_coordinator(devices))
    }

    assert classes["battery"] == SensorDeviceClass.BATTERY


def test_cloud_scene_panel_battery_sensor_is_a_battery() -> None:
    """A cloud OpenAPI scene panel's battery sensor is a battery."""
    device = build_openapi_device(
        {
            "id": 9101,
            "name": "情景面板",
            "pid": _SCENE_PANEL_PID,
            "category": "scene_panel",
            "subDeviceList": [
                {
                    "index": 1,
                    "name": "battery",
                    "category": "battery",
                    "properties": [
                        openapi_prop("bl", 60, "电量", "uint8", unit="%"),
                    ],
                }
            ],
        }
    )

    assert _sensor_device_classes(device)["battery"] == SensorDeviceClass.BATTERY
