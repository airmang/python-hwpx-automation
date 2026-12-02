# SPDX-License-Identifier: Apache-2.0
"""Ledger of what MCP tool descriptions claim, and which test checks each claim.

An agent reads a tool description as a promise about behavior.  The 2026-11
reliability audit sampled those sentences and found some no longer true and
some missing their condition (python-hwpx#833).  This script splits every
published tool description into sentences and keeps them in
``docs/tool-description-claims.json`` with the test ids that check them.

* ``--check`` fails when a ledger sentence is no longer in its description,
  when a description sentence is missing from the ledger, when a named test
  does not exist, or when the number of sentences without a test differs from
  the recorded ceiling.  The ceiling only goes down: covering a sentence means
  lowering it in the same change.
* ``--sync`` rewrites the ledger after descriptions changed: new sentences
  are added without tests, vanished sentences are dropped, tests of kept
  sentences are preserved, and the ceiling is set to the new count.  The diff
  of that rewrite is what a reviewer reads.

Run with the package importable (``PYTHONPATH=src``).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "docs" / "tool-description-claims.json"
SCHEMA = "hwpx.tool-description-claims.v1"

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=\S)")
_TEST_ID = re.compile(r"^(?P<file>[\w./-]+\.py)::(?P<name>test_\w+)(?:\[.*\])?$")


def description_claims(description: str) -> list[str]:
    """The prose sentences of one description, whitespace-normalized.

    Wrapped lines join the line before them, even when they open with a code
    span; a ``- `` line is a list item and stands on its own, and indented
    lines continue the list item above them.  Table rows and indented catalog
    structure are not prose; a paragraph that titles a shared catalog
    (``HWPX ... v1`` without a full stop) ends the prose part.  Catalog
    fingerprints (``sha256:``) are not claims.
    """

    claims: list[str] = []
    for paragraph in re.split(r"\n\s*\n", description):
        units: list[list[str]] = []
        in_item = False
        for line in paragraph.splitlines():
            stripped = line.strip()
            if not stripped or line.startswith(("\t", "|")):
                continue
            if stripped.startswith(("- ", "* ")):
                units.append([stripped[2:].strip()])
                in_item = True
            elif line.startswith(" "):
                if in_item:
                    units[-1].append(stripped)
            elif units and not in_item:
                units[-1].append(stripped)
            else:
                units.append([stripped])
                in_item = False
        if not units:
            continue
        head = " ".join(units[0])
        if head.startswith("HWPX ") and not head.endswith((".", ")")):
            break
        for unit in units:
            for sentence in _SENTENCE_END.split(" ".join(unit)):
                sentence = sentence.strip()
                if "sha256:" in sentence or len(sentence) < 6:
                    continue
                if not sentence.endswith((".", ")", "다", "!", "?")):
                    continue
                claims.append(sentence)
    return claims


def live_descriptions() -> dict[str, str]:
    """Every published tool's description, from the bound runtime registry."""

    from hwpx_automation import runtime as _runtime  # noqa: F401  (binds the registry)
    from hwpx_automation.tool_contract import contract_payload

    return {tool["name"]: tool["description"] for tool in contract_payload()["tools"]}


def live_claims(descriptions: Mapping[str, str]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    ordered: list[tuple[str, str]] = []
    for tool, description in descriptions.items():
        for sentence in description_claims(description):
            key = (tool, sentence)
            if key not in seen:
                seen.add(key)
                ordered.append(key)
    return ordered


def read_ledger(path: Path = LEDGER) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schemaVersion") != SCHEMA:
        raise ValueError(f"{path}: schemaVersion must be {SCHEMA}")
    return data


def _test_exists(test_id: str, root: Path) -> bool:
    match = _TEST_ID.match(test_id)
    if match is None:
        return False
    path = root / match.group("file")
    if not path.is_file():
        return False
    pattern = re.compile(rf"^\s*(?:async\s+)?def {re.escape(match.group('name'))}\(", re.MULTILINE)
    return bool(pattern.search(path.read_text(encoding="utf-8")))


def problems(
    ledger: Mapping[str, Any],
    claims: Iterable[tuple[str, str]],
    *,
    root: Path = ROOT,
) -> list[str]:
    found: list[str] = []
    live = list(claims)
    live_keys = set(live)
    entries = ledger.get("claims", [])
    keys = [(entry["tool"], entry["claim"]) for entry in entries]
    if len(keys) != len(set(keys)):
        found.append("ledger lists a sentence twice")
    for tool, claim in keys:
        if (tool, claim) not in live_keys:
            found.append(f"stale: {tool}: {claim}")
    known = set(keys)
    for tool, claim in live:
        if (tool, claim) not in known:
            found.append(f"not in ledger: {tool}: {claim}")
    for entry in entries:
        for test_id in entry.get("tests", []):
            if not _test_exists(test_id, root):
                found.append(f"unknown test {test_id} for {entry['tool']}: {entry['claim']}")
    untested = sum(1 for entry in entries if not entry.get("tests"))
    ceiling = ledger.get("untestedCeiling")
    if untested != ceiling:
        found.append(
            f"{untested} sentences have no test but untestedCeiling is {ceiling}; "
            "the ceiling records the current count and only goes down"
        )
    return found


def synced(ledger: Mapping[str, Any] | None, claims: Iterable[tuple[str, str]]) -> dict[str, Any]:
    previous = {
        (entry["tool"], entry["claim"]): list(entry.get("tests", []))
        for entry in (ledger or {}).get("claims", [])
    }
    entries = [
        {"tool": tool, "claim": claim, "tests": previous.get((tool, claim), [])}
        for tool, claim in claims
    ]
    return {
        "schemaVersion": SCHEMA,
        "untestedCeiling": sum(1 for entry in entries if not entry["tests"]),
        "claims": entries,
    }


def _write(path: Path, data: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--sync", action="store_true")
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)

    claims = live_claims(live_descriptions())
    if args.sync:
        ledger = read_ledger(args.ledger) if args.ledger.exists() else None
        data = synced(ledger, claims)
        _write(args.ledger, data)
        print(f"{len(data['claims'])} sentences, {data['untestedCeiling']} without a test")
        return 0
    found = problems(read_ledger(args.ledger), claims)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
