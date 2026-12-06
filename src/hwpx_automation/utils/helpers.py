# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, MutableMapping, Sequence
from typing import Any

from ..configuration import env_int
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
        "text": text[:max_chars],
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


def _branch_leading_ranges(branch: Any, sre_parser: Any) -> tuple[tuple[int, int], ...] | None:
    """Extract deterministic leading character-ordinal ranges of *branch*, or ``None`` if nullable/complex."""

    if not branch:
        return None
    op, av = branch[0]
    if op == sre_parser.LITERAL:
        code = int(av)
        return ((code, code),)
    if op == sre_parser.IN:
        if av and av[0][0] == sre_parser.NEGATE:
            return None
        ranges: list[tuple[int, int]] = []
        for item_op, item_av in av:
            if item_op == sre_parser.LITERAL:
                code = int(item_av)
                ranges.append((code, code))
            elif item_op == sre_parser.RANGE:
                ranges.append((int(item_av[0]), int(item_av[1])))
            else:
                return None
        return tuple(sorted(ranges)) if ranges else None
    if op == sre_parser.SUBPATTERN:
        return _branch_leading_ranges(av[3], sre_parser)
    return None


def _branches_overlap(branches: Sequence[Any], sre_parser: Any) -> bool:
    """Return True if any branch inside an alternation can match empty or share a start char."""

    seen: list[tuple[int, int]] = []
    for branch in branches:
        ranges = _branch_leading_ranges(branch, sre_parser)
        if not ranges:
            return True
        for lo, hi in ranges:
            for prev_lo, prev_hi in seen:
                if lo <= prev_hi and prev_lo <= hi:
                    return True
        seen.extend(ranges)
    return False


def _sequence_contains_any_wildcard(subpattern: Any, sre_parser: Any) -> bool:
    for op, av in subpattern:
        if op == sre_parser.ANY:
            return True
        if op == sre_parser.SUBPATTERN and _sequence_contains_any_wildcard(av[3], sre_parser):
            return True
    return False


def _find_unsafe_regex_reason(
    parsed: Any,
    sre_parser: Any,
    *,
    inside_repeat: bool = False,
    repeat_groups: set[int] | None = None,
) -> str | None:
    """Return an error tag ('nested' or 'backtracking') if *parsed* contains ReDoS hazards."""

    repeat_ops = {sre_parser.MAX_REPEAT, sre_parser.MIN_REPEAT}
    possessive = getattr(sre_parser, "POSSESSIVE_REPEAT", None)
    if possessive is not None:
        repeat_ops.add(possessive)

    active_repeat_groups = repeat_groups if repeat_groups is not None else set()
    consecutive_unbounded = 0
    total_unbounded = 0
    any_unbounded = 0

    for op, av in parsed:
        if op in repeat_ops:
            min_count, max_count, subpattern = av
            multi_repeat = max_count == sre_parser.MAXREPEAT or max_count > 1
            if inside_repeat and (multi_repeat or min_count == 0):
                return "nested"
            if max_count == sre_parser.MAXREPEAT:
                consecutive_unbounded += 1
                total_unbounded += 1
                if _sequence_contains_any_wildcard(subpattern, sre_parser):
                    any_unbounded += 1
                if consecutive_unbounded >= 3 or any_unbounded >= 3 or total_unbounded > 6:
                    return "backtracking"
            elif min_count != 0:
                consecutive_unbounded = 0
            nested_reason = _find_unsafe_regex_reason(
                subpattern,
                sre_parser,
                inside_repeat=inside_repeat or multi_repeat,
                repeat_groups=active_repeat_groups,
            )
            if nested_reason is not None:
                return nested_reason
        elif op == sre_parser.SUBPATTERN:
            consecutive_unbounded = 0
            group_id = av[0]
            sub = av[3]
            if group_id is not None and _sequence_has_multi_repeat(sub, sre_parser):
                active_repeat_groups.add(int(group_id))
            nested_reason = _find_unsafe_regex_reason(
                sub,
                sre_parser,
                inside_repeat=inside_repeat,
                repeat_groups=active_repeat_groups,
            )
            if nested_reason is not None:
                return nested_reason
        elif op == sre_parser.BRANCH:
            consecutive_unbounded = 0
            branches = av[1]
            if inside_repeat and len(branches) > 1 and _branches_overlap(branches, sre_parser):
                return "backtracking"
            for branch in branches:
                nested_reason = _find_unsafe_regex_reason(
                    branch,
                    sre_parser,
                    inside_repeat=inside_repeat,
                    repeat_groups=active_repeat_groups,
                )
                if nested_reason is not None:
                    return nested_reason
        elif op in (sre_parser.ASSERT, sre_parser.ASSERT_NOT):
            consecutive_unbounded = 0
            nested_reason = _find_unsafe_regex_reason(
                av[1],
                sre_parser,
                inside_repeat=inside_repeat,
                repeat_groups=active_repeat_groups,
            )
            if nested_reason is not None:
                return nested_reason
        elif op == sre_parser.GROUPREF:
            consecutive_unbounded = 0
            if inside_repeat or int(av) in active_repeat_groups:
                return "backtracking"
        elif op == sre_parser.GROUPREF_EXISTS:
            consecutive_unbounded = 0
            if inside_repeat or int(av[0]) in active_repeat_groups:
                return "backtracking"
            for sub in (av[1], av[2]):
                if sub:
                    nested_reason = _find_unsafe_regex_reason(
                        sub,
                        sre_parser,
                        inside_repeat=inside_repeat,
                        repeat_groups=active_repeat_groups,
                    )
                    if nested_reason is not None:
                        return nested_reason
        else:
            consecutive_unbounded = 0
    return None


def _sequence_has_multi_repeat(subpattern: Any, sre_parser: Any) -> bool:
    repeat_ops = {sre_parser.MAX_REPEAT, sre_parser.MIN_REPEAT}
    possessive = getattr(sre_parser, "POSSESSIVE_REPEAT", None)
    if possessive is not None:
        repeat_ops.add(possessive)
    for op, av in subpattern:
        if op in repeat_ops:
            _min_c, max_c, inner = av
            if max_c == sre_parser.MAXREPEAT or max_c > 1 or _sequence_has_multi_repeat(inner, sre_parser):
                return True
        elif op == sre_parser.SUBPATTERN and _sequence_has_multi_repeat(av[3], sre_parser):
            return True
        elif op == sre_parser.BRANCH and any(_sequence_has_multi_repeat(b, sre_parser) for b in av[1]):
            return True
    return False


def _regex_tree_has_nested_quantifier(parsed: Any, *, inside_repeat: bool = False) -> bool:
    return _find_unsafe_regex_reason(parsed, _sre_parser(), inside_repeat=inside_repeat) is not None


def compile_safe_regex(
    pattern: str,
    *,
    max_length: int = _MAX_SAFE_REGEX_LENGTH,
) -> re.Pattern[str]:
    """Compile a caller-supplied regex after enforcing length and ReDoS limits."""

    if not isinstance(pattern, str):
        raise ValueError("regex pattern must be a string")
    if len(pattern) > max_length:
        raise ValueError(
            f"regex pattern exceeds maximum length of {max_length} characters"
        )
    sre_parser = _sre_parser()
    parsed = sre_parser.parse(pattern)
    reason = _find_unsafe_regex_reason(parsed, sre_parser)
    if reason == "nested":
        raise ValueError("regex pattern contains unsafe nested quantifiers")
    if reason is not None:
        raise ValueError("regex pattern contains unsafe backtracking constructs")
    return re.compile(pattern)
