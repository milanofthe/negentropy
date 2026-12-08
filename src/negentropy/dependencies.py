from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath

from negentropy.config import key_lines

SEGMENT = re.compile(r"::|\.")
PYTHON_IMPORT = re.compile(r"\s*(?:from\s+(\S+)\s+)?import\s+(.*)", re.S)
STRING = re.compile(r"""\br(#*)".*?"\1|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'""", re.S)
MACRO_PATH = re.compile(r"(?<![\w:$.])(?:::\s*)?[A-Za-z_]\w*(?:\s*::\s*(?:[A-Za-z_]\w*|\*))+")
REQUIREMENT = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
CARGO_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")


def named(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name).lower()


def segments(path: str) -> tuple[str, ...]:
    return tuple(named(segment) for segment in SEGMENT.split(path))


def top_level(text: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for index, char in enumerate(text):
        depth += (char == "{") - (char == "}")
        if char == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
    return [part for part in parts + [text[start:]] if part]


def use_tree(tree: str) -> list[str]:
    head, brace, rest = tree.partition("{")
    if not brace:
        return [tree.removesuffix("::self")]
    return [path for item in top_level(rest[: rest.rfind("}")]) for path in use_tree(head + item)]


def rust_paths(text: str) -> list[str]:
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)
    if text.lstrip().startswith(("(", "[", "{")):
        return [re.sub(r"\s", "", path).removeprefix("::") for path in MACRO_PATH.findall(STRING.sub("", text))]
    text = re.sub(r"^\s*(pub\b\s*(\([^)]*\))?\s*)?(use\b|extern\s+crate\b)|\bas\s+\w+|<.*|[\s;]", "", text, flags=re.S)
    return [path.removeprefix("::").removesuffix("::") for path in use_tree(text)]


def python_paths(text: str) -> list[str]:
    found = PYTHON_IMPORT.fullmatch(re.sub(r"#[^\n]*|\\\n|[()]", " ", text))
    if found is None or (found.group(1) or "").startswith("."):
        return []
    prefix = f"{found.group(1)}." if found.group(1) else ""
    return [prefix + name.split()[0] for name in found.group(2).split(",") if name.strip()]


PATHS = {"rust": rust_paths, "python": python_paths}


@dataclass(frozen=True)
class Dependency:
    key: str
    package: str
    line: int


@dataclass(frozen=True)
class Manifest:
    path: str
    package: str
    dependencies: tuple[Dependency, ...]


def cargo(raw: dict) -> list[tuple[tuple[str, ...], str, str, str]]:
    tables = [((), raw), (("workspace",), raw.get("workspace", {}))]
    tables += [(("target", condition), table) for condition, table in raw.get("target", {}).items()]
    return [
        (prefix + (kind, key), key, key, spec.get("package", key) if isinstance(spec, dict) else key)
        for prefix, table in tables
        for kind in CARGO_TABLES
        for key, spec in table.get(kind, {}).items()
    ]


def pyproject(raw: dict) -> list[tuple[tuple[str, ...], str, str, str]]:
    project = raw.get("project", {})
    groups = [(("project", "dependencies"), project.get("dependencies", []))]
    groups += [(("project", "optional-dependencies", extra), listed) for extra, listed in project.get("optional-dependencies", {}).items()]
    found = []
    for table, requirements in groups:
        for requirement in requirements:
            name = REQUIREMENT.match(requirement)
            if name:
                found.append((table, requirement, name.group(1), name.group(1)))
    return found


MANIFESTS = {"Cargo.toml": (cargo, ("package", "name")), "pyproject.toml": (pyproject, ("project", "name"))}


def manifest(path: str, lines: list[str]) -> Manifest | None:
    kind = MANIFESTS.get(PurePosixPath(path).name)
    if kind is None:
        return None
    entries, (outer, inner) = kind
    text = "\n".join(lines)
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    keys = key_lines(text)
    dependencies = []
    for table, needle, key, package in entries(raw):
        start = keys.get(table, 1)
        line = next((number for number in range(start, len(lines) + 1) if needle in lines[number - 1]), start)
        dependencies.append(Dependency(key, package, line))
    return Manifest(path, raw.get(outer, {}).get(inner, ""), tuple(dependencies))
