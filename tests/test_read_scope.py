# SPDX-License-Identifier: Apache-2.0
"""읽기·찾기·검사 도구가 본 자리와 보지 않은 자리를 말한다 (#245, 합성 문서만).

고정 합성 자료(표시 17개, 자리마다 하나)로 문서 전체를 읽는 도구를 모두 돌려, 결과에 없는
표시는 그 도구가 스스로 "보지 않았다"고 밝힌 자리(`notScanned`/`left_out`)에 있어야 한다.
찾기·바꾸기·검사는 같은 자리를 보고, 범위 밖에 남은 수를 말한다.
"""
from __future__ import annotations

import base64
import json
import zipfile
from pathlib import Path

import pytest
from hwpx.document import HwpxDocument

from hwpx_automation.server import (
    batch_replace,
    doc_diff,
    document_extract_json,
    document_to_markdown,
    find_text,
    get_document_map,
    get_document_text,
    get_paragraphs_text,
    get_table_text,
    hwpx_extract_json,
    hwpx_to_html,
    hwpx_to_markdown,
    inspect_fill_residue,
    scan_personal_info,
    search_and_replace,
)

from read_surface_fixture import MARKERS, PLACES, build_document

#: ``left_out`` 의 종류 이름 -> 읽기 도구가 쓰는 자리 이름. 칸 안 표는 ``table`` 로 센다.
_LEFT_OUT_PLACE = {"table": "cell"}


@pytest.fixture()
def marker_doc(tmp_path: Path) -> Path:
    return build_document(tmp_path / "markers.hwpx", MARKERS)


def _blob(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False)


def _declared_out(result: dict) -> set[str]:
    """The places a result says it did not read: ``notScanned`` and ``meta.left_out``."""

    places = {entry["place"] for entry in result.get("notScanned", [])}
    meta = result.get("meta") or {}
    for kind in meta.get("left_out", {}) or {}:
        places.add(_LEFT_OUT_PLACE.get(kind, kind))
    return places


def _missing(result: dict) -> dict[str, str]:
    """Marker key -> its place, for each marker the result does not carry."""

    blob = _blob(result)
    return {key: PLACES[key] for key, marker in MARKERS.items() if marker not in blob}


def _payload(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


READERS = {
    "get_document_text": lambda path: get_document_text(str(path), mask=False),
    "get_document_map": lambda path: get_document_map(str(path)),
    "get_paragraphs_text": lambda path: get_paragraphs_text(str(path)),
    "hwpx_to_markdown": lambda path: hwpx_to_markdown(hwpx_base64=_payload(path), mask=False),
    "hwpx_to_html": lambda path: hwpx_to_html(hwpx_base64=_payload(path)),
    "hwpx_extract_json": lambda path: hwpx_extract_json(hwpx_base64=_payload(path), mask=False),
    "document_to_markdown": lambda path: document_to_markdown(str(path), mask=False),
    "document_extract_json": lambda path: document_extract_json(str(path), mask=False),
}


def test_the_fixture_holds_seventeen_markers_in_their_places(marker_doc: Path) -> None:
    assert len(MARKERS) == 17
    doc = HwpxDocument.open(str(marker_doc))
    try:
        seen: dict[str, str] = {}
        for place in doc.text.iter_paragraphs():
            for key, marker in MARKERS.items():
                if marker in (place.paragraph.text or ""):
                    seen[key] = place.where
    finally:
        doc.close()
    assert seen == PLACES


@pytest.mark.parametrize("tool", sorted(READERS))
def test_a_reader_leaves_out_only_the_places_it_names(tool: str, marker_doc: Path) -> None:
    result = READERS[tool](marker_doc)

    missing = _missing(result)
    declared = _declared_out(result)
    assert set(missing.values()) <= declared, (tool, missing, declared)
    # 본 자리와 보지 않은 자리가 겹치지 않는다
    assert not set(result.get("scanned", [])) & {entry["place"] for entry in result.get("notScanned", [])}


@pytest.mark.parametrize("key", sorted(MARKERS))
def test_find_text_finds_or_counts_every_marker(key: str, marker_doc: Path) -> None:
    result = find_text(str(marker_doc), MARKERS[key])

    found = result["total_matches"]
    left = {entry["place"]: entry["matches"] for entry in result["notScanned"]}
    assert found + result["outOfScopeMatches"] == 1, (key, result)
    if found == 0:
        assert left[PLACES[key]] == 1
    assert result["scanned"] == ["body", "cell"]


def _package_count(path: Path, word: str) -> int:
    """Occurrences of *word* in every part of the package (XML text and the preview text)."""

    with zipfile.ZipFile(path) as archive:
        return sum(archive.read(name).decode("utf-8", "ignore").count(word) for name in archive.namelist())


def _everywhere_document(path: Path, word: str) -> Path:
    texts = {key: f"{key} {word}" for key in MARKERS}
    return build_document(path, texts, document_info=f"info {word}", preview_text=f"preview {word}")


def test_find_replace_and_inspect_look_at_the_same_places(tmp_path: Path) -> None:
    path = _everywhere_document(tmp_path / "same.hwpx", "SAMEWORD")
    in_file = _package_count(path, "SAMEWORD")

    found = find_text(str(path), "SAMEWORD")
    dry = search_and_replace(str(path), "SAMEWORD", "OTHERWORD", dry_run=True)
    batch = batch_replace(str(path), [{"find": "SAMEWORD", "replace": "OTHERWORD"}], dry_run=True)

    # 찾기와 바꾸기는 같은 자리를 보고, 범위 밖에 남는 수를 같게 말한다
    assert found["scanned"] == dry["scanned"] == batch["scanned"]
    assert found["notScanned"] == dry["notScanned"]
    assert found["total_matches"] == dry["replaced_count"]
    assert found["outOfScopeMatches"] == dry["outOfScopeMatches"] == batch["outOfScopeMatches"]
    assert batch["results"][0]["outOfScopeMatches"] == dry["outOfScopeMatches"]
    # 본 것 + 범위 밖이라고 밝힌 것 = 파일에 든 모든 것
    assert found["total_matches"] + found["outOfScopeMatches"] == in_file
    # 검사 도구는 찾기가 범위 밖이라고 한 문단 자리를 모두 본다
    residue = inspect_fill_residue(str(path))
    pii = scan_personal_info(str(path))
    paragraph_places_left = {
        entry["place"] for entry in found["notScanned"] if entry["place"] not in ("document_info", "preview_text")
    }
    assert paragraph_places_left <= set(residue["scanned"])
    assert paragraph_places_left | {"document_info", "preview_text"} <= set(pii["scanned"])


def test_search_and_replace_reports_what_is_left_in_the_file(tmp_path: Path) -> None:
    path = _everywhere_document(tmp_path / "left.hwpx", "SAMEWORD")
    before = _package_count(path, "SAMEWORD")

    result = search_and_replace(str(path), "SAMEWORD", "OTHERWORD")

    after = _package_count(path, "SAMEWORD")
    assert result["replaced_count"] > 0
    assert result["outOfScopeMatches"] > 0
    assert result["replaced_count"] + result["outOfScopeMatches"] == before
    assert after == result["outOfScopeMatches"]


def test_inspect_fill_residue_sees_placeholders_outside_body_and_cells(tmp_path: Path) -> None:
    texts = {key: f"{key} 내용" for key in MARKERS}
    for key in ("header", "footer", "footnote", "memo", "hidden_comment"):
        texts[key] = f"{key} ◯◯◯"
    path = build_document(tmp_path / "residue.hwpx", texts)

    report = inspect_fill_residue(str(path))

    # 8.1: 검사 도구는 판정을 status로 말한다(ok는 "호출이 끝났다").
    assert report["ok"] is True
    assert report["status"] == "failed"
    locations = {finding["location"].split("#", 1)[0] for finding in report["errors"]}
    assert {"header", "footer", "footnote", "memo", "hidden_comment"} <= locations
    assert "body" in report["scanned"] and "header" in report["scanned"]
    assert {entry["place"] for entry in report["notScanned"]} >= {"document_info", "preview_text"}


def test_get_table_text_gives_the_logical_grid_of_a_merged_table(marker_doc: Path) -> None:
    result = get_table_text(str(marker_doc), 0)

    assert result["rows"] == 3 and result["cols"] == 3
    assert all(len(row) == 3 for row in result["data"])
    assert result["data"][0][0] == MARKERS["merged"]
    assert result["data"][1][:2] == [MARKERS["cell_a"], MARKERS["cell_b"]]
    assert result["merged"] == [{"row": 0, "col": 0, "row_span": 1, "col_span": 2}]


def test_doc_diff_sees_a_change_in_a_table_cell_only(tmp_path: Path) -> None:
    old = build_document(tmp_path / "old.hwpx", MARKERS)
    changed = dict(MARKERS, cell_a="CELLZ")
    new = build_document(tmp_path / "new.hwpx", changed)

    report = doc_diff(str(old), str(new))

    assert report["summary"]["counts"]["changed"] == 0  # 본문 문단은 같다
    assert report["summary"]["identical"] is False
    changes = report["placeChanges"]["changes"]
    assert [(c["tag"], c["where"], c["old_text"], c["new_text"]) for c in changes] == [
        ("changed", "cell", "CELLA", "CELLZ")
    ]
    assert "cell" in report["scanned"]


def test_doc_diff_of_the_same_document_is_identical(marker_doc: Path) -> None:
    report = doc_diff(str(marker_doc), str(marker_doc))

    assert report["summary"]["identical"] is True
    assert report["placeChanges"]["changes"] == []


def test_ingest_counts_a_hidden_comment_left_out(tmp_path: Path) -> None:
    path = build_document(tmp_path / "hidden.hwpx", MARKERS)

    result = document_to_markdown(str(path), mask=False)

    if MARKERS["hidden_comment"] not in result["markdown"]:
        assert "hidden_comment" in result["meta"]["left_out"]
        assert result["meta"]["lossiness"] != "low"
