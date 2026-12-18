"""Find Chinese string constants in the integration's runtime Python.

Docstrings and every value inside a logging call are skipped, because log
and docstring cleanup is handled separately. Each hit names its scope: the
enclosing function or class, else the module-level name it is assigned to.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

COMPONENT_ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST_PATH = Path(__file__).with_name("cjk_literal_allowlist.json")
CJK = re.compile(r"[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]")
LOG_METHODS = frozenset(
    {"debug", "info", "warning", "error", "exception", "critical", "log"}
)
MODULE_SCOPE = "<module>"


@dataclass(frozen=True)
class CjkLiteral:
    """One Chinese string constant found in a module."""

    scope: str
    line: int
    text: str


@dataclass(frozen=True)
class AllowlistEntry:
    """Chinese constants one scope may hold, and why."""

    module: str
    scope: str
    reason: str
    strings: frozenset[str] | None

    def allows(self, literal: CjkLiteral) -> bool:
        """Return whether this entry covers a literal in its module."""
        if literal.scope != self.scope:
            return False
        return self.strings is None or literal.text in self.strings


class _Scanner(ast.NodeVisitor):
    def __init__(self) -> None:
        self.scopes: list[str] = []
        self.skipped: set[int] = set()
        self.hits: list[CjkLiteral] = []

    def _skip_docstring(self, node: ast.AST) -> None:
        body = getattr(node, "body", None)
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            self.skipped.add(id(body[0].value))

    def visit_Module(self, node: ast.Module) -> None:
        self._skip_docstring(node)
        self.generic_visit(node)

    def _visit_named_scope(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> None:
        self._skip_docstring(node)
        self.scopes.append(node.name)
        self.generic_visit(node)
        self.scopes.pop()

    visit_FunctionDef = _visit_named_scope
    visit_AsyncFunctionDef = _visit_named_scope
    visit_ClassDef = _visit_named_scope

    def _visit_assignment(self, node: ast.AST, targets: Iterable[ast.expr]) -> None:
        names = [target.id for target in targets if isinstance(target, ast.Name)]
        if self.scopes or not names:
            self.generic_visit(node)
            return
        self.scopes.append(names[0])
        self.generic_visit(node)
        self.scopes.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        self._visit_assignment(node, node.targets)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._visit_assignment(node, [node.target])

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Attribute) and node.func.attr in LOG_METHODS:
            self.skipped.update(id(child) for child in ast.walk(node))
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if (
            isinstance(node.value, str)
            and id(node) not in self.skipped
            and CJK.search(node.value)
        ):
            scope = ".".join(self.scopes) or MODULE_SCOPE
            self.hits.append(CjkLiteral(scope, node.lineno, node.value))


def find_cjk_literals(source: str) -> list[CjkLiteral]:
    """Return the Chinese string constants in one module's source."""
    scanner = _Scanner()
    scanner.visit(ast.parse(source))
    return scanner.hits


def runtime_sources() -> dict[str, str]:
    """Return every runtime module's source, keyed by its path in the component."""
    sources: dict[str, str] = {}
    for path in sorted(COMPONENT_ROOT.rglob("*.py")):
        relative = path.relative_to(COMPONENT_ROOT)
        if relative.parts[0] == "tests":
            continue
        sources[relative.as_posix()] = path.read_text(encoding="utf-8")
    return sources


def load_allowlist(path: Path = ALLOWLIST_PATH) -> list[AllowlistEntry]:
    """Read the allowlist file."""
    payload: Mapping[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return [
        AllowlistEntry(
            module=item["module"],
            scope=item["scope"],
            reason=item["reason"],
            strings=frozenset(item["strings"]) if "strings" in item else None,
        )
        for item in payload["entries"]
    ]


def unlisted_literals(
    sources: Mapping[str, str],
    allowlist: Iterable[AllowlistEntry],
) -> list[str]:
    """Return ``module:line: text`` for every Chinese constant no entry covers."""
    by_module: dict[str, list[AllowlistEntry]] = {}
    for entry in allowlist:
        by_module.setdefault(entry.module, []).append(entry)
    unlisted: list[str] = []
    for module, source in sorted(sources.items()):
        entries = by_module.get(module, [])
        for literal in find_cjk_literals(source):
            if not any(entry.allows(literal) for entry in entries):
                unlisted.append(f"{module}:{literal.line} ({literal.scope}): {literal.text!r}")
    return unlisted


def stale_entries(
    sources: Mapping[str, str],
    allowlist: Iterable[AllowlistEntry],
) -> list[str]:
    """Return entries, or pinned strings, that no longer match any constant."""
    stale: list[str] = []
    for entry in allowlist:
        found = {
            literal.text
            for literal in find_cjk_literals(sources.get(entry.module, ""))
            if literal.scope == entry.scope
        }
        if not found:
            stale.append(f"{entry.module} {entry.scope}: no Chinese constants left")
        elif entry.strings is not None and (missing := sorted(entry.strings - found)):
            stale.append(f"{entry.module} {entry.scope}: no longer holds {missing}")
    return stale
