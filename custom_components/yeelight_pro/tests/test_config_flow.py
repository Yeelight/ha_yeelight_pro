"""配置流程测试."""

import pytest

from homeassistant.data_entry_flow import FlowResultType

import re

from custom_components.yeelight_pro.config_flow_device_picker import device_choices
from custom_components.yeelight_pro.config_flow_helpers import house_choices
from custom_components.yeelight_pro.config_flow_helpers import (
    cloud_auth_method_schema,
    cloud_region_schema,
    lan_config_schema,
    user_schema,
)
from custom_components.yeelight_pro.const import (
    CLOUD_AUTH_METHOD_ACCESS_TOKEN,
    CLOUD_AUTH_METHOD_SCAN_LOGIN,
    CLOUD_REGIONS,
    CONF_CLOUD_REGION,
    CONNECTION_MODE_CLOUD,
    CONNECTION_MODE_LAN,
    CONNECTION_MODE_PRIVATE,
    CONF_CONNECTION_MODE,
    CONF_LAN_GATEWAY_PRODUCT_ID,
    DEFAULT_CLOUD_REGION,
    LAN_GATEWAY_PRODUCT_ID_GATEWAY,
    LAN_GATEWAY_PRODUCT_ID_WIFI_PANEL,
)

from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER

_CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")


def test_house_choices_normalize_cloud_api_variants() -> None:
    """家庭选择项兼容开放平台字段别名，并跳过无 ID 数据."""
    choices = house_choices([
        {"houseId": "house-b", "houseName": ""},
        {"house_id": "house-a", "house_name": "Alpha"},
        {"id": 3, "name": "Beta"},
        {"name": "Missing ID"},
    ], localizer=CHINESE_LOCALIZER)

    assert choices == {
        "house-a": "Alpha",
        3: "Beta",
        "house-b": "易来家庭",
    }


def test_device_picker_labels_on_english_show_only_user_text_in_chinese() -> None:
    """英文系统下设备选择项只有用户起的设备名和房间名可以是中文。"""
    rows = [
        {
            "id": "gw",
            "name": "主网关",
            "category": "gateway",
            "pid": 14336,
            "productName": "S20蓝牙Mesh网关（增强版）",
            "roomName": "客厅",
        },
        {"id": "sw", "name": "三键开关", "category": "relay_switch", "pid": 854019},
        {"id": "door", "name": "门磁", "category": "contact_sensor", "roomName": "玄关"},
        {"id": "lamp", "name": "台灯", "productName": "Yeelight Pro Desk Lamp"},
    ]

    labels = {
        choice.device_id: choice.label
        for choice in device_choices(rows, localizer=ENGLISH_LOCALIZER)
    }

    assert labels == {
        "gw": "主网关 (Gateway (product 14336) / 客厅)",
        "sw": "三键开关 (Relay switch (product 854019))",
        "door": "门磁 (Door sensor / 玄关)",
        "lamp": "台灯 (Yeelight Pro Desk Lamp)",
    }
    user_text = ("主网关", "客厅", "三键开关", "门磁", "玄关", "台灯")
    for label in labels.values():
        for text in user_text:
            label = label.replace(text, "")
        assert not _CJK.search(label), label


def test_cloud_auth_method_schema_uses_localized_labels() -> None:
    """认证方式选择项应使用 HA selector 翻译合同."""
    schema = cloud_auth_method_schema()
    field = next(iter(schema.schema))
    auth_selector = schema.schema[field]

    assert auth_selector.config["translation_key"] == "cloud_auth_method"
    assert auth_selector.config["options"] == [
        CLOUD_AUTH_METHOD_SCAN_LOGIN,
        CLOUD_AUTH_METHOD_ACCESS_TOKEN,
    ]


def test_cloud_region_schema_uses_localized_region_selector() -> None:
    """云端区域选择项应使用 HA selector 翻译合同."""
    schema = cloud_region_schema()
    field = next(iter(schema.schema))
    region_selector = schema.schema[field]

    assert field.schema == CONF_CLOUD_REGION
    assert field.default() == DEFAULT_CLOUD_REGION
    assert region_selector.config["translation_key"] == "cloud_region"
    assert region_selector.config["options"] == CLOUD_REGIONS


def test_user_schema_uses_localized_connection_mode_selector() -> None:
    """连接模式选择项应使用 HA selector 翻译合同."""
    schema = user_schema()
    field = next(iter(schema.schema))
    mode_selector = schema.schema[field]

    assert mode_selector.config["translation_key"] == "connection_mode"
    assert mode_selector.config["options"] == [
        CONNECTION_MODE_CLOUD,
        CONNECTION_MODE_PRIVATE,
        CONNECTION_MODE_LAN,
    ]


def test_lan_manual_schema_uses_localized_gateway_product_selector() -> None:
    """手动 LAN 配置应允许用户选择普通网关或 WiFi 全面屏方法族。"""
    schema = lan_config_schema()
    fields = {field.schema: (field, value) for field, value in schema.schema.items()}
    field, product_selector = fields[CONF_LAN_GATEWAY_PRODUCT_ID]

    assert field.default() == str(LAN_GATEWAY_PRODUCT_ID_GATEWAY)
    assert product_selector.config["translation_key"] == "lan_gateway_product_id"
    assert product_selector.config["options"] == [
        str(LAN_GATEWAY_PRODUCT_ID_GATEWAY),
        str(LAN_GATEWAY_PRODUCT_ID_WIFI_PANEL),
    ]


def test_lan_discovered_schema_uses_localized_manual_option() -> None:
    """LAN 自动发现表单的手动输入选项必须走 translation_key，不得硬编码中文."""
    from custom_components.yeelight_pro.config_flow_helpers import lan_discovered_schema
    from custom_components.yeelight_pro.const import CONF_LAN_GATEWAY_IP

    schema = lan_discovered_schema([("192.168.1.10", 65443, "Gateway (192.168.1.10)")])
    fields = {field.schema: value for field, value in schema.schema.items()}
    gateway_selector = fields[CONF_LAN_GATEWAY_IP]
    assert gateway_selector.config["translation_key"] == "lan_discovered_gateway"
    options = gateway_selector.config["options"]
    manual_option = next(item for item in options if item["value"] == "manual")
    assert manual_option["label"] == "manual"
    discovered_option = next(item for item in options if item["value"] == "192.168.1.10")
    assert discovered_option["label"] == "Gateway (192.168.1.10)"
    assert schema({CONF_LAN_GATEWAY_IP: "manual"}) == {CONF_LAN_GATEWAY_IP: "manual"}
    assert schema({CONF_LAN_GATEWAY_IP: "192.168.1.10"}) == {CONF_LAN_GATEWAY_IP: "192.168.1.10"}


class TestConfigFlow:
    """配置流程测试."""

    def test_init(self, config_flow):
        """测试初始化."""
        assert config_flow.VERSION == 1
        assert config_flow._connection_mode is None
        assert config_flow._cloud_auth_method == CLOUD_AUTH_METHOD_SCAN_LOGIN

    @pytest.mark.asyncio
    async def test_user_step_shows_form(self, config_flow):
        """测试用户步骤显示表单."""
        result = await config_flow.async_step_user()
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "user"

    @pytest.mark.asyncio
    async def test_user_step_cloud_mode(self, config_flow):
        """测试选择云端模式."""
        result = await config_flow.async_step_user(
            {CONF_CONNECTION_MODE: CONNECTION_MODE_CLOUD}
        )
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "cloud_region"
        assert config_flow._connection_mode == CONNECTION_MODE_CLOUD

    @pytest.mark.asyncio
    async def test_user_step_private_mode(self, config_flow):
        """测试选择私有模式."""
        result = await config_flow.async_step_user(
            {CONF_CONNECTION_MODE: CONNECTION_MODE_PRIVATE}
        )
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "private_config"
        assert config_flow._connection_mode == CONNECTION_MODE_PRIVATE
