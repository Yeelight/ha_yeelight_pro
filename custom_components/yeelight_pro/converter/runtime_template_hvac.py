"""运行时温控与安全类属性模板。"""

from __future__ import annotations

from typing import Any, Final

RUNTIME_HVAC_TEMPLATES: Final[dict[str, dict[str, dict[str, Any]]]] = {
    "fresh_air": {
        "vmcp": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "vmcf": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
            "value_range": (1, 100, 1),
        },
    },
    "climate": {
        "acm": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "actt": {
            "kind": "control",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_write",
        },
        "acct": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_only",
        },
        "acf": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "aco": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
    },
    "temp_control": {
        "p": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "acp": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "aco": {
            "kind": "state",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_only",
        },
        "acm": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "actt": {
            "kind": "control",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_write",
        },
        "acct": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_only",
        },
        "acf": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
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
        "tgt": {
            "kind": "control",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_write",
            "value_range": (0, 50, 1),
        },
        "rfhp": {
            "kind": "control",
            "property_type": "apply",
            "format": "boolean",
            "access": "read_write",
        },
        "rfhct": {
            "kind": "state",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_only",
        },
        "rfhtt": {
            "kind": "control",
            "property_type": "apply",
            "format": "float",
            "unit": "°C",
            "access": "read_write",
        },
        "bhm": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "do": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint16",
            "unit": "min",
            "access": "read_write",
            "value_range": (1, 120, 1),
        },
        "ve": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "fa": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "he": {
            "kind": "control",
            "property_type": "apply",
            "format": "uint8",
            "access": "read_write",
        },
        "sa": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
            "value_range": (60, 120, 1),
        },
        "ss": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
        "rst": {
            "kind": "config",
            "property_type": "config",
            "format": "uint8",
            "access": "read_write",
        },
    },
}
