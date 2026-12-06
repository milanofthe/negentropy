from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, fields
from functools import lru_cache
from pathlib import Path

from negentropy.finding import ToolError

CONFIG_NAME = "negentropy.toml"
REPORTED_KEYS = {"check", "match", "reason"}
DUPLICATE_KEYS = {"tokens", "similar", "similar_tokens"}


@lru_cache(maxsize=None)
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
    duplicate: dict[str, float] = field(default_factory=dict)
    allow: dict[str, list[str]] = field(default_factory=dict)
    reported: tuple[dict[str, str], ...] = ()

    @classmethod
    def load(cls, root: Path) -> Config:
        path = root / CONFIG_NAME
        if not path.exists():
            return cls()
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        unknown = set(raw) - {entry.name for entry in fields(cls)}
        if unknown:
            raise ToolError(f"{CONFIG_NAME}: unknown keys {sorted(unknown)}")
        for entry in raw.get("reported", []):
            if set(entry) != REPORTED_KEYS or not all(isinstance(value, str) and value.strip() for value in entry.values()):
                raise ToolError(f"{CONFIG_NAME}: an entry under `reported` needs the texts {sorted(REPORTED_KEYS)}")
        if not set(raw.get("duplicate", {})) <= DUPLICATE_KEYS:
            raise ToolError(f"{CONFIG_NAME}: `duplicate` can only set {sorted(DUPLICATE_KEYS)}")
        return cls(**{key: tuple(value) if isinstance(value, list) else value for key, value in raw.items()})

