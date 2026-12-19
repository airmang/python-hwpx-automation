# SPDX-License-Identifier: Apache-2.0
"""Canonical policy-owner inventory and production-routing gates."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from hwpx_automation import form_fill
from hwpx_automation.handlers import (
    _shared,
    content_edit,
    quality_render,
    specialized,
)
from hwpx_automation.office import authoring, compliance, quality, utilities

ROOT = Path(__file__).resolve().parents[1]
OFFICE = ROOT / "src" / "hwpx_automation" / "office"


def _manifest() -> list[dict[str, str | int]]:
    rows: list[dict[str, str | int]] = []
    for name in ("compliance", "quality", "utilities"):
        for path in sorted((OFFICE / name).rglob("*.py")):
            data = path.read_bytes()
            rows.append(
                {
                    "path": path.relative_to(ROOT).as_posix(),
                    "loc": len(data.splitlines()),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )
    return rows


def test_canonical_policy_owner_inventory_is_complete() -> None:
    rows = _manifest()
    canonical = json.loads(
        (
            ROOT
            / "docs"
            / "architecture"
            / "compliance-quality-utilities-owner.json"
        ).read_text(encoding="utf-8")
    )["canonical"]
    payload = json.dumps(
        rows,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()

    # 7 -> 10 (8.0): python-hwpx 7.0 moved its reference-consistency check
    # (compliance) and the table-cleanup and report-number helpers (utilities)
    # here.
    # 10 -> 11: compliance.image_metadata, location tags left in embedded pictures (#363).
    assert len(rows) == canonical["pythonFiles"] == 11
    # 1684 -> 1443: quality/page_guard.py re-exports core's metrics (#177).
    # 1443 -> 1881: the three modules above (8.0).
    # 1881 -> 1908: table_compute reads a leading label row as the header (8.0).
    # 1908 -> 1918: wrong argument shapes raise ValueError (INVALID_ARGUMENT), not TypeError (8.0).
    # 1918 -> 1962: wider personal-information detector and one masking function (8.1, #248).
    # 1962 -> 1963: the account-number detector reads full-width digits too (8.1, round 3).
    # 1963 -> 2324: compliance.image_metadata and its two names in compliance.__all__ (#363).
    assert sum(int(row["loc"]) for row in rows) == canonical["loc"] == 2324
    assert hashlib.sha256(payload).hexdigest() == canonical[
        "manifestSha256"
    ]
    assert len(compliance.__all__) == 18
    assert len(quality.__all__) == 3
    assert len(utilities.__all__) == 13


def test_all_policy_production_bindings_use_the_automation_owner() -> None:
    bindings = (
        quality_render.inspect_hwpx_official_document_style,
        specialized.DEFAULT_POLICY.__class__,
        specialized.detect_pii,
        specialized.mask_value,
        _shared.mask_pii,
        form_fill.mask_pii,
        content_edit.build_hwpx_table_compute,
    )
    expected_prefixes = (
        "hwpx_automation.office.compliance",
        "hwpx_automation.office.compliance",
        "hwpx_automation.office.compliance",
        "hwpx_automation.office.compliance",
        "hwpx_automation.office.compliance",
        "hwpx_automation.office.compliance",
        "hwpx_automation.office.utilities",
    )
    for binding, expected in zip(bindings, expected_prefixes):
        assert binding.__module__.startswith(expected), binding

    source = Path(authoring.__file__).read_text(encoding="utf-8")
    assert "from ..compliance import" in source
    assert "hwpx.tools.official_lint" not in source
