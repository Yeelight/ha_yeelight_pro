"""Chinese display text in runtime Python must live in the translation files.

Chinese string constants are allowed only where ``cjk_literal_allowlist.json``
lists them with a reason: code that matches Chinese input from Yeelight,
Yeelight's own catalog text, and the few strings that never reach the UI.
Docstrings and log calls are not checked.
"""

from __future__ import annotations

import pytest

from .cjk_literal_scan import (
    AllowlistEntry,
    CjkLiteral,
    find_cjk_literals,
    load_allowlist,
    runtime_sources,
    stale_entries,
    unlisted_literals,
)

EXPLAINED_PREFIXES = ("matching: ", "yeelight source: ", "log only: ")
PENDING_DISPLAY_TEXT = "pending: display text"

SAMPLE_MODULE = '''
"""模块说明。"""

import logging

_LOGGER = logging.getLogger(__name__)
LABELS = {"light": "灯具"}


class Panel:
    """面板。"""

    def title(self, name):
        """标题。"""
        _LOGGER.debug("刷新 %s", name)
        _LOGGER.warning(f"面板 {name} 离线")
        return f"{name} 面板"
'''


def test_scanner_reports_constants_by_scope() -> None:
    """Module-level tables report their name; function text reports the function."""
    assert find_cjk_literals(SAMPLE_MODULE) == [
        CjkLiteral(scope="LABELS", line=7, text="灯具"),
        CjkLiteral(scope="Panel.title", line=17, text=" 面板"),
    ]


def test_scanner_skips_docstrings_and_log_calls() -> None:
    """Docstrings and log messages, f-strings included, are not display text."""
    texts = {literal.text for literal in find_cjk_literals(SAMPLE_MODULE)}

    assert texts.isdisjoint({"模块说明。", "面板。", "标题。", "刷新 %s", "面板 ", " 离线"})


def test_runtime_python_has_no_unlisted_chinese_constants() -> None:
    """Every Chinese constant in runtime code is covered by an allowlist entry."""
    assert unlisted_literals(runtime_sources(), load_allowlist()) == []


def test_allowlist_has_no_stale_entries() -> None:
    """An entry, or a pinned string, that matches nothing must be removed."""
    assert stale_entries(runtime_sources(), load_allowlist()) == []


def test_every_allowlist_entry_states_its_reason() -> None:
    """Each entry says which allowed kind of Chinese text it holds, and why."""
    entries = load_allowlist()

    unexplained = [
        f"{entry.module} {entry.scope}"
        for entry in entries
        if not any(
            entry.reason.startswith(prefix) and entry.reason.removeprefix(prefix).strip()
            for prefix in EXPLAINED_PREFIXES
        )
        and entry.reason != PENDING_DISPLAY_TEXT
    ]

    assert entries
    assert unexplained == []


def test_allowlist_names_each_scope_once() -> None:
    """One entry per module scope keeps the reasons unambiguous."""
    keys = [(entry.module, entry.scope) for entry in load_allowlist()]

    assert len(keys) == len(set(keys))


@pytest.mark.parametrize(
    ("added_line", "expected"),
    [
        ('FALLBACK_TITLE = "易来设备"', ["(FALLBACK_TITLE): '易来设备'"]),
        ('_LOGGER.debug("新的日志 %s", 1)', []),
    ],
    ids=["display-constant", "log-call"],
)
def test_added_chinese_constant_fails_unless_it_is_logged(
    added_line: str,
    expected: list[str],
) -> None:
    """A Chinese constant added to a module the allowlist does not cover fails."""
    sources = runtime_sources()
    module = "entry_title.py"
    assert find_cjk_literals(sources[module]) == []
    sources[module] += f"\n_LOGGER = None\n{added_line}\n"

    unlisted = unlisted_literals(sources, load_allowlist())

    assert [item.split(" ", 1)[1] for item in unlisted] == expected
    assert all(item.startswith(f"{module}:") for item in unlisted)


def test_pinned_entry_rejects_a_new_string_in_its_scope() -> None:
    """A scope with pinned strings does not accept other Chinese text."""
    entry = AllowlistEntry(
        module="sample.py",
        scope="LABELS",
        reason="matching: sample",
        strings=frozenset({"灯"}),
    )

    unlisted = unlisted_literals({"sample.py": SAMPLE_MODULE}, [entry])

    assert unlisted == [
        "sample.py:7 (LABELS): '灯具'",
        "sample.py:17 (Panel.title): ' 面板'",
    ]
