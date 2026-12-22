# SPDX-License-Identifier: Apache-2.0
import json

import pytest
from hwpx import HwpxDocument

from hwpx_automation.office.compact import LocalEdit


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.hwpx"
    with HwpxDocument.new() as doc:
        doc.add_paragraph("초안")
        doc.add_paragraph("보존")
        doc.save(path)
    with HwpxDocument.open(path) as doc:
        key = next(b.id for b in doc.text.iter_blocks() if b.text == "초안")
    return path, key


@pytest.mark.parametrize("profile", ["lite", "standard"])
def test_safe_edit(source, profile):
    path, key = source
    before = path.read_bytes()
    target = path.with_name("result.hwpx")
    plan = LocalEdit(str(path), {key: "제목"}, profile=profile)
    assert "보존" not in plan.prompt("제목 변경")
    reply = json.dumps(
        {"1": "완성"} if profile == "lite" else {"changes": {key: "완성"}}
    )
    assert plan.apply(reply, output=str(target), required=(key,))["ok"]
    assert not plan.apply(reply, output=str(target))["ok"]
    assert not plan.apply(reply, output=str(path))["ok"]
    assert path.read_bytes() == before
    with HwpxDocument.open(target) as d:
        assert [b.text for b in d.text.iter_blocks() if b.text] == ["완성", "보존"]


@pytest.mark.parametrize(
    "reply", ['{"1":"x","1":"y"}', '{"1":"x","2":"z"}', '{"1":null}', "{}", "[]", "bad"]
)
def test_no_partial_output(source, reply):
    path, key = source
    dest = path.with_name("bad.hwpx")
    assert not LocalEdit(str(path), {key: "제목"}).apply(reply, output=str(dest))["ok"]
    assert not dest.exists()


def test_stale_and_incomplete(source):
    path, key = source
    plan = LocalEdit(str(path), {key: "제목"})
    out = str(path.with_name("out.hwpx"))
    reply = '{"1":"x"}'
    assert (
        plan.apply(reply, output=out, required=("other",))["error"]["code"]
        == "INCOMPLETE"
    )
    path.write_bytes(b"stale")
    assert plan.apply(reply, output=out)["error"]["code"] == "STALE"


def test_literal_values(source):
    path, key = source
    plan = LocalEdit(str(path), {key: "표제"})
    out = str(path.with_name("result.hwpx"))
    assert "초안" in plan.form_prompt("변경")
    for reply in ('{"표제":"오답"}', '{"표제":"값","표제":"값"}', '{"기타":"값"}'):
        assert not plan.apply_form(reply, "값으로 변경", output=out)["ok"]
    assert plan.apply_form(
        '{"표제":"값"}', "값으로 변경", output=out, prefixes={key: "제목 "}
    )["ok"]
    with HwpxDocument.open(out) as d:
        assert "제목 값" in {b.text for b in d.text.iter_blocks()}


def test_ambiguous_labels(source):
    path, key = source
    with HwpxDocument.open(path) as d:
        other = next(b.id for b in d.text.iter_blocks() if b.text == "보존")
    with pytest.raises(ValueError):
        LocalEdit(str(path), {key: "제목", other: "제목"}).form_prompt("수정")


def test_fixed_prefix_returned_as_suffix(source):
    path, key = source
    plan = LocalEdit(str(path), {key: "분류"})
    dest = path.with_name("fixed.hwpx")
    result = plan.apply_form('{"분류":"새값 초"}', "새값 초", output=str(dest), prefixes={key: "초"})
    assert result["ok"]
    with HwpxDocument.open(dest) as d:
        assert "초새값" in {b.text for b in d.text.iter_blocks()}
