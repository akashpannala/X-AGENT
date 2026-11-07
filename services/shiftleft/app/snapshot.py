"""Code snapshot extraction and diffing (facts are parsed, never LLM-authored)."""

from __future__ import annotations

import ast
import os
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .extractor import FunctionUnit, extract_functions

_SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    ".pytest_cache",
}
_ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


@dataclass(frozen=True)
class Route:
    key: str
    method: str
    path: str
    file: str
    function: str


def _constant_str(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _route_from_call(unit: FunctionUnit, call: ast.expr) -> list[Route]:
    if not isinstance(call, (ast.Call,)):
        return []
    func = call.func
    if not isinstance(func, ast.Attribute):
        return []
    name = func.attr.lower()
    routes: list[Route] = []
    if name in _ROUTE_METHODS and call.args:
        path = _constant_str(call.args[0])
        if path is not None:
            method = name.upper()
            routes.append(Route(f"{method} {path}", method, path, unit.path, unit.name))
    elif name == "route" and call.args:
        path = _constant_str(call.args[0])
        methods: list[str] = []
        for keyword in call.keywords:
            if keyword.arg == "methods" and isinstance(keyword.value, (ast.List, ast.Tuple)):
                for element in keyword.value.elts:
                    value = _constant_str(element)
                    if value:
                        methods.append(value.upper())
        for method in methods or ["GET"]:
            if path is not None:
                routes.append(Route(f"{method} {path}", method, path, unit.path, unit.name))
    return routes


def _routes_in(source: str, path: str) -> list[Route]:
    tree = ast.parse(source, filename=path)
    units = extract_functions(source, path)
    by_line = {unit.lineno: unit for unit in units}
    routes: list[Route] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            unit = by_line.get(node.lineno)
            if unit is None:
                continue
            for decorator in node.decorator_list:
                routes.extend(_route_from_call(unit, decorator))
    return routes


def _iter_python_files(repo: Path) -> list[Path]:
    files: list[Path] = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [
            name
            for name in dirs
            if name not in _SKIP_DIRS and not name.startswith(".venv")
        ]
        for name in names:
            if name.endswith(".py"):
                files.append(Path(root) / name)
    return sorted(files)


def _imports_in(source: str) -> list[str]:
    tree = ast.parse(source)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return sorted(names)


def build_snapshot(repo: Path) -> dict[str, Any]:
    """Parse the repository into structural facts."""

    repo = repo.resolve()
    functions: list[dict[str, Any]] = []
    routes: list[Route] = []
    imports: set[str] = set()
    files: list[str] = []

    for path in _iter_python_files(repo):
        relative = path.relative_to(repo).as_posix()
        try:
            source = path.read_text(encoding="utf-8")
            units = extract_functions(source, relative)
        except (UnicodeDecodeError, SyntaxError):
            continue
        files.append(relative)
        imports.update(_imports_in(source))
        for unit in units:
            functions.append(
                {
                    "file": unit.path,
                    "qualname": unit.qualname,
                    "lineno": unit.lineno,
                    "end_lineno": unit.end_lineno,
                }
            )
        routes.extend(_routes_in(source, relative))

    return {
        "files": files,
        "functions": functions,
        "routes": [asdict(route) for route in routes],
        "imports": sorted(imports),
    }


def build_diff(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    previous = previous or {"files": [], "functions": [], "routes": [], "imports": []}

    def keys(snapshot: dict[str, Any], field: str, key: str) -> set[str]:
        return {item[key] for item in snapshot.get(field, [])}

    previous_routes = {route["key"] for route in previous.get("routes", [])}
    current_routes = {route["key"] for route in current.get("routes", [])}
    previous_functions = keys(previous, "functions", "qualname")
    current_functions = keys(current, "functions", "qualname")

    return {
        "routes_added": sorted(current_routes - previous_routes),
        "routes_removed": sorted(previous_routes - current_routes),
        "functions_added": sorted(current_functions - previous_functions),
        "functions_removed": sorted(previous_functions - current_functions),
        "imports_added": sorted(set(current.get("imports", [])) - set(previous.get("imports", []))),
        "imports_removed": sorted(set(previous.get("imports", [])) - set(current.get("imports", []))),
    }


def read_dependencies(repo: Path) -> dict[str, str]:
    """Best-effort pinned dependency list from pyproject.toml files."""

    dependencies: dict[str, str] = {}
    for root, dirs, names in os.walk(repo):
        dirs[:] = [
            name
            for name in dirs
            if name not in _SKIP_DIRS and not name.startswith(".venv")
        ]
        if "pyproject.toml" not in names:
            continue
        manifest = Path(root) / "pyproject.toml"
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError):
            continue
        for entry in data.get("project", {}).get("dependencies", []):
            name = entry.split("=", 1)[0].split("[", 1)[0].strip()
            dependencies[name] = entry
    return dependencies
