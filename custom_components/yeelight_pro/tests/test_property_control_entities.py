"""HA entity behavior for schema-backed writable property controls."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from custom_components.yeelight_pro.number import YeelightProDeviceNumber
from custom_components.yeelight_pro.device_select import YeelightProDeviceSelect
from custom_components.yeelight_pro.switch import YeelightProSwitch

from .localization_helpers import ENGLISH_LOCALIZER
from .test_property_control_projection import _property_control_payload
from .test_property_control_registry_extensions import _payload_with_props


def _official_two_key_property_control_payload() -> dict:
    """Build a payload whose channel layout comes from official product evidence."""
    payload = _property_control_payload()
    payload["pid"] = 854018
    payload["ha_device_instance"]["extensions"] = {
        "component_state_keys": {
            "switch_1": {
                "li": "1-li",
                "rd": "1-rd",
                "rg": "1-rg",
                "tra": "1-tra",
            }
        }
    }
    component = payload["ha_device_instance"]["components"][0]
    schema_component = payload["ha_product_model"]["components"][0]
    component["component_id"] = "switch_1"
    component["name"] = "无线开关通道"
    component["desc"] = "无线开关通道"
    component["category"] = "relay_switch"
    schema_component["component_id"] = "switch_1"
    schema_component["name"] = "无线开关通道"
    schema_component["desc"] = "无线开关通道"
    schema_component["category"] = "relay_switch"
    return payload


def test_device_number_name_excludes_device_name(mock_coordinator) -> None:
    """number 实体名只含通道和属性名, 设备名由 HA 前缀一次."""
    payload = _official_two_key_property_control_payload()
    mock_coordinator.get_device.return_value = payload

    number = YeelightProDeviceNumber(
        mock_coordinator,
        "curtain-1",
        component_id="switch_1_rg_number",
    )

    assert number.name == "左键 旋转档位"


def test_device_number_uses_safe_range_when_projection_is_missing(
    mock_coordinator,
) -> None:
    """历史 number 实体失去投影时仍不能向 HA 暴露 None 范围."""
    mock_coordinator.get_device.return_value = None

    number = YeelightProDeviceNumber(
        mock_coordinator,
        "missing-device",
        component_id="other_mppm_number",
    )

    assert number.available is False
    assert number.native_min_value == 0
    assert number.native_max_value == 100


def test_device_select_name_excludes_device_name(mock_coordinator) -> None:
    """select 实体名只含通道和属性名, 设备名由 HA 前缀一次."""
    payload = _official_two_key_property_control_payload()
    mock_coordinator.get_device.return_value = payload

    select = YeelightProDeviceSelect(
        mock_coordinator,
        "curtain-1",
        component_id="switch_1_rd_select",
    )

    assert select.name == "左键 电机方向"


@pytest.mark.asyncio
async def test_device_number_write_sends_indexed_control_key(mock_coordinator) -> None:
    """设备级 number 写入应下发 schema control key."""
    mock_coordinator.get_device.return_value = _official_two_key_property_control_payload()
    mock_coordinator.async_control_device = AsyncMock()
    number = YeelightProDeviceNumber(
        mock_coordinator,
        12345,
        component_id="switch_1_rg_number",
    )

    assert number.name == "左键 旋转档位"
    assert number.native_value == 4
    assert number.entity_category == EntityCategory.CONFIG

    await number.async_set_native_value(90)

    mock_coordinator.async_control_device.assert_awaited_once_with(
        12345,
        {"1-rg": 90},
    )


@pytest.mark.asyncio
async def test_device_select_write_sends_raw_option_code(mock_coordinator) -> None:
    """设备级 select 选择标签后应下发对应 raw code."""
    mock_coordinator.get_device.return_value = _official_two_key_property_control_payload()
    mock_coordinator.async_control_device = AsyncMock()
    select = YeelightProDeviceSelect(
        mock_coordinator,
        12345,
        component_id="switch_1_rd_select",
    )

    assert select.options == ["0", "1"]
    assert select.current_option == "0"
    assert select.translation_key == "property_rd"
    assert select.entity_category == EntityCategory.CONFIG

    await select.async_select_option("1")

    mock_coordinator.async_control_device.assert_awaited_once_with(
        12345,
        {"1-rd": "1"},
    )


@pytest.mark.asyncio
async def test_power_on_behavior_select_stores_catalog_codes(mock_coordinator) -> None:
    """A catalogued select stores its codes, so HA shows them in each user's language."""
    mock_coordinator.get_device.return_value = _payload_with_props(
        state={"bp": "2"},
        props=("bp",),
    )
    select = YeelightProDeviceSelect(
        mock_coordinator,
        12345,
        component_id="component_1_bp_select",
    )

    assert select.options == ["0", "1", "2"]
    assert select.current_option == "2"
    assert select.translation_key == "property_bp"

    await select.async_select_option("1")

    mock_coordinator.async_control_device.assert_awaited_once_with(
        12345,
        {"1-bp": "1"},
    )


def _fan_level_payload_with_cloud_only_code() -> dict:
    """Build a fan-level select whose cloud list adds code 5, which has no translation."""
    payload = _payload_with_props(
        category="temp_control",
        state={"fa": "5"},
        props=("fa",),
    )
    fa_prop = payload["ha_product_model"]["components"][0]["properties"][0]
    fa_prop["property_type"] = "enum"
    fa_prop["value_list"] = [
        {"code": "0", "desc": "关闭"},
        {"code": "1", "desc": "低档"},
        {"code": "5", "desc": "强力"},
    ]
    return payload


@pytest.mark.asyncio
async def test_untranslated_cloud_code_stores_yeelight_label_on_chinese_systems(
    mock_coordinator,
) -> None:
    """A code with no translation keeps Yeelight's Chinese label as the option."""
    mock_coordinator.get_device.return_value = _fan_level_payload_with_cloud_only_code()
    select = YeelightProDeviceSelect(
        mock_coordinator,
        12345,
        component_id="component_1_fa_select",
    )

    assert select.options == ["0", "1", "强力"]
    assert select.current_option == "强力"

    await select.async_select_option("强力")

    mock_coordinator.async_control_device.assert_awaited_once_with(
        12345,
        {"1-fa": "5"},
    )


@pytest.mark.asyncio
async def test_untranslated_cloud_code_stores_english_label_on_english_systems(
    mock_coordinator,
) -> None:
    """Other system languages build an English label from the code instead."""
    mock_coordinator.localizer = ENGLISH_LOCALIZER
    mock_coordinator.get_device.return_value = _fan_level_payload_with_cloud_only_code()
    select = YeelightProDeviceSelect(
        mock_coordinator,
        12345,
        component_id="component_1_fa_select",
    )

    assert select.options == ["0", "1", "Option 5"]
    assert select.current_option == "Option 5"

    await select.async_select_option("Option 5")

    mock_coordinator.async_control_device.assert_awaited_once_with(
        12345,
        {"1-fa": "5"},
    )


def test_select_without_catalogued_choices_uses_the_shared_translation_key(
    mock_coordinator,
) -> None:
    """A select the catalog lists no choices for still translates its empty state."""
    payload = _payload_with_props(state={"st": "1"}, props=("st",))
    st_prop = payload["ha_product_model"]["components"][0]["properties"][0]
    st_prop["value_list"] = [{"code": "1"}, {"code": "2", "desc": "定时"}]
    mock_coordinator.get_device.return_value = payload

    select = YeelightProDeviceSelect(
        mock_coordinator,
        12345,
        component_id="component_1_st_select",
    )

    assert select.options == ["选项 1", "定时"]
    assert select.translation_key == "device_property"


@pytest.mark.asyncio
async def test_device_select_without_choices_stores_the_empty_state_code(
    mock_coordinator,
) -> None:
    """A select that lost its choices stores a code and refuses to select it."""
    mock_coordinator.get_device.return_value = _official_two_key_property_control_payload()
    select = YeelightProDeviceSelect(
        mock_coordinator,
        12345,
        component_id="switch_1_rd_select",
    )
    mock_coordinator.get_device.return_value = None

    assert select.options == ["no_options_available"]
    assert select.current_option is None
    with pytest.raises(HomeAssistantError) as exc_info:
        await select.async_select_option("no_options_available")

    assert exc_info.value.translation_domain == "yeelight_pro"
    assert exc_info.value.translation_key == "select_no_options"
    mock_coordinator.async_control_device.assert_not_awaited()


@pytest.mark.asyncio
async def test_device_switch_write_sends_int_values_for_indicator_switch(
    mock_coordinator,
) -> None:
    """int 型开关语义配置项应按 Yeelight 原始 1/0 写入."""
    payload = _official_two_key_property_control_payload()
    mock_coordinator.get_device.return_value = payload
    mock_coordinator.async_control_device = AsyncMock()
    switch = YeelightProSwitch(
        mock_coordinator,
        12345,
        component_id="switch_1_li_switch",
    )

    assert switch.name == "左键 指示灯"
    assert switch.is_on is True
    assert switch.entity_category == EntityCategory.CONFIG

    await switch.async_turn_off()
    await switch.async_turn_on()

    assert mock_coordinator.async_control_device.await_args_list == [
        ((12345, {"1-li": 0}),),
        ((12345, {"1-li": 1}),),
    ]


@pytest.mark.asyncio
async def test_scaled_number_openapi_range_and_write_roundtrip(mock_coordinator) -> None:
    """带 scale 的可写数值属性应保持 valueRange 浮点精度并在写回时精确逆向乘回."""
    from custom_components.yeelight_pro.adapters.device import scaled_runtime_value
    from custom_components.yeelight_pro.converter.openapi_properties import (
        openapi_property_model,
        openapi_value_range,
    )

    vr = openapi_value_range(
        {"min": 165, "max": 305, "step": 5},
        zoom=1,
        scale=10,
    )
    assert vr is not None
    assert vr.min == 16.5
    assert vr.max == 30.5
    assert vr.step == 0.5

    prop_model = openapi_property_model(
        "rg",
        {
            "propId": "rg",
            "desc": "旋转档位",
            "format": "uint16",
            "access": 7,
            "zoom": 1,
            "scale": 100,
            "valueRange": {"min": 10, "max": 1000, "step": 5},
        },
        category="switch",
        build_property=lambda _p, _c: None,
        string_value=lambda v: str(v).strip() if v not in (None, '') else None,
    )
    assert prop_model is not None
    assert prop_model.value_range is not None
    assert prop_model.value_range.min == 0.1
    assert prop_model.value_range.max == 10.0
    assert prop_model.value_range.step == 0.05

    # Read path scales raw 29 -> 0.29
    assert scaled_runtime_value(29, prop_model) == 0.29

    device_payload = {
        "id": 12345,
        "device_id": 12345,
        "name": "旋钮开关",
        "category": "switch",
        "type": "switch",
        "online": True,
        "params": {"1-rg": 29},
        "ha_product_model": {
            "pid": 9001,
            "name": "Scaled Knob",
            "category": "switch",
            "components": [
                {
                    "component_id": "switch_1",
                    "name": "左键",
                    "category": "switch",
                    "properties": [__import__("dataclasses").asdict(prop_model)],
                }
            ],
        },
        "ha_device_instance": {
            "device_id": "12345",
            "name": "旋钮开关",
            "pid": 9001,
            "category": "switch",
            "online": True,
            "components": [
                {
                    "component_id": "switch_1",
                    "name": "左键",
                    "category": "switch",
                    "available": True,
                    "state": {"rg": scaled_runtime_value(29, prop_model)},
                }
            ],
        },
    }
    mock_coordinator.get_device.return_value = device_payload
    mock_coordinator.async_control_device = AsyncMock()
    number = YeelightProDeviceNumber(
        mock_coordinator,
        12345,
        component_id="switch_1_rg_number",
    )

    assert number.native_min_value == 0.1
    assert number.native_max_value == 10.0
    assert number.native_step == 0.05
    assert number.native_value == 0.29

    # 0.29 * 100 in float is 28.999999999999996; must round cleanly to int 29
    await number.async_set_native_value(0.29)
    mock_coordinator.async_control_device.assert_awaited_once_with(
        12345,
        {"1-rg": 29},
    )
