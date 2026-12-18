"""Which catalog properties may become plain Home Assistant sensors."""

from __future__ import annotations

from dataclasses import replace

from custom_components.yeelight_pro.capabilities import iot_registry
from custom_components.yeelight_pro.capabilities.sensor_safety import (
    APP_INTERNAL_PROPS,
    MAIN_ENTITY_SENSOR_EXCLUDED_PROPS,
    safe_registry_sensor_property,
)
from custom_components.yeelight_pro.capabilities.platform_contract_data import (
    READ_ONLY_BOOL_BINARY_PROPS,
)

# Properties that carry keys, credentials, addresses or account state.
SENSITIVE_PROPS = frozenset({
    "deviceKey",
    "eip",
    "hr_login",
    "hrbk",
    "hrdm",
    "ip",
    "keys_visible",
    "ltk",
    "mac",
    "mei_did",
    "mei_info",
    "mei_login",
    "meibk",
    "mibk",
    "micd",
    "midk",
    "miid",
    "mimac",
    "mp_keys",
    "psk",
    "rmt",
    "ssid",
})

SAFE_SENSOR_PROPS = frozenset({
    "acd", "acdfltr", "acf", "acm", "ae", "ap", "bhm", "bl", "blp", "ch_num",
    "cpt", "cra", "curp", "do", "dver", "ebl", "esv", "esvf", "fa", "fm", "fv",
    "h", "hb_interval", "he", "height", "hk", "hrln", "iec", "level", "lf",
    "lsc", "lsot", "lsv", "luminance", "meiln", "mfl", "miln", "o", "ocp", "ot",
    "pf", "pl", "retrans", "support_rl", "sys_s", "t", "temp", "tra", "ttl",
    "tx_power", "ve", "vol",
})


def test_catalog_properties_safe_as_sensors() -> None:
    """Exactly these catalog properties pass every sensor safety gate."""
    safe = {
        spec.prop
        for spec in iot_registry().properties
        if safe_registry_sensor_property(spec.prop, spec)
    }

    assert safe == SAFE_SENSOR_PROPS


def test_sensitive_properties_never_become_sensors() -> None:
    """A readable scalar property is still refused when it carries secrets.

    Every other gate is opened for each catalog property, so only the
    sensitive-property rule can refuse it.
    """
    gated = APP_INTERNAL_PROPS | MAIN_ENTITY_SENSOR_EXCLUDED_PROPS | READ_ONLY_BOOL_BINARY_PROPS
    refused = {
        spec.prop
        for spec in iot_registry().properties
        if spec.prop not in gated
        and not safe_registry_sensor_property(
            spec.prop,
            replace(spec, access="read", category="application", data_type="string"),
        )
    }

    assert refused == SENSITIVE_PROPS
