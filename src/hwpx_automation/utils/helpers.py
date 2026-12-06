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


def _regex_tree_has_nested_quantifier(parsed: Any, *, inside_repeat: bool = False) -> bool:
    sre_parser = _sre_parser()
    repeat_ops = {sre_parser.MAX_REPEAT, sre_parser.MIN_REPEAT}
    possessive = getattr(sre_parser, "POSSESSIVE_REPEAT", None)
    if possessive is not None:
        repeat_ops.add(possessive)

    for op, av in parsed:
        if op in repeat_ops:
            min_count, max_count, subpattern = av
            multi_repeat = max_count == sre_parser.MAXREPEAT or max_count > 1
            if inside_repeat and (multi_repeat or min_count == 0):
                return True
            if _regex_tree_has_nested_quantifier(
                subpattern,
                inside_repeat=inside_repeat or multi_repeat,
            ):
                return True
        elif op == sre_parser.SUBPATTERN:
            if _regex_tree_has_nested_quantifier(av[3], inside_repeat=inside_repeat):
                return True
        elif op == sre_parser.BRANCH:
            for branch in av[1]:
                if _regex_tree_has_nested_quantifier(branch, inside_repeat=inside_repeat):
                    return True
        elif op in (sre_parser.ASSERT, sre_parser.ASSERT_NOT):
            if _regex_tree_has_nested_quantifier(av[1], inside_repeat=inside_repeat):
                return True
    return False


def compile_safe_regex(
    pattern: str,
    *,
    max_length: int = _MAX_SAFE_REGEX_LENGTH,
) -> re.Pattern[str]:
    """Compile a caller-supplied regex after enforcing length and nested-quantifier limits."""

    if not isinstance(pattern, str):
        raise ValueError("regex pattern must be a string")
    if len(pattern) > max_length:
        raise ValueError(
            f"regex pattern exceeds maximum length of {max_length} characters"
        )
    parsed = _sre_parser().parse(pattern)
    if _regex_tree_has_nested_quantifier(parsed):
        raise ValueError("regex pattern contains unsafe nested quantifiers")
    return re.compile(pattern)
