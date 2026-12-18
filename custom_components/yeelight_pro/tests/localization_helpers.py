"""Integration localizers for tests without a running Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from custom_components.yeelight_pro.device_display import render_model
from custom_components.yeelight_pro.localization import ENGLISH, SIMPLIFIED_CHINESE
from scripts.shipped_localizer import shipped_localizer

ENGLISH_LOCALIZER = shipped_localizer(ENGLISH)
CHINESE_LOCALIZER = shipped_localizer(SIMPLIFIED_CHINESE)


def chinese_model(device_info: Mapping[str, Any]) -> str | None:
    """Return the model line a payload's device_info shows on zh-Hans systems."""
    return render_model(device_info.get("model"), device_info, localizer=CHINESE_LOCALIZER)
