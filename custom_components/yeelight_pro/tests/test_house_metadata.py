"""House helper device name and model in the system language."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from custom_components.yeelight_pro.config_flow_helpers import house_choices
from custom_components.yeelight_pro.const import (
    CONF_ACCOUNT_USERNAME,
    CONF_CLOUD_REGION,
    CONF_CONNECTION_MODE,
    CONF_HOUSE_NAME,
    CONF_PRIVATE_DOMAIN,
    CONNECTION_MODE_CLOUD,
    CONNECTION_MODE_PRIVATE,
)
from custom_components.yeelight_pro.entry_title import config_entry_title
from custom_components.yeelight_pro.house_metadata import (
    house_device_fields,
    house_name_from_choice,
)

from .localization_helpers import CHINESE_LOCALIZER, ENGLISH_LOCALIZER


def _coordinator(house_name: str | None, houses: list | None = None) -> SimpleNamespace:
    entry_data = {} if house_name is None else {CONF_HOUSE_NAME: house_name}
    return SimpleNamespace(house_id=12345, entry_data=entry_data, houses=houses or [])


@pytest.mark.parametrize(
    ("stored", "localizer", "expected_name"),
    [
        ("易来家庭", ENGLISH_LOCALIZER, "Yeelight home"),
        ("易来家庭", CHINESE_LOCALIZER, "易来家庭"),
        ("Yeelight home", CHINESE_LOCALIZER, "易来家庭"),
        ("", ENGLISH_LOCALIZER, "Yeelight home"),
        (None, CHINESE_LOCALIZER, "易来家庭"),
        ("绿地中央公园", ENGLISH_LOCALIZER, "绿地中央公园"),
        ("绿地中央公园", CHINESE_LOCALIZER, "绿地中央公园"),
    ],
)
def test_house_device_name_renders_the_stored_placeholder(
    stored: str | None,
    localizer,
    expected_name: str,
) -> None:
    """已存的占位家庭名按系统语言显示，用户起的名字原样显示。"""
    fields = house_device_fields(_coordinator(stored), localizer=localizer)

    assert fields["name"] == expected_name


@pytest.mark.parametrize(
    ("localizer", "expected_model"),
    [(ENGLISH_LOCALIZER, "Yeelight Pro home"), (CHINESE_LOCALIZER, "Yeelight Pro 家庭")],
    ids=["en", "zh-Hans"],
)
def test_house_device_model_follows_system_language(localizer, expected_model: str) -> None:
    """家庭辅助设备的型号行随系统语言。"""
    fields = house_device_fields(_coordinator("绿地中央公园"), localizer=localizer)

    assert fields["model"] == expected_model


def test_lan_house_node_name_wins_over_the_stored_placeholder() -> None:
    """LAN 拓扑里用户命名的整屋节点优先于已存的占位名。"""
    coordinator = _coordinator("易来家庭", houses=[{"id": 1, "name": "海景房"}])

    assert house_device_fields(coordinator, localizer=ENGLISH_LOCALIZER)["name"] == "海景房"


def test_unnamed_house_choices_use_the_english_placeholder() -> None:
    """英文系统下，未命名家庭的选择项使用英文占位名。"""
    choices = house_choices(
        [{"id": 1, "name": ""}, {"id": 2}, {"id": 3, "name": "Beach house"}],
        localizer=ENGLISH_LOCALIZER,
    )

    assert choices == {3: "Beach house", 1: "Yeelight home", 2: "Yeelight home 2"}
    assert house_name_from_choice(choices, 1, localizer=ENGLISH_LOCALIZER) == "Yeelight home"
    assert house_name_from_choice({}, 9, localizer=ENGLISH_LOCALIZER) == "Yeelight home"


def test_new_entry_title_uses_the_rendered_placeholder() -> None:
    """新建条目的标题使用当时系统语言的占位家庭名。"""
    house_name = house_name_from_choice({}, 1, localizer=ENGLISH_LOCALIZER)

    title = config_entry_title({
        CONF_CONNECTION_MODE: CONNECTION_MODE_CLOUD,
        CONF_ACCOUNT_USERNAME: "user-1",
        CONF_CLOUD_REGION: "cn",
        CONF_HOUSE_NAME: house_name,
    })

    assert title == "Yeelight Pro Cloud (user-1 · CN · Yeelight home)"


def test_existing_entry_title_keeps_the_stored_chinese_placeholder() -> None:
    """已有条目里存的易来家庭保持在标题里，不随系统语言改写。"""
    title = config_entry_title({
        CONF_CONNECTION_MODE: CONNECTION_MODE_PRIVATE,
        CONF_PRIVATE_DOMAIN: "https://10.0.0.10:8080",
        CONF_HOUSE_NAME: "易来家庭",
    })

    assert title == "Yeelight Pro Private (https://10.0.0.10:8080 · 易来家庭)"
