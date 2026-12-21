# SPDX-License-Identifier: Apache-2.0
"""LocalTask contract tests use no server, model weights or private documents."""

from __future__ import annotations

import json

import pytest
from hwpx import HwpxDocument
from hwpx_automation.office.compact import LocalChat, LocalTask, validate_document


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(tmp_path))


@pytest.fixture
def simple():
    return LocalTask(
        ("부서", "제목"),
        tables={"목록": ("번호", "이름", "내용")},
        required=("제목",),
        required_columns={"목록": ("번호", "이름")},
        title="사내 행사",
    )


def no_model(*args):
    raise AssertionError("structured data must bypass inference")


def replies(*answers):
    queue = iter(answers)

    def chat(prompt, schema):
        assert prompt and schema["type"] == "object"
        return next(queue)

    return chat


def publish(draft, dest):
    return draft.save_copy(dest, review_id=draft.preview()["reviewId"])


def test_exact_record_roundtrip_and_frozen_review(simple, tmp_path):
    original = {"제목": "첫 문단\n둘째 문단", "부서": "문화부"}
    rows = simple.csv_rows('\ufeff번호,이름,내용\r\n007,홍여름,"회의, 준비"\r\n002,최봄,\r\n')
    draft = simple.propose(original, tables={"목록": rows}, model=no_model)
    view = draft.preview()
    assert draft.ok and view["reviewRequired"] and view["values"] == original
    assert view["tables"]["목록"][1] == {"번호": "002", "이름": "최봄"}
    assert not list(tmp_path.iterdir())
    rows[0]["이름"] = original["제목"] = view["values"]["제목"] = "바뀜"
    view["tables"]["목록"].clear()
    out = tmp_path / "output" / "시안.hwpx"
    assert not draft.save_copy(out, review_id="another")["ok"]
    assert not out.exists()
    result = publish(draft, out)
    assert result["saved"] and result["ok"] and validate_document(str(out))["ok"]
    with HwpxDocument.open(out) as d:
        assert "첫 문단\n둘째 문단" in d.text.plain()
        assert "바뀜" not in d.text.plain()
        t = d.tables.with_nested[0]
        assert t.cell(1, 0).text == "007"
        assert t.cell(1, 1).text == "홍여름"
        assert t.cell(1, 2).text == "회의, 준비"
        assert t.cell(2, 0).text == "002"
        assert not t.cell(2, 2).text
    before = out.read_bytes()
    assert not publish(draft, out)["ok"] and before == out.read_bytes()


@pytest.mark.parametrize("csv", [
    "", "A", "A,A\n0,1", "A,\n0,1", "A,B\n0,1,2", "A,B\n0", "A,B\n,", "A\n\n",
    'A,B\n"미완성,두번째', " A\n값", "A\n\x00", "A,B\n1,2\n\n3,4",
])
def test_bad_csv_has_no_partial_import(csv):
    with pytest.raises(ValueError):
        LocalTask.csv_rows(csv)


@pytest.mark.parametrize("options", [
    {}, {"fields": ["A", "A"]}, {"fields": [""]}, {"fields": "title"},
    {"fields": ["A"], "tables": {"A": ["B"]}},
    {"tables": {"항목": []}}, {"tables": {"항목": ["C", "C"]}},
    {"fields": ["A"], "required": ["B"]},
    {"tables": {"항목": ["A"]}, "required_columns": {"항목": ["B"]}},
    {"fields": ["A"], "required_columns": {"목록": ["B"]}},
])
def test_schema_is_host_defined(options):
    with pytest.raises((ValueError, TypeError)):
        LocalTask(**options)


@pytest.mark.parametrize(("fields", "tables"), [
    ({}, None), ({"부서": "가"}, {}), ({"제목": "가", "없는 칸": "나"}, {}),
    ({"제목": "1\x00"}, None), ({"제목": "\ud800"}, None), ({"제목": True}, None),
    ({"제목": "가"}, {"목록": []}), ({"제목": "가"}, {"목록": [{"번호": "02"}]}),
    ({"제목": "가"}, {"목록": [None]}), ({"제목": "가"}, {"목록": [{"번호": 2}]}),
    ({"제목": "가"}, {"다른 표": [{"번호": "1"}]}),
    ({"제목": "가"}, {"목록": [{"번호": "1", "이름": "가"}, {}]}),
])
def test_invalid_structured_input_is_atomic(simple, fields, tables, tmp_path):
    plan = simple.propose(fields, tables=tables)
    assert not plan.ok and not plan.preview()["ok"]
    assert not plan.save_copy(tmp_path / "out.hwpx", review_id="")["ok"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("profile", ["lite", "standard", "compare"])
def test_no_cells_in_prompts_and_reuse_approved_headers(simple, profile):
    calls = []

    def model(prompt, schema):
        calls.append((prompt, schema))
        if "다른주제" in schema["properties"]:
            return '{"다른주제":false}'
        if "오류" in schema["properties"]:
            return '{"오류":false}'
        if "표제" in prompt:
            return '{"선택":"제목"}'
        return '{"성함":"이름","순번":"번호"}'

    records = [{"순번": str(i).zfill(3), "성함": "함비밀"} for i in range(75)]
    result = simple.propose({"표제": "연구명단"}, tables={"목록": records}, model=model, profile=profile)
    shown = result.preview()
    assert result.ok and shown["tables"]["목록"][9]["번호"] == "009"
    assert len(calls) == 3
    for secret in ("함비밀", "연구명단", "009", "사내 행사"):
        assert secret not in json.dumps(calls, ensure_ascii=False)
    binding = shown["mapping"]
    records[3]["성함"] = "새사람"
    other = simple.propose({"표제": "두 번째"}, tables={"목록": records}, model=no_model, mapping=binding)
    assert other.ok and other.preview()["tables"]["목록"][3]["이름"] == "새사람"
    assert other.preview()["reviewId"] != shown["reviewId"]
    records[1]["추가"] = "새로운 열"
    assert not simple.propose({"표제": "다음"}, tables={"목록": records}, mapping=binding, model=no_model).ok


@pytest.mark.parametrize("answer", [
    '{"선택":"제목","출력":"x.hwpx"}', '{"선택":"경로"}', '{"선택":"해당 없음"}',
    '{"선택":"제목","선택":"부서"}', '{"선택":123}', '{"선택":null}', "[]", "null", "no",
])
def test_header_model_cannot_add_instructions_or_force_unknown_targets(simple, answer):
    assert not simple.propose({"표제": "행사"}, model=replies(answer)).ok


def test_duplicate_targets_are_refused_even_across_different_rows():
    task = LocalTask(tables={"표": ("A", "B")})
    chat = replies('{"a":"A","b":"A"}')
    draft = task.propose({}, tables={"표": [{"a": "1"}, {"b": "2"}]}, model=chat, profile="lite")
    assert not draft.ok and draft.preview()["error"]["code"] == "COLLISION"


def test_invalid_saved_mapping_never_remaps_exact_headers(simple):
    for invalid in ({"fields": {"제목": "부서"}, "tables": {}}, {}, {"fields": None, "tables": {}}):
        assert not simple.propose({"제목": "교류회"}, mapping=invalid, model=no_model).ok
    assert not simple.propose({"제목": "교류회", "표제": "강연"}, model=replies('{"선택":"제목"}')).ok


def test_free_memo_combined_with_typed_rows(simple):
    def model(prompt, schema):
        assert "명비밀" not in prompt and "명비밀" not in str(schema)
        assert "목록" not in prompt and "목록" not in str(schema)
        assert schema == {"type": "object"}
        return '{"제목":"여름 음악회"}'
    plan = simple.propose("제목 '여름 음악회', 17일 추후 확인", model=model,
                          tables={"목록": [{"번호": "03", "이름": "명비밀"}]})
    assert plan.ok and plan.preview()["unassigned"] == ["17"]
    assert plan.preview()["tables"]["목록"][0]["이름"] == "명비밀"


@pytest.mark.parametrize("bad", [
    '{"기록":[{"칸":"제목","값":"추측"}]}', '{"기록":[{"칸":"대상","값":"별빛"}]}',
    '{"기록":[{"칸":"제목","값":42}]}', '{"기록":[{"칸":"제목","값":"별빛","path":"evil"}]}',
    '{"기록":[{"칸":"제목","값":"별빛"},{"칸":"제목","값":"별빛"}]}',
    '{"기록":[{"칸":"제목","값":"300"}]}', '{"기록":[{"칸":"제목","값":"1234"}]}',
    '{"기록":[]}', '{"기록":null}', '{"기록":[],"output":"unsafe"}', '{"기록":[null]}',
])
def test_memo_reply_cannot_invent_numbers_or_destinations(simple, bad):
    memo = "제목은 별빛. 12,300원 000-1234-9999"
    assert not simple.propose(memo, tables={}, model=replies(bad), profile="standard").ok


@pytest.mark.parametrize("bad_rows", [
    "null", "[]", "{}", '[{}]', '[{"번호":"02","이름":"나"},{}]',
    '[{"번호":"02","이름":"나","경로":""}]', '[{"번호":"02","이름":"나","이름":"다"}]',
    '[{"번호":"02","이름":"나"},{"번호":"02","이름":"추측"}]',
])
def test_one_bad_row_rejects_entire_memo(simple, bad_rows):
    out = '{"제목":"여름","목록":' + bad_rows + '}'
    assert not simple.propose("여름 02 나 다", model=replies(out), profile="standard").ok


def test_json_and_schema_grammar_match(simple):
    memo = "제목은 여름 02 나"
    a = simple.propose(memo, model=replies('{"제목":"여름","목록":[{"번호":"02","이름":"나"}]}'))
    b = simple.propose(memo, profile="standard", model=replies(
        '{"제목":"여름","부서":"","목록":[{"번호":"02","이름":"나","내용":""}]}'))
    assert a.ok and b.ok and a.preview()["values"] == b.preview()["values"]
    assert a.preview()["tables"] == b.preview()["tables"]


def test_existing_document_holds_no_leak_no_overwrite_stale(tmp_path):
    src = tmp_path / "원본비밀.hwpx"
    with HwpxDocument.new() as d:
        d.add_paragraph("담당자   이비밀")
        d.add_paragraph("바꾸지 않는 줄")
        d.save(src)
    with HwpxDocument.open(src) as d:
        key = next(b.id for b in d.text.iter_blocks() if "담당자" in b.text)
    before = src.read_bytes()
    fields = {key: "담당자"}
    with pytest.raises(ValueError):
        LocalTask.edit(src, fields, prefixes={key: "다른 라벨"})
    task = LocalTask.edit(src, fields, prefixes={key: "담당자   "})
    assert not task.propose("성명을 수정하지 마세요", profile="standard", model=replies('{"수정":false}')).ok
    assert not task.propose({"담당자": "이비밀"}).ok
    answers = replies('{"수정":true}', '{"기록":[{"칸":"담당자","값":"박하늘"}]}')

    def private(prompt, schema):
        assert "비밀" not in prompt and "바꾸지 않는 줄" not in prompt
        return answers(prompt, schema)

    draft = task.propose("담당자를 박하늘로 바꿔 주세요", model=private, profile="standard")
    assert draft.ok
    assert draft.preview()["changes"][0]["before"] == ["담당자   이비밀"]
    assert not publish(draft, src)["ok"]
    assert not publish(draft, src.with_suffix(".hwp"))["ok"]
    copy = tmp_path / "수정.hwpx"
    assert publish(draft, copy)["ok"] and before == src.read_bytes()
    with HwpxDocument.open(copy) as d:
        assert "담당자   박하늘" in d.text.plain() and "바꾸지 않는 줄" in d.text.plain()
    src.write_bytes(b"changed")
    assert publish(draft, tmp_path / "stale.hwpx")["error"]["code"] == "STALE"
    assert not (tmp_path / "stale.hwpx").exists()


def test_bad_custom_writer_cannot_publish(simple, tmp_path):
    def wrong(values, records, path):
        path.write_bytes(b"not an HWPX document")
        return {"ok": True}
    target = tmp_path / "bad.hwpx"
    draft = LocalTask(("A",), writer=wrong).propose({"A": "1"})
    assert not publish(draft, target)["ok"]
    assert not target.exists()
    link = tmp_path / "symlink.hwpx"
    link.symlink_to(target)
    assert not publish(simple.propose({"제목": "표제"}), link)["ok"]
    assert not target.exists()


def test_raced_destination_is_preserved(tmp_path):
    out = tmp_path / "race.hwpx"

    def race(values, records, staged):
        with HwpxDocument.new() as doc:
            doc.add_paragraph("검토")
            doc.save(staged)
        out.write_bytes(b"existing")
        return {"ok": True}
    draft = LocalTask(("A",), writer=race).propose({"A": "1"})
    assert not publish(draft, out)["ok"] and out.read_bytes() == b"existing"


@pytest.mark.parametrize("protocol", ["ollama", "strata"])
def test_loopback_and_completion_required(monkeypatch, protocol):
    import http.client

    seen = []
    responses = [
        {"message": {"content": content}, "done": True, "done_reason": x}
        if protocol == "ollama" else {"choices": [{"message": {"content": content}, "finish_reason": x}]}
        for content, x in [('{"선택":"제목"}', "stop"), ('{"오류":false}', "stop"), ('{"선택":"제목"}', "length")]
    ]

    class Fake:
        status = 200

        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 20100

        def request(self, method, path, body, headers):
            seen.append([method, path, json.loads(body)])

        def getresponse(self):
            return self

        def read(self, limit):
            return json.dumps(responses.pop(0)).encode()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Fake)
    local = LocalChat("model", api=protocol, port=20100, cpu_only=protocol=="ollama")
    job = LocalTask(("제목",))
    assert job.propose({"표제": "내용"}, model=local).ok
    assert not job.propose({"표제": "내용"}, model=local).ok
    assert len(seen) == 3 and seen[0][0] == "POST"
    assert seen[0][1] == ("/api/chat" if protocol == "ollama" else "/v1/chat/completions")
    assert "내용" not in str(seen)
    assert not job.propose("A" * 4097, model=local).ok and len(seen) == 3


def test_profile_and_server_configuration():
    with pytest.raises(ValueError):
        LocalTask(("이름",)).propose({"이름": "가"}, profile="guess")
    with pytest.raises(ValueError):
        LocalChat("model", api="remote")
    with pytest.raises(ValueError):
        LocalChat("model", port=70000)
    assert not LocalTask(("이름",)).propose("아무개").ok


def test_schema_is_a_copy_and_approved_names_are_bound_to_it(simple):
    layout = simple.schema()
    assert layout["fields"] == ["부서", "제목"]
    assert layout["tables"]["목록"] == ["번호", "이름", "내용"]
    assert layout["required"] == ["제목"]
    layout["required_columns"]["목록"].clear()
    assert simple.schema()["required_columns"]["목록"] == ["번호", "이름"]
    one = simple.propose({"표제": "강연"}, model=replies('{"선택":"제목"}', '{"오류":false}'))
    approval = one.preview()["mapping"]
    assert simple.propose({"표제": "낭독"}, mapping=approval, model=no_model).ok
    changed = LocalTask(["제목", "표제어"])
    draft = changed.propose({"표제": "낭독"}, mapping=approval, model=no_model)
    assert not draft.ok and draft.preview()["error"]["code"] == "MAPPING_CHANGED"


def test_literal_fields_no_evaluation():
    lines = "\ufeff물품번호=003\r\n식=a=b+c\r\n스페이스=  안쪽  \n"
    assert LocalTask.read_fields(lines) == {"물품번호": "003", "식": "a=b+c", "스페이스": "  안쪽  "}


@pytest.mark.parametrize("data", ("", "제목", "=값", "이름= ", " 이름=가", "A=1\nA=2", "A=x\n\nB=b", "A=\x00"))
def test_bad_field_line_is_not_skipped(data):
    with pytest.raises(ValueError):
        LocalTask.read_fields(data)


def test_spreadsheet_field_values_survive_quotes_line_breaks_and_equals():
    source = '\ufeff제목\t003\r\n본문\t"첫째 ""문장""\r\n\r\n둘째\t문장 = 끝"\r\n'
    assert LocalTask.tsv_fields(source) == {"제목": "003", "본문": '첫째 "문장"\n\n둘째\t문장 = 끝'}
    assert LocalTask.tsv_fields("순서\t=1+2") == {"순서": "=1+2"}


@pytest.mark.parametrize("source", ("", "제목\t", "\t값", "A\t1\nA\t2", "A\t1\n\nB\t2", 'A\t"1', "A\t1\t2", "A\t\x00"))
def test_reject_incomplete_spreadsheet_fields(source):
    with pytest.raises(ValueError):
        LocalTask.tsv_fields(source)


def test_intent_questions_have_a_short_output_budget():
    from hwpx_automation.office.compact import LocalChat, edit_intent
    question = edit_intent("고치지 마세요")
    assert LocalChat("demo")._body(*question)["options"]["num_predict"] == 56
    assert LocalChat("demo", api="strata", max_tokens=32)._body(*question)["max_tokens"] == 32


def test_new_host_policy_rechecks_approved_headers_even_with_same_layout():
    old = LocalTask(["제목"])
    alias = {"이전 제목": "동아리"}
    mapping = old.propose(alias, model=replies('{"선택":"제목"}', '{"오류":false}')).preview()["mapping"]
    current = LocalTask(["제목"], accept_header=lambda key: key != "이전 제목")
    result = current.propose(alias, mapping=mapping, model=no_model)
    assert result.preview()["error"]["code"] == "PROTECTED_INPUT"
    assert current.propose({"제목": "도서관"}, model=no_model).ok


def test_approved_vocabulary_wins_and_ambiguity_is_not_inferred():
    task = LocalTask(
        ["행사명", "팀"],
        tables={"참여자": ("소속", "성명")},
        aliases={"행사명": ("제목",), "팀": ("부서",), "소속": ("부서",), "성명": ("이름",)},
    )
    draft = task.propose({"제목": "교류회", "부서": "기획"}, tables={
        "참여자": [{"부서": "운영", "이름": "가람"}],
    }, model=no_model)
    view = draft.preview()
    assert draft.ok and view["values"] == {"행사명": "교류회", "팀": "기획"}
    assert view["tables"] == {"참여자": [{"소속": "운영", "성명": "가람"}]}
    assert task.propose({"제목": "교류회", "부서": "기획"}, tables={
        "참여자": [{"부서": "운영", "이름": "가람"}],
    }, model=no_model, mapping=view["mapping"]).ok
    assert not task.propose({"제목": "1", "행사명": "2"}, model=no_model).ok
    ambiguous = LocalTask(["A", "B"], aliases={"A": ("A1",), "B": ("A1",)})
    assert ambiguous.propose({"A1": "내용"}, model=no_model).preview()["error"]["code"] == "AMBIGUOUS_HEADER"
    with pytest.raises(ValueError):
        LocalTask(["A"], aliases={"B": ("제목",)})


def test_aliases_remove_only_the_resolved_destination_from_model_choices():
    task = LocalTask(["장소", "내용"], aliases={"내용": ("개요",)})
    def select(prompt, schema):
        if "오류" in schema["properties"]:
            assert "위치" in prompt and "개요" not in prompt
            return '{"오류":false}'
        assert schema["properties"]["선택"]["enum"] == ["장소", "해당 없음"]
        return '{"선택":"장소"}'
    result = task.propose({"개요": "소설", "위치": "강당"}, model=select)
    assert result.preview()["values"] == {"장소": "강당", "내용": "소설"}


def test_bind_headers_without_private_rows(simple):
    links = {"표제": "제목", "부서": "부서"}
    columns = {"목록": {"순번": "번호", "참석자": "이름"}}
    preset = simple.bind_headers(links, tables=columns)
    links.clear()
    columns["목록"].clear()
    assert preset["fields"] == {"표제": "제목", "부서": "부서"}
    assert preset["tables"] == {"목록": {"순번": "번호", "참석자": "이름"}}
    values = {"부서": "기획팀", "표제": "담소"}
    rows = {"목록": [{"참석자": "가온", "순번": "007"}]}
    view = simple.propose(values, tables=rows, mapping=preset, model=no_model).preview()
    assert view["ok"] and view["values"] == {"제목": "담소", "부서": "기획팀"}
    assert view["tables"] == {"목록": [{"번호": "007", "이름": "가온"}]}
    assert not simple.propose({"표제": "담소"}, tables=rows, mapping=preset, model=no_model).ok


@pytest.mark.parametrize(("fields", "tables"), [
    ({}, None),
    ({"표제": "내용"}, None),
    ({"표제": "제목", "성명": "제목"}, None),
    ({"부서": "제목"}, None),
    ({" ": "제목"}, None),
    ({"표제": []}, None),
    ({}, {"목록": {"순서": "제목"}}),
    ({}, {"목록": {}}),
    ({}, {"목록": {"순서": "번호", "순번": "번호"}}),
    ({}, {"미등록": {"순서": "번호"}}),
    ({}, {"목록": ["순서", "순번"]}),
    ("표제", None),
    ({}, ["목록"]),
])
def test_bind_headers_rejects_bad_choices(simple, fields, tables):
    with pytest.raises((TypeError, ValueError)):
        simple.bind_headers(fields, tables=tables)


def test_bind_headers_protects_reserved_sources_and_fixed_aliases():
    job = LocalTask(
        ["제목", "장소"], tables={"목록": ["이름"]},
        aliases={"장소": ["위치"]}, accept_header=lambda key: key != "승인",
    )
    with pytest.raises(ValueError):
        job.bind_headers({"승인": "제목"})
    with pytest.raises(ValueError):
        job.bind_headers({}, tables={"목록": {"승인": "이름"}})
    with pytest.raises(ValueError):
        job.bind_headers({"위치": "제목"})
    fixed = job.bind_headers({"위치": "장소"})
    assert job.propose({"위치": "북관"}, mapping=fixed, model=no_model).ok


def created_reply(*, quote=False, base="일반", fields=None, records=None):
    def entries(record):
        items = [{"값": value, "칸": key} for key, value in record.items()]
        if quote:
            for item in items:
                item["발췌"] = item["값"]
        return items

    data = {base: entries(fields or {})}
    for label, rows in (records or {}).items():
        data[label] = [entries(row) for row in rows]
    return json.dumps(data, ensure_ascii=False)


def test_compare_checked_agreement_and_different_responses(simple):
    note = "주제는 달, 부서는 연구, 도서입니다."
    first = created_reply(fields={"제목": "달", "부서": "연구"})
    repeated = created_reply(quote=True, fields={"제목": "달", "부서": "연구"})
    alt = created_reply(quote=True, fields={"제목": "달", "부서": "도서"})
    d1 = simple.propose(note, tables={}, model=replies(first, repeated), profile="compare")
    assert d1.preview()["comparison"] == "agree" and d1.preview()["reviewDifferences"] == []
    d2 = simple.propose(note, tables={}, model=replies(first, alt, '{"선택":"2"}'), profile="compare")
    assert d2.preview()["comparison"] == "selected"
    assert d2.preview()["reviewDifferences"] == [{"field": "부서"}]
    assert d2.preview()["values"] == {"제목": "달", "부서": "도서"}
    d3 = simple.propose(note, tables={}, model=replies(created_reply(), repeated), profile="compare")
    assert d3.preview()["comparison"] == "one_empty"
    assert d3.preview()["reviewDifferences"] == [{"field": "부서"}, {"field": "제목"}]
    assert d3.preview()["values"] == {"제목": "달", "부서": "연구"}


@pytest.mark.parametrize("decision", [
    '{"선택":"보류"}', '{"선택":null}', '{"선택":"1", "추가":"금지"}', '{"선택":"1","선택":"2"}',
    '{"선택":["1"]}', '{"선택":"3"}', '[]', '{"선택":1}',
])
def test_compare_never_merges_or_overrides_checked_answers(simple, decision):
    model = replies(created_reply(fields={"제목": "가"}), created_reply(quote=True, fields={"제목": "나"}), decision)
    assert not simple.propose("가, 나", model=model, profile="compare").ok


def test_compare_checks_the_entire_response_even_on_one_invalid_candidate(simple):
    first = created_reply(fields={"제목": "가"}, records={"목록": [{"번호": "7", "이름": "수호"}]})
    for alt in [
        created_reply(quote=True, records={"목록": [{"번호": "7", "이름": "다른 이름"}]}),
        created_reply(quote=True, records={"목록": [{"번호": "7", "경로": ""}]}),
        created_reply(quote=True, records={"목록": [{}]}),
        '{"일반":[],"저장":"실행"}',
        '{"일반":[{"칸":"제목","값":"가","발췌":"나"}]}',
        '{"일반":[{"칸":"제목","값":"가","발췌":"가상"}]}',
        '{"일반":[{"칸":"제목","값":"가"}]}',
        '{"일반":[{"칸":"제목","값":"가","발췌":"가"},{"칸":"제목","값":"나","발췌":"나"}]}',
        '{"일반":[{"칸":"제목","값":"가","발췌":0}]}',
        '{"일반":[{"칸":"제목","값":"가","발췌":"가","첨부":"7"}]}',
        '{"일반":[],"목록":false}',
        '{"일반":[{"값":"나"',
    ]:
        assert not simple.propose("가, 나. 7 수호", model=replies(first, alt), profile="compare").ok


def test_compare_keeps_offline_rows_out_of_all_questions(simple):
    questions = []
    answers = replies(created_reply(fields={"제목": "나"}), created_reply(quote=True, fields={"제목": "가"}),
                      '{"선택":"2"}')

    def respond(prompt, schema):
        questions.append((prompt, schema))
        return answers(prompt, schema)

    rows = {"목록": [{"번호": "001", "이름": "모의참가자"}]}
    view = simple.propose("가, 나", tables=rows, model=respond, profile="compare").preview()
    assert view["ok"] and view["values"] == {"제목": "가"} and view["tables"] == rows
    assert len(questions) == 3
    sent = json.dumps(questions, ensure_ascii=False)
    assert "모의참가자" not in sent and "001" not in sent and "목록" not in sent


def test_compare_edit_stops_before_any_extraction(tmp_path):
    path = tmp_path / "변경 전.hwpx"
    with HwpxDocument.new() as doc:
        doc.add_paragraph("가짜이름")
        doc.save(path)
    with HwpxDocument.open(path) as doc:
        block = next(b for b in doc.text.iter_blocks() if b.text == "가짜이름")
    job = LocalTask.edit(path, {block.id: "이름"})
    view = job.propose("그대로 둬", model=replies('{"수정":false}'), profile="compare").preview()
    assert view["error"]["code"] == "HOLD"


@pytest.mark.parametrize("decision", [
    '{"행동":"보류"}', '{"행동":"참고"}', '{"행동":"취소"}', '{"행동":"유지"}',
    '{"행동":"다른 문서"}', '{"행동":"수정","경로":"a"}', '{"행동":true}', '{"수정":true}',
])
def test_compare_edit_requires_a_whole_affirmative_class(tmp_path, decision):
    path = tmp_path / "기존.hwpx"
    with HwpxDocument.new() as doc:
        doc.add_paragraph("이전값")
        doc.save(path)
    with HwpxDocument.open(path) as doc:
        block = next(b for b in doc.text.iter_blocks() if b.text == "이전값")
    job = LocalTask.edit(path, {block.id: "분류"})
    before = path.read_bytes()
    calls = []

    def ask(prompt, schema):
        calls.append(prompt)
        assert list(schema["properties"]) == ["행동"]
        assert not any(s in prompt for s in ("이전값", "분류", "기존.hwpx"))
        return decision

    plan = job.propose("일정 관련 참고입니다.", model=ask, profile="compare")
    assert not plan.ok and len(calls) == 1
    assert "reviewId" not in plan.preview()
    assert not plan.save_copy(tmp_path / "실패.hwpx", review_id="무효")["ok"]
    assert not (tmp_path / "실패.hwpx").exists() and path.read_bytes() == before


@pytest.mark.parametrize("decision", ["수정", "기재"])
def test_compare_edit_can_publish_after_a_fresh_review(tmp_path, decision):
    path = tmp_path / "이전.hwpx"
    with HwpxDocument.new() as doc:
        doc.add_paragraph("첫째")
        doc.save(path)
    with HwpxDocument.open(path) as doc:
        block = next(b for b in doc.text.iter_blocks() if b.text == "첫째")
    job = LocalTask.edit(path, {block.id: "순서"})
    before = path.read_bytes()
    plan = job.propose("둘째로 고쳐주세요.", profile="compare", model=replies(
        json.dumps({"행동": decision}), '{"기록":[{"칸":"순서","값":"둘째"}]}', '{"순서":"둘째"}',
    ))
    assert plan.preview()["comparison"] == "agree"
    target = tmp_path / "사본.hwpx"
    assert publish(plan, target)["ok"]
    with HwpxDocument.open(target) as doc:
        assert "둘째" in doc.text.plain()
    assert before == path.read_bytes()


@pytest.mark.parametrize("profile", ["lite", "standard", "compare"])
def test_order_and_sparse_columns_do_not_change_the_questions(profile):
    task = LocalTask(("날짜", "모임"), tables={"기록": ("시간", "내용"), "출석": ("성명", "부서")})
    names = {"일시": "날짜", "주제": "모임", "시각": "시간", "메모": "내용", "이름": "성명", "소속": "부서"}

    def run(values, tables):
        questions = []

        def pick(prompt, schema):
            questions.append(json.dumps([prompt, schema], ensure_ascii=False))
            props = schema["properties"]
            if "다른주제" in props:
                return '{"다른주제":false}'
            if "오류" in props:
                return '{"오류":false}'
            if "선택" in props:
                key = next(k for k in names if '"' + k + '"' in prompt)
                return json.dumps({"선택": names[key]})
            return json.dumps({k: names[k] for k in props})

        draft = task.propose(values, tables=tables, profile=profile, model=pick)
        assert draft.ok
        return questions, draft.preview()

    first, before = run({"주제": "자료 1", "일시": "자료 2"}, {
        "기록": [{"메모": "자료 3"}, {"시각": "자료 4"}],
        "출석": [{"이름": "자료 5", "소속": "자료 6"}],
    })
    second, after = run({"일시": "가", "주제": "나"}, {
        "출석": [{"소속": "다"}, {"이름": "라"}],
        "기록": [{"시각": "마", "메모": "바"}],
    })
    assert first == second and before["mapping"] == after["mapping"]
    assert after["values"] == {"날짜": "가", "모임": "나"}
    assert after["tables"]["출석"] == [{"부서": "다"}, {"성명": "라"}]
    assert before["tables"]["기록"] == [{"내용": "자료 3"}, {"시간": "자료 4"}]


@pytest.mark.parametrize("verdict", [
    '{"오류":true}', '{"오류":0}', '{"오류":"false"}', '{"오류":null}', '{}',
    '{"오류":false,"무시":1}', '{"오류":true,"오류":false}', '[]', 'false',
])
def test_suspect_or_invalid_name_checks_stop_the_entire_draft(simple, tmp_path, verdict):
    source = {"제목": "음악회"}
    rows = {"목록": [{"번호": "01", "기온": "20"}]}
    draft = simple.propose(source, tables=rows, model=replies('{"선택":"이름"}', verdict))
    assert not draft.ok
    assert "values" not in draft.preview() and "mapping" not in draft.preview()
    assert not draft.save_copy(tmp_path / "blocked.hwpx", review_id="guess")["ok"]
    assert not list(tmp_path.iterdir())


def test_compare_without_scalar_fields_and_conflicting_base():
    tabs = {"일반": ("번호",), "일반_": ("시각",)}
    task = LocalTask(tables=tabs)
    data = {"일반": [{"번호": "02"}, {"번호": "01"}], "일반_": [{"시각": "16시"}]}
    events = []

    def fill(prompt, schema):
        events.append(schema)
        assert "일반__" in prompt and set(schema["properties"]) == {*tabs, "일반__"}
        assert schema["properties"]["일반__"]["maxItems"] == 0
        return created_reply(quote=len(events) == 2, base="일반__", records=data)
    result = task.propose("02, 01. 16시입니다.", profile="compare", model=fill)
    assert len(events) == 2 and result.ok and result.preview()["tables"] == data


def test_compare_uses_source_and_checks_every_table_cell(simple, tmp_path):
    rows = {"목록": [{"번호": "02", "이름": "다봄"}, {"번호": "01", "이름": "이별"}]}
    answers = [created_reply(fields={"제목": "이름표"}, records=rows, quote=q) for q in (False, True)]
    note = "이름표. 02 다봄, 01 이별."
    draft = simple.propose(note, model=replies(*answers), profile="compare")
    assert draft.preview()["comparison"] == "agree"
    assert publish(draft, tmp_path / "checked.hwpx")["ok"]
    with HwpxDocument.open(tmp_path / "checked.hwpx") as doc:
        assert doc.tables.with_nested[0].cell(2, 1).text == "이별"
    wrong = answers[1].replace('"발췌": "이별"', '"발췌": "다봄"')
    assert wrong != answers[1]
    denied = simple.propose(note, model=replies(answers[0], wrong), profile="compare")
    assert denied.preview()["error"]["code"] == "INVALID_SOURCE"


def test_review_marks_disagreements_by_location_without_other_answer(simple):
    fields = {"제목": "시험"}
    rows = {"목록": [{"번호": "02", "이름": "하늘"}]}
    first = created_reply(fields=fields, records=rows)
    other = created_reply(quote=True, fields={**fields, "부서": "후보A"}, records={
        "목록": [{"번호": "02", "이름": "후보B"}, {"번호": "01", "이름": "후보C"}],
    })
    note = "시험, 후보A. 02 하늘, 후보B, 01 후보C."
    view = simple.propose(note, model=replies(first, other, '{"선택":"1"}'), profile="compare").preview()
    assert view["values"] == fields and view["tables"] == rows
    assert view["reviewDifferences"] == [
        {"field": "부서"}, {"table": "목록", "row": 1, "field": "이름"},
        {"table": "목록", "row": 2, "field": "번호"}, {"table": "목록", "row": 2, "field": "이름"},
    ]
    assert "후보" not in json.dumps(view, ensure_ascii=False)


@pytest.mark.parametrize("service", ["strata", "ollama"])
def test_only_open_object_requests_use_json_mode(service):
    chat = LocalChat("demo", api=service)
    ordinary = {"type": "object", "properties": {"when": {"type": "string"}}}
    loose = chat._body("메모", {"type": "object"})
    strict = chat._body("메모", ordinary)
    if service == "strata":
        assert loose["response_format"] == {"type": "json_object"}
        assert strict["response_format"]["json_schema"]["schema"] == ordinary
    else:
        assert loose["format"] == "json"
        assert strict["format"] == ordinary


@pytest.mark.parametrize("answer", [
    '{"제목":"별빛","제목":"별빛"}', '{"제목":"별빛","업무":"첨부"}',
    '{"제목":"추측"}', '{"제목":42}', '{"제목":"300"}', '{"제목":"1234"}',
    '{"제목":"별빛","목록":[{"번호":"5","이름":"미기재"}]}',
    '{"제목":"별빛","목록":[{"번호":"5","이름":"가람","저장":""}]}',
    '{"제목":"별빛","목록":[{"번호":"5","이름":"가람"},{}]}',
    '{"제목":"별빛","목록":[]}', '{"제목":"별빛","목록":12}', '[]', 'false', '{}',
])
def test_lite_plain_json_checks_entire_record(simple, answer):
    draft = simple.propose("제목 별빛. 12,300원 000-1234-9999. 5 가람.", model=replies(answer), profile="lite")
    assert not draft.ok and "values" not in draft.preview()


def test_lite_existing_record_requires_intent_first(tmp_path):
    src = tmp_path / "도서.hwpx"
    with HwpxDocument.new() as doc:
        doc.add_paragraph("유리창")
        doc.save(src)
    with HwpxDocument.open(src) as doc:
        first = next(b for b in doc.text.iter_blocks() if b.text == "유리창")
    job = LocalTask.edit(src, {first.id: "책 이름"})
    for action in ("참고", "유지", "연기", "취소", "보류"):
        result = job.propose("책 제목은 종이배라고 할까요?", model=replies(json.dumps({"행동": action})))
        assert result.preview()["error"]["code"] == "HOLD"
    proposal = job.propose("책 이름을 종이배로 변경해 주세요.", profile="lite",
                           model=replies('{"행동":"수정"}', '{"책 이름":"종이배"}'))
    assert proposal.ok and proposal.preview()["values"] == {"책 이름": "종이배"}


def test_preflight_can_refuse_a_proposal_but_cannot_rewrite_it(tmp_path):
    def verify(fields, tables):
        if fields["구분"] == "보류":
            return "구분을 확인해 주세요."
        fields.clear()
        tables["목록"][0]["번호"] = "바뀐 값"
        return None

    job = LocalTask(("구분",), tables={"목록": ("번호",)}, check_values=verify)
    rows = {"목록": [{"번호": "001"}]}
    blocked = job.propose({"구분": "보류"}, tables=rows)
    assert not blocked.ok and "reviewId" not in blocked.preview()
    path = tmp_path / "확인.hwpx"
    assert blocked.save_copy(path, review_id="")["error"]["code"] == "INVALID_VALUES"
    assert not path.exists()
    draft = job.propose({"구분": "완료"}, tables=rows)
    assert draft.preview()["values"] == {"구분": "완료"}
    assert draft.preview()["tables"] == rows == {"목록": [{"번호": "001"}]}
    assert publish(draft, path)["ok"]
    with HwpxDocument.open(path) as doc:
        body = doc.text.plain()
    assert "완료" in body and "001" in body and "바뀐 값" not in body


@pytest.mark.parametrize("bad", [False, True, "  ", {}])
def test_ambiguous_preflight_never_approves(bad):
    with pytest.raises(TypeError, match="check_values"):
        LocalTask(("A",), check_values=bad)
    with pytest.raises(TypeError, match="check_values"):
        LocalTask(("A",), check_values=lambda values, tables: bad).propose({"A": "ok"})


def test_memo_and_separate_table_can_use_different_profiles(simple):
    seen = []

    def ask(prompt, schema):
        assert "기밀값" not in prompt
        seen.append(schema)
        if schema == {"type": "object"}:
            return '{"제목":"출석"}'
        if "오류" in schema["properties"]:
            return '{"오류":false}'
        assert set(schema["properties"]) == {"순번", "성명"}
        return '{"순번":"번호","성명":"이름"}'

    data = {"목록": [{"순번": "007", "성명": "기밀값"}]}
    plan = simple.propose("제목은 출석", model=ask, tables=data, profile="lite", header_profile="standard")
    assert plan.ok and len(seen) == 3
    assert plan.preview()["tables"] == {"목록": [{"번호": "007", "이름": "기밀값"}]}
    assert plan.preview()["values"] == {"제목": "출석"}
    with pytest.raises(ValueError, match="header_profile"):
        simple.propose("제목은 출석", model=no_model, tables=data, header_profile="other")


@pytest.mark.parametrize(("replies_for_topic", "ok"), [
    (['{"다른주제":false}'], True),
    (['{"다른주제":true}', '{"무관":false}'], True),
    (['{"다른주제":true}', '{"무관":true}'], False),
    (['{"다른주제":true}', '{"무관":0}'], False),
    (['{"다른주제":true}', '{"무관":false,"extra":true}'], False),
    (['{"다른주제":0}'], False),
    (['{"다른주제":null}'], False),
    (['{"다른주제":false,"무관":false}'], False),
    (['{"다른주제":false,"다른주제":true}'], False),
])
def test_small_header_check_only_retries_explicit_rejection(simple, replies_for_topic, ok):
    answers = ['{"선택":"제목"}', *replies_for_topic]
    questions = []

    def respond(prompt, schema):
        assert "숨길 내용" not in prompt and "숨길 내용" not in json.dumps(schema, ensure_ascii=False)
        questions.append(tuple(schema["properties"]))
        return answers.pop(0)

    draft = simple.propose({"표제": "숨길 내용"}, profile="lite", model=respond)
    assert draft.ok is ok and not answers
    assert questions == [("선택",), ("다른주제",)] + ([("무관",)] if len(replies_for_topic) == 2 else [])
    assert ("values" in draft.preview()) is ok


@pytest.mark.parametrize("selection", [[], "제목", ["제목", "제목"], ["도시"], ["목록"], ["부서"], [""], ["제목", 0]])
def test_selected_names_must_be_valid_before_calling_chat(simple, selection):
    draft = simple.propose("제목은 수업", model=no_model, selected_fields=selection)
    assert not draft.ok and draft.preview()["error"]["code"] == "INVALID_SELECTION"


def test_selected_names_never_filter_structured_payload(simple):
    raw = {"부서": "교무", "제목": "연수"}
    refused = simple.propose(raw, selected_fields=["제목"], model=no_model)
    assert not refused.ok and refused.preview()["error"]["code"] == "INVALID_SELECTION"
    assert simple.propose(raw, model=no_model).preview()["values"] == raw


@pytest.mark.parametrize("reply", ['{}', '{"부서":"교무"}', '{"제목":"연수","부서":"교무"}', '{"제목":"창작"}'])
def test_selected_names_keep_literal_and_full_subset_checks(simple, reply):
    draft = simple.propose("교무 연수", model=replies(reply), selected_fields=["제목"])
    assert not draft.ok


def test_selected_names_follow_template_and_have_no_side_effects(simple, tmp_path):
    before = simple.schema()
    rows = [{"번호": "015", "이름": "가람"}]
    selected = ["제목", "부서"]

    def read(prompt, schema):
        assert "015" not in prompt and "가람" not in prompt
        assert prompt.index("부서") < prompt.index("제목")
        return '{"제목":"독서주간","부서":"학년부"}'

    draft = simple.propose("독서주간은 학년부", tables={"목록": rows}, model=read,
                           selected_fields=selected)
    assert draft.ok
    selected.clear()
    rows[0]["번호"] = "3"
    assert draft.preview()["selectedFields"] == ["부서", "제목"]
    assert draft.preview()["tables"]["목록"][0]["번호"] == "015"
    assert publish(draft, tmp_path / "연습.hwpx")["ok"]
    assert simple.schema() == before
    stopped = simple.propose("독서주간은 학년부", selected_fields=["부서", "제목"], model=replies('{"제목":"독서주간"}'))
    assert not stopped.ok and stopped.preview()["error"]["code"] == "INCOMPLETE"


def test_single_selected_field_limits_questions_and_keeps_tables(simple):
    def reader(prompt, schema):
        assert "부서" not in prompt and "제목" in prompt and "목록" in prompt and "번호" in prompt
        return '{"제목":"독서주간", "목록":[{"번호":"01","이름":"여름"}]}'

    draft = simple.propose("독서주간, 01 여름", model=reader, selected_fields=["제목"])
    assert draft.ok and draft.preview()["selectedFields"] == ["제목"]
    missing = simple.propose("01 여름", model=replies('{"목록":[{"번호":"01","이름":"여름"}]}'),
                             selected_fields=["제목"])
    assert not missing.ok and missing.preview()["error"]["code"] == "INCOMPLETE"


def test_selected_field_still_needs_positive_edit_intent(tmp_path):
    with HwpxDocument.new() as doc:
        doc.add_paragraph("연습")
        doc.add_paragraph("회의실")
        doc.save(tmp_path / "자료.hwpx")
    with HwpxDocument.open(tmp_path / "자료.hwpx") as src:
        ids = [b.id for b in src.text.iter_blocks() if b.text in ("연습", "회의실")]
    task = LocalTask.edit(tmp_path / "자료.hwpx", {ids[0]: "제목", ids[1]: "장소"})
    held = task.propose("아까 강당으로 바꿔 달라는 것은 취소합니다.", selected_fields=["장소"],
                        model=replies('{"행동":"취소"}'))
    assert not held.ok and held.preview()["error"]["code"] == "HOLD"
    draft = task.propose("강당", selected_fields=["장소"], model=replies('{"행동":"수정"}', '{"장소":"강당"}'))
    assert draft.ok
    assert publish(draft, tmp_path / "수정본.hwpx")["ok"]
    with HwpxDocument.open(tmp_path / "수정본.hwpx") as updated:
        assert "연습" in updated.text.plain() and "강당" in updated.text.plain()


@pytest.mark.parametrize("protocol", ["strata", "ollama"])
def test_thinking_is_explicit_and_does_not_shorten_the_intent_budget(protocol):
    from hwpx_automation.office.compact import edit_intent

    task = edit_intent("이번에는 바꾸지 마세요.")
    before = LocalChat("demo", api=protocol)._body(*task)
    after = LocalChat("demo", api=protocol, max_tokens=1500, thinking=True)._body(*task)
    if protocol == "strata":
        assert not before["chat_template_kwargs"]["enable_thinking"]
        assert after["chat_template_kwargs"]["enable_thinking"] is True
        assert after["max_tokens"] == 1500 and before["max_tokens"] == 56
        assert before["response_format"] == after["response_format"]
    else:
        assert not before["think"] and after["think"] is True
        assert after["options"]["num_predict"] == 1500 and before["options"]["num_predict"] == 56
        assert before["format"] == after["format"]
    assert before["messages"] == after["messages"] and before["stream"] is after["stream"] is False
    with pytest.raises(ValueError):
        LocalChat("demo", api=protocol, thinking="false")  # type: ignore[arg-type]


@pytest.mark.parametrize("name, model_id, api, profiles", [
    ("mistral", "nemochonk-ultra", "strata", ("compare", "compare")),
    ("e2b", "gemma4:e2b", "ollama", ("lite", "lite")),
    ("e4b", "gemma4:e4b", "ollama", ("lite", "standard")),
    ("qwen4", "qwen4-35b-a3b-balanced", "strata", ("compare", "compare")),
])
def test_preset_is_explicit_and_requires_the_selected_model(name, model_id, api, profiles, monkeypatch):
    import http.client

    replies = [None, "other", model_id]
    seen = []

    class Connection:
        status = 200

        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("127.0.0.1", 12111, 7)

        def request(self, method, path, body, headers):
            assert method == "POST"
            seen.append((path, json.loads(body)))

        def getresponse(self):
            return self

        def read(self, limit):
            msg = {"content": '{"결과":"일치"}'}
            payload = (
                {"done": True, "done_reason": "stop", "message": msg}
                if api == "ollama" else
                {"choices": [{"message": msg, "finish_reason": "stop"}]}
            )
            selected = replies.pop(0)
            if selected is not None:
                payload["model"] = selected
            return json.dumps(payload).encode()

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    assert name in LocalChat.presets()
    chat = LocalChat.preset(name, port=12111, timeout=7)
    assert chat.model == model_id and chat.api == api
    assert chat.cpu_only == (api == "ollama")
    assert chat.profiles == profiles and not chat.thinking and chat.max_tokens == 800
    assert not seen
    for _ in range(2):
        with pytest.raises(ValueError, match="응답한 모델"):
            chat("질문", {"type": "object"})
    assert json.loads(chat("질문", {"type": "object"})) == {"결과": "일치"}
    assert len(seen) == 3
    for path, data in seen:
        assert data["model"] == model_id
        if api == "strata":
            assert path == "/v1/chat/completions"
            assert data["chat_template_kwargs"] == {"enable_thinking": False}
        else:
            assert path == "/api/chat" and data["options"]["num_gpu"] == 0
    assert LocalChat.preset(name, thinking=True).max_tokens == (1536 if api == "ollama" else 3072)


def test_presets_do_not_pick_another_model_on_error():
    for key in ("first", "auto", "", "mistral ", None, [], 1):
        with pytest.raises(ValueError):
            LocalChat.preset(key)
    with pytest.raises(ValueError):
        LocalChat.preset("e2b", thinking=1)
    with pytest.raises(ValueError):
        LocalChat("model", require_model_id=1)


def test_local_task_uses_presets_unless_caller_specifies_strategy(monkeypatch):
    import hwpx_automation.office.compact._local_task as module

    called = []
    job = LocalTask(("제목", "장소"))
    extract = module.extract
    structured = module.structured

    def observe_extract(*args, **kwargs):
        called.append(("memo", args[4]))
        return extract(*args, **kwargs)

    def observe_header(*args, **kwargs):
        called.append(("header", args[5]))
        return structured(*args, **kwargs)

    monkeypatch.setattr(module, "extract", observe_extract)
    monkeypatch.setattr(module, "structured", observe_header)
    monkeypatch.setattr(LocalChat, "__call__", lambda *a: "null")
    for preset in LocalChat.presets():
        chat = LocalChat.preset(preset)
        job.propose("제목은 새 학기", model=chat)
        assert called[-2:] == [("header", chat.profiles[1]), ("memo", chat.profiles[0])]
        job.propose("제목은 새 학기", model=chat, profile="standard", header_profile="compare")
        assert called[-2:] == [("header", "compare"), ("memo", "standard")]
        assert job.propose({"제목":"새 학기"}, model=chat).ok
        assert called[-1] == ("header", chat.profiles[1])


def test_mistral_low_reasoning_uses_the_measured_transport():
    chat = LocalChat.preset("mistral", reasoning_effort="low", port=9112, timeout=25)
    body = chat._body("질문", {"type": "object"})
    assert chat.require_model_id and chat.thinking and chat.context == 8192
    assert (chat.port, chat.timeout) == (9112, 25)
    assert body["model"] == "nemochonk-ultra" and body["reasoning_effort"] == "low"
    assert body["chat_template_kwargs"] == {"enable_thinking": True}
    assert body["max_tokens"] == 2048 and body["seed"] == 2718
    assert body["response_format"] == {"type": "json_object"}
    limited = LocalChat.preset("mistral", thinking=True)
    assert limited.max_tokens == 3072 and "reasoning_effort" not in limited._body("질문", {"type": "object"})
    assert "reasoning_effort" not in LocalChat("custom")._body("질문", {"type": "object"})


@pytest.mark.parametrize("name, value", [
    ("e4b", "low"), ("qwen4", "low"), ("e2b", "low"), ("mistral", "high"), ("mistral", False),
])
def test_unsupported_reasoning_settings_fail_before_io(name, value):
    with pytest.raises(ValueError):
        LocalChat.preset(name, reasoning_effort=value)
    with pytest.raises(ValueError):
        LocalChat("custom", api="strata", reasoning_effort="low")
    with pytest.raises(ValueError):
        LocalChat("custom", thinking=True, reasoning_effort="low")
