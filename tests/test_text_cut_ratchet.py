# SPDX-License-Identifier: Apache-2.0
"""Ratchet: a text is cut short for output through ``masked_cut`` only.

A handler that cut a text itself (``text[:limit]``) and masked afterwards let the first digits of a number
the cut ran through go out unmasked. ``masked_cut`` masks first when the call asked for masking. This
counts, per module, the slices ``x[:n]`` whose bound is named as a length budget (limit, chars, preview,
remaining); what is left is not text (lists of results, of child paths). A new one fails here: cut the
text with :func:`hwpx_automation.office.compliance.pii.masked_cut`, or, when it is not text, run
``python tests/test_text_cut_ratchet.py --update`` and say why in the commit.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "hwpx_automation"
LOCK = ROOT / "tests" / "data" / "text_cut_census.json"
_BUDGET = re.compile(r"limit|chars|preview|remaining", re.IGNORECASE)
_OWNER = "masking.py"  # masked_cut itself


def _names(node: ast.AST) -> str:
    return " ".join(
        part.id if isinstance(part, ast.Name) else part.attr
        for part in ast.walk(node)
        if isinstance(part, (ast.Name, ast.Attribute))
    )


def census() -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        module = path.relative_to(SOURCE).as_posix()
        if module == _OWNER:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.Slice)
            and node.slice.lower is None
            and node.slice.upper is not None
            and _BUDGET.search(_names(node.slice.upper))
        )
        if found:
            counts[module] = found
    return counts


def test_no_new_text_cut_outside_masked_cut() -> None:
    locked = json.loads(LOCK.read_text(encoding="utf-8"))
    grown = {module: (count, locked.get(module, 0)) for module, count in census().items() if count > locked.get(module, 0)}
    assert not grown, (
        "a new slice cut to a length budget (now, locked): "
        f"{grown}. Cut text with masked_cut so a masked call never returns the start of a number; "
        "if it is not text, update the lock (see this module's docstring)."
    )


if __name__ == "__main__" and "--update" in sys.argv:
    LOCK.write_text(json.dumps(census(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(LOCK.read_text(encoding="utf-8"))
