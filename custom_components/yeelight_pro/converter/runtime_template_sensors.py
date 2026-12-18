"""运行时传感类属性模板。"""

from __future__ import annotations

from typing import Any, Final

RUNTIME_SENSOR_TEMPLATES: Final[dict[str, dict[str, dict[str, Any]]]] = {
    "binary_sensor": {
        "mv": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "dc": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "alm": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
    },
    "contact_sensor": {
        "dc": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "alm": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "bl": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_only",
            "value_range": (0, 100, 1),
        },
    },
    "human_sensor": {
        "mv": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "alm": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "luminance": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "lx",
            "access": "read_only",
        },
        "bl": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_only",
            "value_range": (0, 100, 1),
        },
        "blp": {
            "kind": "config",
            "property_type": "config",
            "format": "boolean",
            "access": "read_write",
        },
        "li": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
    },
    "light_sensor": {
        "luminance": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "lx",
            "access": "read_only",
        },
        "level": {
            "kind": "state",
            "property_type": "apply",
            "format": "int",
            "access": "read_only",
        },
        "bl": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_only",
            "value_range": (0, 100, 1),
        },
        "blp": {
            "kind": "config",
            "property_type": "config",
            "format": "boolean",
            "access": "read_write",
        },
        "li": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
    },
    "sensor": {
        "t": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_only",
        },
        "h": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "%",
            "access": "read_only",
        },
        "luminance": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "lx",
            "access": "read_only",
        },
        "level": {
            "kind": "state",
            "property_type": "apply",
            "format": "int",
            "access": "read_only",
        },
    },
    "other": {
        "t": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_only",
        },
        "h": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "%",
            "access": "read_only",
        },
        "temp": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_only",
        },
        "luminance": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "lx",
            "access": "read_only",
        },
        "curp": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "W",
            "access": "read_only",
        },
        "iec": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "Wh",
            "access": "read_only",
        },
        "bl": {
            "kind": "state",
            "property_type": "apply",
            "format": "uint8",
            "unit": "%",
            "access": "read_only",
            "value_range": (0, 100, 1),
        },
    },
}
