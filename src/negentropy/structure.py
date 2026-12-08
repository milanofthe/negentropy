from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import combinations

SHINGLE_TOKENS = 6
COMMON_SHINGLE = 64
TOKEN = re.compile(
    r"""//[^\n]*|/\*.*?\*/|\br(\#+)".*?"\1|\#[^\n]*|'''.*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\\n])*'"""
    r"""|[A-Za-z_][A-Za-z_0-9]*|\d\w*(?:\.(?!\.)\w*)?(?:(?<=[eE])[+-]\d\w*)?|\S""",
    re.S,
)
FIELD = re.compile(r"(?:pub\b(?:\s*\([^)]*\))?\s*)?((?:r#)?\w+)\s*:(?!:)\s*(.+?)(?:\s*=.*)?", re.S)
KEPT = frozenset(
    "if else elif for while loop match return break continue in let mut fn def class try except finally raise "
    "with yield lambda not and or is as await async unsafe move ref where true false True False None".split()
)


def code_tokens(text: str) -> list[re.Match]:
    return [token for token in TOKEN.finditer(text) if not token.group().startswith(("//", "/*", "#"))]


def shape_of(tokens: list[str], numbered: bool = True) -> tuple[str, ...]:
    renamed: dict[str, int] = {}
    shape = []
    for index, token in enumerate(tokens):
        if not (token[0].isalpha() or token[0] == "_") or token in KEPT:
            shape.append(token)
        elif index + 1 < len(tokens) and tokens[index + 1] in ("(", "!"):
            shape.append(token)
        elif index and tokens[index - 1] in (".", ":") and tokens[index - 2 : index] != [".", "."]:
            shape.append(token)
        else:
            shape.append(f"${renamed.setdefault(token, len(renamed))}" if numbered else "$")
    return tuple(shape)


def with_renamed_variables(function: str) -> tuple[str, ...]:
    return shape_of([token.group() for token in code_tokens(function.partition("(")[2])])


def significant_digits(literal: str) -> int:
    mantissa = re.split(r"[eE]", re.sub(r"_|f32$|f64$|[jJ]$", "", literal))[0]
    return len(mantissa.replace(".", "").lstrip("0").rstrip("0"))


def resemblances(shapes: list[tuple[str, ...]], least: float) -> dict[tuple[int, int], float]:
    holders: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for number, shape in enumerate(shapes):
        for shingle in {shape[start : start + SHINGLE_TOKENS] for start in range(len(shape) - SHINGLE_TOKENS + 1)}:
            holders[shingle].append(number)
    candidates: dict[int, set[int]] = defaultdict(set)
    for members in holders.values():
        if len(members) <= COMMON_SHINGLE:
            for position, one in enumerate(members):
                for other in members[position + 1 :]:
                    candidates[other].add(one)
    found = {}
    compared = SequenceMatcher(None, autojunk=False)
    for other, ones in candidates.items():
        compared.set_seq2(shapes[other])
        for one in ones:
            compared.set_seq1(shapes[one])
            if compared.real_quick_ratio() >= least and compared.quick_ratio() >= least:
                ratio = compared.ratio()
                if ratio >= least:
                    found[(one, other)] = ratio
    return found


def closest(pairs: dict[tuple[int, int], float]) -> list[tuple[int, int, float]]:
    nearest: dict[int, tuple[float, int]] = {}
    for (one, other), ratio in pairs.items():
        nearest[other] = max(nearest.get(other, (0.0, one)), (ratio, one))
    return [(other, one, ratio) for other, (ratio, one) in sorted(nearest.items())]


def field_of(declaration: str) -> tuple[str, str] | None:
    found = FIELD.fullmatch(declaration.strip())
    return (found.group(1), "".join(found.group(2).split())) if found else None


def overlaps(sets: list[frozenset], least: float) -> dict[tuple[int, int], float]:
    holders: dict[object, list[int]] = defaultdict(list)
    for number, members in enumerate(sets):
        for member in members:
            holders[member].append(number)
    shared = Counter(pair for numbers in holders.values() for pair in combinations(numbers, 2))
    ratios = {(one, other): 2 * count / (len(sets[one]) + len(sets[other])) for (one, other), count in shared.items()}
    return {pair: ratio for pair, ratio in ratios.items() if ratio >= least}


@dataclass(frozen=True)
class Repeat:
    original: int
    start: int
    end: int
    copy: int
    copy_start: int
    copy_end: int
    matched: int

    @property
    def ratio(self) -> float:
        return 2 * self.matched / (self.end - self.start + self.copy_end - self.copy_start)

    @property
    def size(self) -> int:
        return min(self.end - self.start, self.copy_end - self.copy_start)

    def extended(self, start: int, copy_start: int, length: int) -> Repeat | None:
        overlap = max(0, self.end - start, self.copy_end - copy_start)
        end, copy_end = start + length, copy_start + length
        if overlap >= length or self.original == self.copy and self.copy_start < end:
            return None
        return replace(self, end=end, copy_end=copy_end, matched=self.matched + length - overlap)


def runs(texts: list[str], seed: int) -> dict[tuple[int, int], list[tuple[int, int, int]]]:
    first: dict[int, tuple[int, int]] = {}
    diagonals: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    for number, text in enumerate(texts):
        for start in range(len(text) - seed + 1):
            original, at = first.setdefault(hash(text[start : start + seed]), (number, start))
            if original != number or start - at >= seed:
                diagonals[(original, number, start - at)].append(at)
    found: dict[tuple[int, int], list[tuple[int, int, int]]] = defaultdict(list)
    for (original, copy, shift), starts in diagonals.items():
        begin = previous = starts[0]
        for start in starts[1:] + [None]:
            if start == previous + 1:
                previous = start
                continue
            length = previous - begin + seed
            if original != copy or shift >= length:
                found[(original, copy)].append((begin, begin + shift, length))
            begin = previous = start
    return found


def repeats(sequences: list[tuple[str, ...]], seed: int, least: float, size: int) -> list[Repeat]:
    codes: dict[str, str] = {}
    texts = ["".join(codes.setdefault(token, chr(len(codes))) for token in sequence) for sequence in sequences]
    found = []
    for (original, copy), listed in runs(texts, seed).items():
        chains: list[Repeat] = []
        for start, copy_start, length in sorted(listed):
            for index in range(len(chains) - 1, -1, -1):
                longer = chains[index].extended(start, copy_start, length)
                if longer is not None and longer.ratio >= least:
                    chains[index] = longer
                    break
            else:
                chains.append(Repeat(original, start, start + length, copy, copy_start, copy_start + length, length))
        found += [chain for chain in chains if chain.size >= size]
    return found
