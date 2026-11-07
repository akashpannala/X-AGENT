"""AST extraction of Python functions and changed line ranges."""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from dataclasses import dataclass

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class FunctionUnit:
    path: str
    qualname: str
    name: str
    lineno: int
    end_lineno: int
    source: str
    decorators: tuple[str, ...] = ()


def _decorator_name(node: ast.expr) -> str:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _decorator_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def extract_functions(source: str, path: str = "<memory>") -> list[FunctionUnit]:
    """Return every function (including methods and nested functions)."""

    tree = ast.parse(source, filename=path)
    lines = source.splitlines()
    units: list[FunctionUnit] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                start = child.lineno
                end = child.end_lineno or child.lineno
                source_start = start
                if child.decorator_list:
                    source_start = min(
                        decorator.lineno for decorator in child.decorator_list
                    )
                text = "\n".join(lines[source_start - 1 : end])
                decorators = tuple(
                    name
                    for name in (_decorator_name(d) for d in child.decorator_list)
                    if name
                )
                units.append(
                    FunctionUnit(
                        path=path,
                        qualname=qualname,
                        name=child.name,
                        lineno=start,
                        end_lineno=end,
                        source=text,
                        decorators=decorators,
                    )
                )
                visit(child, f"{qualname}.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")

    visit(tree, "")
    return units


def changed_ranges(diff_text: str) -> dict[str, list[tuple[int, int]]]:
    """Map new-file paths to inclusive added/changed line ranges from a diff."""

    ranges: dict[str, list[tuple[int, int]]] = defaultdict(list)
    current: str | None = None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            current = None if target == "/dev/null" else target.removeprefix("b/")
            continue
        match = _HUNK_RE.match(line)
        if match and current is not None:
            start = int(match.group(1))
            length = int(match.group(2) or "1")
            if length > 0:
                ranges[current].append((start, start + length - 1))
    return dict(ranges)


def select_changed(
    units: list[FunctionUnit], ranges: list[tuple[int, int]]
) -> list[FunctionUnit]:
    """Keep units whose line span intersects any changed range."""

    return [
        unit
        for unit in units
        if any(unit.lineno <= end and start <= unit.end_lineno for start, end in ranges)
    ]
