# SPDX-License-Identifier: Apache-2.0
"""Opt-in report designs: preserve caller content and refuse unsupported choices."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import jsonschema
import pytest
from hwpx import HwpxDocument

from hwpx_automation.office.authoring import (
    create_document_from_plan, get_document_plan_schema, normalize_document_plan,
    validate_document_plan,
)
from hwpx_automation.office.authoring.report_design import (
    DesignOptions, DesignOptionsError, design_catalog, get_font_pack, get_palette,
    resolve_design_options,
)


def _plan(*blocks: dict) -> dict:
    return {
        "schemaVersion": "hwpx.document_plan.v1", "title": "실행 계획",
        "design": {"layout": "brief", "palette": "teal", "font_pack": "hancom_sans"},
        "blocks": list(blocks) or [{"type": "paragraph", "text": "새 내용"}],
    }


def test_catalog_choices_are_independent_and_detached() -> None:
    options = resolve_design_options({"palette": "teal"})
    assert options == DesignOptions(palette="teal")
    assert get_font_pack("hancom_serif").body != get_font_pack("hancom_sans").body
    catalog = design_catalog()
    catalog["palettes"]["teal"]["primary"] = "#000000"
    assert get_palette("teal").primary != "#000000"
    assert set(catalog["palettes"]) == {"ink_blue", "teal", "mono"}


@pytest.mark.parametrize("options, path", [
    (None, "design"), ("teal", "design"), ({"pallete": "teal"}, "design.pallete"),
    ({"layout": "unknown"}, "design.layout"), ({"palette": []}, "design.palette"),
    ({"font_pack": "installed-anywhere"}, "design.font_pack"),
])
def test_invalid_choices_name_the_option_before_rendering(options: object, path: str) -> None:
    with pytest.raises(DesignOptionsError) as caught:
        resolve_design_options(options)
    assert caught.value.path == path
    plan = _plan()
    plan["design"] = options
    report = validate_document_plan(plan)
    assert not report.ok
    assert path in {issue.path for issue in report.issues}


def test_normalizing_design_preserves_content_and_numeric_values() -> None:
    plan = _plan(
        {"type": "summary", "title": "요지", "text": "학교별 과제를 실행합니다."},
        {"type": "metrics", "items": [{"label": "참여", "value": 18, "unit": "명"}]},
        {"type": "steps", "items": [{"label": "검토", "detail": "근거를 확인합니다."}]},
        {"type": "gantt", "year": 2027, "rows": [{"label": "시범 운영", "start": 3, "end": 6, "checkpoints": [6]}]},
        {"type": "budget", "items": [{"label": "자료 제작", "basis": "6개 학급", "planned": 1200000, "spent": 950000}]},
        {"type": "comparison", "unit": "분", "target_label": "적용 전", "actual_label": "적용 후",
         "items": [{"label": "문서 정리", "target": 60, "actual": 45}]},
        {"type": "table", "header": ["구분", "인원"], "rows": [["교원", 18]], "widths_mm": [98, 72]},
    )
    before = deepcopy(plan)
    normalized = normalize_document_plan(plan)
    restored = normalized.to_dict()
    assert validate_document_plan(restored).ok
    assert plan == before
    assert restored["design"] == before["design"]
    assert restored["blocks"] == before["blocks"]
    assert isinstance(restored["blocks"][1]["items"][0]["value"], int)
    normalized.blocks[1].data["items"][0]["value"] = 30
    assert plan["blocks"][1]["items"][0]["value"] == 18


@pytest.mark.parametrize("role", ["body", "caption"])
def test_paragraph_semantic_role_is_preserved_without_freeform_formatting(role: str) -> None:
    block = {"type": "paragraph", "text": "출처: 가상 예시", "role": role}
    plan = _plan(block)
    assert validate_document_plan(plan).ok
    jsonschema.validate(plan, get_document_plan_schema())
    assert normalize_document_plan(plan).to_dict()["blocks"][0] == block


@pytest.mark.parametrize("block, fragment", [
    ({"type": "paragraph", "text": "본문", "runs": [{"text": "강조", "bold": True}]}, "runs"),
    ({"type": "paragraph", "text": "본문", "role": "hero"}, "role"),
    ({"type": "memo", "text": "본문", "memo": "메모"}, "blocks[0]"),
    ({"type": "metrics", "items": [{"label": "참여", "value": True}]}, "value"),
    ({"type": "metrics", "items": [{"label": "참여", "value": float("nan")}]}, "value"),
    ({"type": "metrics", "items": [{"label": "참여", "value": 1}] * 5}, "items"),
    ({"type": "gantt", "year": 2027, "rows": [{"label": "실행", "start": 6, "end": 3}]}, "rows[0]"),
    ({"type": "gantt", "year": 2027, "rows": [{"label": "실행", "start": 3, "end": 6, "checkpoints": [7]}]}, "rows[0]"),
    ({"type": "budget", "items": [{"label": "자료", "basis": "제작", "planned": -1}]}, "planned"),
    ({"type": "budget", "items": [{"label": "자료", "basis": "제작", "planned": 100, "spent": None}]}, "spent"),
    ({"type": "budget", "items": [{"label": "자료", "basis": "제작", "planned": 100, "spent": 50},
                                    {"label": "연수", "basis": "운영", "planned": 100}]}, "blocks[0]"),
    ({"type": "comparison", "unit": "명", "items": [{"label": "참여", "target": 0, "actual": 1}]}, "target"),
    ({"type": "table", "header": ["분류", "인원"], "rows": [["교원"]]}, "blocks[0]"),
    ({"type": "table", "header": ["분류", "인원"], "rows": [["교원", 18]], "widths_mm": [100, 100]}, "blocks[0]"),
])
def test_invalid_designed_content_is_not_silently_discarded(block: dict, fragment: str) -> None:
    report = validate_document_plan(_plan(block))
    assert not report.ok
    assert any(fragment in issue.path for issue in report.issues)


@pytest.mark.parametrize("extra", [
    {"schemaVersion": "hwpx.document_plan.v2"}, {"look": "report"},
    {"designProfile": "report"}, {"preset": "government_report"},
    {"stylePreset": "government_report"}, {"sections": []},
])
def test_conflicting_routes_are_explicit_errors(extra: dict) -> None:
    report = validate_document_plan(_plan() | extra)
    assert not report.ok
    assert {issue.code for issue in report.issues} & {"conflicting_design_options", "design_schema_version"}


def test_invalid_design_is_refused_before_a_document_is_created(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_document(*args: object, **kwargs: object) -> None:
        raise AssertionError("invalid input must not reach the document engine")

    monkeypatch.setattr(HwpxDocument, "new", no_document)
    with pytest.raises(ValueError, match="runs"):
        create_document_from_plan(_plan({"type": "paragraph", "text": "본문", "runs": []}))
    with pytest.raises(ValueError, match="preset cannot be combined"):
        create_document_from_plan(_plan(), preset="government_report")


def test_exported_schema_is_conditional_and_matches_legacy_and_designed_tables() -> None:
    schema = get_document_plan_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    designed = _plan({"type": "table", "header": ["항목"], "rows": [["내용"]]})
    jsonschema.validate(designed, schema)
    legacy = {
        "schemaVersion": "hwpx.document_plan.v1", "title": "기존 표",
        "blocks": [{"type": "table", "columns": [{"key": "item", "label": "항목"}], "rows": [{"item": "내용"}]}],
    }
    jsonschema.validate(legacy, schema)
    assert validate_document_plan(legacy).ok
    assert "design" not in normalize_document_plan(legacy).to_dict()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_plan({"type": "paragraph", "text": "내용", "runs": []}), schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_plan() | {"look": "report"}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"schemaVersion": "hwpx.document_plan.v1", "blocks": [{"type": "summary", "text": "내용"}]}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_plan({"type": "budget", "items": [{"label": "자료", "basis": "제작", "planned": -1}]}), schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_plan({"type": "comparison", "unit": "명", "items": [{"label": "참여", "target": 0, "actual": 1}]}), schema)


def test_existing_mcp_tools_expose_and_create_the_same_designed_plan(tmp_path: Path) -> None:
    from hwpx_automation import server

    plan = _plan(
        {"type": "metrics", "items": [{"label": "참여 교사", "value": 18, "unit": "명"}]},
        {"type": "gantt", "year": 2027, "rows": [{"label": "시범 운영", "start": 3, "end": 6}]},
    )
    assert server.get_document_plan_schema() == get_document_plan_schema()
    checked = server.validate_document_plan(plan)
    assert checked["can_create"] is True
    assert checked["normalizedPlan"]["design"] == plan["design"]
    # The MCP callable forwards its established default style_preset; that
    # neutral default must not prevent the user's explicit design selection.
    path = tmp_path / "designed-through-existing-tool.hwpx"
    result = server.create_document_from_plan(str(path), checked["normalizedPlan"])
    assert result["created"] is True
    assert result["design"] == plan["design"]
    with HwpxDocument.open(path) as document:
        assert document.validate().ok
        text = document.text.plain()
        assert "참여 교사" in text and "18" in text and "시범 운영" in text
        assert len(document.tables) >= 2


_OFFICIAL_CONFLICTS = [
    pytest.param({"gyeolmun": {"issuer": "가상기관장", "productionNumber": "가상-1", "disclosure": "공개"}},
                 "gyeolmun", id="gyeolmun"),
    pytest.param({"metadata": {"document_type": "공문"}}, "metadata.document_type", id="official-document-type"),
    pytest.param({"metadata": {"documentType": "official_notice"}}, "metadata.documentType", id="official-profile-id"),
    pytest.param({"document_type": "가정통신문"}, "document_type", id="home-notice-top-level"),
]


@pytest.mark.parametrize("extra, path", _OFFICIAL_CONFLICTS)
def test_official_closing_block_is_refused_rather_than_dropped(
    extra: dict, path: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hwpx_automation import server

    plan = _plan() | extra
    report = validate_document_plan(plan)
    assert not report.ok
    assert ("conflicting_design_options", path) in {(issue.code, issue.path) for issue in report.issues}
    checked = server.validate_document_plan(plan)
    assert checked["can_create"] is False

    def no_document(*args: object, **kwargs: object) -> None:
        raise AssertionError("a plan whose 결문 would be dropped must not reach the document engine")

    monkeypatch.setattr(HwpxDocument, "new", no_document)
    with pytest.raises(ValueError, match="design"):
        create_document_from_plan(plan)


def test_report_document_types_keep_the_design_route() -> None:
    assert validate_document_plan(_plan() | {"metadata": {"document_type": "보고서"}}).ok
    assert validate_document_plan(_plan() | {"metadata": {"document_type": "성과 검토보고"}}).ok


def test_computed_fields_expand_in_designed_text_as_in_v1() -> None:
    plan = _plan(
        {"type": "paragraph", "text": "Amount {{ commas(3000) }}"},
        {"type": "table", "header": ["항목", "금액"], "rows": [["예산", "{{ commas(1234567) }}원"]]},
        {"type": "steps", "items": [{"label": "집행", "detail": "{{ commas(2500) }}원 집행"}]},
    )
    assert validate_document_plan(plan).ok
    blocks = normalize_document_plan(plan).to_dict()["blocks"]
    assert blocks[0]["text"] == "Amount 3,000"
    assert blocks[1]["rows"] == [["예산", "1,234,567원"]]
    assert blocks[2]["items"][0]["detail"] == "2,500원 집행"
    text = create_document_from_plan(plan).text.plain()
    assert "Amount 3,000" in text and "1,234,567원" in text and "2,500원 집행" in text
    assert "{{" not in text


@pytest.mark.parametrize("block, path", [
    ({"type": "paragraph", "text": "{{ unknown_fn(1) }}"}, "blocks[0].text"),
    ({"type": "bullets", "items": ["정상", "{{ commas(1 }}"]}, "blocks[0].items[1]"),
    ({"type": "table", "header": ["항목"], "rows": [["{{ unknown_fn(1) }}"]]}, "blocks[0].rows[0][0]"),
])
def test_unknown_or_malformed_computed_fields_are_refused_on_the_design_route(block: dict, path: str) -> None:
    from hwpx_automation import server

    report = validate_document_plan(_plan(block))
    assert not report.ok
    assert path in {issue.path for issue in report.issues}
    assert server.validate_document_plan(_plan(block))["can_create"] is False
    with pytest.raises(ValueError):
        create_document_from_plan(_plan(block))


def test_renderer_size_limits_are_reported_by_preflight() -> None:
    from hwpx_automation import server

    steps = {"type": "steps", "items": [{"label": f"단계 {i}", "detail": "가" * 240} for i in range(4)]}
    plan = _plan({"type": "paragraph", "text": "서론"}, steps)
    report = validate_document_plan(plan)
    assert not report.ok
    issue = next(issue for issue in report.issues if issue.code == "design_block_too_large")
    assert issue.path == "blocks[1]"
    assert issue.suggestion and "split" in issue.suggestion
    checked = server.validate_document_plan(plan)
    assert checked["can_create"] is False

    tall_row = {"type": "table", "header": ["항목", "설명"], "rows": [["가", "나" * 300]],
                "widths_mm": [158, 12]}
    tall = validate_document_plan(_plan(tall_row))
    assert ("design_block_too_large", "blocks[0]") in {(issue.code, issue.path) for issue in tall.issues}
    # What preflight accepts, the renderer draws.
    fitting = _plan({"type": "steps", "items": [{"label": "단계", "detail": "가" * 120} for _ in range(2)]})
    assert validate_document_plan(fitting).ok
    create_document_from_plan(fitting)


def test_exported_schema_refuses_gyeolmun_with_design() -> None:
    schema = get_document_plan_schema()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_plan() | {"gyeolmun": {"issuer": "가상기관장"}}, schema)


def test_constructed_document_plan_expands_computed_fields() -> None:
    from hwpx_automation.office.authoring import DocumentBlock, DocumentPlan

    constructed = DocumentPlan(
        title="실행 계획", design=DesignOptions(),
        blocks=[DocumentBlock("paragraph", {"text": "Amount {{ commas(3000) }}"})],
    )
    text = create_document_from_plan(constructed).text.plain()
    assert "Amount 3,000" in text and "{{" not in text
    unknown = DocumentPlan(
        title="실행 계획", design=DesignOptions(),
        blocks=[DocumentBlock("paragraph", {"text": "{{ unknown_fn(1) }}"})],
    )
    with pytest.raises(ValueError, match="unknown"):
        create_document_from_plan(unknown)


# --- table column widths and header height (#361) ---------------------------------------------
# Every size below is this package's own estimate. None of it is a Hancom measurement.

_PLAN_HEADER = ["순번", "추진 내용", "예산(원)"]
_PLAN_ROWS = [
    ["1", "교과 연계 인공지능 프로젝트 수업을 위한 학년별 공동 실습 자료 개발 및 공개 수업 운영", "3,500,000"],
    ["2", "결과 공유", "400,000"],
]
_LONG_HEADER = "연도별 전체 학급 교과 융합 프로젝트 공동 운영 평가 참여 인원 및 성과 분석"


def _table_sizes(path: Path) -> tuple[list[float], list[float]]:
    """(column widths, row heights) in mm of the first table with a repeated header row."""
    document = HwpxDocument.open(path)
    table = next(t for p in document.paragraphs for t in p.tables if t.column_count > 1 and t.row_count > 1)
    widths = [table.cell(0, c).width * 25.4 / 7200 for c in range(table.column_count)]
    heights = [table.cell(r, 0).height * 25.4 / 7200 for r in range(table.row_count)]
    return widths, heights


def test_omitted_and_explicit_widths_are_unchanged() -> None:
    from hwpx_automation.office.authoring.report_design import table_column_widths, table_row_heights

    assert table_column_widths(_PLAN_HEADER, None, _PLAN_ROWS) == pytest.approx([170 / 3] * 3)
    assert table_column_widths(_PLAN_HEADER, [20, 120, 30], _PLAN_ROWS) == [20.0, 120.0, 30.0]
    # A one-line header keeps the 8 mm row and body rows keep their heights.
    assert table_row_heights(_PLAN_HEADER, _PLAN_ROWS, None) == pytest.approx([8.0, 17.9, 8.5])
    assert table_row_heights(["구분", "인원"], [["교원", 18]], [98, 72]) == pytest.approx([8.0, 8.5])


def test_auto_widths_follow_content_within_the_public_limits() -> None:
    from hwpx_automation.office.authoring.report_design import auto_table_column_widths

    widths = auto_table_column_widths(_PLAN_HEADER, _PLAN_ROWS)
    assert all(width >= 12 for width in widths) and sum(widths) <= 170.0
    assert sum(widths) == pytest.approx(170, abs=0.05)
    assert widths[1] > 100 > widths[2] > widths[0]  # the text column takes the room


@pytest.mark.parametrize("header, rows", [
    (["구분", "일시", "금액", "비율", "비고"],
     [["개회", "2026. 3. 2.(월)", "1,250,000원", "33.3%", "사전 신청자에 한해 주차를 지원하며 참석 명단은 별도로 안내"],
      ["폐회", "2026-03-03", 400000, "△5.2%", ""]]),
    (["a", "b", "c", "d", "e", "f"], [[1234567890123456] * 6]),
    (["가" * 80, "나" * 80, "다" * 80], [["라" * 300, "마\n바\n사", 1]]),
    (["항목"], [["내용"]]),
])
def test_auto_widths_always_respect_the_limits(header: list, rows: list) -> None:
    from hwpx_automation.office.authoring.report_design import auto_table_column_widths

    widths = auto_table_column_widths(header, rows)
    assert len(widths) == len(header)
    assert all(width >= 12 for width in widths) and sum(widths) <= 170.0


def test_auto_widths_keep_amounts_and_dates_on_one_line() -> None:
    from hwpx_automation.office.authoring.report_design import (
        auto_table_column_widths, estimate_lines, table_cell_text,
    )

    header = ["구분", "일시", "금액", "비고"]
    rows = [["개회", "2026. 3. 2.(월)", 1250000, "사전 신청자에 한해 주차를 지원하며 참석 명단은 별도로 안내한다"],
            ["폐회", "2026. 3. 3.(화)", 400000, "없음"]]
    widths = auto_table_column_widths(header, rows)
    for column in (1, 2):
        assert all(estimate_lines(table_cell_text(row[column]), widths[column] - 4, 9.5) == 1 for row in rows)
    assert widths[3] == max(widths)


def test_a_long_header_raises_the_header_row_in_preflight_and_output(tmp_path: Path) -> None:
    from hwpx_automation.office.authoring.report_design import table_row_heights

    block = {"type": "table", "header": ["항목", _LONG_HEADER], "rows": [["수업", "12"]], "widths_mm": [150, 20]}
    heights = table_row_heights(block["header"], block["rows"], block["widths_mm"])
    assert heights[0] > 30  # eight estimated lines, not the 8 mm of a one-line header
    plan = _plan(block)
    assert validate_document_plan(plan).ok
    out = tmp_path / "header.hwpx"
    create_document_from_plan(plan).save(out)
    widths, written = _table_sizes(out)
    assert widths == pytest.approx([150, 20], abs=0.05)
    assert written == pytest.approx(heights, abs=0.05)


def test_auto_widths_are_written_as_validated(tmp_path: Path) -> None:
    from hwpx_automation.office.authoring.report_design import auto_table_column_widths, table_row_heights

    block = {"type": "table", "header": _PLAN_HEADER, "rows": _PLAN_ROWS, "widths_mm": "auto"}
    plan = _plan(block)
    jsonschema.validate(plan, get_document_plan_schema())
    assert validate_document_plan(plan).ok
    assert normalize_document_plan(plan).to_dict()["blocks"][0]["widths_mm"] == "auto"
    out = tmp_path / "auto.hwpx"
    create_document_from_plan(plan).save(out)
    widths, heights = _table_sizes(out)
    assert widths == pytest.approx(auto_table_column_widths(_PLAN_HEADER, _PLAN_ROWS), abs=0.05)
    assert heights == pytest.approx(table_row_heights(_PLAN_HEADER, _PLAN_ROWS, "auto"), abs=0.05)
    text = HwpxDocument.open(out).text.plain()
    assert all(str(cell) in text for row in _PLAN_ROWS for cell in row)


def test_a_table_without_widths_is_written_as_before(tmp_path: Path) -> None:
    out = tmp_path / "even.hwpx"
    create_document_from_plan(_plan({"type": "table", "header": _PLAN_HEADER, "rows": _PLAN_ROWS})).save(out)
    widths, heights = _table_sizes(out)
    assert widths == pytest.approx([170 / 3] * 3, abs=0.05)
    assert heights == pytest.approx([8.0, 17.9, 8.5], abs=0.05)


def test_a_row_that_cannot_fit_names_its_block_row_and_column() -> None:
    tall = {"type": "table", "header": ["항목", "설명"], "rows": [["가", "나"], ["다", "라" * 300]],
            "widths_mm": [158, 12]}
    report = validate_document_plan(_plan({"type": "paragraph", "text": "서론"}, tall))
    issue = next(issue for issue in report.issues if issue.code == "design_block_too_large")
    assert issue.path == "blocks[1]"
    assert "rows[1]" in issue.message and "column 2 '설명'" in issue.message
    from hwpx_automation.office.authoring.designed_report import create_designed_report
    from hwpx_automation.office.authoring.report_design import resolve_design_options

    with pytest.raises(ValueError, match="column 2"):  # the renderer refuses with the same words
        create_designed_report(_plan(tall), design=resolve_design_options({}))
    assert not validate_document_plan(_plan({"type": "table", "header": ["가"], "rows": [["나"]], "widths_mm": "wide"})).ok


# --- photos with captions (#366) ----------------------------------------------------------------

def _photo(path: Path, size: tuple[int, int], kind: str = "PNG") -> str:
    pillow = pytest.importorskip("PIL.Image")
    pillow.new("RGB", size, "teal").save(path, kind)
    return path.name


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([str(tmp_path)]))
    return tmp_path


def test_summary_photos_and_budget_share_one_designed_report(workspace: Path) -> None:
    wide, tall = _photo(workspace / "wide.jpg", (800, 600), "JPEG"), _photo(workspace / "tall.png", (600, 900))
    plan = _plan(
        {"type": "summary", "text": "활동 결과 요약"},
        {"type": "image_grid", "images": [{"path": wide, "caption": "모둠 활동"}, {"path": tall, "caption": "발표"}]},
        {"type": "budget", "items": [{"label": "자료", "basis": "제작", "planned": 100000}]},
    )
    jsonschema.validate(plan, get_document_plan_schema())
    assert validate_document_plan(plan).ok
    out = workspace / "photos.hwpx"
    create_document_from_plan(plan).save(out)
    document = HwpxDocument.open(out)
    text = document.text.plain()
    assert text.index("활동 결과 요약") < text.index("모둠 활동") < text.index("발표") < text.index("합계")
    pictures = document.media.pictures
    assert len(pictures) == len(document.media.images) == 2
    # Each picture keeps its own proportions.
    assert pictures[0].width / pictures[0].height == pytest.approx(800 / 600, rel=0.01)
    assert pictures[1].width / pictures[1].height == pytest.approx(600 / 900, rel=0.01)
    # A photo and its caption sit in one cell of a table Hancom keeps on one page.
    grid = next(t for t in document.tables.with_nested if "모둠 활동" in t.cell(0, 0).text)
    assert grid.treat_as_char and grid.row_count == 1
    assert "발표" in grid.cell(0, 2).text


def test_a_single_photo_is_the_one_column_grid(workspace: Path) -> None:
    from hwpx_automation.office.authoring.report_design import image_grid_geometry, image_grid_items

    name = _photo(workspace / "one.png", (1000, 500))
    single = {"type": "image", "path": name, "caption": "전경", "width_mm": 90}
    assert image_grid_items(single) == ([{"path": name, "caption": "전경"}], 1, 90)
    _, pictures, rows = image_grid_geometry([(1000, 500)], ["전경"], 1, 90)
    assert pictures == [pytest.approx((90, 45))] and rows[0] > 45
    out = workspace / "one.hwpx"
    create_document_from_plan(_plan(single)).save(out)
    picture = HwpxDocument.open(out).media.pictures[0]
    assert (picture.width * 25.4 / 7200, picture.height * 25.4 / 7200) == pytest.approx((90, 45), abs=0.1)


def test_build_image_grid_output_is_a_designed_block(workspace: Path) -> None:
    from hwpx_automation.office.authoring import build_image_grid

    names = [_photo(workspace / f"p{i}.png", (400, 300)) for i in range(3)]
    block = build_image_grid([{"path": name, "caption": f"사진 {i}"} for i, name in enumerate(names)],
                             columns=3, image_width_mm=40)
    plan = _plan(block)
    assert validate_document_plan(plan).ok
    out = workspace / "grid.hwpx"
    create_document_from_plan(plan).save(out)
    pictures = HwpxDocument.open(out).media.pictures
    assert [round(picture.width * 25.4 / 7200) for picture in pictures] == [40, 40, 40]


def test_missing_and_unusable_photos_are_named_before_a_document_is_made(workspace: Path) -> None:
    good = _photo(workspace / "good.png", (40, 30))
    (workspace / "notes.png").write_bytes(b"not a picture")
    plan = _plan({"type": "image_grid", "images": [
        {"path": good}, {"path": "missing.jpg"}, {"path": "notes.png"}, {"path": "/etc/hostname"}]})
    report = validate_document_plan(plan)
    assert not report.ok
    paths = {issue.path: issue.message for issue in report.issues if issue.code == "design_image_unreadable"}
    assert set(paths) == {f"blocks[0].images[{i}].path" for i in (1, 2, 3)}
    assert "missing.jpg" in paths["blocks[0].images[1].path"]
    assert "workspace" in paths["blocks[0].images[3].path"]
    with pytest.raises(Exception):
        create_document_from_plan(plan)
    assert not validate_document_plan(_plan({"type": "image", "path": ""})).ok
    assert not validate_document_plan(_plan({"type": "image_grid", "images": []})).ok


def test_the_v2_photo_grid_is_unchanged(workspace: Path) -> None:
    name = _photo(workspace / "v2.png", (40, 30))
    plan = {"schemaVersion": "hwpx.document_plan.v2", "title": "사진 대지",
            "blocks": [{"type": "image_grid", "columns": 2, "images": [{"path": name, "caption": "하나"}]}]}
    assert validate_document_plan(plan).ok
    document = create_document_from_plan(plan)
    assert "1. 하나" in document.text.plain()  # the v2 caption table and numbered caption, as before


# --- 2x2 matrix and SWOT (#370) -----------------------------------------------------------------

_LONG_ITEM = "지역 기관과 연계한 프로젝트 수업을 학년별로 운영하고 결과를 학부모 공개 수업으로 공유하는 방안을 검토한다"


def _matrix_cells(path: Path, title: str) -> list[str]:
    document = HwpxDocument.open(path)
    table = next(t for t in document.tables.with_nested if any(title in (p.cell.text or "") for p in t.iter_grid()))
    return [position.cell.text for position in table.iter_grid() if position.is_anchor]


def test_swot_is_the_matrix_and_survives_a_reopen(tmp_path: Path) -> None:
    from hwpx_automation.office.authoring.report_design import matrix_from_block

    swot = {"type": "swot", "title": "환경 분석", "strengths": ["교원 역량", _LONG_ITEM], "weaknesses": ["공간 부족"],
            "opportunities": ["지역 연계"], "threats": []}
    matrix = matrix_from_block(swot)
    assert [q["title"] for q in matrix["quadrants"]] == ["강점 (S)", "약점 (W)", "기회 (O)", "위협 (T)"]
    plan = _plan(swot)
    jsonschema.validate(plan, get_document_plan_schema())
    assert validate_document_plan(plan).ok
    out = tmp_path / "swot.hwpx"
    create_document_from_plan(plan).save(out)
    cells = _matrix_cells(out, "강점 (S)")
    quadrants = [cell for cell in cells if "(" in cell and ")" in cell]
    assert [cell.split("\n")[0] for cell in quadrants] == ["강점 (S)", "약점 (W)", "기회 (O)", "위협 (T)"]
    assert quadrants[0].split("\n")[1:] == ["· 교원 역량", "· " + _LONG_ITEM]  # order and the long item kept
    assert quadrants[3] == "위협 (T)"
    assert "환경 분석" in HwpxDocument.open(out).text.plain()


def test_matrix_axes_and_quadrant_order(tmp_path: Path) -> None:
    matrix = {"type": "matrix", "x_axis": {"label": "긴급도", "values": ["높음", "낮음"]},
              "y_axis": {"label": "중요도", "values": ["높음", "낮음"]},
              "quadrants": [{"title": "즉시 실행", "items": ["가", "나"]}, {"title": "계획", "items": ["다"]},
                            {"title": "위임"}, {"title": "보류", "items": ["라"]}]}
    assert validate_document_plan(_plan(matrix)).ok
    out = tmp_path / "matrix.hwpx"
    create_document_from_plan(_plan(matrix)).save(out)
    assert _matrix_cells(out, "즉시 실행") == [
        "중요도 ＼ 긴급도", "높음", "낮음", "높음", "즉시 실행\n· 가\n· 나", "계획\n· 다", "낮음", "위임", "보류\n· 라"]
    bare = {"type": "matrix", "quadrants": [{"title": t} for t in ("가", "나", "다", "라")]}
    create_document_from_plan(_plan(bare)).save(tmp_path / "bare.hwpx")
    assert _matrix_cells(tmp_path / "bare.hwpx", "가") == ["가", "나", "다", "라"]
    # Every quadrant has drawn borders, so the four areas stay apart in black and white.
    table = next(t for t in HwpxDocument.open(tmp_path / "bare.hwpx").tables.with_nested)
    assert len({table.cell(r, c).border_fill_id_ref for r in range(2) for c in range(2)}) == 1


@pytest.mark.parametrize("block, fragment", [
    ({"type": "matrix", "quadrants": [{"title": "가"}] * 3}, "quadrants"),
    ({"type": "matrix", "quadrants": [{"title": "가"}] * 4, "x_axis": {"label": "축", "values": ["하나"]}}, "x_axis"),
    ({"type": "swot", "strengths": ["가"], "weaknesses": [], "opportunities": []}, "blocks[0]"),
    ({"type": "swot", "strengths": ["가"] * 9, "weaknesses": [], "opportunities": [], "threats": []}, "strengths"),
])
def test_malformed_matrices_are_refused(block: dict, fragment: str) -> None:
    report = validate_document_plan(_plan(block))
    assert not report.ok and any(fragment in issue.path for issue in report.issues)


def test_a_quadrant_too_long_for_a_page_is_named() -> None:
    from hwpx_automation.office.authoring.report_design import matrix_too_long

    fits = {"type": "swot", "strengths": ["가"], "weaknesses": ["나" * 200] * 3, "opportunities": [], "threats": []}
    assert matrix_too_long(fits) is None and validate_document_plan(_plan(fits)).ok
    swot = dict(fits, weaknesses=["나" * 200] * 8)
    report = validate_document_plan(_plan({"type": "paragraph", "text": "서론"}, swot))
    issue = next(issue for issue in report.issues if issue.code == "design_block_too_large")
    assert issue.path == "blocks[1]" and "weaknesses" in issue.message and "약점 (W)" in issue.message
    matrix = {"type": "matrix", "quadrants": [{"title": "가"}, {"title": "나"}, {"title": "다"},
                                              {"title": "라", "items": ["마" * 200] * 8}]}
    assert "quadrants[3] '라'" in (matrix_too_long(matrix) or "")


# --- callout, timeline, bars, survey shares, before/after ---------------------------------------


_EVIDENCE_BLOCKS = [
    {"type": "callout", "tone": "evidence", "title": "응답률", "text": "420명 중 318명이 답했다.", "source": "가상 설문"},
    {"type": "timeline", "title": "추진 경과", "events": [{"when": "2026. 3.", "label": "조사", "detail": "면담"},
                                                      {"when": "2026. 5.", "label": "운영"}]},
    {"type": "bars", "unit": "명", "items": [{"label": "1학년", "value": 82}, {"label": "2학년", "value": 0}],
     "highlight": ["1학년"]},
    {"type": "likert", "scale": ["불만", "보통", "만족"], "items": [{"label": "도움이 되었다", "counts": [1, 1, 1]}]},
    {"type": "prepost", "unit": "점", "scale_max": 5, "items": [{"label": "계획", "before": 3.1, "after": 3.4},
                                                              {"label": "점검", "before": 3.6, "after": 3.5}]},
]


def test_evidence_blocks_are_editable_tables_and_shapes(tmp_path: Path) -> None:
    from hwpx.tools.package_validator import validate_package

    plan = _plan(*_EVIDENCE_BLOCKS)
    assert validate_document_plan(plan).ok
    jsonschema.validate(plan, get_document_plan_schema())
    out = tmp_path / "evidence.hwpx"
    create_document_from_plan(plan).save(out)
    assert validate_package(out).ok
    with HwpxDocument.open(out) as document:
        cells = [[document_cell.text for row in table.rows for document_cell in row.cells] for table in document.tables]
        text = "\n".join(cell for table in cells for cell in table)
        assert not list(document.media.pictures)
    for expected in ("근거  |  응답률", "출처: 가상 설문", "2026. 3.", "면담", "82 명", "0 명", "33.4% · 33.3% · 33.3%", "n=3", "+0.3", "−0.1"):
        assert expected in text, expected


def test_shares_add_up_and_scales_start_from_a_round_top() -> None:
    from hwpx_automation.office.authoring.report_design import answer_shares, bar_scale_maximum, value_difference

    for counts in ([1, 1, 1], [1, 1, 30, 150, 136], [0, 7], [1, 1, 1, 1, 3], [999, 1]):
        shares = answer_shares(counts)
        assert sum(shares) == 100 and all((share == 0) <= (count * 1000 // sum(counts) == 0) for share, count in zip(shares, counts))
    assert [bar_scale_maximum(values) for values in ([104], [82, 3], [0], [1000], [0.7])] == [120, 100, 1, 1000, pytest.approx(0.8)]
    assert bar_scale_maximum([3], 5) == 5
    assert str(value_difference(3.1, 3.4)) == "0.3"


@pytest.mark.parametrize("block, fragment", [
    ({"type": "callout", "text": "가", "tone": "danger"}, "tone"),
    ({"type": "timeline", "events": []}, "events"),
    ({"type": "bars", "items": [{"label": "가", "value": -1}]}, "value"),
    ({"type": "bars", "items": [{"label": "가", "value": 6}], "scale_max": 5}, "blocks[0]"),
    ({"type": "bars", "items": [{"label": "가", "value": 6}], "highlight": ["나"]}, "blocks[0]"),
    ({"type": "likert", "scale": ["불만", "만족"], "items": [{"label": "가", "counts": [1, 2, 3]}]}, "blocks[0]"),
    ({"type": "likert", "scale": ["불만", "만족"], "items": [{"label": "가", "counts": [0, 0]}]}, "items[0]"),
    ({"type": "prepost", "items": [{"label": "가", "before": 1, "after": 6}], "scale_max": 5}, "blocks[0]"),
])
def test_malformed_evidence_blocks_are_refused(block: dict, fragment: str) -> None:
    report = validate_document_plan(_plan(block))
    assert not report.ok and any(fragment in issue.path for issue in report.issues)
