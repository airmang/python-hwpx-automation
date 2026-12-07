# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, MutableMapping
from typing import Any

from ..configuration import env_int
from ..masking import masked_cut
from ..workspace import WorkspaceResolver


class BoundedExpiringStore(MutableMapping[str, Any]):
    """A process-local mapping with an entry limit and a time-to-live.

    Long-lived servers keep per-request state here (analysis plans, replay
    results). Without a bound that state grows with every call. The oldest
    entry is dropped when the limit is reached, and an entry older than
    ``ttl_seconds`` behaves as if it had never been stored.
    """

    def __init__(
        self,
        *,
        max_entries: int,
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.RLock()

    def _purge(self) -> None:
        deadline = self._clock() - self.ttl_seconds
        while self._items:
            key, (stored_at, _) = next(iter(self._items.items()))
            if stored_at > deadline:
                break
            del self._items[key]

    def __getitem__(self, key: str) -> Any:
        with self._lock:
            self._purge()
            return self._items[key][1]

    def __setitem__(self, key: str, value: Any) -> None:
        with self._lock:
            self._purge()
            self._items.pop(key, None)
            self._items[key] = (self._clock(), value)
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)

    def __delitem__(self, key: str) -> None:
        with self._lock:
            del self._items[key]

    def __iter__(self) -> Iterator[str]:
        with self._lock:
            self._purge()
            return iter(list(self._items))

    def __len__(self) -> int:
        with self._lock:
            self._purge()
            return len(self._items)


def default_max_chars() -> int:
    return max(1, env_int("MAX_CHARS", 10000))


MAX_CHARS = default_max_chars()


def resolve_path(filename: str) -> str:
    return str(WorkspaceResolver.from_environment().resolve(filename, must_exist=False))


def truncate_response(text: str, max_chars: int = None) -> dict:
    if max_chars is None:
        max_chars = default_max_chars()
    total = len(text)
    if total <= max_chars:
        return {"text": text, "total_chars": total, "truncated": False}
    return {
        "text": masked_cut(text, max_chars),
        "total_chars": total,
        "truncated": True,
    }


_MAX_SAFE_REGEX_LENGTH = 256


def _sre_parser() -> Any:
    """The stdlib regex parser: ``re._parser`` from Python 3.11, ``sre_parse`` on 3.10."""

    try:
        import re._parser as parser  # type: ignore[import-not-found]
    except ImportError:  # Python 3.10
        import sre_parse as parser  # type: ignore[no-redef]
    return parser


# One rule decides whether a caller's regex can backtrack exponentially: inside
# a repetition that may run more than once, no step may be able to match the
# same text in two ways. That covers a nested quantifier (``(a+)+``) and an
# alternation whose branches can start alike or match nothing (``(a|a)*``,
# ``(a|ab)*``, ``(ab|[a-z]c)*``). The first-character sets are computed from the
# parsed tree; anything the analysis cannot pin down counts as overlapping.
_NESTED_QUANTIFIER = "unsafe nested quantifiers"
_AMBIGUOUS_ALTERNATION = "unsafe alternation inside a repetition (branches can match alike or match nothing)"
_ANY_CHAR = ("any",)
_COMPLEMENT_CATEGORIES = {
    frozenset({"CATEGORY_DIGIT", "CATEGORY_NOT_DIGIT"}),
    frozenset({"CATEGORY_SPACE", "CATEGORY_NOT_SPACE"}),
    frozenset({"CATEGORY_WORD", "CATEGORY_NOT_WORD"}),
}
_CATEGORY_PATTERNS = {
    "CATEGORY_DIGIT": r"\d",
    "CATEGORY_NOT_DIGIT": r"\D",
    "CATEGORY_SPACE": r"\s",
    "CATEGORY_NOT_SPACE": r"\S",
    "CATEGORY_WORD": r"\w",
    "CATEGORY_NOT_WORD": r"\W",
}


def _repeat_ops(sre_parser: Any) -> set[Any]:
    ops = {sre_parser.MAX_REPEAT, sre_parser.MIN_REPEAT}
    possessive = getattr(sre_parser, "POSSESSIVE_REPEAT", None)
    if possessive is not None:
        ops.add(possessive)
    return ops


def _first_atoms(parsed: Any, sre_parser: Any) -> tuple[set[tuple[Any, ...]], bool]:
    """The atoms a match of ``parsed`` can start with, and whether it can match empty."""

    atoms: set[tuple[Any, ...]] = set()
    repeat_ops = _repeat_ops(sre_parser)
    for op, av in parsed:
        if op == sre_parser.LITERAL:
            atoms.add(("lit", av))
            return atoms, False
        if op == sre_parser.IN:
            if any(item_op == sre_parser.NEGATE for item_op, _ in av):
                atoms.add(_ANY_CHAR)
            else:
                for item_op, item_av in av:
                    if item_op == sre_parser.LITERAL:
                        atoms.add(("lit", item_av))
                    elif item_op == sre_parser.RANGE:
                        atoms.add(("range", item_av[0], item_av[1]))
                    elif item_op == sre_parser.CATEGORY:
                        atoms.add(("cat", str(item_av)))
                    else:
                        atoms.add(_ANY_CHAR)
            return atoms, False
        if op in (sre_parser.ANY, sre_parser.NOT_LITERAL):
            atoms.add(_ANY_CHAR)
            return atoms, False
        if op in (sre_parser.AT, sre_parser.ASSERT, sre_parser.ASSERT_NOT):
            continue  # zero width
        if op == sre_parser.SUBPATTERN:
            sub_atoms, nullable = _first_atoms(av[3], sre_parser)
        elif getattr(sre_parser, "ATOMIC_GROUP", None) is not None and op == sre_parser.ATOMIC_GROUP:
            sub_atoms, nullable = _first_atoms(av, sre_parser)
        elif op == sre_parser.BRANCH:
            sub_atoms, nullable = set(), False
            for branch in av[1]:
                branch_atoms, branch_nullable = _first_atoms(branch, sre_parser)
                sub_atoms |= branch_atoms
                nullable = nullable or branch_nullable
        elif op in repeat_ops:
            min_count, _max_count, subpattern = av
            sub_atoms, nullable = _first_atoms(subpattern, sre_parser)
            nullable = nullable or min_count == 0
        else:  # back references, conditionals: unknown
            atoms.add(_ANY_CHAR)
            return atoms, True
        atoms |= sub_atoms
        if not nullable:
            return atoms, False
    return atoms, True


def _char_in_atom(char: str, atom: tuple[Any, ...], ignore_case: bool) -> bool:
    variants = {char, char.lower(), char.upper()} if ignore_case else {char}
    for variant in variants:
        code = ord(variant)
        kind = atom[0]
        if kind == "any":
            return True
        if kind == "lit" and code == atom[1]:
            return True
        if kind == "range" and atom[1] <= code <= atom[2]:
            return True
        if kind == "cat" and re.fullmatch(_CATEGORY_PATTERNS.get(atom[1], "."), variant):
            return True
    return False


def _atoms_overlap(left: tuple[Any, ...], right: tuple[Any, ...], ignore_case: bool) -> bool:
    if left[0] == "lit":
        return _char_in_atom(chr(left[1]), right, ignore_case)
    if right[0] == "lit":
        return _char_in_atom(chr(right[1]), left, ignore_case)
    if left[0] == "range" and right[0] == "range" and not ignore_case:
        return left[1] <= right[2] and right[1] <= left[2]
    if left[0] == "cat" and right[0] == "cat":
        return frozenset({left[1], right[1]}) not in _COMPLEMENT_CATEGORIES
    return True  # ranges against categories, case-folded ranges, any: assume they meet


def _branches_ambiguous(branches: Any, sre_parser: Any, ignore_case: bool) -> bool:
    firsts: list[set[tuple[Any, ...]]] = []
    for branch in branches:
        atoms, nullable = _first_atoms(branch, sre_parser)
        if nullable:
            return True
        for earlier in firsts:
            if any(_atoms_overlap(a, b, ignore_case) for a in atoms for b in earlier):
                return True
        firsts.append(atoms)
    return False


def _unsafe_regex_reason(
    parsed: Any, *, inside_repeat: bool = False, ignore_case: bool = False
) -> str | None:
    sre_parser = _sre_parser()
    repeat_ops = _repeat_ops(sre_parser)

    for op, av in parsed:
        if op in repeat_ops:
            min_count, max_count, subpattern = av
            multi_repeat = max_count == sre_parser.MAXREPEAT or max_count > 1
            if inside_repeat and (multi_repeat or min_count == 0):
                return _NESTED_QUANTIFIER
            reason = _unsafe_regex_reason(
                subpattern, inside_repeat=inside_repeat or multi_repeat, ignore_case=ignore_case
            )
            if reason:
                return reason
        elif op == sre_parser.SUBPATTERN:
            _group, add_flags, del_flags, subpattern = av
            scoped_ignore_case = bool(
                (ignore_case or add_flags & re.IGNORECASE) and not del_flags & re.IGNORECASE
            )
            reason = _unsafe_regex_reason(
                subpattern, inside_repeat=inside_repeat, ignore_case=scoped_ignore_case
            )
            if reason:
                return reason
        elif getattr(sre_parser, "ATOMIC_GROUP", None) is not None and op == sre_parser.ATOMIC_GROUP:
            reason = _unsafe_regex_reason(av, inside_repeat=inside_repeat, ignore_case=ignore_case)
            if reason:
                return reason
        elif op == sre_parser.BRANCH:
            if inside_repeat and _branches_ambiguous(av[1], sre_parser, ignore_case):
                return _AMBIGUOUS_ALTERNATION
            for branch in av[1]:
                reason = _unsafe_regex_reason(branch, inside_repeat=inside_repeat, ignore_case=ignore_case)
                if reason:
                    return reason
        elif op in (sre_parser.ASSERT, sre_parser.ASSERT_NOT):
            reason = _unsafe_regex_reason(av[1], inside_repeat=inside_repeat, ignore_case=ignore_case)
            if reason:
                return reason
    return None


def compile_safe_regex(
    pattern: str,
    *,
    max_length: int = _MAX_SAFE_REGEX_LENGTH,
) -> re.Pattern[str]:
    """Compile a caller-supplied regex after enforcing a length limit and rejecting
    patterns that can backtrack exponentially (see ``_unsafe_regex_reason``)."""

    if not isinstance(pattern, str):
        raise ValueError("regex pattern must be a string")
    if len(pattern) > max_length:
        raise ValueError(
            f"regex pattern exceeds maximum length of {max_length} characters"
        )
    parsed = _sre_parser().parse(pattern)
    ignore_case = bool(parsed.state.flags & re.IGNORECASE)
    reason = _unsafe_regex_reason(parsed, ignore_case=ignore_case)
    if reason is not None:
        raise ValueError(f"regex pattern contains {reason}")
    return re.compile(pattern)
