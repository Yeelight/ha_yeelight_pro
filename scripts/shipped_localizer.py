"""Build an integration localizer from the shipped translation files.

Scripts and tests run without Home Assistant, so they read ``en.json`` and
``zh-Hans.json`` directly. ``common`` entries keep bare keys and ``entity``
entries keep their dotted path, the way the integration loads them.
"""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
from typing import Any

from custom_components.yeelight_pro.localization import SUPPORTED_LANGUAGES, Localizer

_TRANSLATIONS = (
    Path(__file__).resolve().parents[1] / "custom_components" / "yeelight_pro" / "translations"
)


@cache
def _catalogs() -> dict[str, dict[str, str]]:
    """Read each shipped translation file once."""
    catalogs: dict[str, dict[str, str]] = {}
    for language in SUPPORTED_LANGUAGES:
        payload = json.loads(
            (_TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8")
        )
        catalog = dict(payload.get("common", {}))
        catalog.update(_flatten("entity", payload.get("entity", {})))
        catalogs[language] = catalog
    return catalogs


def _flatten(prefix: str, node: Any) -> dict[str, str]:
    if not isinstance(node, dict):
        return {prefix: node}
    flat: dict[str, str] = {}
    for key, value in node.items():
        flat.update(_flatten(f"{prefix}.{key}", value))
    return flat


def shipped_localizer(language: str) -> Localizer:
    """Return a localizer that renders the shipped text in ``language``."""
    return Localizer(language=language, catalogs=_catalogs())


__all__ = ["shipped_localizer"]
