from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
from functools import cached_property
from collections.abc import Callable, Hashable, Iterator

from negentropy.codebase import Codebase
from negentropy.config import CONFIG_NAME, budget_lines, matches
from negentropy.dependencies import PATHS, Manifest, manifest, named, segments
from negentropy.finding import Finding
from negentropy.rules import Rule, Rulebook, Selector
from negentropy.structure import (
    closest, code_tokens, field_of, overlaps, repeats, resemblances, shape_of, significant_digits, with_renamed_variables,
)
from negentropy.syntax import Match, parse


def without(text: str, allowed: str) -> str:
    return text.translate({ord(char): None for char in allowed}) if allowed else text


def column_of(text: str, allowed: str, shown: int) -> int:
    if not allowed:
        return shown
    kept = [column for column, char in enumerate(text) if char not in allowed]
    return kept[shown] if shown < len(kept) else len(text)


Pair = tuple[Match, Match, str]


def identical(shaped: list[tuple[Match, Hashable]]) -> tuple[list[Pair], list[tuple[Match, Hashable]]]:
    first: dict[Hashable, Match] = {}
    reported: list[Pair] = []
    for match, shape in shaped:
        if shape in first:
            reported.append((match, first[shape], "identical to"))
        else:
            first[shape] = match
    return reported, [(match, shape) for shape, match in first.items()]


def similar(distinct: list[tuple[Match, Hashable]], compare: Callable, least: float) -> list[Pair]:
    pairs = compare([shape for _, shape in distinct], least)
    return [(distinct[other][0], distinct[one][0], f"{int(100 * ratio)} percent identical to") for other, one, ratio in closest(pairs)]


def names_of(selector: Selector, text: str) -> str:
    characters = sorted(set("".join(selector.line.findall(text))))
    return ", ".join(f"U+{ord(char):04X} {unicodedata.name(char, 'UNNAMED')}" for char in characters)


class Engine:
    def __init__(self, codebase: Codebase, book: Rulebook | None = None):
        self.codebase = codebase
        self.book = book or Rulebook.load(codebase.root, codebase.config)
        self.matched: set[int] = set()
        self.spans: dict[str, dict[str, tuple[list[int], list[int]]]] = {}
        self.whole: dict[tuple[str, str], bool] = {}

    @cached_property
    def parsed(self) -> dict[Selector, list[Match]]:
        of_rules = [selector for rule in self.book.about("codebase") for selector in rule.every_selector]
        of_scopes = [selector for scope in self.book.scopes.values() for selector in scope.selectors]
        syntactic = [selector for selector in of_rules + of_scopes if selector.rule is not None]
        return parse(self.codebase.root, self.codebase.files, syntactic, self.book.languages)

    def ranges(self, name: str) -> dict[str, tuple[list[int], list[int]]]:
        if name not in self.spans:
            spans: dict[str, list[tuple[int, int]]] = {}
            for selector in self.book.scopes[name].selectors:
                for match in self.selected(selector):
                    spans.setdefault(match.path, []).append((match.start, match.end))
            self.spans[name] = {}
            for path, listed in spans.items():
                starts, ends = [], []
                for start, end in sorted(listed):
                    if ends and start <= ends[-1]:
                        ends[-1] = max(ends[-1], end)
                    else:
                        starts.append(start)
                        ends.append(end)
                self.spans[name][path] = (starts, ends)
        return self.spans[name]

    def inside(self, name: str, match: Match) -> bool:
        if (name, match.path) not in self.whole:
            scope = self.book.scopes[name]
            self.whole[(name, match.path)] = scope.everywhere or matches(match.path, scope.paths)
        if self.whole[(name, match.path)]:
            return True
        if match.start is None or match.path not in self.ranges(name):
            return False
        starts, ends = self.ranges(name)[match.path]
        index = bisect_right(starts, match.start) - 1
        return index >= 0 and match.start < ends[index]

    def line(self, path: str, number: int, text: str, column: int | None = None) -> Match:
        column = len(text) - len(text.lstrip()) if column is None else column
        starts = self.codebase.starts(path)
        start = starts[min(number, len(starts)) - 1] + len(text[:column].encode("utf-8"))
        return Match(path, (number,), text, start, start + len(text[column:].encode("utf-8")))

    def raw(self, selector: Selector) -> Iterator[Match]:
        files = self.codebase.files
        if selector.rule is not None:
            yield from self.parsed[selector]
        elif selector.file:
            yield from (Match(path, (1,), path) for path in files if matches(path, selector.file))
        else:
            allowed = getattr(self.codebase.config, selector.allow) if selector.allow else ""
            for path, lines in self.codebase.texts.items():
                if selector.files and not matches(path, selector.files):
                    continue
                for number, text in enumerate(lines, start=1):
                    shown = without(text, allowed)
                    hit = selector.line.search(shown)
                    if hit:
                        yield replace(self.line(path, number, text, column_of(text, allowed, hit.start())), text=shown)

    def selected(self, selector: Selector) -> Iterator[Match]:
        for match in self.raw(selector):
            if selector.matches and not selector.matches.search(match.text):
                continue
            if any(pattern.search(match.text) for pattern in selector.unless):
                continue
            digits = significant_digits(match.text) if selector.digits_over or selector.digits_up_to else 0
            if selector.digits_over is not None and digits <= selector.digits_over:
                continue
            if selector.digits_up_to is not None and digits > selector.digits_up_to:
                continue
            if all(self.inside(name, match) for name in selector.within) and not any(
                self.inside(name, match) for name in selector.outside
            ):
                yield match

    def located(self, match: Match) -> str:
        lines = self.codebase.texts.get(match.path, [])
        source = lines[match.lines[0] - 1] if match.lines[0] <= len(lines) else ""
        return f"{match.path}: {source}"

    def allowed(self, rule: Rule, match: Match) -> bool:
        patterns = self.codebase.config.allow.get(rule.name, ())
        return any(re.search(pattern, self.located(match)) for pattern in patterns)

    def reason(self, rule: Rule, match: Match) -> str:
        for index, entry in enumerate(self.codebase.config.reported):
            if entry["check"] == rule.name and re.search(entry["match"], self.located(match)):
                self.matched.add(index)
                return entry["reason"]
        return ""

    def found(self, rule: Rule, selector: Selector) -> Iterator[Match]:
        return (match for match in self.selected(selector) if not self.allowed(rule, match))

    def each(self, rule: Rule) -> Iterator[Finding]:
        seen = set()
        for selector in rule.selectors:
            for match in self.found(rule, selector):
                detail = names_of(selector, match.text) if selector.names else selector.detail
                reason = self.reason(rule, match)
                for line in match.lines:
                    if (match.path, line) not in seen:
                        seen.add((match.path, line))
                        yield Finding(rule.name, match.path, line, detail, reason)

    def unique(self, rule: Rule) -> Iterator[Finding]:
        found = [match for selector in rule.selectors for match in self.found(rule, selector)]
        shaped = [(match, with_renamed_variables(match.text)) for match in sorted(found, key=lambda match: (match.path, match.lines[0]))]
        reported, distinct = identical([(match, shape) for match, shape in shaped if len(shape) >= rule.tokens])
        if rule.similar:
            long = [
                (match, shape)
                for match, shape in distinct
                if len(shape) >= rule.similar_tokens and not any(self.inside(name, match) for name in rule.similar_outside)
            ]
            reported += similar(long, resemblances, rule.similar)
        reported += self.data_types(rule)
        for match, original, relation in reported:
            detail = f"{relation} {original.path}:{original.lines[0]}"
            yield Finding(rule.name, match.path, match.lines[0], detail, self.reason(rule, match))
        if rule.similar:
            functions = [match for selector in rule.selectors for match in self.raw(selector)]
            yield from self.fragments(rule, {match.path for match in found}, functions, [match for match, _, _ in reported])

    def data_types(self, rule: Rule) -> list[Pair]:
        types = sorted((match for selector in rule.types for match in self.found(rule, selector)), key=lambda match: (match.path, match.start))
        spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for index, match in enumerate(types):
            spans[match.path].append((match.start, index))
        fields: dict[int, set[tuple[str, str]]] = defaultdict(set)
        for match in (match for selector in rule.type_fields for match in self.selected(selector)):
            listed = spans.get(match.path, [])
            position = bisect_right(listed, (match.start, len(types))) - 1
            while position >= 0 and types[listed[position][1]].end < match.end:
                position -= 1
            field = field_of(match.text)
            if position >= 0 and field:
                fields[listed[position][1]].add(field)
        shaped = [(match, frozenset(fields[index])) for index, match in enumerate(types)]
        reported, distinct = identical([(match, shape) for match, shape in shaped if len(shape) >= rule.fields])
        if rule.similar:
            reported += similar(distinct, overlaps, rule.similar)
        return reported

    def fragments(self, rule: Rule, paths: set[str], functions: list[Match], reported: list[Match]) -> Iterator[Finding]:
        places: list[tuple[str, list[int]]] = []
        shapes: list[tuple[str, ...]] = []
        bounds: dict[str, set[int]] = defaultdict(set)
        for function in functions:
            bounds[function.path] |= {function.lines[0], function.lines[-1] + 1}
        for path in sorted(paths):
            lines = self.codebase.texts.get(path, [])
            excluded = {
                number
                for number, text in enumerate(lines, start=1)
                if text.strip() and any(self.inside(name, self.line(path, number, text)) for name in rule.similar_outside)
            }
            cuts = sorted(bounds[path] | excluded | {number + 1 for number in excluded} | {1, len(lines) + 1})
            for first, after in zip(cuts, cuts[1:]):
                if first in excluded:
                    continue
                stretch = "\n".join(lines[first - 1 : after - 1])
                tokens, numbers, line, counted = [], [], first, 0
                for token in code_tokens(stretch):
                    line += stretch.count("\n", counted, token.start())
                    counted = token.start()
                    tokens.append(token.group())
                    numbers.append(line)
                if len(tokens) >= rule.similar_tokens:
                    places.append((path, numbers))
                    shapes.append(shape_of(tokens, numbered=False))
        claimed = {(match.path, match.lines[0], match.lines[-1]) for match in reported}
        for repeat in sorted(repeats(shapes, rule.tokens, rule.similar, rule.similar_tokens), key=lambda repeat: -repeat.size):
            (path, numbers), (original, before) = places[repeat.copy], places[repeat.original]
            first, last = numbers[repeat.copy_start], numbers[repeat.copy_end - 1]
            if any(path == other and first <= end and start <= last for other, start, end in claimed):
                continue
            claimed.add((path, first, last))
            match = Match(path, (first,), "")
            if self.allowed(rule, match):
                continue
            percent = "" if repeat.ratio == 1 else f" {int(100 * repeat.ratio)} percent"
            span = f"{before[repeat.start]}-{before[repeat.end - 1]}"
            detail = f"{last - first + 1} lines{percent} identical to {original}:{span}"
            yield Finding(rule.name, path, first, detail, self.reason(rule, match))

    def code_lines(self, rule: Rule) -> dict[str, int]:
        per_path = Counter(match.path for selector in rule.selectors for match in self.selected(selector))
        return {
            group: sum(count for path, count in per_path.items() if matches(path, (group,)))
            for group in self.codebase.config.budget
        }

    def budget(self, rule: Rule) -> Iterator[Finding]:
        budgets = self.codebase.config.budget
        if not budgets:
            return
        lines = budget_lines("\n".join(self.codebase.texts.get(CONFIG_NAME, [])))
        for group, count in self.code_lines(rule).items():
            allowed = budgets[group]
            if count == allowed:
                continue
            side = f"{count - allowed} over" if count > allowed else f"{allowed - count} under"
            match = Match(CONFIG_NAME, (lines.get(group, 1),), "")
            detail = f"{group}: {count} code lines, {side} the budget of {allowed}"
            yield Finding(rule.name, CONFIG_NAME, match.lines[0], detail, self.reason(rule, match))

    @cached_property
    def manifests(self) -> list[Manifest]:
        found = (manifest(path, lines) for path, lines in self.codebase.texts.items())
        return [entry for entry in found if entry]

    def imported(self, selectors: tuple[Selector, ...]) -> list[tuple[Match, str]]:
        found = [
            (match, path)
            for selector in selectors
            for match in self.selected(selector)
            for path in PATHS[selector.languages[0]](match.text)
        ]
        return sorted(found, key=lambda item: (item[0].path, item[0].lines[0]))

    def imports(self, rule: Rule) -> Iterator[Finding]:
        entries = self.codebase.config.imports
        if not entries:
            return
        keys = sorted(((segments(key), key) for key in entries), key=lambda item: -len(item[0]))
        seen = set()
        for match, path in self.imported(rule.selectors):
            parts = segments(path)
            key = next((key for prefix, key in keys if parts[: len(prefix)] == prefix), None)
            if key is None or matches(match.path, entries[key]) or self.allowed(rule, match):
                continue
            detail = f"{key} may only be used in {', '.join(entries[key]) or 'no path'}"
            if (match.path, match.lines[0], key) not in seen:
                seen.add((match.path, match.lines[0], key))
                yield Finding(rule.name, match.path, match.lines[0], detail, self.reason(rule, match))
        internal = {named(entry.package) for entry in self.manifests if entry.package}
        entered = {named(key) for key in entries}
        for entry in self.manifests:
            for dependency in entry.dependencies:
                if named(dependency.package) in internal or named(dependency.key) in entered:
                    continue
                match = Match(entry.path, (dependency.line,), "")
                if not self.allowed(rule, match):
                    detail = f"{dependency.key} has no entry under `imports`"
                    yield Finding(rule.name, entry.path, dependency.line, detail, self.reason(rule, match))

    def unmatched(self, rule: Rule) -> Iterator[Finding]:
        lines = self.codebase.texts.get(CONFIG_NAME, [])
        headers = [n for n, text in enumerate(lines, start=1) if re.match(r"\s*\[\[reported\]\]", text)]
        for index, entry in enumerate(self.codebase.config.reported):
            if index not in self.matched:
                line = headers[index] if index < len(headers) else 1
                yield Finding(rule.name, CONFIG_NAME, line, f"{entry['check']}: {entry['match']}")

    def findings(self) -> list[Finding]:
        rules = self.book.about("codebase")
        kinds = {"each": self.each, "unique": self.unique, "budget": self.budget, "imports": self.imports}
        found = [finding for rule in rules if rule.kind in kinds for finding in kinds[rule.kind](rule)]
        return found + [finding for rule in rules if rule.kind == "unmatched" for finding in self.unmatched(rule)]


def findings(codebase: Codebase) -> list[Finding]:
    return Engine(codebase).findings()
