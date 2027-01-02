from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import pytest
from hwpx import HwpxDocument

import hwpx_automation.api as api
import hwpx_automation.server as server
import hwpx_automation.form_fill as form_fill_module
from hwpx_automation.core.document import open_doc, save_doc
from hwpx_automation.form_fill import CanonicalFormFillInput, FormFillPlanInput
from hwpx_automation.fastmcp_adapter import snapshot_runtime_tools
from hwpx.tools.package_validator import validate_package
from hwpx.tools.validator import validate_document


HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def _append(parent: ET.Element, tag: str, attrs: dict[str, str] | None = None):
    child = parent.makeelement(tag, attrs or {})
    parent.append(child)
    return child


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_template(path: Path, *, duplicate: bool = False) -> None:
    server.create_document(str(path))
    server.add_heading(str(path), "교과협의회 회의록", level=1)
    server.add_table(
        str(path),
        3,
        2,
        [["일시", ""], ["장소", ""], ["참석자", ""]],
    )
    if duplicate:
        server.add_heading(str(path), "후속 회의", level=2)
        server.add_table(str(path), 1, 2, [["일시", ""]])


def _add_click_here_field(
    path: Path,
    *,
    name: str = "일시",
    prompt: str = "회의 일시",
    value: str = "입력하세요",
) -> None:
    doc = open_doc(str(path))
    paragraph = doc.add_paragraph("", include_run=False)
    p = paragraph.element
    begin_run = _append(p, f"{HP}run", {"charPrIDRef": "0"})
    ctrl = _append(begin_run, f"{HP}ctrl", {"type": "FORM", "id": f"ctrl-{name}"})
    field_begin = _append(
        ctrl,
        f"{HP}fieldBegin",
        {
            "id": f"field-{name}",
            "fieldid": f"field-{name}",
            "type": "CLICK_HERE",
            "name": name,
            "prompt": prompt,
        },
    )
    parameters = _append(field_begin, f"{HP}parameters", {"count": "2"})
    _append(parameters, f"{HP}stringParam", {"name": "FieldName"}).text = name
    _append(parameters, f"{HP}stringParam", {"name": "Instruction"}).text = prompt
    text_run = _append(p, f"{HP}run", {"charPrIDRef": "0"})
    _append(text_run, f"{HP}t").text = value
    end_run = _append(p, f"{HP}run", {"charPrIDRef": "0"})
    end_ctrl = _append(end_run, f"{HP}ctrl")
    _append(end_ctrl, f"{HP}fieldEnd", {"beginIDRef": f"field-{name}", "fieldid": f"field-{name}"})
    paragraph.section.mark_dirty()
    save_doc(doc, str(path))


def _structured_input() -> dict:
    return {
        "schemaVersion": "hwpx.formfill.v1",
        "source": {"type": "structured"},
        "fields": [
            {"key": "meeting.date", "label": "일시", "value": "2026-05-05 10:00"},
            {"key": "meeting.place", "label": "장소", "value": "AI실"},
            {"key": "meeting.attendees", "label": "참석자", "value": "김교사, 이교사"},
        ],
    }


def _write_minimal_docx(path: Path, rows: list[tuple[str, str]]) -> None:
    row_xml = []
    for label, value in rows:
        row_xml.append(
            "<w:tr>"
            f"<w:tc><w:p><w:r><w:t>{escape(label)}</w:t></w:r></w:p></w:tc>"
            f"<w:tc><w:p><w:r><w:t>{escape(value)}</w:t></w:r></w:p></w:tc>"
            "</w:tr>"
        )
    document_xml = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
        "<w:body><w:tbl>" + "".join(row_xml) + "</w:tbl></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'/>")
        archive.writestr("word/document.xml", document_xml)


def test_form_fill_tools_are_exposed() -> None:
    names = set(snapshot_runtime_tools(server.mcp))

    assert {"list_form_fields", "fill_form_field", "analyze_form_fill", "apply_form_fill"}.issubset(names)


def test_list_and_fill_native_form_field_returns_open_safety(tmp_path: Path) -> None:
    source = tmp_path / "native-form.hwpx"
    server.create_document(str(source))
    _add_click_here_field(source, name="장소", prompt="회의 장소", value="미정")

    fields = server.list_form_fields(str(source))

    assert fields["fieldCount"] == 1
    assert fields["fields"][0]["name"] == "장소"
    assert fields["fields"][0]["prompt"] == "회의 장소"
    assert fields["fields"][0]["current_value"] == "미정"

    result = server.fill_form_field(str(source), "AI실", name="장소")

    assert result["field"]["current_value"] == "AI실"
    assert result["style_preserved"] is True
    assert result["openSafety"]["ok"] is True
    assert server.list_form_fields(str(source))["fields"][0]["current_value"] == "AI실"


def test_analyze_form_fill_prefers_native_form_fields(tmp_path: Path) -> None:
    source = tmp_path / "native-analysis.hwpx"
    destination = tmp_path / "native-filled.hwpx"
    server.create_document(str(source))
    _add_click_here_field(source, name="일시", prompt="회의 일시", value="입력하세요")

    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [{"key": "meeting.date", "label": "일시", "value": "2026-06-11"}],
        },
        destination_filename=str(destination),
    )

    assert analysis["formFields"]["available"] is True
    assert analysis["resolved_count"] == 1
    mapping = analysis["mappings"]["resolved"][0]
    assert mapping["kind"] == "form-field"
    assert mapping["confidenceGrade"] == "label-exact"

    result = server.apply_form_fill(analysis=analysis, confirm=True)

    assert result["handoff_status"] == "ready"
    assert result["validation"]["openSafety"]["ok"] is True
    assert result["touched"][0]["kind"] == "form-field"
    assert server.list_form_fields(str(destination))["fields"][0]["current_value"] == "2026-06-11"


def test_analyze_form_fill_reports_table_label_fallback_without_form_fields(tmp_path: Path) -> None:
    source = tmp_path / "table-template.hwpx"
    destination = tmp_path / "table-filled.hwpx"
    _build_template(source)

    analysis = server.analyze_form_fill(
        str(source),
        input_json=_structured_input(),
        destination_filename=str(destination),
    )

    assert analysis["formFields"]["available"] is False
    assert analysis["formFields"]["fallback"] == "table-label"
    assert {item["confidenceGrade"] for item in analysis["mappings"]["resolved"]} == {"label-exact"}


def test_analyze_form_fill_marks_fuzzy_label_confidence(tmp_path: Path) -> None:
    source = tmp_path / "fuzzy-template.hwpx"
    server.create_document(str(source))
    server.add_table(str(source), 1, 2, [["참석자명", ""]])

    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [{"key": "attendees", "label": "참석자", "value": "김교사"}],
        },
    )

    assert analysis["resolved_count"] == 1
    mapping = analysis["mappings"]["resolved"][0]
    assert mapping["method"] == "label-path-fuzzy"
    assert mapping["confidenceGrade"] == "label-fuzzy"


def test_analyze_form_fill_is_non_mutating_and_apply_preserves_source(tmp_path: Path) -> None:
    source = tmp_path / "meeting-template.hwpx"
    destination = tmp_path / "meeting-filled.hwpx"
    _build_template(source)
    source_hash_before = _sha256(source)
    source_mtime_before = source.stat().st_mtime_ns

    analysis = server.analyze_form_fill(
        str(source),
        input_json=_structured_input(),
        destination_filename=str(destination),
    )

    assert analysis["mutated"] is False
    assert analysis["source"]["unchanged_after_analysis"] is True
    assert analysis["resolved_count"] == 3
    assert analysis["unresolved_count"] == 0
    assert not destination.exists(), "analysis must not copy or fill the destination"
    assert _sha256(source) == source_hash_before

    result = server.apply_form_fill(analysis=analysis, confirm=True)

    assert result["handoff_status"] == "ready"
    assert result["source"]["preserved"] is True
    assert result["source"]["sha256_before"] == source_hash_before
    assert result["source"]["mtime_ns_before"] == source_mtime_before
    assert destination.exists()
    assert result["destination"]["changed"] is True
    assert result["validation"]["validate_structure"]["ok"] is True
    assert result["validation"]["validate_package"]["ok"] is True
    assert result["validation"]["validate_document"]["ok"] is True
    assert result["validation"]["openSafety"]["ok"] is True
    assert result["repair"]["openSafety"]["ok"] is True
    assert validate_package(destination).ok
    assert validate_document(destination).ok
    assert _sha256(source) == source_hash_before
    assert source.stat().st_mtime_ns == source_mtime_before

    filled = server.get_table_text(str(destination), 0)["data"]
    assert filled == [
        ["일시", "2026-05-05 10:00"],
        ["장소", "AI실"],
        ["참석자", "김교사, 이교사"],
    ]
    assert all(item["style_preserved"] for item in result["applied"])
    assert {item["text"] for item in result["touched"]} >= {"2026-05-05 10:00", "AI실", "김교사, 이교사"}


def test_apply_form_fill_preserves_existing_destination_when_validation_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "meeting-template.hwpx"
    destination = tmp_path / "meeting-filled.hwpx"
    _build_template(source)
    _build_template(destination)
    destination_hash_before = _sha256(destination)

    analysis = server.analyze_form_fill(
        str(source),
        input_json=_structured_input(),
        destination_filename=str(destination),
    )

    def blocked_validation(path: str) -> dict:
        return {
            "validate_structure": {"ok": True},
            "validate_package": {"ok": True},
            "validate_document": {"ok": True},
            "openSafety": {"ok": False, "summary": f"forced failure for {path}"},
        }

    monkeypatch.setattr(form_fill_module, "_runtime_validation", blocked_validation)

    result = server.apply_form_fill(analysis=analysis, confirm=True)

    assert result["handoff_status"] == "blocked"
    assert result["persisted"] is False
    assert _sha256(destination) == destination_hash_before
    assert not list(tmp_path.glob(f".{destination.stem}.*"))


def test_apply_form_fill_preserves_existing_destination_when_save_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "meeting-template.hwpx"
    destination = tmp_path / "meeting-filled.hwpx"
    _build_template(source)
    _build_template(destination)
    destination_hash_before = _sha256(destination)

    analysis = server.analyze_form_fill(
        str(source),
        input_json=_structured_input(),
        destination_filename=str(destination),
    )

    def fail_save(*args: object, **kwargs: object) -> None:
        raise RuntimeError("forced save failure")

    monkeypatch.setattr(form_fill_module, "_save_form_fill_document", fail_save)

    with pytest.raises(RuntimeError, match="forced save failure"):
        server.apply_form_fill(analysis=analysis, confirm=True)

    assert _sha256(destination) == destination_hash_before
    assert not list(tmp_path.glob(f".{destination.stem}.*"))


def test_duplicate_label_analysis_blocks_apply_until_explicit_coordinate(tmp_path: Path) -> None:
    source = tmp_path / "duplicate-template.hwpx"
    destination = tmp_path / "duplicate-filled.hwpx"
    _build_template(source, duplicate=True)

    ambiguous = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [{"key": "date", "label": "일시", "value": "2026-05-05"}],
        },
        destination_filename=str(destination),
    )

    assert ambiguous["resolved_count"] == 0
    assert ambiguous["unresolved_count"] == 1
    assert ambiguous["mappings"]["unresolved"][0]["reason"] == "ambiguous label"
    assert ambiguous["mappings"]["unresolved"][0]["candidate_count"] == 2

    blocked = server.apply_form_fill(analysis=ambiguous, confirm=True)
    assert blocked["handoff_status"] == "blocked"
    assert not destination.exists()

    explicit = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [
                {
                    "key": "date",
                    "label": "일시",
                    "value": "2026-05-05",
                    "target": {"kind": "cell", "table_index": 1, "row": 0, "col": 1},
                }
            ],
        },
        destination_filename=str(destination),
    )
    result = server.apply_form_fill(analysis=explicit, confirm=True)

    assert result["handoff_status"] == "ready"
    assert server.get_table_text(str(destination), 1)["data"][0][1] == "2026-05-05"
    assert server.get_table_text(str(destination), 0)["data"][0][1] == ""


def _occurrence_field(key: str, path: str, value: str = "값") -> dict:
    return {"key": key, "label": "이름", "value": value, "target": {"kind": "label-path", "path": path}}


def test_analyze_form_fill_takes_the_occurrence_path_fill_by_path_takes(tmp_path: Path) -> None:
    """`이름[1] > right` picks one of two `이름` cells in analyze as it does in fill_by_path (#352)."""

    source = tmp_path / "occurrence-template.hwpx"
    destination = tmp_path / "occurrence-filled.hwpx"
    server.create_document(str(source))
    server.add_table(str(source), 2, 4, [["이름", "", "이름", ""], ["소속", "", "비고", ""]])

    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [
                _occurrence_field("first", "이름[1] > right", "홍길동"),
                _occurrence_field("second", "이름[2] > right", "김철수"),
                {"key": "bare", "label": "이름", "value": "값"},
            ],
        },
        destination_filename=str(destination),
    )

    # A bare duplicate label is still refused as ambiguous; drop it and analyze again to apply.
    assert [entry["key"] for entry in analysis["mappings"]["unresolved"]] == ["bare"]
    assert analysis["mappings"]["unresolved"][0]["reason"] == "ambiguous label"
    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [
                _occurrence_field("first", "이름[1] > right", "홍길동"),
                _occurrence_field("second", "이름[2] > right", "김철수"),
            ],
        },
        destination_filename=str(destination),
    )
    assert analysis["unresolved_count"] == 0
    resolved = {entry["key"]: entry for entry in analysis["mappings"]["resolved"]}
    assert (resolved["first"]["row"], resolved["first"]["col"]) == (0, 1)
    assert (resolved["second"]["row"], resolved["second"]["col"]) == (0, 3)
    assert resolved["first"]["method"] == "label-path"

    result = server.apply_form_fill(analysis=analysis, confirm=True)
    assert result["handoff_status"] == "ready"
    assert server.get_table_text(str(destination), 0)["data"][0] == ["이름", "홍길동", "이름", "김철수"]

    # The same paths land on the same cells through fill_by_path.
    filled = server.fill_by_path(str(source), {"이름[1] > right": "홍길동", "이름[2] > right": "김철수"})
    assert filled["applied_count"] == 2
    assert server.get_table_text(str(source), 0)["data"][0] == ["이름", "홍길동", "이름", "김철수"]


def test_analyze_form_fill_occurrence_path_failures_keep_fill_by_path_reasons(tmp_path: Path) -> None:
    source = tmp_path / "occurrence-failures.hwpx"
    server.create_document(str(source))
    # The second 이름 is in the last column: nothing lies to its right.
    server.add_table(str(source), 2, 3, [["이름", "", "이름"], ["소속", "", ""]])

    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "fields": [
                _occurrence_field("beyond", "이름[3] > right"),
                _occurrence_field("edge", "이름[2] > right"),
                _occurrence_field("below", "이름[2] > down"),
                _occurrence_field("unknown", "없는라벨[1] > right"),
            ],
        },
        destination_filename=str(tmp_path / "occurrence-failures-out.hwpx"),
    )

    resolved = {entry["key"]: entry for entry in analysis["mappings"]["resolved"]}
    unresolved = {entry["key"]: entry for entry in analysis["mappings"]["unresolved"]}
    assert unresolved["beyond"]["reason"] == "label occurrence out of range: 3 of 2"
    assert unresolved["edge"]["reason"] == "navigation out of bounds"
    assert (resolved["below"]["row"], resolved["below"]["col"]) == (1, 2)
    assert unresolved["unknown"]["reason"] == "label not found"

    failed = {
        entry["path"]: entry["reason"]
        for entry in server.fill_by_path(str(source), {"이름[3] > right": "값", "이름[2] > right": "값"})["failed"]
    }
    assert failed == {
        "이름[3] > right": unresolved["beyond"]["reason"],
        "이름[2] > right": unresolved["edge"]["reason"],
    }


def test_docx_origin_normalizes_to_same_fill_result_as_structured_json(tmp_path: Path) -> None:
    source = tmp_path / "docx-template.hwpx"
    from_json = tmp_path / "from-json.hwpx"
    from_docx = tmp_path / "from-docx.hwpx"
    docx = tmp_path / "meeting-input.docx"
    _build_template(source)
    _write_minimal_docx(
        docx,
        [("일시", "2026-05-05 10:00"), ("장소", "AI실"), ("참석자", "김교사, 이교사")],
    )

    json_analysis = server.analyze_form_fill(
        str(source),
        input_json=_structured_input(),
        destination_filename=str(from_json),
    )
    docx_analysis = server.analyze_form_fill(
        str(source),
        input_docx=str(docx),
        destination_filename=str(from_docx),
    )

    assert docx_analysis["canonicalInput"]["source"]["type"] == "docx"
    assert docx_analysis["resolved_count"] == json_analysis["resolved_count"] == 3

    json_result = server.apply_form_fill(analysis=json_analysis, confirm=True)
    docx_result = server.apply_form_fill(analysis=docx_analysis, confirm=True)

    assert json_result["handoff_status"] == "ready"
    assert docx_result["handoff_status"] == "ready"
    assert server.get_table_text(str(from_json), 0)["data"] == server.get_table_text(str(from_docx), 0)["data"]


def test_paragraph_placeholder_fill_preserves_paragraph_style(tmp_path: Path) -> None:
    source = tmp_path / "placeholder-template.hwpx"
    destination = tmp_path / "placeholder-filled.hwpx"
    _build_template(source)
    placeholder_index = server.add_paragraph(str(source), "안건: {{agenda_1}}")["paragraph_index"]
    doc = open_doc(str(source))
    ET.SubElement(doc.paragraphs[placeholder_index].element, f"{HP}lineSegArray")
    save_doc(doc, str(source))
    source_hash_before = _sha256(source)

    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "source": {"type": "structured"},
            "paragraphs": [
                {
                    "key": "agenda.1",
                    "text": "AI 활용 수업 설계",
                    "target": {"kind": "placeholder", "token": "{{agenda_1}}"},
                    "stylePolicy": "preserve-placeholder",
                }
            ],
        },
        destination_filename=str(destination),
    )
    result = server.apply_form_fill(analysis=analysis, confirm=True)

    assert result["handoff_status"] == "ready"
    assert result["source"]["preserved"] is True
    assert _sha256(source) == source_hash_before
    assert result["applied"][0]["replaced_count"] == 1
    assert result["applied"][0]["style_preserved"] is True
    assert result["touched"][0]["kind"] == "placeholder"
    assert result["touched"][0]["paragraph_index"] == placeholder_index
    assert server.get_paragraph_text(str(destination), placeholder_index)["text"] == "안건: AI 활용 수업 설계"
    filled = open_doc(str(destination))
    assert filled.paragraphs[placeholder_index].element.find(f"{HP}lineSegArray") is None


def test_existing_sample_hwpx_safe_coordinate_fill_smoke(tmp_path: Path) -> None:
    source = Path("tests/sample.hwpx")
    destination = tmp_path / "sample-filled.hwpx"
    source_hash_before = _sha256(source)
    source_mtime_before = source.stat().st_mtime_ns

    analysis = server.analyze_form_fill(
        str(source),
        input_json={
            "schemaVersion": "hwpx.formfill.v1",
            "source": {"type": "structured"},
            "fields": [
                {
                    "key": "sample.a2",
                    "label": "A2",
                    "value": "샘플 회귀 검증",
                    "target": {"kind": "cell", "table_index": 0, "row": 0, "col": 1},
                }
            ],
        },
        destination_filename=str(destination),
    )
    result = server.apply_form_fill(analysis=analysis, confirm=True)

    assert result["handoff_status"] == "ready"
    assert result["source"]["preserved"] is True
    assert _sha256(source) == source_hash_before
    assert source.stat().st_mtime_ns == source_mtime_before
    assert result["validation"]["validate_structure"]["ok"] is True
    assert result["validation"]["openSafety"]["ok"] is True
    assert result["repair"]["openSafety"]["ok"] is True
    assert validate_package(destination).ok
    assert validate_document(destination).ok
    assert server.get_table_text(str(destination), 0)["data"][0][1] == "샘플 회귀 검증"


def test_invalid_docx_returns_structured_recovery_hint(tmp_path: Path) -> None:
    source = tmp_path / "template.hwpx"
    bad_docx = tmp_path / "bad.docx"
    _build_template(source)
    bad_docx.write_text("not a zip", encoding="utf-8")

    with pytest.raises(ValueError, match="provide input_json"):
        server.analyze_form_fill(str(source), input_docx=str(bad_docx))


# -- the three input forms mean the same, and "ready" means filled (#410, #411, #412, #406) ------------


def _paragraph_input(**paragraph: object) -> dict:
    return {
        "schemaVersion": "hwpx.formfill.v1",
        "paragraphs": [{"key": "a", "target": {"kind": "placeholder", "token": "{{a}}"}, **paragraph}],
    }


def _runs(path: Path, *paragraphs: list[str]) -> Path:
    """A document with one paragraph per list, one run per string."""

    document = HwpxDocument.new()
    for texts in paragraphs:
        paragraph = document.add_paragraph("", include_run=False)
        for text in texts:
            paragraph.add_run(text)
    document.save(path)
    return path


def _body(path: Path) -> list[str]:
    return [paragraph.text for paragraph in open_doc(str(path)).paragraphs if paragraph.text]


@pytest.mark.parametrize("tool", [api.analyze_form_fill, server.analyze_form_fill])
@pytest.mark.parametrize("paragraph, value, policy", [
    ({"text": "수업 설계"}, "수업 설계", "preserve-placeholder"),
    ({"text": "수업 설계", "value": ""}, "", "preserve-placeholder"),
    ({"text": "수업 설계", "value": None}, "수업 설계", "preserve-placeholder"),
    ({"value": 0}, "0", "preserve-placeholder"),
    ({"value": False}, "False", "preserve-placeholder"),
    ({"text": "수업 설계", "stylePolicy": "preserve-target"}, "수업 설계", "preserve-target"),
])
def test_a_paragraph_means_the_same_as_dict_json_and_model(
    tmp_path: Path, tool: Callable, paragraph: dict, value: str, policy: str
) -> None:
    source = _runs(tmp_path / "in.hwpx", ["안건: {{a}}"])
    data = _paragraph_input(**paragraph)
    for number, given in enumerate((data, json.dumps(data), CanonicalFormFillInput.model_validate(data))):
        output = tmp_path / f"out{number}.hwpx"
        plan = tool(source_filename=str(source), input_json=given, destination_filename=str(output))
        (mapping,) = plan["mappings"]["resolved"]
        assert (mapping["value"], mapping["stylePolicy"]) == (value, policy)
        # The plan may come back through its own model as well.
        typed = FormFillPlanInput.model_validate(plan)
        assert api.apply_form_fill(analysis=typed)["handoff_status"] == "ready"
        assert _body(output) == [f"안건: {value}"]


def test_field_defaults_stay_and_null_is_no_value(tmp_path: Path) -> None:
    source = tmp_path / "in.hwpx"
    _build_template(source)
    data = {"fields": [{"label": "일시"}, {"label": "장소", "value": None}]}
    for given in (data, CanonicalFormFillInput.model_validate(data)):
        resolved = api.analyze_form_fill(source_filename=str(source), input_json=given)["mappings"]["resolved"]
        assert [(item["value"], item["stylePolicy"]) for item in resolved] == [("", "preserve-target")] * 2


@pytest.mark.parametrize("paragraphs, code, found, replaceable", [
    ([["안건"]], "placeholder_not_found", 0, 0),
    ([["안건: {{", "a}}"]], "placeholder_split_across_runs", 1, 0),
    ([["안건: {{a}}"], ["다시 {{", "a}}"]], "placeholder_partly_split_across_runs", 2, 1),
])
def test_a_placeholder_that_cannot_be_filled_completely_blocks(
    tmp_path: Path, paragraphs: list[list[str]], code: str, found: int, replaceable: int
) -> None:
    source = _runs(tmp_path / "in.hwpx", *paragraphs)
    output = _runs(tmp_path / "out.hwpx", ["이미 있던 문서"])
    before = (_sha256(source), _sha256(output))

    plan = server.analyze_form_fill(
        str(source), input_json=_paragraph_input(text="새 안건"), destination_filename=str(output)
    )
    assert plan["resolved_count"] == 0
    (entry,) = plan["mappings"]["unresolved"]
    assert (entry["reason_code"], entry["found_count"], entry["replaceable_count"]) == (code, found, replaceable)
    assert not any("안건" in str(value) for value in entry.values())  # counts and codes, no document text
    assert server.apply_form_fill(analysis=plan)["handoff_status"] == "blocked"

    # A plan made before this check says "resolved": the apply finds out for itself.
    plan["mappings"] = {
        "unresolved": [],
        "resolved": [{"kind": "placeholder", "key": "a", "token": "{{a}}", "value": "새 안건"}],
    }
    result = server.apply_form_fill(analysis=plan)
    assert result["handoff_status"] == "blocked" and result["persisted"] is False
    assert result["reason_code"] == "placeholders_not_filled"
    assert [item["reason_code"] for item in result["unresolved"]] == [code]
    assert (_sha256(source), _sha256(output)) == before
    assert sorted(path.name for path in tmp_path.iterdir()) == ["in.hwpx", "out.hwpx"]


@pytest.mark.parametrize("value", ["새 안건", "", "두 줄\n안건", "{{a}} 다시"])
def test_a_placeholder_repeated_in_whole_runs_is_filled_everywhere(tmp_path: Path, value: str) -> None:
    source = _runs(tmp_path / "in.hwpx", ["{{a}}, {{a}}"], ["앞 ", "{{a}}", " 뒤"])
    output = tmp_path / "out.hwpx"
    plan = server.analyze_form_fill(
        str(source), input_json=_paragraph_input(value=value), destination_filename=str(output)
    )
    result = server.apply_form_fill(analysis=plan)
    assert result["handoff_status"] == "ready"
    assert (result["applied"][0]["found_count"], result["applied"][0]["replaced_count"]) == (3, 3)
    assert _body(output) == [f"{value}, {value}", f"앞 {value} 뒤"]


def test_two_placeholders_in_one_paragraph_are_both_kept(tmp_path: Path) -> None:
    source = _runs(tmp_path / "in.hwpx", ["{{a}} 그리고 {{b}}"])
    data = {"paragraphs": [
        {"key": name, "text": name.upper(), "target": {"kind": "placeholder", "token": f"{{{{{name}}}}}"}}
        for name in "ab"
    ]}
    plan = api.analyze_form_fill(
        source_filename=str(source), input_json=data, destination_filename=str(tmp_path / "out.hwpx")
    )
    assert api.apply_form_fill(analysis=plan)["handoff_status"] == "ready"
    assert _body(tmp_path / "out.hwpx") == ["A 그리고 B"]


@pytest.mark.parametrize("by", ["plan_id", "analysis"])
def test_a_plan_is_not_applied_to_a_source_that_changed(tmp_path: Path, by: str) -> None:
    source, output = tmp_path / "in.hwpx", tmp_path / "out.hwpx"
    _build_template(source)
    _runs(output, ["이미 있던 문서"])
    kept = _sha256(output)

    def plan() -> dict:
        return server.analyze_form_fill(
            str(source), input_json=_structured_input(), destination_filename=str(output)
        )

    old = plan()
    same = tmp_path / "same-content.hwpx"
    same.write_bytes(source.read_bytes())

    with open_doc(str(source)) as document:  # a table goes in front: table 0 is now another table
        document.sections[0].paragraphs[0].add_table(3, 2)
        document.save(source)
    changed = _sha256(source)

    given = {"plan_id": old["plan_id"]} if by == "plan_id" else {"analysis": old}
    result = server.apply_form_fill(**given)
    assert result["handoff_status"] == "blocked" and result["persisted"] is False
    assert result["reason_code"] == "source_changed_since_analysis"
    assert result["source"]["matches_analysis"] is False and "analyze_form_fill" in result["next_action"]
    assert (_sha256(source), _sha256(output)) == (changed, kept)

    # The same content at another path is the document that was analyzed.
    moved = server.apply_form_fill(
        **given, source_filename=str(same), destination_filename=str(tmp_path / "moved.hwpx")
    )
    assert moved["handoff_status"] == "ready" and moved["source"]["matches_analysis"] is True

    # Mapping anew, by a new analysis or by giving the input again, fits the source as it is now.
    for call in ({"analysis": plan()}, {**given, "canonical_input": _structured_input()}):
        fresh = server.apply_form_fill(**call)
        assert fresh["handoff_status"] == "ready" and fresh["source"]["matches_analysis"] is True
        assert server.get_table_text(str(output), 1)["data"][1] == ["장소", "AI실"]


def test_a_plan_without_a_hash_is_applied_and_says_it_was_not_compared(tmp_path: Path) -> None:
    source = tmp_path / "in.hwpx"
    _build_template(source)
    plan = server.analyze_form_fill(
        str(source), input_json=_structured_input(), destination_filename=str(tmp_path / "out.hwpx")
    )
    del plan["source"]["sha256"]
    result = server.apply_form_fill(analysis=plan)
    assert result["handoff_status"] == "ready" and result["source"]["matches_analysis"] is None


def _form_with_a_one_point_cell(path: Path) -> Path:
    """이름 takes its value in a 1pt cell, 학과 in a 9pt one; the 6pt note and the 1pt gap are meant so."""

    document = HwpxDocument.new()
    table = document.add_table(2, 2)
    for row, (label, size) in enumerate((("이름", 1), ("학과", 9))):
        table.cell(row, 0).text = label
        paragraph = table.cell(row, 1).paragraphs[0]
        style = document.styles.ensure_run(size=size)
        paragraph.char_pr_id_ref = style
        for run in paragraph.runs:
            run.char_pr_id_ref = style
    document.add_paragraph("주: 작은 각주", char_pr_id_ref=document.styles.ensure_run(size=6))
    document.add_paragraph("", char_pr_id_ref=document.styles.ensure_run(size=1))
    document.save(path)
    return path


@pytest.mark.parametrize("target", [None, {"kind": "cell", "table_index": 0, "row": 0, "col": 1}])
def test_a_value_that_takes_a_tiny_size_is_told_before_and_after(tmp_path: Path, target: dict | None) -> None:
    source = _form_with_a_one_point_cell(tmp_path / "in.hwpx")
    before = _sha256(source)
    name = {"label": "이름", "value": "홍길동", **({"target": target} if target else {})}
    plan = server.analyze_form_fill(
        str(source), input_json={"fields": [name, {"label": "학과", "value": "국어"}]},
        destination_filename=str(tmp_path / "out.hwpx"),
    )
    result = server.apply_form_fill(analysis=plan)
    for report in (plan["smallText"], result["smallText"]):
        assert report["status"] == "found"
        (found,) = report["findings"]  # only the new text: not 학과, the note or the empty gap
        assert found["sizePt"] == 1.0 and (found["location"]["row"], found["location"]["column"]) == (0, 1)
        assert "홍길동" not in str(report)
    assert result["applied"][0]["style_preserved"] is True and result["review_required"] is True
    assert _sha256(source) == before

    fine = server.analyze_form_fill(
        str(source), input_json={"fields": [{"label": "학과", "value": "국어"}]},
        destination_filename=str(tmp_path / "fine.hwpx"),
    )
    assert fine["smallText"] == {"status": "none", "findings": []}
    assert server.apply_form_fill(analysis=fine)["review_required"] is False
