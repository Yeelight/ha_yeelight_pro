"""Yeelight IoT property display-name contract tests."""

from __future__ import annotations

import json
from pathlib import Path

from custom_components.yeelight_pro.localization import property_key

from .iot_registry_csv_helpers import csv_rows

ZH_HANS_JSON = Path(__file__).resolve().parents[1] / "translations" / "zh-Hans.json"


def test_chinese_property_labels_match_iot_csv() -> None:
    """zh-Hans 属性名必须等于易来 CSV 描述裁剪后的展示文本."""
    common = json.loads(ZH_HANS_JSON.read_text(encoding="utf-8"))["common"]
    descriptions = _property_descriptions_by_prop()

    labels = {prop: common.get(property_key(prop)) for prop in descriptions}

    assert descriptions, "the CSVs list property descriptions"
    assert labels == {
        prop: _display_description(description)
        for prop, description in descriptions.items()
    }


def _property_descriptions_by_prop() -> dict[str, str]:
    descriptions: dict[str, str] = {}
    for name in ("基础组件_属性.csv", "基础信息_属性.csv"):
        for row in csv_rows(name):
            prop = (row.get("缩写") or row.get("属性名称") or "").strip()
            description = row.get("描述", "").strip()
            if prop and description:
                descriptions[prop] = description
    return descriptions


def _display_description(value: str) -> str:
    text = value.strip()
    for separator in ("（", "(", "，", ",", "；", ";", "：", ":"):
        text = text.split(separator, 1)[0].strip()
    return text or value
