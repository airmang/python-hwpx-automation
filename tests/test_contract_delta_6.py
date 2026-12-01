from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from hwpx_automation.tool_contract import (
    RELEASED_CONTRACT_HASH,
    contract_hash,
    contract_payload,
)


ROOT = Path(__file__).resolve().parents[1]


def _load(name: str) -> dict:
    return json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))


def test_7_1_0_contract_delta_remains_frozen() -> None:
    """The published edit-preservation receipt is immutable after 7.2 moves."""

    delta = _load("tool-contract-delta-7.1.0.json")

    assert delta["target"]["contractHash"] == "ba0211fc854a0a97"

    assert delta["baseline"]["contractHash"] == "8c278ebd5becba08"
    assert delta["baseline"]["defaultToolCount"] == 128
    assert delta["baseline"]["advancedToolCount"] == 136
    assert delta["target"]["defaultToolCount"] == 128
    assert delta["target"]["advancedToolCount"] == 136
    assert delta["target"]["skillRequiredToolCount"] == 29

    assert delta["delta"]["addedTools"] == []
    assert delta["delta"]["removedTools"] == []
    assert delta["delta"]["promotedTools"] == []
    assert delta["delta"]["profileMoves"] == []

    assert delta["floors"]["minAutomationVersion"] == delta["floors"]["minMcpVersion"] == "7.1.0"
    assert delta["floors"]["minPythonHwpx"] == "6.4.0"
    assert delta["floors"]["minSkillVersion"] == "2.0.0"


def test_7_2_0_contract_delta_remains_frozen() -> None:
    delta = _load("tool-contract-delta-7.2.0.json")
    assert delta["baseline"]["contractHash"] == "ba0211fc854a0a97"
    assert delta["target"]["contractHash"] == "5e5c23651f92785a"
    assert delta["delta"]["changedInputSchemas"] == ["replace_picture"]
    assert delta["floors"]["minAutomationVersion"] == delta["floors"]["minMcpVersion"] == "7.2.0"
    assert delta["floors"]["minPythonHwpx"] == "6.5.0"
    assert delta["floors"]["minSkillVersion"] == "2.0.0"


def test_7_0_3_receipt_remains_frozen_and_chains_into_candidate() -> None:
    frozen = _load("tool-contract-delta-7.0.3.json")
    candidate = _load("tool-contract-delta-7.1.0.json")
    assert frozen["target"]["contractHash"] == "8c278ebd5becba08"
    assert frozen["target"]["contractHash"] == candidate["baseline"]["contractHash"]


def test_6_8_1_delta_receipt_is_frozen_and_chains_into_the_7_0_1_baseline() -> None:
    """The historical 6.8.1 receipt stays frozen against its own hashes and its
    target must be exactly the 7.0.0 baseline."""

    frozen = _load("tool-contract-delta-6.8.1.json")
    delta = _load("tool-contract-delta-7.0.1.json")
    assert frozen["target"]["contractHash"] == "6ba7bc0ca7226f2f"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]
    assert frozen["baseline"]["contractHash"] == "98510af22d13899c"
    assert frozen["delta"]["addedTools"] == []


def test_6_7_1_delta_receipt_is_frozen_and_chains_into_the_6_8_0_baseline() -> None:
    """The historical 6.7.1 receipt stays frozen against its own hashes and its
    target must be exactly the 6.8.1 baseline."""

    frozen = _load("tool-contract-delta-6.7.1.json")
    delta = _load("tool-contract-delta-6.8.1.json")
    assert frozen["target"]["contractHash"] == "98510af22d13899c"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]
    assert frozen["delta"]["addedTools"] == ["compose_official_draft", "compose_simple_draft"]


def test_6_6_4_delta_receipt_is_frozen_and_chains_into_the_6_7_1_baseline() -> None:
    """The historical 6.6.4 receipt stays frozen against its own hashes (not the
    live contract) and its target must be exactly the 6.7.1 baseline."""

    frozen = _load("tool-contract-delta-6.6.4.json")
    delta = _load("tool-contract-delta-6.7.1.json")
    assert frozen["target"]["contractHash"] == "19898dba41495c47"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]

    assert frozen["baseline"]["contractHash"] == "f61d2c60c0aa0413"
    assert frozen["baseline"]["defaultToolCount"] == 125
    assert frozen["baseline"]["advancedToolCount"] == 133
    assert frozen["delta"]["addedTools"] == ["run_edit_plan"]


def test_6_4_2_delta_receipt_is_frozen_and_chains_into_the_6_5_baseline() -> None:
    """The historical 6.4.2 receipt stays frozen against its own hashes (not the
    live contract) and its target must be exactly the 6.5.0 baseline."""

    frozen = _load("tool-contract-delta-6.4.2.json")
    delta = _load("tool-contract-delta-6.5.1.json")
    assert frozen["target"]["contractHash"] == "dbdbdfaac26148b7"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]

    assert frozen["baseline"]["contractHash"] == "236f8ea855c875fe"
    assert frozen["baseline"]["defaultToolCount"] == 122
    assert frozen["baseline"]["advancedToolCount"] == 130
    assert [tool["name"] for tool in frozen["changedTools"]] == ["format_table"]


def test_6_3_1_delta_receipt_is_frozen_and_chains_into_the_6_4_1_baseline() -> None:
    """The historical 6.3.1 receipt stays frozen against its own hashes (not the
    live contract) and its target must be exactly the 6.4.1 baseline."""

    frozen = _load("tool-contract-delta-6.3.1.json")
    delta = _load("tool-contract-delta-6.4.2.json")
    assert frozen["target"]["contractHash"] == "236f8ea855c875fe"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]

    assert frozen["baseline"]["contractHash"] == "342cf672f29cd183"
    assert frozen["baseline"]["defaultToolCount"] == 121
    assert frozen["baseline"]["advancedToolCount"] == 129
    assert frozen["delta"]["addedTools"] == ["add_chart"]


def test_6_2_1_delta_receipt_is_frozen_and_chains_into_the_6_3_baseline() -> None:
    """The historical 6.2.1 receipt stays frozen against its own hashes (not the
    live contract) and its target must be exactly the 6.3.0 baseline."""

    frozen = _load("tool-contract-delta-6.2.1.json")
    delta = _load("tool-contract-delta-6.3.1.json")
    assert frozen["target"]["contractHash"] == "342cf672f29cd183"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]

    assert frozen["baseline"]["contractHash"] == "ac1a422376b5ac84"
    assert frozen["baseline"]["defaultToolCount"] == 120
    assert frozen["baseline"]["advancedToolCount"] == 128
    assert frozen["delta"]["addedTools"] == ["add_equation"]


def test_6_1_3_delta_receipt_is_frozen_and_chains_into_the_6_2_baseline() -> None:
    """The historical 6.1.3 receipt stays frozen; its target must be exactly
    the 6.2.1 baseline."""

    frozen = _load("tool-contract-delta-6.1.3.json")
    delta = _load("tool-contract-delta-6.2.1.json")
    assert frozen["target"]["contractHash"] == "ac1a422376b5ac84"
    assert frozen["target"]["contractHash"] == delta["baseline"]["contractHash"]
    assert frozen["target"]["defaultToolCount"] == delta["baseline"]["defaultToolCount"]
    assert frozen["target"]["advancedToolCount"] == delta["baseline"]["advancedToolCount"]

    assert frozen["baseline"]["contractHash"] == "0ce938371f0b55a6"
    assert frozen["baseline"]["defaultToolCount"] == 119
    assert frozen["baseline"]["advancedToolCount"] == 127
    assert frozen["delta"]["addedTools"] == ["add_form_field"]


def test_6_0_delta_receipt_chains_into_the_6_1_baseline() -> None:
    """The historical 6.0.0 receipt stays frozen; its target must be exactly
    the 6.1.0 baseline so the release hash chain has no gap."""

    superseded = _load("tool-contract-delta-6.0.0.json")
    delta = _load("tool-contract-delta-6.1.3.json")
    assert superseded["hash"] == delta["baseline"]["contractHash"]
    assert superseded["toolCounts"] == {
        "default": delta["baseline"]["defaultToolCount"],
        "advanced": delta["baseline"]["advancedToolCount"],
        "skillRequired": delta["baseline"]["skillRequiredToolCount"],
    }


SOURCE_CORE_FLOOR_HASH = "c3f17979a7b9a38d"
AUDIT_DELTA = "tool-contract-delta-source-audit-2026-11.json"
AUDIT_HASH = "71622c28a07913d1"
CORE_FLOOR_7_DELTA = "tool-contract-delta-source-core-floor-7.json"


def test_source_core_floor_delta_is_the_recorded_predecessor() -> None:
    """The floor-only source delta is history now; the audit delta builds on it."""

    delta = _load("tool-contract-delta-source-core-floor.json")
    assert delta["baseline"]["contractHash"] == "5e5c23651f92785a"
    assert delta["target"]["contractHash"] == SOURCE_CORE_FLOOR_HASH
    assert delta["releaseStatus"] == "unreleased-source"


def test_source_audit_delta_is_the_recorded_predecessor() -> None:
    """The audit delta is history now; the core 7.0 floor delta builds on it."""

    delta = _load(AUDIT_DELTA)
    assert delta["releaseStatus"] == "unreleased-source"
    assert delta["baseline"]["contractHash"] == SOURCE_CORE_FLOOR_HASH
    assert delta["target"]["contractHash"] == AUDIT_HASH
    assert delta["target"]["defaultToolCount"] == 128
    assert delta["target"]["advancedToolCount"] == 136
    assert delta["target"]["skillRequiredToolCount"] == 29


CORE_FLOOR_7_HASH = "1b572e4ed5e410e6"
V8_DELTA = "tool-contract-delta-8.0.0.json"
V8_HASH = "c895883d5f4350ae"


def test_source_core_floor_7_delta_is_the_recorded_predecessor() -> None:
    """The core 7.0 floor delta is history now; the 8.0 agent-command v2 delta builds on it."""

    delta = _load(CORE_FLOOR_7_DELTA)
    assert delta["releaseStatus"] == "unreleased-source"
    assert delta["baseline"]["contractHash"] == AUDIT_HASH
    assert delta["target"]["contractHash"] == CORE_FLOOR_7_HASH
    assert delta["floors"]["minPythonHwpx"] == "7.0.0"
    assert delta["target"]["defaultToolCount"] == 128
    assert delta["target"]["advancedToolCount"] == 136
    assert delta["target"]["skillRequiredToolCount"] == 29


def test_8_0_0_delta_is_the_recorded_predecessor() -> None:
    """The 8.0 agent-command v2 delta is history now; the 8.1 result-meaning delta builds on it."""

    delta = _load(V8_DELTA)
    assert delta["releaseStatus"] == "unreleased-source"
    assert delta["baseline"]["contractHash"] == CORE_FLOOR_7_HASH
    assert delta["target"]["contractHash"] == V8_HASH
    assert delta["floors"]["minPythonHwpx"] == "7.0.0"
    assert delta["target"]["defaultToolCount"] == 128
    assert delta["target"]["advancedToolCount"] == 136
    assert delta["target"]["skillRequiredToolCount"] == 29
    assert delta["delta"]["addedTools"] == delta["delta"]["removedTools"] == []


def _without_delta(payload: dict, name: str) -> dict:
    """The payload with exactly the recorded tool changes of delta *name* undone."""

    delta = _load(name)
    restored = copy.deepcopy(payload)
    changed = set()
    for section, tools in (
        ("tools", restored["tools"]),
        ("baselineClassification", restored["baselineClassification"]["tools"]),
    ):
        previous = delta["previous"][section]
        for tool in tools:
            fields = previous.get(tool["name"])
            if fields:
                assert set(fields) <= set(tool), tool["name"]
                tool.update(copy.deepcopy(fields))
                changed.add(tool["name"])
    assert changed == set(delta["changedTools"])
    return restored


V81_DELTA = "tool-contract-delta-8.1.0.json"
V81_HASH = "ef2f5a9eab7871ca"


def test_8_1_0_delta_matches_live_contract() -> None:
    delta = _load(V81_DELTA)
    contract = _load("tool-contract.generated.json")
    assert delta["releaseStatus"] == "unreleased-source"
    assert delta["baseline"]["contractHash"] == V8_HASH
    assert delta["target"]["contractHash"] == contract["contractHash"] == contract_hash()
    assert contract_hash() == RELEASED_CONTRACT_HASH == V81_HASH
    assert contract["minPythonHwpx"] == delta["floors"]["minPythonHwpx"] == "7.0.0"
    assert delta["target"]["defaultToolCount"] == 128
    assert delta["target"]["advancedToolCount"] == 136
    assert delta["target"]["skillRequiredToolCount"] == 29
    assert delta["delta"]["addedTools"] == delta["delta"]["removedTools"] == []
    # Per-tool notes also name tools whose schema stayed the same but whose result meaning changed.
    assert delta["changes"] and all({"tool", "kind", "change", "issue"} <= set(c) for c in delta["changes"])


def _before_v81() -> dict:
    """The live payload with the 8.1 result-meaning, scope and masking delta undone."""

    return _without_delta(contract_payload(), V81_DELTA)


def test_8_1_0_delta_changes_only_its_listed_tools() -> None:
    assert _payload_hash(_before_v81()) == V8_HASH


def _before_v8() -> dict:
    """The live payload with the 8.1 and 8.0 agent-command v2 deltas undone."""

    return _without_delta(_before_v81(), V8_DELTA)


def test_8_0_0_delta_changes_only_its_listed_tools() -> None:
    assert _payload_hash(_before_v8()) == CORE_FLOOR_7_HASH


def _payload_hash(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _with_core_floor(payload: dict, floor: str) -> dict:
    """The payload with the python-hwpx floor (top level and per tool) set to *floor*."""

    restored = copy.deepcopy(payload)
    restored["minPythonHwpx"] = floor
    for tool in restored["tools"] + restored["baselineClassification"]["tools"]:
        requirement = tool["availabilityRequirement"]
        if requirement is not None and requirement["dependency"] == "python-hwpx":
            requirement["minimumVersion"] = floor
    return restored


def _before_core_floor_7() -> dict:
    """The live payload with the 8.0 delta and the core 7.0 floor delta undone."""

    return _with_core_floor(_before_v8(), "6.10.0")


def test_core_floor_7_delta_changes_only_the_core_dependency_floor() -> None:
    assert _payload_hash(_before_core_floor_7()) == AUDIT_HASH


def _without_audit_delta(payload: dict) -> dict:
    """The live payload with exactly the audit delta's recorded tool changes undone."""

    delta = _load(AUDIT_DELTA)
    restored = copy.deepcopy(payload)
    changed = set()
    for section, tools in (
        ("tools", restored["tools"]),
        ("baselineClassification", restored["baselineClassification"]["tools"]),
    ):
        previous = delta["previous"][section]
        for tool in tools:
            fields = previous.get(tool["name"])
            if fields:
                assert set(fields) <= set(tool), tool["name"]
                tool.update(copy.deepcopy(fields))
                changed.add(tool["name"])
    assert changed == set(delta["changedTools"])
    return restored


def test_source_audit_delta_changes_only_its_listed_tools() -> None:
    """Undoing the listed changes reproduces the predecessor hash exactly."""

    assert _payload_hash(_without_audit_delta(_before_core_floor_7())) == SOURCE_CORE_FLOOR_HASH


def test_source_delta_changes_only_the_core_dependency_floor() -> None:
    baseline = _with_core_floor(_without_audit_delta(_before_core_floor_7()), "6.5.0")
    assert _payload_hash(baseline) == "5e5c23651f92785a"
