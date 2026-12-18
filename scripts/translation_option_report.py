"""Compare catalogued option names with Yeelight cloud labels seen in tests.

On zh-Hans, a catalogued select shows its option names from ``zh-Hans.json``
even when Yeelight's cloud sends its own label. This report lists every code
where the two differ, so a maintainer can review the wording before merge.
The cloud labels come from the ``value_list``/``valueList`` payloads in the
integration's test fixtures.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from custom_components.yeelight_pro.localization import property_key

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "custom_components" / "yeelight_pro" / "tests"
_PROP_ID_KEYS = ("prop_id", "propId", "prop", "id")
_VALUE_LIST_KEYS = ("value_list", "valueList")

CloudLabels = dict[tuple[str, str], set[tuple[str, str]]]


def option_label_report(
    option_codes: Mapping[str, list[str]],
    chinese: Mapping[str, Any],
) -> str:
    """Return the review list as Markdown."""
    cloud, unattributed = fixture_option_labels()
    states = chinese.get("entity", {}).get("select", {})
    differing: list[str] = []
    matching = unseen = 0
    for prop, codes in sorted(option_codes.items()):
        for code in codes:
            ours = states.get(property_key(prop), {}).get("state", {}).get(code)
            seen = cloud.get((prop, code), set())
            if not seen:
                unseen += 1
            for label, where in sorted(seen):
                if label == ours:
                    matching += 1
                    continue
                differing.append(f"| `{prop}` | `{code}` | {ours} | {label} | {where} |")
    lines = [
        "# Catalogued option codes whose Yeelight cloud label differs",
        "",
        f"- Fixture labels that match zh-Hans.json: {matching}",
        f"- Fixture labels that differ: {len(differing)}",
        f"- Catalogued codes with no fixture label: {unseen}",
        "",
    ]
    if differing:
        lines += [
            "| Property | Code | zh-Hans.json | Cloud label | Seen in |",
            "|---|---|---|---|---|",
            *differing,
        ]
    else:
        lines.append("No catalogued option code has a differing cloud label in the fixtures.")
    if unattributed:
        lines += [
            "",
            "Labelled value lists with no literal property ID (check by hand):",
            "",
            *(f"- {where}: {labels}" for where, labels in unattributed),
        ]
    return "\n".join(lines) + "\n"


def fixture_option_labels() -> tuple[CloudLabels, list[tuple[str, str]]]:
    """Return cloud option labels found in test fixtures, by property and code.

    Also returns the labelled value lists whose property ID is not a literal
    in the same dict, which this scan cannot attribute.
    """
    labels: CloudLabels = defaultdict(set)
    unattributed: list[tuple[str, str]] = []
    for path in sorted(FIXTURE_ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            fields = _constant_fields(node)
            prop = next((fields[key] for key in _PROP_ID_KEYS if key in fields), None)
            items = next((fields[key] for key in _VALUE_LIST_KEYS if key in fields), None)
            if not isinstance(items, ast.List):
                continue
            where = f"{path.relative_to(ROOT)}:{node.lineno}"
            pairs = list(_code_labels(items))
            if not isinstance(prop, str):
                if pairs:
                    unattributed.append((where, ", ".join(f"{c}={t}" for c, t in pairs)))
                continue
            for code, label in pairs:
                labels[(prop, code)].add((label, where))
    return labels, unattributed


def _code_labels(items: ast.List) -> Iterator[tuple[str, str]]:
    for item in items.elts:
        if not isinstance(item, ast.Dict):
            continue
        fields = _constant_fields(item)
        code, label = fields.get("code"), fields.get("desc")
        if isinstance(code, (str, int)) and isinstance(label, str):
            yield str(code).strip(), label


def _constant_fields(node: ast.Dict) -> dict[str, Any]:
    """Return a dict literal's string keys, with constant values unwrapped."""
    fields: dict[str, Any] = {}
    for key, value in zip(node.keys, node.values):
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            fields[key.value] = value.value if isinstance(value, ast.Constant) else value
    return fields
