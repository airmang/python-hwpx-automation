# SPDX-License-Identifier: Apache-2.0
"""기본 양식 여섯 가지: 내용 틀, 두 모양, 색, 명령줄. 자료는 모두 지어낸 것이다."""
from __future__ import annotations

from io import StringIO
import json
from pathlib import Path

import pytest

from hwpx import HwpxDocument
from hwpx_automation.basic_documents import (
    BASIC_DOCUMENT_COLORS, BasicDocumentError, create_basic_document, document_frame, document_schema,
    list_basic_documents, main, sample_content, write_basic_document,
)
from hwpx_automation.office.authoring.basic_document_content import (
    FormField, Table, field_rows, money_unit, right_columns, show_date,
)
from hwpx_automation.office.authoring.basic_document_design import ACCENTS

KINDS = [item["kind"] for item in list_basic_documents()]
LOOKS = ["standard", "design", "public"]


def _texts(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key not in {"type", "width", "path"}:
                yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)
    elif isinstance(value, str) and value:
        yield value


def _flat(text: str) -> str:
    return "".join(text.split())


@pytest.mark.parametrize("look", LOOKS)
@pytest.mark.parametrize("kind", KINDS)
def test_sample_becomes_a_valid_document_in_both_looks(kind, look, tmp_path):
    document = create_basic_document(kind, sample_content(kind), look=look)
    path = tmp_path / "sample.hwpx"
    assert document.save(path).ok
    reopened = HwpxDocument.open(path)
    assert reopened.validate().ok


@pytest.mark.parametrize("look", LOOKS)
@pytest.mark.parametrize("kind", KINDS)
def test_every_text_of_the_content_is_written(kind, look):
    content = sample_content(kind)
    whole = _flat(create_basic_document(kind, content, look=look).text.plain())
    missing = [text for text in _texts(content) if _flat(show_date(text)) not in whole]
    if kind == "event_notice" and look == "design":
        missing.remove("2027-04-17")
        assert "4.17" in whole and "2027년토요일" in whole
    assert missing == []


@pytest.mark.parametrize("kind", KINDS)
def test_frame_names_every_field_and_is_refused_until_filled(kind):
    frame = document_frame(kind)
    assert set(frame) == set(document_schema(kind)["properties"])
    with pytest.raises(BasicDocumentError) as caught:
        create_basic_document(kind, frame)
    assert any("아직 채우지 않은 칸" in problem for problem in caught.value.problems)


def test_problems_are_reported_together_with_their_places():
    content = sample_content("결과 보고서")
    content["budget"][1]["amount"] = -1
    content["survey"]["items"][0]["counts"] = [1, 2]
    content["colour"] = "red"
    with pytest.raises(BasicDocumentError) as caught:
        create_basic_document("결과 보고서", content)
    places = " ".join(caught.value.problems)
    assert "budget[1].amount" in places and "survey" in places and "colour" in places


def test_names_can_be_korean_and_unknown_choices_list_the_known_ones():
    content = sample_content("1쪽요약보고")
    korean = create_basic_document("1쪽 요약 보고", content, look="디자인형", color="초록")
    keyed = create_basic_document("one_page_brief", content, look="design", color="green")
    assert korean.text.plain() == keyed.text.plain()
    for options in ({"kind": "소설"}, {"look": "화려하게"}, {"color": "분홍"}):
        with pytest.raises(BasicDocumentError, match="쓸 수 있는"):
            create_basic_document(**{"kind": "회의록", "content": content, **options})


@pytest.mark.parametrize("look", LOOKS)
def test_optional_parts_can_be_left_out(look):
    small = {
        "operating_plan": {"title": "짧은 계획", "organization": "가상 기관", "date": "2027. 1."},
        "result_report": {"title": "짧은 행사", "organization": "가상 기관", "date": "2027. 1."},
        "minutes": {"title": "짧은 회의", "date": "2027-01-04", "time": "10:00", "place": "회의실", "attendees": "두 사람",
                    "writer": "담당", "topics": [{"title": "하나", "discussion": ["의견"]}]},
        "application": {"title": "신청서", "recipient": "가상 기관장 귀하", "groups": [{"title": "신청인", "fields": [{"label": "성명"}]}]},
        "event_notice": {"title": "작은 행사", "organization": "가상 기관", "date": "5월 가운데", "time": "낮", "place": "마당",
                         "audience": "누구나", "fee": "무료", "contact": {"name": "담당", "phone": "000"}},
        "one_page_brief": {"title": "짧은 보고", "organization": "담당", "date": "2027-01-04", "conclusion": "그대로 둡니다."},
    }
    assert set(small) == set(KINDS)
    for kind, content in small.items():
        assert create_basic_document(kind, content, look=look).validate().ok, kind


def test_budget_total_is_computed_and_the_unit_never_rounds():
    assert money_unit([10000, 250000]) == (10000, "만 원")
    assert money_unit([10000, 5000]) == (1000, "천 원")
    assert money_unit([10000, 5001]) == (1, "원")
    content = sample_content("operating_plan")
    content["budget"] = [{"label": "가", "amount": 1234567}, {"label": "나", "amount": 1}]
    for look in LOOKS:
        assert "1,234,568" in create_basic_document("operating_plan", content, look=look).text.plain()


def test_form_fields_fill_rows_and_choices_take_a_whole_row():
    fields = [FormField(label=name, width=width) for name, width in
              (("가", "half"), ("나", "half"), ("다", "third"), ("라", "third"), ("마", "third"), ("바", "full"))]
    fields.append(FormField(label="사", type="choice", options=["예", "아니오"]))
    rows = field_rows(fields, {"full": 1, "half": 2, "third": 3})
    assert [[field.label for field in row] for row in rows] == [["가", "나"], ["다", "라", "마"], ["바"], ["사"]]


def test_only_number_columns_go_right():
    table = Table(header=["이름", "내용", "수", "정원"], rows=[["가", "2027년 봄 과정", 3, "20명"], ["나", "여름", 10, "5명"]])
    assert right_columns(table) == (2, 3)


def _contrast(first: str, second: str) -> float:
    def light(color: str) -> float:
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        parts = [part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4 for part in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(first), light(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("color", list(BASIC_DOCUMENT_COLORS))
def test_design_colours_stay_readable(color):
    accent = ACCENTS[color]
    assert _contrast(accent.main, "#FFFFFF") >= 4.5
    assert _contrast(accent.main, accent.tint) >= 4.0
    assert _contrast(accent.spark, "#14171C") >= 7
    assert _contrast(accent.glow, "#14171C") >= 7


@pytest.mark.parametrize("look", LOOKS)
@pytest.mark.parametrize("color", list(BASIC_DOCUMENT_COLORS))
def test_every_colour_works(look, color):
    assert create_basic_document("행사 안내문", sample_content("행사 안내문"), look=look, color=color).validate().ok


def test_same_content_gives_the_same_ids():
    first, second = (create_basic_document("회의록", sample_content("회의록"), look="design") for _ in range(2))
    assert first.sections[0].element.xpath("//*/@id") == second.sections[0].element.xpath("//*/@id")


@pytest.mark.parametrize("look", LOOKS)
def test_photos_keep_their_proportions(look, workspace_photo):
    content = sample_content("result_report")
    content["photos"] = [{"path": workspace_photo, "caption": "가로 사진"}]
    document = create_basic_document("result_report", content, look=look)
    pictures = list(document.sections[0].element.iter("{*}pic"))
    assert len(pictures) == 1
    size = pictures[0].find("{*}sz")
    assert int(size.get("width")) / int(size.get("height")) == pytest.approx(2, rel=0.01)


@pytest.fixture
def workspace_photo(tmp_path, monkeypatch):
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([str(tmp_path)]))
    (tmp_path / "photo.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 20, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + b"\x80" * 40) * 20)) + chunk(b"IEND", b""))
    return "photo.png"


def test_an_unreadable_photo_is_named_before_the_document_is_made(workspace_photo):
    content = sample_content("result_report")
    content["photos"] = [{"path": workspace_photo}, {"path": "없는사진.png"}]
    with pytest.raises(BasicDocumentError) as caught:
        create_basic_document("result_report", content)
    assert [problem.split(":")[0] for problem in caught.value.problems] == ["photos[1].path"]


# --- 명령줄 ---
def _run(*arguments: str) -> tuple[int, str, str]:
    out, err = StringIO(), StringIO()
    return main(["basic-document", *arguments], prog="hwpx", stdout=out, stderr=err), out.getvalue(), err.getvalue()


def test_command_lists_frames_and_creates(tmp_path):
    code, text, _ = _run("list")
    assert code == 0 and "회의록 (minutes)" in text and "디자인형(design)" in text
    code, text, _ = _run("sample", "minutes")
    content = tmp_path / "content.json"
    content.write_text(text, encoding="utf-8")
    assert code == 0 and json.loads(text) == sample_content("minutes")
    target = tmp_path / "회의록.hwpx"
    code, text, _ = _run("--json", "create", "회의록", "--content", str(content), "--look", "디자인형", "--out", str(target))
    result = json.loads(text)
    assert code == 0 and result["look"] == "design" and Path(result["output"]) == target
    assert HwpxDocument.open(target).validate().ok
    before = target.read_bytes()
    code, _, error = _run("create", "회의록", "--sample", "--look", "auto", "--out", str(target))
    assert code == 2 and error and target.read_bytes() == before


def test_command_reports_unfilled_frame(tmp_path):
    content = tmp_path / "frame.json"
    content.write_text(json.dumps(document_frame("minutes"), ensure_ascii=False), encoding="utf-8")
    code, _, error = _run("create", "minutes", "--content", str(content), "--look", "추천", "--out", str(tmp_path / "x.hwpx"))
    assert code == 2 and "아직 채우지 않은 칸" in error
    assert not (tmp_path / "x.hwpx").exists()


def test_command_asks_for_the_look_instead_of_choosing_silently(tmp_path):
    target = tmp_path / "안내.hwpx"
    code, _, error = _run("create", "행사 안내문", "--sample", "--out", str(target))
    assert code == 2 and not target.exists()
    assert "깔끔한 기본형," in error and "세련된 디자인형(추천)," in error and "공공기관형" in error and "--look auto" in error


def test_each_kind_recommends_a_look_and_auto_uses_it(tmp_path):
    listed = {item["kind"]: item for item in list_basic_documents()}
    assert {kind for kind, item in listed.items() if item["recommendedLook"] == "design"} == {"event_notice"}
    assert all(item["lookQuestion"].count("(추천)") == 1 for item in listed.values())
    for kind in ("event_notice", "minutes"):
        result = write_basic_document(kind, sample_content(kind), str(tmp_path / f"{kind}.hwpx"))
        assert result["look"] == listed[kind]["recommendedLook"]


def test_the_hwpx_command_knows_it():
    from hwpx_automation.office.agent.cli import main as hwpx

    out = StringIO()
    assert hwpx(["basic-document", "list"], stdout=out, stderr=StringIO()) == 0
    assert "신청서" in out.getvalue()


def test_one_page_kind_warns_when_it_runs_over(tmp_path):
    content = sample_content("one_page_brief")
    content["reasons"] = ["긴 까닭을 여러 문장으로 적어 한 쪽을 넘깁니다. " * 5] * 4
    content["budget"] = content["budget"] * 3
    result = write_basic_document("one_page_brief", content, str(tmp_path / "over.hwpx"), look="design")
    assert result["estimatedPages"] == 2 and "1쪽 양식" in result["warnings"][0]
