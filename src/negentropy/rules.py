from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from negentropy.config import Config
from negentropy.finding import ToolError

PACKAGE = Path(__file__).resolve().parent
SELECTOR_KEYS = {
    "language", "rule", "line", "file", "files", "allow", "names", "after_subject", "prose",
    "matches", "unless", "in", "not_in", "detail", "digits_over", "digits_up_to",
}
SHARED_KEYS = {"matches", "unless", "in", "not_in", "detail", "digits_over", "digits_up_to"}
RULE_KEYS = SHARED_KEYS | {
    "name", "message", "cleanup", "phase", "kind", "subject", "select", "tokens", "similar", "similar_tokens", "similar_not_in", "unless_subject",
    "fields", "select_types", "select_fields",
}
KINDS = {"each", "unique", "budget", "imports", "unmatched"}


def read_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def listed(value) -> tuple:
    if value is None:
        return ()
    return tuple(value) if isinstance(value, (list, tuple)) else (value,)


@dataclass(frozen=True, eq=False)
class Selector:
    languages: tuple[str, ...] = ()
    rule: dict | None = None
    line: re.Pattern | None = None
    file: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    allow: str | None = None
    names: bool = False
    after_subject: bool = False
    prose: bool = False
    matches: re.Pattern | None = None
    unless: tuple[re.Pattern, ...] = ()
    within: tuple[str, ...] = ()
    outside: tuple[str, ...] = ()
    detail: str = ""
    digits_over: int | None = None
    digits_up_to: int | None = None

    @classmethod
    def of(cls, raw: dict, shared: dict, source: str) -> Selector:
        unknown = set(raw) - SELECTOR_KEYS
        if unknown:
            raise ToolError(f"{source}: a selector has unknown keys {sorted(unknown)}")
        if sum(key in raw for key in ("rule", "line", "file")) != 1:
            raise ToolError(f"{source}: a selector must have exactly one of the keys rule, line and file")
        merged = {**shared, **raw}
        return cls(
            languages=listed(raw.get("language")),
            rule=raw.get("rule"),
            line=re.compile(raw["line"]) if "line" in raw else None,
            file=listed(raw.get("file")),
            files=listed(raw.get("files")),
            allow=raw.get("allow"),
            names=bool(raw.get("names")),
            after_subject=bool(raw.get("after_subject")),
            prose=bool(raw.get("prose")),
            matches=re.compile(merged["matches"]) if "matches" in merged else None,
            unless=tuple(re.compile(text) for text in listed(shared.get("unless")) + listed(raw.get("unless"))),
            within=listed(shared.get("in")) + listed(raw.get("in")),
            outside=listed(shared.get("not_in")) + listed(raw.get("not_in")),
            detail=merged.get("detail", ""),
            digits_over=merged.get("digits_over"),
            digits_up_to=merged.get("digits_up_to"),
        )


def selectors(raw: dict, source: str, key: str = "select") -> tuple[Selector, ...]:
    shared = {name: raw[name] for name in SHARED_KEYS if name in raw}
    return tuple(Selector.of(entry, shared, source) for entry in raw.get(key, []))


@dataclass(frozen=True, eq=False)
class Rule:
    name: str
    message: str
    kind: str = "each"
    subjects: tuple[str, ...] = ("codebase",)
    selectors: tuple[Selector, ...] = ()
    tokens: int = 0
    similar: float = 0.0
    similar_tokens: int = 0
    similar_outside: tuple[str, ...] = ()
    fields: int = 0
    types: tuple[Selector, ...] = ()
    type_fields: tuple[Selector, ...] = ()
    unless_subject: re.Pattern | None = None
    cleanup: str = ""
    phase: str = ""

    @classmethod
    def load(cls, path: Path) -> Rule:
        raw = read_yaml(path)
        source = path.name
        unknown = set(raw) - RULE_KEYS
        if unknown or "name" not in raw or "message" not in raw:
            raise ToolError(f"{source}: a check needs a name and a message; unknown keys: {sorted(unknown)}")
        kind = raw.get("kind", "each")
        if kind not in KINDS:
            raise ToolError(f"{source}: kind must be one of {sorted(KINDS)}")
        return cls(
            name=raw["name"],
            message=raw["message"],
            kind=kind,
            subjects=listed(raw.get("subject", "codebase")),
            selectors=selectors(raw, source),
            tokens=raw.get("tokens", 0),
            similar=raw.get("similar", 0.0),
            similar_tokens=raw.get("similar_tokens", 0),
            similar_outside=listed(raw.get("similar_not_in")),
            fields=raw.get("fields", 0),
            types=selectors(raw, source, "select_types"),
            type_fields=selectors(raw, source, "select_fields"),
            unless_subject=re.compile(raw["unless_subject"]) if "unless_subject" in raw else None,
            cleanup=raw.get("cleanup", ""),
            phase=raw.get("phase", ""),
        )

    @property
    def every_selector(self) -> tuple[Selector, ...]:
        return self.selectors + self.types + self.type_fields


@dataclass(frozen=True, eq=False)
class Scope:
    paths: tuple[str, ...] = ()
    selectors: tuple[Selector, ...] = ()
    everywhere: bool = False


@dataclass(frozen=True)
class Phase:
    name: str
    reason: str


@dataclass(frozen=True, eq=False)
class Rulebook:
    rules: tuple[Rule, ...]
    phases: tuple[Phase, ...]
    scopes: dict[str, Scope]
    languages: dict[str, list[str]]
    terms: str = ""
    reported: str = ""

    @classmethod
    def load(cls, root: Path, config: Config) -> Rulebook:
        base = read_yaml(PACKAGE / "base.yml")
        phases = tuple(Phase(entry["name"], entry["reason"]) for entry in base["phases"])
        rules = [
            replace(Rule.load(PACKAGE / "checks" / f"{name}.yml"), phase=entry["name"])
            for entry in base["phases"]
            for name in entry["checks"]
        ]
        rules = [replace(rule, **config.duplicate) if rule.name == "duplicate" else rule for rule in rules]
        for directory in config.rules:
            for path in sorted((root / directory).glob("*.yml")):
                own = Rule.load(path)
                rules.append(replace(own, phase=own.phase or base["own_phase"]))
        order = [phase.name for phase in phases]
        misplaced = sorted(rule.name for rule in rules if rule.phase not in order)
        if misplaced:
            raise ToolError(f"the checks {misplaced} name a phase that does not exist; the phases are {order}")
        rules.sort(key=lambda rule: order.index(rule.phase))
        names = [rule.name for rule in rules]
        excepted = set(config.allow) | {entry["check"] for entry in config.reported}
        unknown = (set(config.off) | excepted) - set(names)
        if unknown or len(names) != len(set(names)):
            raise ToolError(f"check names must be unique, and `off`, `allow` and `reported` may only name existing checks; unknown: {sorted(unknown)}")
        scopes = {}
        for name, raw in base["scopes"].items():
            configured = getattr(config, raw["config"]) if "config" in raw else None
            fallback = raw.get("default")
            paths = configured if configured is not None else fallback
            scopes[name] = Scope(
                paths=listed(raw.get("paths")) + listed(paths),
                selectors=selectors(raw, f"scope {name}"),
                everywhere="config" in raw and paths is None,
            )
        book = cls(tuple(rule for rule in rules if rule.name not in config.off), phases, scopes, base["languages"], base["terms"], base["reported"])
        for rule in book.rules:
            for named in [selector.within + selector.outside for selector in rule.every_selector] + [rule.similar_outside]:
                missing = set(named) - set(scopes)
                if missing:
                    raise ToolError(f"{rule.name}: unknown scopes {sorted(missing)}; the existing scopes are {sorted(scopes)}")
        return book

    def about(self, subject: str) -> list[Rule]:
        return [rule for rule in self.rules if subject in rule.subjects]
