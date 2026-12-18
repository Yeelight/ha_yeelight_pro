"""Translation payload helpers for local HA verification."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .constants import SOURCE_COMPONENT_ROOT
from .report import VerificationReport
from .storage_helpers import read_json, storage_path

ENGLISH = "en"
SIMPLIFIED_CHINESE = "zh-Hans"
DISPLAY_LANGUAGES = (ENGLISH, SIMPLIFIED_CHINESE)


@dataclass(frozen=True)
class DisplayText:
    """Integration text the checked HA shows, in its system language.

    The integration shows Simplified Chinese only when the system language
    is exactly ``zh-Hans`` and English otherwise. When the HA configuration
    does not name a language, both languages are expected.
    """

    languages: tuple[str, ...]
    payloads: Mapping[str, Mapping[str, Any]]

    def texts(self, path: tuple[str, ...]) -> set[str]:
        """Return the text at ``path`` in each expected language."""
        return self._texts(path, self.languages)

    def other_texts(self, path: tuple[str, ...]) -> set[str]:
        """Return the text at ``path`` in the languages the HA does not show."""
        others = tuple(language for language in DISPLAY_LANGUAGES if language not in self.languages)
        return self._texts(path, others) - self.texts(path)

    def _texts(self, path: tuple[str, ...], languages: tuple[str, ...]) -> set[str]:
        values = (value_at(self.payloads.get(language, {}), path) for language in languages)
        return {value for value in values if isinstance(value, str) and value}


def ha_display_text(config_dir: Path | None) -> DisplayText:
    """Return the integration text a Home Assistant config directory shows."""
    language = _system_language(config_dir) if config_dir is not None else None
    languages = (
        DISPLAY_LANGUAGES
        if language is None
        else (SIMPLIFIED_CHINESE if language == SIMPLIFIED_CHINESE else ENGLISH,)
    )
    payloads = {
        language: _display_payload(config_dir, language) for language in DISPLAY_LANGUAGES
    }
    return DisplayText(languages=languages, payloads=payloads)


def _system_language(config_dir: Path) -> str | None:
    """Return the system language saved in HA's core config, if any."""
    try:
        data = read_json(storage_path(config_dir, "core.config")).get("data")
    except (OSError, ValueError):
        return None
    language = data.get("language") if isinstance(data, Mapping) else None
    return language if isinstance(language, str) and language else None


def _display_payload(config_dir: Path | None, language: str) -> Mapping[str, Any]:
    """Read the installed translation file, else the repository's copy."""
    relative = Path("translations") / f"{language}.json"
    installed = (
        config_dir / "custom_components" / "yeelight_pro" / relative
        if config_dir is not None
        else None
    )
    path = installed if installed is not None and installed.exists() else SOURCE_COMPONENT_ROOT / relative
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def read_translation_payloads(
    install_root: Path,
    translation_files: tuple[str, ...],
    report: VerificationReport,
) -> dict[str, dict[str, Any]]:
    """Read installed translation JSON payloads without importing HA."""
    payloads: dict[str, dict[str, Any]] = {}
    for relative_path in translation_files:
        path = install_root / relative_path
        if not path.exists():
            report.fail(f"installed translation file is missing: {relative_path}")
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as err:
            report.fail(f"invalid translation JSON in {relative_path}: {err}")
            continue
        if not isinstance(payload, dict):
            report.fail(f"translation JSON must be an object: {relative_path}")
            continue
        payloads[relative_path] = payload
    return payloads


def leaf_paths(value: object, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    """Return leaf key paths from a nested translation payload."""
    if not isinstance(value, Mapping):
        return {prefix}
    paths: set[tuple[str, ...]] = set()
    for key, child in value.items():
        paths.update(leaf_paths(child, (*prefix, str(key))))
    return paths


def mapping_at(payload: Mapping[str, Any], path: tuple[str, ...]) -> Mapping[str, Any]:
    """Return a nested mapping or an empty mapping when absent."""
    current: object = payload
    for key in path:
        if not isinstance(current, Mapping):
            return {}
        current = current.get(key)
    if isinstance(current, Mapping):
        return current
    return {}


def value_at(payload: Mapping[str, Any], path: tuple[str, ...]) -> object:
    """Return a nested value or None when absent."""
    current: object = payload
    for key in path:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current


def format_paths(paths: list[tuple[str, ...]]) -> list[str]:
    """Format key paths for compact failure output."""
    return [format_path(path) for path in paths[:10]]


def format_path(path: tuple[str, ...]) -> str:
    """Format one translation key path."""
    return ".".join(path)
