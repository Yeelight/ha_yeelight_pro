"""Integration-authored display text in the Home Assistant system language.

Text the integration writes itself (property labels, channel names, model
lines, placeholders) lives in the ``common`` section of the translation files,
and the option names of catalogued selects under ``entity``. Each config entry loads one snapshot at setup and keeps it until it reloads, so
every name the entry produces uses the same language. Simplified Chinese is
used only when the system language is exactly ``zh-Hans``; every other language
shows English.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN

ENGLISH = "en"
SIMPLIFIED_CHINESE = "zh-Hans"
SUPPORTED_LANGUAGES = (ENGLISH, SIMPLIFIED_CHINESE)

_COMMON_CATEGORY = "common"
_ENTITY_CATEGORY = "entity"
_COMPONENT_PREFIX = f"component.{DOMAIN}."
_COMMON_PREFIX = f"{_COMMON_CATEGORY}."
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NON_WORD = re.compile(r"[^A-Za-z0-9]+")


def display_language(system_language: str | None) -> str:
    """Return the language integration text uses for a system language."""
    return SIMPLIFIED_CHINESE if system_language == SIMPLIFIED_CHINESE else ENGLISH


def translation_key(identifier: str) -> str:
    """Return the translation key for a Yeelight identifier.

    camelCase becomes snake_case and everything is lowercased, because
    hassfest only accepts lowercase slug keys.
    """
    words = _NON_WORD.sub("_", _CAMEL_BOUNDARY.sub("_", identifier))
    return "_".join(part for part in words.lower().split("_") if part)


def property_key(prop_id: str) -> str:
    """Return the ``common`` key of a catalogued property's label.

    A catalogued select uses the same key as its entity translation key, so
    its option names live under ``entity.select.<key>.state.<code>``.
    """
    return f"property_{translation_key(prop_id)}"


def option_key(prop_id: str, code: str) -> str:
    """Return the key of a catalogued select option's name."""
    return f"{_ENTITY_CATEGORY}.select.{property_key(prop_id)}.state.{code}"


def entity_name_key(domain: str, entity_translation_key: str) -> str:
    """Return the key of an entity's translated name."""
    return f"{_ENTITY_CATEGORY}.{domain}.{entity_translation_key}.name"


def runtime_property_key(prop_id: str) -> str:
    """Return the ``common`` key of a runtime-template property name."""
    return f"runtime_{translation_key(prop_id)}"


def sensor_key(sensor_id: str) -> str:
    """Return the ``common`` key of a sensor label, by its sensor id."""
    return f"sensor_{translation_key(sensor_id)}"


def binary_sensor_key(sensor_id: str) -> str:
    """Return the ``common`` key of a binary-sensor label, by its sensor id."""
    return f"binary_sensor_{translation_key(sensor_id)}"


def analytics_key(sensor_id: str) -> str:
    """Return the ``common`` key of a house analytics sensor name."""
    return f"analytics_{translation_key(sensor_id)}"


def node_key(node_kind: str) -> str:
    """Return the ``common`` key of a topology node label (room, area, house)."""
    return f"node_{translation_key(node_kind)}"


def english_label(identifier: str) -> str:
    """Return a readable English label built from an identifier."""
    words = translation_key(identifier).split("_")
    text = " ".join(words)
    return text[:1].upper() + text[1:]


@dataclass(frozen=True)
class Localizer:
    """Integration text for one display language, with both catalogs at hand."""

    language: str
    catalogs: Mapping[str, Mapping[str, str]]

    @property
    def is_chinese(self) -> bool:
        """Return whether integration text renders in Simplified Chinese."""
        return self.language == SIMPLIFIED_CHINESE

    def in_language(self, language: str) -> Localizer:
        """Return the same snapshot rendering in another supported language."""
        return Localizer(language=language, catalogs=self.catalogs)

    @property
    def english(self) -> Localizer:
        """Return the same snapshot rendering in English."""
        return self.in_language(ENGLISH)

    @property
    def chinese(self) -> Localizer:
        """Return the same snapshot rendering in Simplified Chinese."""
        return self.in_language(SIMPLIFIED_CHINESE)

    def get(self, key: str, **placeholders: object) -> str | None:
        """Return the translated text for ``key``, or None when it is missing."""
        template = self.catalogs.get(self.language, {}).get(key)
        if template is None:
            return None
        return template.format(**placeholders) if placeholders else template

    def text(self, key: str, **placeholders: object) -> str:
        """Return the translated text for a key the translation files must hold."""
        value = self.get(key, **placeholders)
        if value is None:
            raise KeyError(f"missing {self.language} translation: {key}")
        return value

    def label(
        self,
        key: str,
        *,
        identifier: str,
        source_text: str | None = None,
        **placeholders: object,
    ) -> str:
        """Return the display label for an item Yeelight may also name.

        Chinese systems keep Yeelight's own text first, so today's wording does
        not shift, then the translation file, then the raw identifier. English
        systems never show Yeelight's Chinese text: they use the translation
        file, then a label built from the identifier.
        """
        if self.is_chinese:
            if source_text:
                return source_text
            return self.get(key, **placeholders) or identifier
        return self.get(key, **placeholders) or english_label(identifier)


async def async_load_localizer(hass: HomeAssistant) -> Localizer:
    """Load both translation catalogs and pick the system display language.

    ``common`` keys are kept bare; ``entity`` keys keep their dotted path, so
    option names read as ``entity.select.<key>.state.<code>``.
    """
    catalogs: dict[str, dict[str, str]] = {}
    for language in SUPPORTED_LANGUAGES:
        catalog: dict[str, str] = {}
        for category in (_COMMON_CATEGORY, _ENTITY_CATEGORY):
            flat = await async_get_translations(hass, language, category, [DOMAIN])
            for key, value in flat.items():
                path = key.removeprefix(_COMPONENT_PREFIX)
                if path.startswith(f"{category}."):
                    catalog[path.removeprefix(_COMMON_PREFIX)] = value
        catalogs[language] = catalog
    return Localizer(
        language=display_language(hass.config.language),
        catalogs=catalogs,
    )
