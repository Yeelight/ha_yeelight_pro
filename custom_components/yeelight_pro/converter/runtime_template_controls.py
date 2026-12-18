"""运行时控制类属性模板。"""

from __future__ import annotations

from typing import Any, Final

from .runtime_template_constants import (
    DEFAULT_BRIGHTNESS_RANGE,
    DEFAULT_COLOR_TEMP_RANGE_KELVIN,
)

RUNTIME_CONTROL_TEMPLATES: Final[dict[str, dict[str, dict[str, Any]]]] = {
    "light": {
        "p": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "sp": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "l": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_write",
            "value_range": DEFAULT_BRIGHTNESS_RANGE,
        },
        "ct": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint16",
            "unit": "kelvin",
            "access": "read_write",
            "value_range": DEFAULT_COLOR_TEMP_RANGE_KELVIN,
        },
        "c": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint32",
            "access": "read_write",
        },
        "m": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_only",
        },
    },
    "switch": {
        "p": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "sp": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
    },
    "relay_switch": {
        "p": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "sp": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "l": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_write",
            "value_range": DEFAULT_BRIGHTNESS_RANGE,
        },
        "slisaon": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
        "slisaon_rdy": {
            "kind": "state",
            "property_type": "config",
            "format": "boolean",
            "access": "read_only",
        },
        "run_speed": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
            "value_range": DEFAULT_BRIGHTNESS_RANGE,
        },
        "run_speed_rdy": {
            "kind": "state",
            "property_type": "config",
            "format": "boolean",
            "access": "read_only",
        },
        "li": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
    },
    "cover": {
        "cp": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_only",
        },
        "tp": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_write",
        },
    },
    "curtain": {
        "cp": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_only",
        },
        "tp": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_write",
            "value_range": (0, 100, 1),
        },
        "rd": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
        "li": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
    },
}
