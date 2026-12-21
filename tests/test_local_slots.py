# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.office.compact import (
    LocalFields,
    LocalSlotEdit,
    edit_intent,
    edit_requested,
)


def source(folder: Path, filename: str, *lines: str) -> str:
    path = folder / filename
    with HwpxDocument.new() as doc:
        for line in lines:
            doc.add_paragraph(line)
        doc.save(path)
    return str(path)


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        "[]",
        '{"a":3}',
        '{"a":"12"}',
        '{"a":"x","a":"x"}',
        '{"b":"x"}',
        '{"a":"x","path":"x"}',
        '{"a":" x"}',
        '{"a":null}',
        '{"a":""}',
    ],
)
def test_invalid_object(raw):
    assert not LocalFields(("a",)).parse(raw, "x and 123")["ok"]


def test_group_edit_and_repeat(tmp_path):
    src = source(tmp_path, "in.hwpx", "To: Ana (ID: X01)", "Owner: Ana", "Other")
    marked = source(tmp_path, "tags.hwpx", "To: [A] (ID: [B])", "Owner: [A]", "Other")
    before = Path(src).read_bytes()
    job = LocalSlotEdit(src, marked, {"name": "[A]", "number": "[B]"})
    assert "Ana" not in job.prompt("change")
    dst = str(tmp_path / "out.hwpx")
    reply = json.dumps({"number": "Y02", "name": "Ben"})
    assert not job.apply(reply, "Ben", output=dst)["ok"]
    assert not Path(dst).exists()
    result = job.apply(reply, "Ben Y02", output=dst, required=("name", "number"))
    assert (
        result["ok"]
        and result["reviewRequired"]
        and result["changedFields"] == ["name", "number"]
    )
    assert Path(src).read_bytes() == before
    with HwpxDocument.open(dst) as doc:
        assert [b.text for b in doc.text.iter_blocks() if b.text] == [
            "To: Ben (ID: Y02)",
            "Owner: Ben",
            "Other",
        ]


def test_preserves_other_field_and_fixed_text(tmp_path):
    src = source(tmp_path, "in.hwpx", "담당자: 김별   확인자: 이달 (서명)")
    marked = source(tmp_path, "tpl.hwpx", "담당자: [[a]]   확인자: [[b]] (서명)")
    job = LocalSlotEdit(src, marked, {"담당자": "[[a]]", "확인자": "[[b]]"})
    out = str(tmp_path / "out.hwpx")
    reply = '{"확인자":"나비"}'
    assert not job.apply(reply, "나비", output=out, required=("담당자",))["ok"]
    assert job.apply(reply, "나비", output=out)["ok"]
    with HwpxDocument.open(out) as doc:
        assert "담당자: 김별   확인자: 나비 (서명)" in doc.text.plain()


@pytest.mark.parametrize("text", ["first second third", "first", ""])
def test_ambiguous_boundaries_never_publish(tmp_path, text):
    src = source(tmp_path, "in.hwpx", text)
    marked = source(tmp_path, "m.hwpx", "@1 @2")
    dst = str(tmp_path / "out.hwpx")
    job = LocalSlotEdit(src, marked, {"a": "@1", "b": "@2"})
    assert not job.apply('{"a":"x"}', "x", output=dst)["ok"]
    assert not Path(dst).exists()


def test_reject_mismatched_form(tmp_path):
    a = source(tmp_path, "a.hwpx", "1", "second")
    b = source(tmp_path, "b.hwpx", "token", "unexpected")
    with pytest.raises(ValueError):
        LocalSlotEdit(a, b, {"key": "token"})
    with pytest.raises(ValueError):
        LocalSlotEdit(a, b, {"key": "missing"})


def test_preview_binds_source_and_fields_without_writing(tmp_path):
    src = source(tmp_path, "sample.hwpx", "Host: Ada and Lee", "Owner: Ada")
    tpl = source(tmp_path, "map.hwpx", "Host: @A and @B", "Owner: @A")
    path = tmp_path / "changed.hwpx"
    job = LocalSlotEdit(src, tpl, {"first": "@A", "second": "@B"})
    raw = '{"first":"Ray"}'
    request = "Fix Ray and Kay"
    proposed = job.preview(raw, request)
    assert proposed["fields"] == [{"field": "first", "before": ["Ada", "Ada"], "after": "Ray"}]
    assert sorted(x.name for x in tmp_path.iterdir()) == ["map.hwpx", "sample.hwpx"]
    for other in ['{"first":"Kay"}', '{"second":"Ray"}']:
        refusal = job.apply(other, request, output=str(path), review_id=proposed["reviewId"])
        assert refusal["error"]["code"] == "REVIEW_CHANGED"
        assert not path.exists()
    assert job.apply(raw, request, output=str(path), review_id=proposed["reviewId"])["ok"]
    Path(src).write_bytes(path.read_bytes())
    assert job.preview(raw, request)["error"]["code"] == "STALE"


def test_only_host_may_select_an_editable_subset(tmp_path):
    src = source(tmp_path, "sample.hwpx", "Price: 1 / Approved: OK")
    tpl = source(tmp_path, "map.hwpx", "Price: @@A / Approved: @@B")
    labels = {"price": "@@A", "approval": "@@B"}
    with pytest.raises(ValueError):
        LocalSlotEdit(src, tpl, labels, editable=("elsewhere",))
    job = LocalSlotEdit(src, tpl, labels, editable=("price",))
    assert "approval" not in job.prompt("order")
    assert not job.preview('{"approval":"2"}', "2")["ok"]
    preview = job.preview('{"price":"2"}', "2")
    assert preview["fields"] == [{"field": "price", "before": ["1"], "after": "2"}]


@pytest.mark.parametrize("fragment,memo", [
    ("12", "12,000원"), ("000원", "12,000원"), ("4", "4.5점"), ("5점", "4.5점"),
    ("33", "133명"), ("a\x00", "a\x00"), ("\ud800", "\ud800"),
])
def test_fragments_and_invalid_xml_are_rejected(fragment, memo):
    assert not LocalFields(("amount",)).parse(json.dumps({"amount": fragment}), memo)["ok"]


def test_whole_amount_and_multiple_literal_occurrences():
    reader = LocalFields(("amount", "count"))
    assert reader.parse('{"amount":"12,000원","count":"12"}', "12,000원 12명")["ok"]


def test_reviewed_values_resolve_only_matching_ambiguous_boundaries(tmp_path):
    src = source(tmp_path, "prior.hwpx", "Alpha Beta North Hall")
    tpl = source(tmp_path, "marked.hwpx", "[A] [B]")
    fields = {"name": "[A]", "location": "[B]"}
    before = {"name": "Alpha Beta", "location": "North Hall"}
    for bad in ({"name": "Alpha"}, {**before, "location": "South Hall"}):
        with pytest.raises(ValueError):
            LocalSlotEdit(src, tpl, fields, previous=bad)
    job = LocalSlotEdit(src, tpl, fields, previous=before)
    before["name"] = "Changed"
    assert "Alpha" not in job.prompt("Ada")
    out = str(tmp_path / "result.hwpx")
    assert job.apply('{"name":"Ada"}', "Ada", output=out)["ok"]
    with HwpxDocument.open(out) as doc:
        assert "Ada North Hall" in doc.text.plain()

def test_intent_is_a_separate_choice_without_source_or_fields():
    memo = "장소는 북관으로 바꾸고 시간은 그대로 두세요."
    prompt, schema = edit_intent(memo)
    assert prompt.endswith(memo)
    assert schema["properties"] == {"수정": {"type": "boolean"}}
    assert schema["required"] == ["수정"] and not schema["additionalProperties"]
    assert edit_requested('{"수정": true}')


@pytest.mark.parametrize("raw", [
    '{"수정":false}', '{"수정":"true"}', '{"수정":1}', '{"수정":null}',
    '{"수정":true,"경로":"x.hwpx"}', '{"수정":false,"수정":true}',
    '["수정"]', 'true', '{}', 'null', '{"수정":true', 'yes',
])
def test_only_a_strict_affirmative_allows_proposing_edits(raw):
    assert not edit_requested(raw)
