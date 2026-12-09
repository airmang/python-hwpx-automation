# SPDX-License-Identifier: Apache-2.0
"""Opt-in report designs: preserve caller content and refuse unsupported choices."""
from __future__ import annotations

from copy import deepcopy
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
