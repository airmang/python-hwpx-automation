# SPDX-License-Identifier: Apache-2.0
"""가림 계약: 글을 돌려주는 도구가 원문을 주는 (도구, 자리) 쌍 = 허용 목록 (#248, 합성 문서만).

`docs/masking-contract.json` 이 기준이다. 자리마다 다른 지어낸 번호를 넣은 문서로 도구를 모두
돌려, 기본 인자에서 원문 번호가 나오는 자리가 목록의 `rawPlaces` 와 같고 `mask=True` 에서는
하나도 나오지 않는지 본다. 새 도구가 목록 어디에도 없으면 실패한다. 탐지 형식 표도 확인한다.
"""
from __future__ import annotations

import base64
import functools
import inspect
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from hwpx_automation.office.compact import read_outline
from hwpx_automation.office.compliance import DEFAULT_POLICY, detect_pii, mask_pii
from hwpx_automation.tool_bindings import TOOL_BINDINGS
from hwpx_automation.tool_contract import TOOL_SPECS

from read_surface_fixture import MARKERS, PLACES, build_document

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "docs" / "masking-contract.json").read_text(encoding="utf-8"))
DOCUMENT = (ROOT / "docs" / "masking-contract.md").read_text(encoding="utf-8")

#: 자리 키마다 다른 지어낸 휴대폰 번호(010-5550-01NN).
NUMBERS = {key: f"010-5550-{index:04d}" for index, key in enumerate(sorted(MARKERS), start=101)}
INFO_NUMBER = "010-5550-0201"
PREVIEW_NUMBER = "010-5550-0202"
NUMBER_PLACE = {**{NUMBERS[key]: PLACES[key] for key in MARKERS}, INFO_NUMBER: "document_info", PREVIEW_NUMBER: "preview_text"}

MASKED = CONTRACT["maskedByDefault"]
RAW = CONTRACT["rawByContract"]
CLASSES = ("maskedByDefault", "rawByContract", "rawNoMask", "noDocumentText", "noDocumentInput")


@functools.lru_cache(maxsize=None)
def _core_maps_table_captions() -> bool:
    """Whether the installed core puts a table's caption in its table map (python-hwpx#896, core 7.2).

    The contract lists `caption` for the two map tools; with an older core their maps carry no caption."""

    from hwpx import HwpxDocument

    doc = HwpxDocument.new()
    doc.add_table(1, 1).set_caption("c")
    return "caption" in doc.tables.map()["tables"][0]


def _number_document(directory: Path) -> Path:
    texts = {key: f"{key} {NUMBERS[key]}" for key in MARKERS}
    return build_document(
        directory / "numbers.hwpx",
        texts,
        document_info=f"info {INFO_NUMBER}",
        preview_text=f"preview {PREVIEW_NUMBER}",
    )


def _calls(path: Path) -> dict[str, dict[str, Any]]:
    """Arguments that make each read tool return what it can of the document."""

    fn = str(path)
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    cell = {"kind": "table_cell_paragraph", "table_index": 0, "row": 1, "col": 0, "cell_paragraph_index": 0}
    return {
        "get_document_text": {"filename": fn},
        "hwpx_to_markdown": {"hwpx_base64": payload},
        "hwpx_to_html": {"hwpx_base64": payload},
        "hwpx_extract_json": {"hwpx_base64": payload},
        "document_to_markdown": {"filename": fn},
        "document_extract_json": {"filename": fn},
        "get_paragraph_text": {"filename": fn, "paragraph_index": 0},
        "get_paragraphs_text": {"filename": fn},
        "get_location_text": {"filename": fn, "location": cell},
        "get_table_text": {"filename": fn},
        "get_table_map": {"filename": fn},
        "find_cell_by_label": {"filename": fn, "label_text": "cell_a"},
        "find_text": {"filename": fn, "text_to_find": "010-5550"},
        "get_document_outline": {"filename": fn},
        "get_document_map": {"filename": fn},
        "get_document_node": {"filename": fn},
        "query_document_nodes": {"filename": fn, "selector": "paragraph"},
        "doc_diff": {"old_filename": fn, "new_filename": fn},
        "scan_form_guidance": {"filename": fn},
        "list_form_fields": {"filename": fn},
        "inspect_fill_residue": {"filename": fn},
        "inspect_official_document_style": {"filename": fn},
        "package_get_text": {"filename": fn, "part_name": "Contents/section0.xml"},
        "package_get_xml": {"filename": fn, "part_name": "Contents/section0.xml"},
        "object_find_by_tag": {"filename": fn, "tag_name": "t"},
        "object_find_by_attr": {"filename": fn, "attr_name": "id"},
        # 문서 글을 싣지 않는 도구
        "get_document_info": {"filename": fn},
        "list_styles": {"filename": fn},
        "extract_style_profile": {"filename": fn},
        "scan_personal_info": {"filename": fn},
        "inspect_mail_merge_placeholders": {"filename": fn},
        "validate_structure": {"filename": fn},
        "lint_text_conventions": {"filename": fn},
        "inspect_document_quality": {"filename": fn},
        "inspect_document_authoring_quality": {"filename": fn},
        "inspect_operating_plan_quality": {"filename": fn},
        "inspect_reference_consistency": {"filename": fn},
        "package_parts": {"filename": fn},
        "verify_question_splits": {"filename": fn},
    }


def _raw_places(result: Any) -> list[str]:
    blob = json.dumps(result, ensure_ascii=False, default=str)
    return sorted({place for number, place in NUMBER_PLACE.items() if number in blob})


def _tool(name: str) -> Callable[..., Any]:
    return TOOL_BINDINGS[name]


# --------------------------------------------------------------------------- #
# 목록이 도구 표면 전체를 덮는다 (래칫)
# --------------------------------------------------------------------------- #


def test_every_read_tool_is_classified_once() -> None:
    classified: dict[str, str] = {}
    for name in CLASSES:
        entries = CONTRACT[name]
        for tool in entries:
            assert tool not in classified, (tool, classified.get(tool), name)
            classified[tool] = name
    read_tools = {spec.name for spec in TOOL_SPECS if not spec.mutates}
    assert set(classified) == read_tools, (
        sorted(read_tools - set(classified)),
        sorted(set(classified) - read_tools),
    )


def test_the_mask_argument_and_its_default_follow_the_list() -> None:
    for spec in TOOL_SPECS:
        if spec.mutates:
            continue
        parameters = inspect.signature(_tool(spec.name)).parameters
        if spec.name in MASKED:
            assert parameters["mask"].default is True, spec.name
        elif spec.name in RAW:
            assert parameters["mask"].default is False, spec.name
        else:
            assert "mask" not in parameters, spec.name


def test_the_document_names_every_tool_with_a_mask_argument() -> None:
    for tool in (*MASKED, *RAW, *CONTRACT["rawNoMask"], *CONTRACT["minimalProfile"]):
        assert f"`{tool}`" in DOCUMENT, tool


# --------------------------------------------------------------------------- #
# (도구, 자리) 원문 노출 = 허용 목록
# --------------------------------------------------------------------------- #


def test_the_fixture_puts_a_different_number_in_every_place(tmp_path: Path) -> None:
    path = _number_document(tmp_path)
    report = _tool("scan_personal_info")(filename=str(path))
    assert report["total"] == len(NUMBER_PLACE)


@pytest.mark.parametrize("tool", sorted({*MASKED, *RAW}))
def test_raw_numbers_come_back_only_where_the_contract_says(tool: str, tmp_path: Path) -> None:
    path = _number_document(tmp_path)
    arguments = _calls(path)[tool]
    func = _tool(tool)

    default = func(**arguments)
    masked = func(**arguments, mask=True)

    expected = (MASKED.get(tool) or RAW[tool])["rawPlaces"]
    if tool in ("get_document_map", "get_table_map") and not _core_maps_table_captions():
        expected = [place for place in expected if place != "caption"]
    assert _raw_places(default) == expected, tool
    assert _raw_places(masked) == [], tool


@pytest.mark.parametrize("tool", sorted(CONTRACT["noDocumentText"]))
def test_tools_without_document_text_return_no_number(tool: str, tmp_path: Path) -> None:
    path = _number_document(tmp_path)
    arguments = _calls(path).get(tool)
    if arguments is None:
        pytest.skip(f"{tool} needs arguments this test does not build; its class is reviewed by hand")
    assert _raw_places(_tool(tool)(**arguments)) == []


def test_edit_responses_echo_raw_text_as_the_contract_says(tmp_path: Path) -> None:
    path = _number_document(tmp_path)
    echo = CONTRACT["editEcho"]["tools"]

    replaced = _tool("search_and_replace")(
        filename=str(path), find_text="010-5550", replace_text="999-5550", dry_run=True
    )
    edits = _tool("apply_edits")(
        filename=str(path),
        operations=[{"type": "replace_text", "findText": NUMBERS["body"], "replaceText": "바꾼 글"}],
        dry_run=True,
    )

    assert _raw_places(replaced) == echo["search_and_replace"]["rawPlaces"]
    assert _raw_places(edits) == echo["apply_edits"]["rawPlaces"]


def test_minimal_read_outline_masks_when_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([str(tmp_path)]))
    path = _number_document(tmp_path)

    raw = read_outline(str(path), max_chars=50_000)
    masked = read_outline(str(path), max_chars=50_000, mask=True)

    assert raw["ok"] and masked["ok"]
    assert _raw_places(raw)  # 원문이 기본
    assert _raw_places(masked) == []
    assert masked["masked"] is True


# --------------------------------------------------------------------------- #
# 탐지 형식 표
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("row", CONTRACT["detectionFormats"], ids=lambda row: row["example"])
def test_detection_format_table(row: dict[str, Any]) -> None:
    spans = detect_pii(row["example"], DEFAULT_POLICY)
    kinds = [span["type"] for span in spans]
    if row["type"] is None:
        assert kinds == [], row
        return
    assert kinds == [row["type"]], row
    if row["type"] in ("phone", "rrn", "email", "card"):
        assert spans[0]["start"] == 0 and spans[0]["end"] == len(row["example"]), row
        masked = mask_pii(row["example"], DEFAULT_POLICY)
        assert masked != row["example"]
        if row["type"] != "email":  # 가린 이메일(s****@도메인)도 이메일 꼴이다
            assert not detect_pii(masked, DEFAULT_POLICY), masked


def test_the_document_shows_the_detection_format_table() -> None:
    for row in CONTRACT["detectionFormats"]:
        assert f"| `{row['example']}` |" in DOCUMENT, row["example"]
