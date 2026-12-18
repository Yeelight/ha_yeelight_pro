"""Integration text follows the Home Assistant system language."""

from __future__ import annotations

import pytest

from homeassistant.core import HomeAssistant

from custom_components.yeelight_pro.localization import (
    ENGLISH,
    SIMPLIFIED_CHINESE,
    async_load_localizer,
    english_label,
    option_key,
    translation_key,
)

from scripts.shipped_localizer import shipped_localizer


@pytest.mark.parametrize(
    ("system_language", "expected_language", "expected_text"),
    [
        ("zh-Hans", SIMPLIFIED_CHINESE, "按键 2"),
        ("en", ENGLISH, "Button 2"),
        ("de", ENGLISH, "Button 2"),
        ("zh-Hant", ENGLISH, "Button 2"),
    ],
)
async def test_loads_common_text_in_the_system_language(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    system_language: str,
    expected_language: str,
    expected_text: str,
) -> None:
    """Only zh-Hans selects Chinese; every other language falls back to English."""
    hass.config.language = system_language

    localizer = await async_load_localizer(hass)

    assert localizer.language == expected_language
    assert localizer.text("channel_button", index=2) == expected_text


async def test_snapshot_ignores_later_system_language_changes(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """The snapshot keeps its language until the entry reloads."""
    hass.config.language = "en"
    localizer = await async_load_localizer(hass)

    hass.config.language = "zh-Hans"

    assert localizer.text("channel_button", index=1) == "Button 1"


async def test_snapshot_holds_both_languages(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Callers can read the other language from the same snapshot."""
    hass.config.language = "en"
    localizer = await async_load_localizer(hass)

    chinese = localizer.in_language(SIMPLIFIED_CHINESE)

    assert chinese.language == SIMPLIFIED_CHINESE
    assert chinese.text("channel_button", index=3) == "按键 3"
    assert chinese.in_language(ENGLISH).text("channel_button", index=3) == "Button 3"


@pytest.mark.parametrize(
    ("system_language", "expected"),
    [("en", ["Forward", "Reverse"]), ("zh-Hans", ["正向", "反向"])],
)
async def test_loads_catalogued_option_names(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    system_language: str,
    expected: list[str],
) -> None:
    """The snapshot also holds the option names of catalogued selects."""
    hass.config.language = system_language

    localizer = await async_load_localizer(hass)

    assert [localizer.get(option_key("rd", code)) for code in ("0", "1")] == expected
    assert shipped_localizer(localizer.language).get(option_key("rd", "1")) == expected[1]


@pytest.mark.parametrize(
    ("language", "expected"),
    [(ENGLISH, "Xyz"), (SIMPLIFIED_CHINESE, "未知属性")],
)
def test_uncatalogued_identifier_label(language: str, expected: str) -> None:
    """English builds a label from the identifier; Chinese keeps Yeelight's text."""
    localizer = shipped_localizer(language)

    label = localizer.label("property_xyz", identifier="xyz", source_text="未知属性")

    assert label == expected


def test_chinese_label_prefers_yeelight_text_over_the_translation() -> None:
    """Chinese systems keep Yeelight's own wording when it supplies one."""
    localizer = shipped_localizer(SIMPLIFIED_CHINESE)

    label = localizer.label("channel_button", identifier="button", source_text="一键")

    assert label == "一键"


def test_english_label_never_uses_yeelight_chinese_text() -> None:
    """English systems use the translation even when Yeelight supplies Chinese."""
    localizer = shipped_localizer(ENGLISH)

    label = localizer.label(
        "channel_button",
        identifier="button",
        source_text="一键",
        index=1,
    )

    assert label == "Button 1"


def test_chinese_label_without_any_text_uses_the_identifier() -> None:
    """An uncatalogued item with no Yeelight text shows its identifier on zh-Hans."""
    localizer = shipped_localizer(SIMPLIFIED_CHINESE)

    assert localizer.label("property_xyz", identifier="xyz") == "xyz"


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("xyz", "Xyz"),
        ("nightMode", "Night mode"),
        ("3rdPartySyncBitmask", "3rd party sync bitmask"),
        ("power_on_state", "Power on state"),
        ("colorRGB", "Color rgb"),
    ],
)
def test_english_label_from_identifier(identifier: str, expected: str) -> None:
    """Identifiers become a readable sentence-case label."""
    assert english_label(identifier) == expected


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("battery", "battery"),
        ("nightMode", "night_mode"),
        ("3rdPartySyncBitmask", "3rd_party_sync_bitmask"),
        ("colorRGB", "color_rgb"),
        ("power-on.state", "power_on_state"),
    ],
)
def test_translation_key_from_identifier(identifier: str, expected: str) -> None:
    """Catalog identifiers map to lowercase snake_case translation keys."""
    assert translation_key(identifier) == expected
