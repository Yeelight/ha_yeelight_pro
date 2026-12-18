"""Shared helpers for config-flow tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.yeelight_pro.config_flow import YeelightProConfigFlow
from custom_components.yeelight_pro.const import CONNECTION_MODE_CLOUD
from custom_components.yeelight_pro.localization import Localizer

from .localization_helpers import CHINESE_LOCALIZER

FLOW_LOCALIZER_MODULES = (
    "custom_components.yeelight_pro.config_flow",
    "custom_components.yeelight_pro.config_flow_helpers",
    "custom_components.yeelight_pro.config_flow_device_picker",
)


def use_flow_localizer(monkeypatch: pytest.MonkeyPatch, localizer: Localizer) -> None:
    """Make config flows load ``localizer`` without Home Assistant translations."""
    for module in FLOW_LOCALIZER_MODULES:
        monkeypatch.setattr(
            f"{module}.async_load_localizer",
            AsyncMock(return_value=localizer),
        )


@pytest.fixture
def config_flow(monkeypatch: pytest.MonkeyPatch) -> YeelightProConfigFlow:
    """创建配置流程实例."""
    use_flow_localizer(monkeypatch, CHINESE_LOCALIZER)
    return YeelightProConfigFlow()


def prepare_cloud_flow(config_flow: YeelightProConfigFlow) -> None:
    """填充进入家庭选择步骤前所需的云端状态."""
    config_flow._connection_mode = CONNECTION_MODE_CLOUD
    config_flow._domain = "api.yeelight.com"
    config_flow._access_token = "test_token"
    config_flow.hass = MagicMock()
