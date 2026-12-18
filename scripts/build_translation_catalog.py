"""Build the catalog and label entries of the integration's translation files.

Run from the repository root::

    python -m scripts.build_translation_catalog            # write the files
    python -m scripts.build_translation_catalog --report   # option-label review

Where each entry's text comes from:

* zh-Hans property names: the trimmed descriptions in the ``docs/iot``
  property CSVs, which always win.
* Other zh-Hans text, including option names: the text already in
  ``zh-Hans.json``, which is its only home.
* English: the text already in ``en.json``. A key with no English yet gets a
  draft (a property's catalog ``full_name``, or words built from the key),
  printed so a reviewer rewrites it.

The script owns the ``property_*`` keys of ``common`` and the
``entity.select.property_*`` option states: it adds catalog entries and drops
entries the catalog no longer lists. It also copies the empty-state name from
``entity.select.device_property`` to every other select, since any select can
show that state. Every other entry is kept. Rerunning it reproduces the same
files, and ``strings.json`` always equals ``en.json``.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
import csv
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from custom_components.yeelight_pro.capabilities import iot_registry  # noqa: E402
from custom_components.yeelight_pro.localization import (  # noqa: E402
    english_label,
    property_key,
)
from scripts.translation_option_report import option_label_report  # noqa: E402

COMPONENT_ROOT = ROOT / "custom_components" / "yeelight_pro"
TRANSLATIONS = COMPONENT_ROOT / "translations"
IOT_DOCS = ROOT / "docs" / "iot"
PROPERTY_CSVS = ("基础组件_属性.csv", "基础信息_属性.csv")
PROPERTY_PREFIX = "property_"
EMPTY_STATE = "no_options_available"
EMPTY_STATE_SOURCE = "device_property"
# Home Assistant's rule for entity state translation keys.
STATE_KEY = re.compile(r"^(?!.+[_-]{2})(?![_-])[a-z0-9-_]+(?<![_-])$")
_PLACEHOLDER = re.compile(r"{[^{}]+}")
_DESCRIPTION_SEPARATORS = ("（", "(", "，", ",", "；", ";", "：", ":")

Payload = dict[str, Any]


def main(argv: list[str] | None = None) -> int:
    """Write the translation files, or print the option-label review."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--report",
        action="store_true",
        help="print catalogued option codes whose Yeelight cloud label differs",
    )
    args = parser.parse_args(argv)
    english, chinese = _read("en"), _read("zh-Hans")
    if args.report:
        print(option_label_report(_option_codes(), chinese), end="")
        return 0

    drafted: list[str] = []
    english["common"], chinese["common"] = _build_common(english, chinese, drafted)
    english_select, chinese_select = _build_states(english, chinese, drafted)
    english.setdefault("entity", {})["select"] = english_select
    chinese.setdefault("entity", {})["select"] = chinese_select
    for name, payload in (
        ("translations/en.json", english),
        ("translations/zh-Hans.json", chinese),
        ("strings.json", english),
    ):
        (COMPONENT_ROOT / name).write_text(_dump(payload), encoding="utf-8")
    _print_findings(drafted)
    return 0


def _build_common(
    english: Payload,
    chinese: Payload,
    drafted: list[str],
) -> tuple[dict[str, str], dict[str, str]]:
    props = {property_key(spec.prop): spec for spec in iot_registry().properties}
    existing_zh = _kept(chinese.get("common", {}), set(props))
    existing_en = _kept(english.get("common", {}), set(props))
    zh = {**existing_zh, **csv_property_labels()}
    missing = sorted((set(props) | set(existing_en)) - set(zh))
    if missing:
        raise SystemExit(f"no zh-Hans text for {missing}; add it to zh-Hans.json")
    en: dict[str, str] = {}
    for key, text in zh.items():
        en[key] = existing_en.get(key) or _draft(key, text, props)
        if key not in existing_en:
            drafted.append(f"common.{key}")
    return _sorted(en), _sorted(zh)


def _build_states(
    english: Payload,
    chinese: Payload,
    drafted: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    old_en = english.get("entity", {}).get("select", {})
    old_zh = chinese.get("entity", {}).get("select", {})
    en = {key: value for key, value in old_en.items() if not key.startswith(PROPERTY_PREFIX)}
    zh = {key: value for key, value in old_zh.items() if not key.startswith(PROPERTY_PREFIX)}
    for prop, codes in sorted(_option_codes().items(), key=lambda item: property_key(item[0])):
        key = property_key(prop)
        en_states = old_en.get(key, {}).get("state", {})
        zh_states = old_zh.get(key, {}).get("state", {})
        en[key], zh[key] = {"state": {}}, {"state": {}}
        for code in codes:
            zh_text = zh_states.get(code)
            if not zh_text:
                raise SystemExit(f"no zh-Hans name for option {prop}={code}")
            zh[key]["state"][code] = zh_text
            en[key]["state"][code] = en_states.get(code) or f"Option {code}"
            if code not in en_states:
                drafted.append(f"entity.select.{key}.state.{code}")
    _share_empty_state(en, "en")
    _share_empty_state(zh, "zh-Hans")
    return en, zh


def _share_empty_state(selects: dict[str, Any], language: str) -> None:
    """Give every select the empty-state name its source entry holds."""
    text = selects.get(EMPTY_STATE_SOURCE, {}).get("state", {}).get(EMPTY_STATE)
    if not text:
        raise SystemExit(
            f"no {language} text for entity.select.{EMPTY_STATE_SOURCE}"
            f".state.{EMPTY_STATE}; add it to the translation file"
        )
    for entry in selects.values():
        entry.setdefault("state", {})[EMPTY_STATE] = text


def csv_property_labels() -> dict[str, str]:
    """Return each documented property's trimmed CSV description, by key."""
    labels: dict[str, str] = {}
    for name in PROPERTY_CSVS:
        with (IOT_DOCS / name).open(newline="", encoding="utf-8-sig") as csv_file:
            for row in csv.DictReader(csv_file):
                prop = (row.get("缩写") or row.get("属性名称") or "").strip()
                description = (row.get("描述") or "").strip()
                if prop and description:
                    labels[property_key(prop)] = _display_description(description)
    return labels


def _option_codes() -> dict[str, list[str]]:
    """Return catalog option codes that can be entity state keys, by property."""
    return {
        spec.prop: [str(code) for code in spec.value_list if STATE_KEY.match(str(code))]
        for spec in iot_registry().properties
        if spec.value_list
    }


def invalid_option_codes() -> list[str]:
    """Return catalog option codes Home Assistant cannot use as state keys."""
    return [
        f"{spec.prop}={code}"
        for spec in iot_registry().properties
        for code in spec.value_list
        if not STATE_KEY.match(str(code))
    ]


def _display_description(value: str) -> str:
    """Trim a CSV description to the short label shown today."""
    text = value.strip()
    for separator in _DESCRIPTION_SEPARATORS:
        text = text.split(separator, 1)[0].strip()
    return text or value


def _draft(key: str, chinese_text: str, props: Mapping[str, Any]) -> str:
    """Return a first English draft for a key that has none yet."""
    if key in props:
        name = str(props[key].full_name or props[key].prop)
        return name[:1].upper() + name[1:]
    namespace = "binary_sensor" if key.startswith("binary_sensor_") else key.split("_", 1)[0]
    words = english_label(key.removeprefix(f"{namespace}_"))
    placeholders = _PLACEHOLDER.findall(chinese_text)
    return " ".join((words, *placeholders))


def _kept(entries: Mapping[str, str], catalog_keys: set[str]) -> dict[str, str]:
    """Return existing entries, minus property labels the catalog dropped."""
    return {
        key: text
        for key, text in entries.items()
        if not key.startswith(PROPERTY_PREFIX) or key in catalog_keys
    }


def _sorted(entries: Mapping[str, str]) -> dict[str, str]:
    return {key: entries[key] for key in sorted(entries)}


def _read(language: str) -> Payload:
    payload: Payload = json.loads(
        (TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8")
    )
    return payload


def _dump(payload: Payload) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _print_findings(drafted: list[str]) -> None:
    for code in invalid_option_codes():
        print(f"option code is not a valid state key, left untranslated: {code}")
    if drafted:
        print(f"{len(drafted)} English drafts to review:")
        for key in drafted:
            print(f"  {key}")


if __name__ == "__main__":
    raise SystemExit(main())
