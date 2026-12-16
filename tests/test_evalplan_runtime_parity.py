# SPDX-License-Identifier: Apache-2.0
"""Behavior parity between the automation owner and the frozen core 4.x copy.

``hwpx.evalplan_fill`` is gone from core as of python-hwpx 5.0. Structural
claims (exports, signatures, dataclass fields) compare the live automation module's
``tests.parity_fingerprint.fingerprint()`` against
``tests/parity_fingerprints/evalplan.json``. ``RubricItem``/``RubricSubArea``
are reachable module attributes but not in ``__all__`` (``Rubric.items``
holds a list of ``RubricItem``; ``RubricSubArea`` composes it) — the
pre-freeze version of this file checked their dataclass shape explicitly by
name, so this one does too, via the same ``parity_fingerprint._describe_class``
the fingerprint module itself uses. Behavioural claims (parsing, skeleton
projection, structural-ops planning, and the fill/finalize byte output) compare
against ``tests/parity_fingerprints/evalplan.golden.json``. Both were captured
from a scratch git worktree at the commit before removal (see
``scripts/freeze_parity_fingerprints.py --historical``) rather than a live
``hwpx.evalplan_fill`` import.

The filled document's raw bytes (``result["_data"]``) can't live in JSON —
the golden recorded their SHA-256 and length instead; the test now checks the
digest of the document's parts (``CORE_PARTS_SHA256``), which does not depend on
how the zip was compressed, as ``test_exam_runtime_parity.py`` hashes each part.

Those bytes come from the installed core's ``table_patch`` edits, so a
deliberate core change to them moves the digest while the parsed plan and
``fillResult`` stay the frozen ones. The golden keeps the frozen bytes (core up
to 6.10.0); ``CORE_PARTS_SHA256`` holds the outputs after the reviewed core
changes since (#659, #677, described there). Core 6.11.0 matched none: it set a
page-split table's height to 0 (core #539, fixed in core #672).

Every assertion the pre-freeze version of this file made is still made here;
none needed dropping.
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import warnings
import zipfile
from pathlib import Path

import hwpx
import pytest

import parity_fingerprint
from parity_fingerprint import fingerprint

from hwpx_automation.office.evalplan import runtime as canonical

SYNTHETIC_MD = """# 2026학년도 2학기 3학년 「합성 과목」 교수학습운영 및 평가계획

> **담당교사: 홍길동**

## Ⅰ. 교수학습 운영 계획

| 월 | 주 | 단원 | 성취기준 | 수업방법 | 주안점 |
|---|---|---|---|---|---|
| 8 | 3 | 단원1 | [12합성01-01] | 강의 | 주안점1 |

## Ⅱ. 평가 세부 계획

### 1. 평가의 목적
가. 목적 하나.

### 2. 평가의 기본 방향
가. 방향 하나.

### 3. 평가 방침
가. 방침 하나.

### 4. 성취기준 및 성취수준
**가. 교육과정 성취기준·평가기준(상/중/하)**

| 성취기준 | 상 | 중 | 하 |
|---|---|---|---|
| [12합성01-01] 표준 하나 | 상1 | 중1 | 하1 |

**나. 영역별 성취수준(A/B/C)**

| 영역 | A | B | C |
|---|---|---|---|
| 영역 가 | A1 | B1 | C1 |

### 5. 기준 성취율과 성취도
| 성취율(원점수) | 성취도 |
|---|---|
| 80% 이상 | A |
| 60% 이상 ~ 80% 미만 | B |
| 60% 미만 | C |

### 6. 평가의 종류와 반영비율
| 구분 | ① 영역 가 | ② 영역 나 | 합계 |
|---|---|---|---|
| 영역 만점 | 60점(60%) | 40점(40%) | 100% |

### 7. 수행평가 세부기준
**① 영역 가 (60점)** · [12합성01-01]

| 평가항목 | 채점 기준(배점) |
|---|---|
| 항목1 | 완비 **40** / 부분 **20** |
| 기본점수 **18** · 장기 미인정 결석 **17** | |

### 8. 정의적 능력 평가
- 요소 하나.

### 9. 수행평가 미응시자
가. 처리 하나.

### 10. 평가 유의사항
- 유의 하나.

### 11. 평가 결과 분석 및 활용
- 활용 하나.
"""

DETAILED_S7 = """### 7. 수행평가 세부기준

#### ① 영역 가

- **평가 영역명**: 영역 가 ｜ **영역 만점**: 60점
- **수행과제**: 합성 과제
- **성취기준 / 성취수준(A~E)**: [12합성01-01]
- **평가 방법**: ☑ 산출물

**［세부 영역 가. 세부 하나 (60점)］ 평가요소 ｜ 수행수준(채점 기준) ｜ 배점**

| 평가요소 | 수행수준(채점 기준) | 배점 |
|---|---|---|
| 항목1 | 완비하여 산출함 | 40 |
| | 부분만 완성함 | 20 |
| **가. 소계** | | **60** |

**［영역 공통］**

| 구분 | 배점 |
|---|---|
| 기본점수 | 18 |
| 장기 미인정 결석자 | 17 |

"""

DETAILED_MD = (
    SYNTHETIC_MD[: SYNTHETIC_MD.index("### 7. 수행평가 세부기준")]
    + DETAILED_S7
    + SYNTHETIC_MD[SYNTHETIC_MD.index("### 8. 정의적 능력 평가") :]
)

# hwpx itself (the top-level package) is not removed, only many of its
# submodules — so the core repo root is still reachable this way even though
# `from hwpx import evalplan_fill` no longer is. Same technique
# test_form_fill_wild_safety.py uses for its own core-fixture reads.
CORE_ROOT = Path(hwpx.__file__).resolve().parents[2]
BLANK_3HAK = CORE_ROOT / "tests" / "fixtures" / "m105_evalplan" / "blank_form_3hak.hwpx"

# A relative, deterministic non-existent path: parse_review_file embeds the
# path it was given verbatim (not resolved to absolute), so this reproduces
# byte-identically against the golden captured at freeze time — unlike
# pytest's tmp_path, which is a fresh absolute path every run.
MISSING_PATH = "__parity_fixture_missing__/missing-review.md"

_FIXTURES = Path(__file__).parent / "parity_fingerprints"
FROZEN = json.loads((_FIXTURES / "evalplan.json").read_text(encoding="utf-8"))["modules"]
GOLDEN = json.loads((_FIXTURES / "evalplan.golden.json").read_text(encoding="utf-8"))["calls"]

# The filled document's parts, as one digest (each part's name and the SHA-256 of its bytes as stored
# uncompressed): the zip layer (zlib level and implementation, entry dates) differs between
# machines, the parts do not. The values are the outputs the reviewed core changes settled on:
# core #659 (``split_cell_vertical`` leaves its new cells as one empty paragraph, copied
# paragraphs get ids of their own) and core #677 (the cleanup phase clears only the text the
# target run holds itself, so a guidance-coloured run holding a table keeps the table's first
# cell). They were frozen before as whole-file hashes (``dc5056d4…`` for "all:synthetic",
# ``09e642d2…``/``8272e38f…`` for the clean phase, the golden's for "structural:synthetic"); the
# same files give these digests. Change one only for such a reviewed core change, never to quiet a
# regression.
#
# The clean phase also moved on purpose in this repository (automation #205): it now drops the
# form's ``(**) : …`` legend line and its ``ex) …`` example lines from the AI box of 평가 유의사항,
# and fills the ``(**)`` slot when §10 says what AI may not be used for. The two clean digests are
# that output (before: ``65c33a7a…`` synthetic, ``54ddbb65…`` detailed); its three new finalize
# report keys are checked in ``_check_finalize_205`` and left out of the frozen comparison.
#
# The layout tidy (2026-12, see ``_check_layout_2026_12``) moved the "all" and both clean
# digests again (before: ``545dca10…`` all, ``a23eceaf…`` clean synthetic, ``0507b5ba…``
# clean detailed).
# The title now places the grade and subject inside their two CLICK_HERE
# ranges. Only the first cell changed in the two clean samples (8bd4aafb,
# 4d4240f8). Empty ranges made Hancom show two red prompts after opening.
CORE_PARTS_SHA256 = {
    "structural:synthetic": "2fd5242eefa6dfec4b1e084770b41c7a13ba5482406ac89765fe4462746235ee",
    "all:synthetic": "4e1b31682be8aa1f397da5e347def7a3b1ed04cf0d513a6698f13baa38e551f3",
    "clean:synthetic": "7c138c20b6d9878bd86b6daa33e1465effcee6c4d9a21bbe371abe7347a5f9d7",
    "clean:detailed": "092ceb28734450fd968b2982907b209aa9b251da230a2501aff9875f42eddb42",
}

FINALIZE_KEYS_205 = ("ai_slot_filled", "placeholder_lines_deleted", "placeholders_left")


def _check_finalize_205(result: dict) -> dict:
    """The clean phase's #205 report keys, checked and then removed so the rest still
    compares with the frozen result. Neither synthetic MD's §10 names what AI may not be
    used for, so the slot stays and is reported; the legend and two example lines go."""
    finalize = result.get("content_report", {}).get("finalize")
    if finalize is None:
        return result
    assert finalize["ai_slot_filled"] is False
    assert finalize["placeholder_lines_deleted"] == 3
    assert len(finalize["placeholders_left"]) == 1
    assert "(**)" in finalize["placeholders_left"][0]
    report = {k: v for k, v in finalize.items() if k not in FINALIZE_KEYS_205}
    return {**result, "content_report": {**result["content_report"], "finalize": report}}


# The layout tidy (2026-12) moved the fill and clean phases on purpose: the schedule keeps
# exactly the review's rows, filled tables lose their leftover empty sample paragraphs and
# come down to their usual row height, and the clean phase names the 수행평가 영역 above each
# rubric table and drops the 정기시험 guidance of a plan without one. Its new report keys are
# checked here and left out of the frozen comparison; the clean phase deletes 8 more
# paragraphs (the 정기시험 block, the §11 정기시험 line and the 4-나 sample 영역 labels).
CLEAN_DELETED_2026_12 = 29


def _check_layout_2026_12(result: dict) -> dict:
    report = result.get("content_report")
    if not report:
        return result
    report = dict(report)
    schedule = dict(report["schedule"])
    assert schedule.pop("rows_changed") == 1 - 21  # one review row; the blank has 21
    report["schedule"] = schedule
    layout = report.pop("layout")
    assert layout["tables"] == 5 and not layout["skipped"]
    finalize = report.get("finalize")
    if finalize is not None:
        finalize = dict(finalize)
        assert finalize.pop("exam_guidance_dropped") is True
        assert finalize.pop("rubric_captions") == 1
        assert finalize["deleted"] == CLEAN_DELETED_2026_12
        finalize["deleted"] = 21
        report["finalize"] = finalize
    return {**result, "content_report": report}


def _parts_sha256(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        listing = sorted(
            (info.filename, hashlib.sha256(archive.read(info)).hexdigest()) for info in archive.infolist()
        )
    joined = "\n".join(f"{name} {digest}" for name, digest in listing)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


# Core #711 (reviewed) stopped warning that the manifest does not list
# version.xml: every Hangul-saved HWPX keeps it at the fixed path unlisted, so
# it is the normal state. The frozen fillResult still carries that one warning
# in openSafety.validatePackage; it is accepted present or absent, nothing else.
CORE_711_DROPPED_WARNING = (
    "Contents/content.hpf: manifest does not reference a version part; "
    "engine will fall back to 'version.xml'"
)


def _without_core_711_warning(result: object) -> object:
    if not isinstance(result, dict):
        return result
    safety = result.get("openSafety")
    package = safety.get("validatePackage") if isinstance(safety, dict) else None
    if not (isinstance(package, dict) and isinstance(package.get("warnings"), list)):
        return result
    warnings = [w for w in package["warnings"] if w != CORE_711_DROPPED_WARNING]
    return {
        **result,
        "openSafety": {**safety, "validatePackage": {**package, "warnings": warnings}},
    }


def _jsonify(value: object) -> object:
    """Round-trip through JSON so tuples (``dataclasses.asdict`` keeps
    ``RubricItem.levels: list[tuple[str, str]]`` as ``tuple``) compare equal
    to GOLDEN, which already went through JSON and came back as ``list`` —
    the same normalisation ``test_exam_runtime_parity.py`` needed."""

    return json.loads(json.dumps(value, ensure_ascii=False))


def test_public_api_and_dataclass_shape_matches_frozen_core() -> None:
    assert fingerprint(canonical) == FROZEN["hwpx.evalplan_fill"]

    for name in ("RubricItem", "RubricSubArea"):
        described = parity_fingerprint._describe_class(getattr(canonical, name))
        assert described == GOLDEN["extraDataclasses"][name]


@pytest.mark.parametrize("label,markdown", [("synthetic", SYNTHETIC_MD), ("detailed", DETAILED_MD)])
def test_synthetic_parse_and_skeleton_matches_frozen_core(label: str, markdown: str) -> None:
    canonical_content = canonical.parse_review_md(markdown)
    expected = GOLDEN["parses"][label]

    assert canonical_content.to_dict() == expected["toDict"]
    assert _jsonify(dataclasses.asdict(canonical_content)) == expected["asDict"]
    assert canonical.expected_skeleton(canonical_content) == expected["expectedSkeleton"]


@pytest.mark.parametrize(
    "label,markdown",
    [
        ("empty", ""),
        ("titleOnly", "# 제목만"),
        ("s7Only", "### 7. 수행평가 세부기준\n"),
    ],
)
def test_empty_and_partial_input_matches_frozen_core(label: str, markdown: str) -> None:
    canonical_content = canonical.parse_review_md(markdown)
    assert _jsonify(dataclasses.asdict(canonical_content)) == GOLDEN["emptyPartial"][label]


@pytest.mark.skipif(
    not BLANK_3HAK.is_file(),
    reason="public evaluation-plan blank fixture is unavailable",
)
@pytest.mark.parametrize(
    ("phase", "md_label", "markdown"),
    [
        ("structural", "synthetic", SYNTHETIC_MD),
        ("all", "synthetic", SYNTHETIC_MD),
        ("clean", "synthetic", SYNTHETIC_MD),
        ("clean", "detailed", DETAILED_MD),
    ],
)
def test_plan_fill_and_cleanup_byte_matches_frozen_core(
    phase: str, md_label: str, markdown: str
) -> None:
    expected = GOLDEN["fillCases"][f"{phase}:{md_label}"]
    canonical_content = canonical.parse_review_md(markdown)

    assert _jsonify(canonical.plan_structural_ops(BLANK_3HAK, canonical_content)) == (
        expected["structuralOps"]
    )

    canonical_result = canonical.fill_evalplan(
        BLANK_3HAK,
        canonical_content,
        phase=phase,
    )
    data = canonical_result.pop("_data")
    canonical_result = _check_layout_2026_12(_check_finalize_205(canonical_result))
    assert _without_core_711_warning(_jsonify(canonical_result)) == _without_core_711_warning(
        expected["fillResult"]
    )
    assert _parts_sha256(data) == CORE_PARTS_SHA256[f"{phase}:{md_label}"]


def test_missing_input_refusal_matches_frozen_core() -> None:
    try:
        canonical.parse_review_file(MISSING_PATH)
    except FileNotFoundError as exc:
        payload = (type(exc).__name__, str(exc))
    else:
        raise AssertionError("call unexpectedly succeeded")

    assert payload == (
        GOLDEN["missingInputError"]["type"],
        GOLDEN["missingInputError"]["message"],
    )


@pytest.mark.parametrize("blank", [BLANK_3HAK, BLANK_3HAK.with_name("blank_form_1-2hak.hwpx")])
def test_clean_title_keeps_anonymous_form_pairs_and_reports_the_written_text(blank: Path) -> None:
    import re

    from hwpx.table_patch import table_text

    if not blank.is_file():
        pytest.skip("public evaluation-plan blank fixture is unavailable")

    def raw_cell(data: bytes) -> bytes:
        _, table, grid, _ = canonical._grid_of(data, 0)
        cell = grid[0, 0]
        return table[cell.start:cell.end]

    grade = "3" if blank == BLANK_3HAK else "2"
    content = canonical.EvalPlanContent(title=f"2026학년도 2학기 {grade}학년 「국어 & 수학」 평가계획")
    source = blank.read_bytes()
    with warnings.catch_warnings():
        # A verified title is a plain success: nothing is left for the user to check.
        warnings.simplefilter("error")
        output, report = canonical.finalize_evalplan(source, content)
    assert report["title"]
    before, after = raw_cell(source), raw_cell(output)
    for tag, count in [(b"ctrl", 4), (b"container", 2)]:
        pattern = rb"<hp:" + tag + rb"[^>]*>.*?</hp:" + tag + rb">"
        original = re.findall(pattern, before, re.S)
        assert len(original) == count
        assert re.findall(pattern, after, re.S) == original

    # Hancom inserts a visible red prompt into each empty CLICK_HERE on open.
    segments = re.split(rb"<hp:ctrl>.*?</hp:ctrl>", after, flags=re.S)
    assert [table_text(x) for x in segments] == [
        "2026학년도 2학기 ", grade, "학년 ", "「국어 & 수학」", " 평가계획",
    ]
    # Once the two fields are filled, the result is no longer a blank template.
    with pytest.raises(ValueError, match="Not a blank evaluation-plan title"):
        canonical.finalize_evalplan(output, content)


@pytest.mark.skipif(not BLANK_3HAK.is_file(), reason="public evaluation-plan blank fixture is unavailable")
@pytest.mark.parametrize("change", ["unpaired", "named", "occupied", "missing-slot"])
def test_title_cleanup_never_consumes_an_unrelated_or_broken_field(change: str) -> None:
    from hwpx.patch import rewrite_package_parts

    data = BLANK_3HAK.read_bytes()
    path = "Contents/section0.xml"
    section, start, end = canonical._title_bounds(data)
    cell = section[start:end]
    if change == "missing-slot":
        import re

        pairs = re.findall(rb"<hp:ctrl><hp:field(?:Begin|End).*?</hp:ctrl>", cell, re.S)
        altered = cell.replace(pairs[2], b"", 1).replace(pairs[3], b"", 1)
    elif change == "unpaired":
        altered = cell.replace(b'beginIDRef="', b'beginIDRef="9', 1)
    elif change == "occupied":
        altered = cell.replace(b"<hp:t>**</hp:t>", b"<hp:t>other</hp:t>", 1)
    else:
        altered = cell.replace(b'type="CLICK_HERE" name=""', b'type="CLICK_HERE" name="other"', 1)
    assert altered != cell
    source = rewrite_package_parts(data, {path: section[:start] + altered + section[end:]})
    reason = {
        "unpaired": "Unpaired evaluation-plan title field",
        "named": "Unsupported evaluation-plan title controls",
        "occupied": "Not a blank evaluation-plan title",
        "missing-slot": "Unsupported evaluation-plan title controls",
    }[change]
    with pytest.raises(ValueError, match=reason):
        canonical.finalize_evalplan(source, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))


def _plain_table(
    text: str, size: int = 1, *, plan: bool = True,
    bands: tuple[str, str] = ("Ⅰ 교수학습 운영 계획", "Ⅱ 평가 세부 계획"),
) -> bytes:
    with hwpx.HwpxDocument.new() as doc:
        doc.add_table(size, size).cell(0, 0).text = text
        if plan:
            for label in bands:
                numeral, _, heading = label.rpartition(" 교수") if "교수" in label else label.rpartition(" 평가")
                band = doc.add_table(1, 2)
                band.cell(0, 0).text = numeral
                band.cell(0, 1).text = label[len(numeral):].strip()
        return doc.to_bytes()


_PLAIN_TITLE = "2026학년도 1학기 3학년 과학 평가계획"


@pytest.mark.parametrize(("label", "size"), [
    ("담당자", 2), ("담당자", 1), ("평가계획 담당자", 1),
    ("", 1), (_PLAIN_TITLE, 2), ("평가계획", 1),
])
def test_unrelated_first_cell_is_refused_before_writing(
    label: str, size: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hwpx.table_patch as patch

    data = _plain_table(label, size)
    monkeypatch.setattr(patch, "fill_cells", lambda *a, **kw: pytest.fail("wrong target"))
    with pytest.raises(ValueError, match="title"):
        canonical.finalize_evalplan(data, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))


def test_plain_heading_is_recognised_and_the_result_is_read_back() -> None:
    title = "2026학년도 2학기 3학년 과학 평가계획"
    result, report = canonical.finalize_evalplan(_plain_table(_PLAIN_TITLE), canonical.EvalPlanContent(title=title))
    assert report["title"] is True
    with hwpx.HwpxDocument.open(result) as doc:
        assert doc.tables[0].cell(0, 0).text == title


def test_no_success_when_title_fill_was_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    data = _plain_table(_PLAIN_TITLE)
    monkeypatch.setattr(canonical, "_patch", lambda *a, **kw: SimpleNamespace(data=data, open_safety={"ok": True}))
    with pytest.raises(ValueError, match="title did not match"):
        canonical.finalize_evalplan(data, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))


@pytest.mark.parametrize("name", ["", "other"])
def test_single_title_field_without_decoration_is_never_consumed(name: str) -> None:
    from hwpx.patch import rewrite_package_parts
    from hwpx.table_patch import section_parts

    data = _plain_table(_PLAIN_TITLE)
    path = "Contents/section0.xml"
    old = f"<hp:t>{_PLAIN_TITLE}</hp:t>"
    replacement = (
        f'<hp:ctrl><hp:fieldBegin id="32" type="CLICK_HERE" name="{name}" dirty="1" fieldid="11"/></hp:ctrl>'
        + old + '<hp:ctrl><hp:fieldEnd beginIDRef="32" fieldid="11"/></hp:ctrl>'
    )
    section = section_parts(data)[path]
    assert section.count(old.encode()) == 1
    source = rewrite_package_parts(data, {path: section.replace(old.encode(), replacement.encode())})
    with pytest.raises(ValueError, match="Unsupported evaluation-plan title controls"):
        canonical.finalize_evalplan(source, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))


def test_competing_headings_are_not_resolved_by_table_order() -> None:
    with hwpx.HwpxDocument.new() as doc:
        doc.add_table(1, 1).cell(0, 0).text = _PLAIN_TITLE
        for numeral, heading in [("Ⅰ", "교수학습 운영 계획"), ("Ⅱ", "평가 세부 계획")]:
            band = doc.add_table(1, 2)
            band.cell(0, 0).text = numeral
            band.cell(0, 1).text = heading
        doc.add_table(1, 1).cell(0, 0).text = _PLAIN_TITLE.replace("과학", "수학")
        source = doc.to_bytes()
    with pytest.raises(ValueError, match="Missing or ambiguous evaluation-plan title"):
        canonical.finalize_evalplan(source, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))


def test_final_cleanup_cannot_silently_undo_the_title(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from hwpx import table_patch

    source = _plain_table(_PLAIN_TITLE)
    monkeypatch.setattr(table_patch, "strip_trailing_table_captions",
                        lambda data: SimpleNamespace(data=source, applied=()))
    with pytest.raises(ValueError, match="Final evaluation-plan title"):
        canonical.finalize_evalplan(source, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))


@pytest.mark.skipif(not BLANK_3HAK.is_file(), reason="public evaluation-plan blank fixture is unavailable")
def test_late_loss_of_a_marker_is_refused_without_reporting_replacement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re
    import warnings
    from types import SimpleNamespace

    from hwpx import table_patch
    from hwpx.patch import rewrite_package_parts

    def lose_marker(data: bytes) -> SimpleNamespace:
        path = "Contents/section0.xml"
        section = table_patch.section_parts(data)[path]
        damaged, count = re.subn(rb"<hp:ctrl><hp:fieldEnd.*?</hp:ctrl>", b"", section, count=1, flags=re.S)
        assert count == 1
        return SimpleNamespace(data=rewrite_package_parts(data, {path: damaged}), applied=())

    monkeypatch.setattr(table_patch, "strip_trailing_table_captions", lose_marker)
    with warnings.catch_warnings(record=True) as emitted:
        warnings.simplefilter("always")
        with pytest.raises(ValueError, match="title moved a field"):
            canonical.finalize_evalplan(BLANK_3HAK.read_bytes(), canonical.EvalPlanContent(title=_PLAIN_TITLE))
    assert not emitted


def test_a_title_like_notice_without_plan_sections_is_not_a_target(monkeypatch: pytest.MonkeyPatch) -> None:
    from hwpx import table_patch

    data = _plain_table(_PLAIN_TITLE, plan=False)
    monkeypatch.setattr(table_patch, "fill_cells", lambda *a, **kw: pytest.fail("notice overwritten"))
    with pytest.raises(ValueError, match="title"):
        canonical.finalize_evalplan(data, canonical.EvalPlanContent(title="2026학년도 2학기 3학년 국어 평가계획"))

@pytest.mark.skipif(not BLANK_3HAK.is_file(), reason="public evaluation-plan blank fixture is unavailable")
@pytest.mark.parametrize("title", [
    "2026학년도 2학기 3학년  평가계획",
    "2026학년도 2학기 3학년 ** 평가계획",
    "2026학년도 2학기 3학년 교수학습운영 및 평가계획",
    "2026학년도 1학기 공통수학1 평가계획",
    "2026학년도 3학년 국어 평가계획",
    "2026학년도 1학기 2~3학년 음악 평가계획",
])
@pytest.mark.parametrize("blank", [BLANK_3HAK, BLANK_3HAK.with_name("blank_form_1-2hak.hwpx")])
def test_a_title_without_one_grade_and_subject_is_left_and_the_rest_is_finished(blank: Path, title: str) -> None:
    from hwpx.table_patch import table_text

    def heading(data: bytes) -> str:
        section, start, end = canonical._title_bounds(data)
        return table_text(section[start:end])

    source = blank.read_bytes()
    with pytest.warns(UserWarning, match="evalplan-title-not-written") as caught:
        output, report = canonical.finalize_evalplan(source, canonical.EvalPlanContent(title=title))
    assert len(caught) == 1
    assert report["title"] is False
    assert heading(output) == heading(source)
    # The cleanup that does not depend on the title still ran.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        without, _ = canonical.finalize_evalplan(source, canonical.EvalPlanContent())
    assert output == without


@pytest.mark.parametrize("bands", [
    ("I 교수학습 운영 계획", "II 평가 세부 계획"),
    ("1. 교수학습 운영 계획", "2. 평가 세부 계획"),
    ("교수학습 운영 계획", "평가 세부 계획"),
])
@pytest.mark.parametrize("heading", [_PLAIN_TITLE, "2026학년도 1학기 과학 평가계획"])
def test_a_schools_own_numbering_and_heading_wording_are_accepted(bands: tuple[str, str], heading: str) -> None:
    title = "2026학년도 1학기 공통수학1 평가계획"
    result, report = canonical.finalize_evalplan(
        _plain_table(heading, bands=bands), canonical.EvalPlanContent(title=title)
    )
    assert report["title"]
    with hwpx.HwpxDocument.open(result) as doc:
        assert doc.tables[0].cell(0, 0).text == title


@pytest.mark.skipif(not BLANK_3HAK.is_file(), reason="public evaluation-plan blank fixture is unavailable")
def test_a_numeric_grade_in_the_blank_cannot_be_overwritten(monkeypatch: pytest.MonkeyPatch) -> None:
    from hwpx import table_patch

    monkeypatch.setattr(table_patch, "fill_cells", lambda *a, **kw: pytest.fail("wrong grade reached writer"))
    content = canonical.EvalPlanContent(title="2026학년도 2학기 2학년 수학 평가계획")
    with pytest.raises(ValueError, match="grade conflicts"):
        canonical.finalize_evalplan(BLANK_3HAK.read_bytes(), content)
