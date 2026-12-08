from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, fields
from functools import cache
from pathlib import Path

from negentropy.finding import ToolError

CONFIG_NAME = "negentropy.toml"
REPORTED_KEYS = {"check", "match", "reason"}
DUPLICATE_KEYS = {"tokens", "similar", "similar_tokens", "fields"}
KEY = r"\"(?:[^\"\\]|\\.)*\"|'[^']*'|[\w-]+(?:\s*\.\s*[\w-]+)*"
TABLE = re.compile(r"\s*\[\[?\s*([^\[\]]*?)\s*\]\]?\s*(#.*)?$")
ENTRY = re.compile(rf"\s*({KEY})\s*=")
BUDGET_ENTRY = re.compile(rf"(\s*({KEY})\s*=\s*)(\d[\d_]*)(.*)$")


@cache
def glob_pattern(glob: str) -> re.Pattern[str]:
    parts = re.split(r"(\*\*/|\*\*|\*|\?)", glob)
    translated = {"**/": "(.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(translated.get(part, re.escape(part)) for part in parts) + r"\Z")


def matches(path: str, globs) -> bool:
    return any(glob_pattern(glob).match(path) for glob in globs)


@dataclass(frozen=True)
class Config:
    public: tuple[str, ...] | None = None
    markdown: tuple[str, ...] | None = None
    constants: tuple[str, ...] | None = None
    library: tuple[str, ...] | None = None
    exempt: tuple[str, ...] = ()
    rules: tuple[str, ...] = ()
    off: tuple[str, ...] = ()
    characters: str = ""
    budget: dict[str, int] = field(default_factory=dict)
    imports: dict[str, list[str]] = field(default_factory=dict)
    duplicate: dict[str, float] = field(default_factory=dict)
    allow: dict[str, list[str]] = field(default_factory=dict)
    reported: tuple[dict[str, str], ...] = ()

    @classmethod
    def load(cls, root: Path) -> Config:
        path = root / CONFIG_NAME
        if not path.exists():
            return cls()
        try:
            raw = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            raise ToolError(f"{CONFIG_NAME}: {error}") from error
        unknown = set(raw) - {entry.name for entry in fields(cls)}
        if unknown:
            raise ToolError(f"{CONFIG_NAME}: unknown keys {sorted(unknown)}")
        for entry in raw.get("reported", []):
            if set(entry) != REPORTED_KEYS or not all(isinstance(value, str) and value.strip() for value in entry.values()):
                raise ToolError(f"{CONFIG_NAME}: an entry under `reported` needs the texts {sorted(REPORTED_KEYS)}")
        if not all(isinstance(value, int) and value >= 0 for value in raw.get("budget", {}).values()):
            raise ToolError(f"{CONFIG_NAME}: a budget under `budget` is a number of lines")
        if not all(isinstance(globs, list) and all(isinstance(glob, str) for glob in globs) for globs in raw.get("imports", {}).values()):
            raise ToolError(f"{CONFIG_NAME}: an entry under `imports` is a list of the globs of paths that may import it")
        if not set(raw.get("duplicate", {})) <= DUPLICATE_KEYS:
            raise ToolError(f"{CONFIG_NAME}: `duplicate` can only set {sorted(DUPLICATE_KEYS)}")
        return cls(**{key: tuple(value) if isinstance(value, list) else value for key, value in raw.items()})


def toml(text: str) -> dict | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def key_path(document: str) -> tuple[str, ...]:
    table = toml(document)
    if table is None:
        return ()
    path = []
    while isinstance(table, dict) and len(table) == 1:
        key = next(iter(table))
        path.append(key)
        table = table[key]
    return tuple(path)


def key_lines(text: str) -> dict[tuple[str, ...], int]:
    table, found = (), {}
    for number, line in enumerate(text.splitlines(), start=1):
        header = TABLE.match(line)
        entry = ENTRY.match(line)
        if header and (path := key_path(f"[{header.group(1)}]")):
            table = path
            found.setdefault(table, number)
        elif entry and (path := key_path(f"{entry.group(1)} = 0")):
            found.setdefault(table + path[:1], number)
    return found


def budget_lines(text: str) -> dict[str, int]:
    return {path[1]: number for path, number in key_lines(text).items() if len(path) == 2 and path[0] == "budget"}


def lowered_budgets(text: str, counts: dict[str, int]) -> str:
    lines = text.splitlines(keepends=True)
    for group, number in budget_lines(text).items():
        entry = BUDGET_ENTRY.match(lines[number - 1])
        if group in counts and counts[group] < int(entry.group(3).replace("_", "")):
            lines[number - 1] = f"{entry.group(1)}{counts[group]}{entry.group(4)}" + "\n" * lines[number - 1].endswith("\n")
    return "".join(lines)
