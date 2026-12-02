# SPDX-License-Identifier: Apache-2.0
"""Every sentence of a published tool description is in the claims ledger.

python-hwpx#833: a description is a promise an agent acts on.  The ledger
(docs/tool-description-claims.json) names the test that checks each sentence;
the number of sentences without one is recorded and only goes down.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "description_claims", ROOT / "scripts" / "description_claims.py"
)
assert _SPEC is not None and _SPEC.loader is not None
claims_tool = importlib.util.module_from_spec(_SPEC)
sys.modules["description_claims"] = claims_tool
_SPEC.loader.exec_module(claims_tool)


def test_ledger_matches_the_live_descriptions_and_names_real_tests() -> None:
    ledger = claims_tool.read_ledger()
    live = claims_tool.live_claims(claims_tool.live_descriptions())
    assert claims_tool.problems(ledger, live) == []


def test_sentence_split_keeps_prose_and_drops_catalog_structure() -> None:
    description = (
        "문서 끝에 문단을 추가합니다. dry_run=True이면 원본을 저장하지 않습니다.\n\n"
        "Shared catalog sha256:abc.\n\n"
        "HWPX agent document interface v2\n\n"
        "paragraph\n  readable: text\n"
    )
    assert claims_tool.description_claims(description) == [
        "문서 끝에 문단을 추가합니다.",
        "dry_run=True이면 원본을 저장하지 않습니다.",
    ]


def test_a_changed_sentence_is_reported_stale_and_new() -> None:
    ledger = {
        "schemaVersion": claims_tool.SCHEMA,
        "untestedCeiling": 1,
        "claims": [{"tool": "t", "claim": "옛 문장입니다.", "tests": []}],
    }
    found = claims_tool.problems(ledger, [("t", "새 문장입니다.")])
    assert "stale: t: 옛 문장입니다." in found
    assert "not in ledger: t: 새 문장입니다." in found


def test_the_ceiling_must_equal_the_untested_count() -> None:
    claim = ("t", "문장입니다.")
    covered = {
        "schemaVersion": claims_tool.SCHEMA,
        "untestedCeiling": 1,
        "claims": [
            {
                "tool": "t",
                "claim": "문장입니다.",
                "tests": [
                    "tests/test_tool_description_claims.py::test_the_ceiling_must_equal_the_untested_count"
                ],
            }
        ],
    }
    # Covering a sentence without lowering the ceiling is reported.
    assert any("untestedCeiling is 1" in line for line in claims_tool.problems(covered, [claim]))
    covered["untestedCeiling"] = 0
    assert claims_tool.problems(covered, [claim]) == []


def test_unknown_test_ids_are_reported() -> None:
    ledger = {
        "schemaVersion": claims_tool.SCHEMA,
        "untestedCeiling": 0,
        "claims": [{"tool": "t", "claim": "문장입니다.", "tests": ["tests/test_nope.py::test_x"]}],
    }
    assert claims_tool.problems(ledger, [("t", "문장입니다.")]) == [
        "unknown test tests/test_nope.py::test_x for t: 문장입니다."
    ]
