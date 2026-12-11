# SPDX-License-Identifier: Apache-2.0
"""Template engine (``hwpx_automation.template``, #342)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from hwpx import HwpxDocument
from hwpx_automation.template import (
    TEMPLATE_REPORT_VERSION,
    TemplateDataError,
    TemplateMissingVariableError,
    inspect_template,
    render_many,
    render_template,
)

FULL = {"학생": {"이름": "홍길동"}, "점수": 85, "학교": "가나고", "항목": [{"값": "첫째"}]}


def _template(tmp_path: Path, body: str = "이름 {{학생.이름}} 점수 {{점수}} 첫 {{항목.0.값}}") -> Path:
    doc = HwpxDocument.new()
    doc.add_paragraph(body)
    table = doc.add_table(1, 2)
    table.cell(0, 0).text = "학교"
    table.cell(0, 1).text = "{{학교}}"
    doc.page.set_header(text="머리말 {{학교}}")
    path = tmp_path / "tpl.hwpx"
    doc.save(path)
    return path


def _texts(source: Path | bytes) -> list[str]:
    doc = HwpxDocument.open(source)
    try:
        return [place.paragraph.text for place in doc.text.iter_paragraphs()]
    finally:
        doc.close()


def test_inspect_lists_keys_roots_and_marks_that_are_not_variables(tmp_path: Path) -> None:
    report = inspect_template(_template(tmp_path, "{{학생.이름}} {{이 름}} {{안닫힘"))

    assert report["report_version"] == TEMPLATE_REPORT_VERSION
    assert report["keys"] == ["학교", "학생.이름"]
    assert report["roots"] == ["학교", "학생"]
    assert report["problems"] == [
        {"code": "template-variable-name-invalid", "text": "{{이 름}}"},
        {"code": "template-variable-unclosed", "text": "{{안닫힘"},
    ]


def test_render_fills_nested_keys_in_body_table_and_header(tmp_path: Path) -> None:
    result = render_template(_template(tmp_path), FULL, output=tmp_path / "out.hwpx")

    assert result.ok and result.open_safety["ok"] is True
    assert result.missing_keys == () and result.unresolved_placeholders == ()
    assert result.output_path == tmp_path / "out.hwpx"
    assert (tmp_path / "out.hwpx").read_bytes() == result.data
    text = "\n".join(_texts(result.data))
    assert "이름 홍길동 점수 85 첫 첫째" in text
    assert "머리말 가나고" in text and text.count("가나고") == 2
    assert "{{" not in text


def test_report_has_names_and_counts_but_no_values(tmp_path: Path) -> None:
    report = render_template(_template(tmp_path), FULL).to_dict()

    assert report["ok"] is True and report["outputPath"] is None
    assert report["keys"] == ["점수", "학교", "학생.이름", "항목.0.값"]
    assert report["replacedCount"] == 5
    assert "홍길동" not in json.dumps(report, ensure_ascii=False)


def test_variable_split_over_runs_of_different_formatting_is_filled(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    paragraph = doc.add_paragraph("성명: {{")
    paragraph.add_run("성", bold=True)
    paragraph.add_run("명}} 끝")
    path = tmp_path / "split.hwpx"
    doc.save(path)

    result = render_template(path, {"성명": "홍길동"})

    assert result.ok and "성명: 홍길동 끝" in _texts(result.data)


def test_a_flat_key_with_a_dot_wins_over_the_nested_path(tmp_path: Path) -> None:
    data = {**FULL, "학생.이름": "납작"}

    assert "이름 납작 점수" in "\n".join(_texts(render_template(_template(tmp_path), data).data))


def test_missing_variable_stops_before_anything_is_written(tmp_path: Path) -> None:
    out = tmp_path / "out.hwpx"
    data = {**FULL, "점수": float("nan"), "학교": None}

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(_template(tmp_path), data, output=out)

    assert caught.value.keys == ("점수", "학교")
    assert "점수" in str(caught.value) and not out.exists()


def test_missing_blank_empties_and_keep_leaves_the_mark(tmp_path: Path) -> None:
    template = _template(tmp_path)
    data = {key: value for key, value in FULL.items() if key != "점수"}

    blank = render_template(template, data, missing="blank")
    keep = render_template(template, data, missing="keep")

    assert blank.ok and blank.missing_keys == ("점수",)
    assert "이름 홍길동 점수  첫 첫째" in _texts(blank.data)
    assert keep.ok and keep.kept_placeholders == ("{{점수}}",)
    assert "이름 홍길동 점수 {{점수}} 첫 첫째" in _texts(keep.data)


def test_values_become_text_the_way_a_form_wants(tmp_path: Path) -> None:
    template = _template(tmp_path, "{{a}}|{{b}}|{{c}}|{{d}}|{{e}}|{{f}}")
    data = {
        "a": 85.0,
        "b": 3.14,
        "c": dt.datetime(2026, 3, 2),
        "d": dt.datetime(2026, 3, 2, 9, 30),
        "e": dt.date(2026, 3, 2),
        "f": True,
        "학교": "가",
    }

    text = "\n".join(_texts(render_template(template, data).data))

    assert "85|3.14|2026-03-02|2026-03-02 09:30:00|2026-03-02|True" in text


def test_a_value_that_is_a_list_or_dict_is_refused(tmp_path: Path) -> None:
    with pytest.raises(TemplateDataError, match="not a single value"):
        render_template(_template(tmp_path, "{{학생}}"), FULL)


def test_a_value_holding_a_mark_of_the_template_is_refused_and_not_echoed(tmp_path: Path) -> None:
    data = {**FULL, "점수": "비밀값 {{학교}}"}

    with pytest.raises(TemplateDataError) as caught:
        render_template(_template(tmp_path), data)

    assert "'점수'" in str(caught.value) and "비밀값" not in str(caught.value)


def test_a_mark_in_a_value_that_is_not_in_the_template_is_reported_unresolved(tmp_path: Path) -> None:
    result = render_template(_template(tmp_path), {**FULL, "점수": "{{다른것}}"})

    assert result.ok is False and result.unresolved_placeholders == ("{{다른것}}",)


def test_json_file_and_bytes_template(tmp_path: Path) -> None:
    data_path = tmp_path / "data.json"
    data_path.write_text(json.dumps(FULL, ensure_ascii=False), encoding="utf-8")

    result = render_template(_template(tmp_path).read_bytes(), data_path)

    assert result.ok and "이름 홍길동 점수 85 첫 첫째" in _texts(result.data)


@pytest.mark.parametrize("data", [["a"], 3, "data.csv"])
def test_data_of_another_shape_is_refused(tmp_path: Path, data: object) -> None:
    with pytest.raises(TemplateDataError):
        render_template(_template(tmp_path), data)


def test_unknown_missing_policy_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="missing policy"):
        render_template(_template(tmp_path), FULL, missing="skip")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="missing policy"):
        render_many(_template(tmp_path), [FULL], missing="keep")  # type: ignore[arg-type]


def test_an_untouched_part_keeps_its_bytes(tmp_path: Path) -> None:
    from zipfile import ZipFile

    template = _template(tmp_path)
    render_template(template, FULL, output=tmp_path / "out.hwpx")

    with ZipFile(template) as before, ZipFile(tmp_path / "out.hwpx") as after:
        assert before.namelist() == after.namelist()
        assert before.read("Contents/header.xml") == after.read("Contents/header.xml")
        assert before.read("Contents/section0.xml") != after.read("Contents/section0.xml")


def test_render_many_writes_one_document_per_row_with_nested_keys(tmp_path: Path) -> None:
    rows = [
        {"이름": "홍길동", "학생": {"이름": "홍길동"}, "점수": 85.0, "학교": "가나고", "항목": [{"값": "ㄱ"}]},
        {"이름": "성춘향", "학생": {"이름": "성춘향"}, "점수": 90.5, "학교": "다라고", "항목": [{"값": "ㄴ"}]},
    ]

    report = render_many(_template(tmp_path), rows, output_dir=tmp_path / "out", filename_pattern="{이름}.hwpx")

    assert report["ok"] is True and report["createdCount"] == 2
    assert "이름 홍길동 점수 85 첫 ㄱ" in _texts(tmp_path / "out" / "홍길동.hwpx")
    assert "이름 성춘향 점수 90.5 첫 ㄴ" in _texts(tmp_path / "out" / "성춘향.hwpx")
    assert "홍길동" not in json.dumps({**report, "rows": [], "needsReview": []}, ensure_ascii=False).replace(
        str(tmp_path), ""
    ).replace("홍길동.hwpx", "")


def test_render_many_missing_error_names_the_row_and_writes_nothing(tmp_path: Path) -> None:
    rows = [{**FULL}, {**FULL, "점수": None}, {**FULL, "점수": ""}]

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_many(_template(tmp_path), rows, output_dir=tmp_path / "out")

    assert caught.value.keys == ("점수",) and caught.value.row_index == 2 and caught.value.row_count == 2
    assert not (tmp_path / "out").exists()


def test_render_many_missing_blank_writes_and_flags_the_row(tmp_path: Path) -> None:
    rows = [{**FULL}, {**FULL, "점수": None}]

    report = render_many(_template(tmp_path), rows, output_dir=tmp_path / "out", missing="blank")

    assert report["createdCount"] == 2 and report["ok"] is False
    assert [item["rowIndex"] for item in report["needsReview"]] == [2]
    assert report["needsReview"][0]["missingKeys"] == ["점수"]
    assert "이름 홍길동 점수  첫 첫째" in _texts(tmp_path / "out" / "002.hwpx")


def test_pandas_series_one_row_frame_and_frame_rows(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    template = _template(tmp_path, "{{이름}} {{점수}} {{날짜}}")
    frame = pd.DataFrame(
        {
            "이름": ["홍길동", "성춘향"],
            "점수": [85, None],  # the column becomes float: 85.0 and NaN
            "날짜": pd.to_datetime(["2026-03-02", "2026-03-03"]),
            "학교": ["가나고", "다라고"],
        }
    )

    assert "홍길동 85 2026-03-02" in _texts(render_template(template, frame.iloc[0]).data)
    assert "홍길동 85 2026-03-02" in _texts(render_template(template, frame.head(1)).data)
    with pytest.raises(TemplateDataError, match="render_many"):
        render_template(template, frame)
    with pytest.raises(TemplateMissingVariableError) as caught:
        render_many(template, frame, output_dir=tmp_path / "out")
    assert caught.value.row_index == 2 and caught.value.keys == ("점수",)

    report = render_many(
        template, frame.fillna({"점수": 0}), output_dir=tmp_path / "out", filename_pattern="{이름}.hwpx"
    )
    assert report["ok"] is True
    assert "성춘향 0 2026-03-03" in _texts(tmp_path / "out" / "성춘향.hwpx")


def test_the_module_does_not_import_pandas() -> None:
    import subprocess
    import sys

    code = "import sys, hwpx_automation.template; assert 'pandas' not in sys.modules and 'numpy' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_numpy_missing_scalars_are_missing_and_arrays_are_refused(tmp_path: Path) -> None:
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    template = _template(tmp_path, "{{a}} {{b}} {{c}}")
    base = {"학교": "가", "a": np.float32(1.5), "b": np.datetime64("2026-03-02T00:00:00.000000000"), "c": np.int64(3)}

    assert "1.5 2026-03-02 3" in _texts(render_template(template, base).data)
    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(template, {**base, "a": np.float32("nan"), "b": np.datetime64("NaT", "ns")})
    assert caught.value.keys == ("a", "b")
    for value in (np.array([1, 2]), pd.Series([1, 2])):
        with pytest.raises(TemplateDataError, match="not a single value"):
            render_template(template, {**base, "a": value})


def test_a_frame_of_the_wrong_size_is_refused_before_its_rows_are_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Frame:
        columns = ("a",)

        def __len__(self) -> int:
            return 100_000

        def to_dict(self, orient: str) -> list[dict[str, object]]:
            raise AssertionError("the rows were made before the size was checked")

    with pytest.raises(TemplateDataError, match="100000 rows"):
        render_template(_template(tmp_path), Frame())
    with pytest.raises(TemplateDataError, match="more than 10000 rows"):
        render_many(_template(tmp_path), Frame(), output_dir=tmp_path / "out")


@pytest.mark.parametrize("rows", [123, "bad.txt", {"no": "rows"}, [1, 2]])
def test_render_many_rows_of_another_shape_raise_the_template_error(tmp_path: Path, rows: object) -> None:
    with pytest.raises(TemplateDataError):
        render_many(_template(tmp_path), rows, output_dir=tmp_path / "out")


def test_values_that_complete_a_mark_together_are_refused(tmp_path: Path) -> None:
    template = _template(tmp_path, "{{a}}{{b}} / {{c}}")
    data = {"학교": "가", "a": "{", "b": "{c}}", "c": "비밀"}

    with pytest.raises(TemplateDataError, match="make a variable mark"):
        render_template(template, data)
    with pytest.raises(TemplateDataError, match=r"row 1"):
        render_many(template, [data], output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()
    # Braces that complete nothing are plain text.
    assert "{x} / 비밀" in _texts(render_template(template, {**data, "a": "{x", "b": "}"}).data)


def _split_mark_template(tmp_path: Path) -> Path:
    doc = HwpxDocument.new()
    paragraph = doc.add_table(1, 1).cell(0, 0).paragraphs[0]
    paragraph.add_run("{{")
    paragraph.add_run("이름", bold=True)
    paragraph.add_run("}} 님")
    path = tmp_path / "split-cell.hwpx"
    doc.save(path)
    return path


def _runs_with_text(source: Path | bytes) -> list[tuple[str, str]]:
    doc = HwpxDocument.open(source)
    try:
        return [
            (run.text, str(run.char_pr_id_ref))
            for place in doc.text.iter_paragraphs()
            for run in place.paragraph.runs
            if run.text
        ]
    finally:
        doc.close()


def test_a_value_filling_a_split_mark_takes_the_formatting_of_the_marks_first_character(tmp_path: Path) -> None:
    # Measured on Hancom 2024 (#342): without this the value came out "홍길" plain and "동" bold.
    template = _split_mark_template(tmp_path)
    plain = _runs_with_text(template)[0][1]

    single = render_template(template, {"이름": "홍길동전"})
    report = render_many(template, [{"이름": "홍길동전"}], output_dir=tmp_path / "out")

    for output in (single.data, tmp_path / "out" / "001.hwpx"):
        runs = _runs_with_text(output)
        assert "".join(text for text, _ in runs) == "홍길동전 님"
        assert {ref for text, ref in runs if set(text) & set("홍길동전")} == {plain}
    assert single.ok and report["ok"] is True


def test_a_mark_that_is_kept_keeps_the_formatting_of_its_runs(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    paragraph = doc.add_table(1, 1).cell(0, 0).paragraphs[0]
    paragraph.add_run("{{")
    paragraph.add_run("name", bold=True)
    paragraph.add_run("}} / {{")
    paragraph.add_run("other", bold=True)
    paragraph.add_run("}}")
    path = tmp_path / "keep.hwpx"
    doc.save(path)
    before = _runs_with_text(path)

    untouched = render_template(path, {}, missing="keep")
    one_filled = render_template(path, {"other": "값"}, missing="keep")

    assert untouched.replaced_count == 0 and untouched.kept_placeholders == ("{{name}}", "{{other}}")
    assert _runs_with_text(untouched.data) == before
    runs = _runs_with_text(one_filled.data)
    assert runs[:2] == before[:2]  # "{{" plain, "name" bold: the kept mark as it was
    assert "".join(text for text, _ in runs) == "{{name}} / 값"
    assert runs[-1][1] == before[0][1]  # the value takes the formatting of its mark's first character


# -- stage 2: table row repeat ---------------------------------------------------------------

STUDENTS = [
    {"번호": 1, "이름": "홍길동", "점수": 85.0},
    {"번호": 2, "이름": "성춘향", "점수": 90.5},
    {"번호": 3, "이름": "이몽룡", "점수": 70},
]


def _roster(tmp_path: Path, *, name_cell: str = "{{학생.이름}}") -> Path:
    doc = HwpxDocument.new()
    doc.add_paragraph("{{반}} 명단")
    table = doc.add_table(3, 3)
    for col, text in enumerate(["번호", "이름", "점수"]):
        table.cell(0, col).text = text
    table.cell(1, 0).text = "{{학생.번호}}"
    table.cell(1, 1).text = name_cell
    table.cell(1, 2).text = "{{학생.점수}}점"
    table.cell(2, 0).text = "합계"
    table.cell(2, 2).text = "{{합계}}"
    path = tmp_path / "roster.hwpx"
    doc.save(path)
    return path


def _grid(source: Path | bytes, index: int = 0) -> list[list[str]]:
    doc = HwpxDocument.open(source)
    try:
        return [[cell.text for cell in row.cells] for row in doc.tables.all[index].rows]
    finally:
        doc.close()


def test_a_row_with_list_variables_repeats_once_per_item(tmp_path: Path) -> None:
    result = render_template(_roster(tmp_path), {"반": "3-1", "학생": STUDENTS, "합계": 245.5})

    assert result.ok and result.repeated_rows == 3 and result.unresolved_placeholders == ()
    assert result.keys == ("반", "학생.번호", "학생.이름", "학생.점수", "합계")
    assert _grid(result.data) == [
        ["번호", "이름", "점수"],
        ["1", "홍길동", "85점"],
        ["2", "성춘향", "90.5점"],
        ["3", "이몽룡", "70점"],
        ["합계", "", "245.5"],
    ]
    assert "3-1 명단" in _texts(result.data)


def test_a_dataframe_is_a_list_of_rows(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(STUDENTS)

    result = render_template(_roster(tmp_path), {"반": "3-1", "학생": frame, "합계": frame["점수"].sum()})

    assert _grid(result.data)[1:4] == [["1", "홍길동", "85점"], ["2", "성춘향", "90.5점"], ["3", "이몽룡", "70점"]]
    assert _grid(result.data)[4] == ["합계", "", "245.5"]


def test_an_empty_list_removes_the_row_and_one_item_keeps_it(tmp_path: Path) -> None:
    template = _roster(tmp_path)

    none = render_template(template, {"반": "3-1", "학생": [], "합계": 0})
    one = render_template(template, {"반": "3-1", "학생": STUDENTS[:1], "합계": 85})

    assert none.ok and _grid(none.data) == [["번호", "이름", "점수"], ["합계", "", "0"]]
    assert one.ok and _grid(one.data)[1] == ["1", "홍길동", "85점"] and len(_grid(one.data)) == 3


def test_the_repeated_rows_keep_the_formatting_of_the_template_row(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    table = doc.add_table(1, 2)
    first = table.cell(0, 0).paragraphs[0]
    first.add_run("{{")
    first.add_run("학생.이름", bold=True)
    first.add_run("}} 님")
    second = table.cell(0, 1).paragraphs[0]
    second.add_run("{{학생.점수}}", bold=True)
    path = tmp_path / "format.hwpx"
    doc.save(path)
    plain, bold = _runs_with_text(path)[0][1], _runs_with_text(path)[1][1]

    result = render_template(path, {"학생": STUDENTS})

    runs = _runs_with_text(result.data)
    assert [text for text, _ in runs] == ["홍길동", " 님", "85", "성춘향", " 님", "90.5", "이몽룡", " 님", "70"]
    # Names take the formatting of the mark's first character, scores the bold of their mark.
    assert [ref for _, ref in runs] == [plain, plain, bold] * 3


def test_a_missing_value_in_an_item_names_only_that_variable(tmp_path: Path) -> None:
    students = [STUDENTS[0], {**STUDENTS[1], "이름": None}]
    template = _roster(tmp_path)

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(template, {"반": "3-1", "학생": students, "합계": 1})
    assert caught.value.keys == ("학생.이름",)

    blank = render_template(template, {"반": "3-1", "학생": students, "합계": 1}, missing="blank")
    keep = render_template(template, {"반": "3-1", "학생": students, "합계": 1}, missing="keep")
    assert blank.ok and blank.missing_keys == ("학생.이름",) and _grid(blank.data)[2] == ["2", "", "90.5점"]
    assert keep.ok and keep.kept_placeholders == ("{{학생.이름}}",)
    assert _grid(keep.data)[2] == ["2", "{{학생.이름}}", "90.5점"]


def test_what_cannot_repeat_is_refused(tmp_path: Path) -> None:
    data = {"반": "3-1", "학생": STUDENTS, "합계": 1, "과목": [{"이름": "국어"}]}

    with pytest.raises(TemplateDataError, match="outside a table cell"):
        render_template(_template(tmp_path, "{{학생.이름}}"), {**data, "학교": "가"})
    with pytest.raises(TemplateDataError, match="two lists"):
        render_template(_roster(tmp_path, name_cell="{{학생.이름}} {{과목.이름}}"), data)
    with pytest.raises(TemplateDataError, match="must be mappings"):
        render_template(_roster(tmp_path), {**data, "학생": ["홍길동"]})
    with pytest.raises(TemplateDataError, match="not a single value"):
        render_template(_roster(tmp_path), {**data, "학생": [{**STUDENTS[0], "이름": ["a"]}]})

    doc = HwpxDocument.new()
    table = doc.add_table(2, 2)
    table.merge_cells(0, 0, 1, 0)
    table.cell(0, 0).text = "{{학생.이름}}"
    merged = tmp_path / "merged.hwpx"
    doc.save(merged)
    with pytest.raises(TemplateDataError, match="merged over several rows"):
        render_template(merged, data)


def test_an_indexed_item_does_not_repeat_the_row(tmp_path: Path) -> None:
    result = render_template(
        _roster(tmp_path, name_cell="{{학생.0.이름}}"), {"반": "3-1", "학생": STUDENTS[:1], "합계": 1}
    )

    assert _grid(result.data)[1] == ["1", "홍길동", "85점"]


def test_item_values_that_make_a_mark_are_refused(tmp_path: Path) -> None:
    students = [{**STUDENTS[0], "이름": "{{합"}]
    template = _roster(tmp_path, name_cell="{{학생.이름}}계}}")

    with pytest.raises(TemplateDataError, match="repeated table row"):
        render_template(template, {"반": "3-1", "학생": students, "합계": "비밀"})


def test_two_tables_and_a_nested_table_each_repeat_their_own_row(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    first = doc.add_table(2, 1)
    first.cell(0, 0).text = "{{학생.이름}}"
    inner = first.cell(1, 0).add_table(1, 1)
    inner.cell(0, 0).text = "{{과목.이름}}"
    second = doc.add_table(1, 1)
    second.cell(0, 0).text = "{{과목.이름}} 담당"
    path = tmp_path / "tables.hwpx"
    doc.save(path)

    result = render_template(path, {"학생": STUDENTS[:2], "과목": [{"이름": "국어"}, {"이름": "수학"}, {"이름": "영어"}]})

    texts = [text for text in _texts(result.data) if text]
    assert result.ok and result.repeated_rows == 8
    assert texts == ["홍길동", "성춘향", "국어", "수학", "영어", "국어 담당", "수학 담당", "영어 담당"]


def test_render_many_repeats_rows_in_each_document(tmp_path: Path) -> None:
    rows = [
        {"반": "3-1", "학생": STUDENTS, "합계": 245.5},
        {"반": "3-2", "학생": STUDENTS[:1], "합계": 85},
    ]

    report = render_many(_roster(tmp_path), rows, output_dir=tmp_path / "out", filename_pattern="{반}.hwpx")

    assert report["ok"] is True and report["createdCount"] == 2
    assert len(_grid(tmp_path / "out" / "3-1.hwpx")) == 5 and len(_grid(tmp_path / "out" / "3-2.hwpx")) == 3
    assert _grid(tmp_path / "out" / "3-2.hwpx")[1:] == [["1", "홍길동", "85점"], ["합계", "", "85"]]

    rows[1]["학생"] = [{**STUDENTS[0], "점수": None}]
    with pytest.raises(TemplateMissingVariableError) as caught:
        render_many(_roster(tmp_path), rows, output_dir=tmp_path / "out2")
    assert caught.value.keys == ("학생.점수",) and caught.value.row_index == 2
    assert not (tmp_path / "out2").exists()

    blank = render_many(_roster(tmp_path), rows, output_dir=tmp_path / "out3", missing="blank")
    assert blank["createdCount"] == 2 and [item["rowIndex"] for item in blank["needsReview"]] == [2]
    assert _grid(tmp_path / "out3" / "002.hwpx")[1] == ["1", "홍길동", "점"]


def _lined_roster(tmp_path: Path, *, rows: int) -> Path:
    """Heading row, then the template row with a double top line and a thick bottom line, then plain rows."""

    doc = HwpxDocument.new()
    table = doc.add_table(rows, 2)
    table.cell(1, 0).text = "{{학생.이름}}"
    table.cell(1, 1).text = "{{학생.점수}}"
    for col in range(2):
        cell = table.cell(1, col)
        cell.border_fill_id_ref = doc.styles.ensure_border_fill(
            base_border_fill_id_ref=cell.border_fill_id_ref,
            sides={"top": {"type": "DOUBLE_SLIM", "width_mm": 0.5}, "bottom": {"width_mm": 0.4}},
        )
    path = tmp_path / f"lined-{rows}.hwpx"
    doc.save(path)
    return path


def _lines(source: bytes) -> list[tuple[str, float]]:
    """``(top line type, bottom line width)`` of the first cell of each row."""

    out = HwpxDocument.open(source)
    try:
        return [
            (row.cells[0].border_fill.top.type, row.cells[0].border_fill.bottom.width_mm)
            for row in out.tables.all[0].rows
        ]
    finally:
        out.close()


def test_copied_rows_inside_a_table_take_the_bottom_line_of_the_row_above_as_their_top_line(tmp_path: Path) -> None:
    # Measured on Hancom 2024 (#342, python-hwpx #980): its own "add row" does this; a plain copy
    # drew the double line under the heading again between every two rows.
    result = render_template(_lined_roster(tmp_path, rows=3), {"학생": STUDENTS})

    assert result.ok
    assert _lines(result.data) == [
        ("SOLID", 0.12),
        ("DOUBLE_SLIM", 0.4),
        ("SOLID", 0.4),
        ("SOLID", 0.4),
        ("SOLID", 0.12),
    ]


def test_copied_rows_below_the_last_row_keep_the_tables_bottom_edge_on_the_last_one(tmp_path: Path) -> None:
    # Measured on Hancom 2024 (python-hwpx #980): past the table's bottom edge the outermost new row
    # is an unchanged copy and each row above it takes its own top line as its bottom line.
    result = render_template(_lined_roster(tmp_path, rows=2), {"학생": STUDENTS})

    assert result.ok
    assert [top for top, _ in _lines(result.data)] == ["SOLID", "DOUBLE_SLIM", "DOUBLE_SLIM", "DOUBLE_SLIM"]
    assert [bottom for _, bottom in _lines(result.data)] == [0.12, 0.5, 0.5, 0.4]


def _table_flow(source: Path | bytes) -> list[tuple[bool, str]]:
    doc = HwpxDocument.open(source)
    try:
        return [(bool(table.treat_as_char), str(table.page_split)) for table in doc.tables.all]
    finally:
        doc.close()


def test_a_table_made_taller_than_the_page_is_set_to_run_across_pages(tmp_path: Path) -> None:
    # Measured on Hancom 2024 (#342): a table treated as a character is cut at the page end
    # (23 of 40 rows shown), also when Hancom itself adds the rows.
    import warnings

    doc = HwpxDocument.new()
    for _ in range(2):
        table = doc.add_table(1, 1)
        table.cell(0, 0).text = "{{학생.이름}}"
    untouched = doc.add_table(1, 1)
    untouched.cell(0, 0).text = "고정"
    path = tmp_path / "long.hwpx"
    doc.save(path)
    before = _table_flow(path)
    assert all(treat_as_char for treat_as_char, _ in before)  # a new table is treated as a character
    many = [{"이름": f"학생 {n}"} for n in range(200)]

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # no table-taller-than-page warning is left to give
        long = render_template(path, {"학생": many})
    short = render_template(path, {"학생": many[:3]})

    assert long.ok and long.tables_set_to_split == 2 and long.to_dict()["tablesSetToSplit"] == 2
    assert _table_flow(long.data) == [(False, "CELL"), (False, "CELL"), before[2]]
    assert short.tables_set_to_split == 0 and _table_flow(short.data) == before

    report = render_many(path, [{"학생": many}, {"학생": many[:3]}], output_dir=tmp_path / "out")
    assert report["ok"] is True
    assert (report["repeatedRows"], report["tablesSetToSplit"]) == (406, 2)
    assert [(row["repeatedRows"], row["tablesSetToSplit"]) for row in report["rows"]] == [(400, 2), (6, 0)]
    assert _table_flow(tmp_path / "out" / "001.hwpx") == [(False, "CELL"), (False, "CELL"), before[2]]


# -- stage 3: value formats -----------------------------------------------------------------


def _one(tmp_path: Path, body: str, data: dict[str, object], **options: object) -> str:
    result = render_template(_template(tmp_path, body), {"학교": "가나고", **data}, **options)  # type: ignore[arg-type]
    assert result.unresolved_placeholders == ()
    return _texts(result.data)[0]


def test_comma_and_fixed_format_numbers(tmp_path: Path) -> None:
    body = "{{금액|comma}} / {{ 평균 | fixed:1 }} / {{평균|fixed:0}} / {{큰값|fixed:2|comma}} / {{글|comma}} / {{금액}}"
    data = {"금액": 1234567, "평균": 85.25, "큰값": 1234567.891, "글": "1,234.50"}

    assert _one(tmp_path, body, data) == "1,234,567 / 85.3 / 85 / 1,234,567.89 / 1,234.50 / 1234567"
    assert _one(tmp_path, "{{a|comma}} {{b|fixed:1}} {{c|fixed:1}}", {"a": 85.0, "b": -0.04, "c": 3}) == "85 0.0 3.0"


def test_date_format_writes_korean_dates(tmp_path: Path) -> None:
    body = "{{날|date:YYYY년 M월 D일(ddd)}} / {{날|date:YY.MM.DD}} / {{때|date:A h시 mm분}} / {{글|date:M월 D일 dddd}}"
    data = {"날": dt.date(2026, 3, 2), "때": dt.datetime(2026, 3, 2, 14, 5), "글": "2026.3.2."}

    assert _one(tmp_path, body, data) == "2026년 3월 2일(월) / 26.03.02 / 오후 2시 05분 / 3월 2일 월요일"
    assert _one(tmp_path, "{{때|date:[D-day] HH:mm:ss}}", {"때": "2026-03-02T09:08:07"}) == "D-day 09:08:07"


def test_default_fills_a_missing_value_and_is_not_counted_missing(tmp_path: Path) -> None:
    body = "[{{비고|default:-}}] [{{금액|comma|default:없음}}] [{{금액|default:0|fixed:1}}] [{{메모|default:}}]"

    result = render_template(_template(tmp_path, body), {"학교": "가나고", "비고": None, "메모": ""})

    assert result.ok and result.missing_keys == ()
    assert _texts(result.data)[0] == "[-] [없음] [0.0] []"
    assert _one(tmp_path, body, {"비고": "전학", "금액": 5000, "메모": "가"}) == "[전학] [5,000] [5000.0] [가]"


def test_a_formatted_mark_without_a_value_follows_the_missing_policy(tmp_path: Path) -> None:
    path = _template(tmp_path, "금액 {{금액|comma}} 원")

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(path, {"학교": "가나고"})
    assert caught.value.keys == ("금액",)
    assert _texts(render_template(path, {"학교": "가나고"}, missing="blank").data)[0] == "금액  원"
    kept = render_template(path, {"학교": "가나고"}, missing="keep")
    assert kept.kept_placeholders == ("{{금액|comma}}",) and _texts(kept.data)[0] == "금액 {{금액|comma}} 원"


@pytest.mark.parametrize(
    ("mark", "value", "said"),
    [
        ("{{값|comma}}", "많음", "not a number"),
        ("{{값|comma}}", True, "not a number"),
        ("{{값|fixed:1}}", float("inf"), "finite"),
        ("{{값|date:YYYY}}", "내일", "not a date"),
        ("{{값|date:YYYY}}", 20260302, "not a date"),
    ],
)
def test_a_value_a_format_cannot_take_is_refused_without_echoing_it(
    tmp_path: Path, mark: str, value: object, said: str
) -> None:
    with pytest.raises(TemplateDataError) as caught:
        render_template(_template(tmp_path, mark), {"학교": "가나고", "값": value}, output=tmp_path / "out.hwpx")

    assert said in str(caught.value) and "'값'" in str(caught.value)
    assert "많음" not in str(caught.value) and "내일" not in str(caught.value)
    assert not (tmp_path / "out.hwpx").exists()


@pytest.mark.parametrize("mark", ["{{값|쉼표}}", "{{값|comma:3}}", "{{값|fixed}}", "{{값|fixed:99}}", "{{값|date}}", "{{값|}}"])
def test_an_unknown_format_is_a_problem_of_the_template(tmp_path: Path, mark: str) -> None:
    path = _template(tmp_path, f"{mark} {{{{값|comma}}}}")

    report = inspect_template(path)
    assert report["keys"] == ["값", "학교"]
    assert [(item["code"], item["text"]) for item in report["problems"]] == [("template-format-unknown", mark)]
    assert {"token": "{{값|comma}}", "key": "값", "filters": [{"name": "comma", "arg": ""}]} in report["placeholders"]
    with pytest.raises(TemplateDataError, match="template mark"):
        render_template(path, {"학교": "가나고", "값": 1})
    with pytest.raises(TemplateDataError, match="template mark"):
        render_many(path, [{"학교": "가나고", "값": 1}], output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_formats_work_in_repeated_rows(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    table = doc.add_table(2, 3)
    table.cell(0, 0).text = "이름"
    table.cell(1, 0).text = "{{학생.이름}}"
    table.cell(1, 1).text = "{{학생.점수|fixed:1}}점"
    table.cell(1, 2).text = "{{학생.비고|default:-}}"
    path = tmp_path / "rows.hwpx"
    doc.save(path)

    result = render_template(path, {"학생": [*STUDENTS, {"번호": 4, "이름": "변학도", "점수": "60", "비고": "전입"}]})

    assert result.ok and result.missing_keys == () and result.repeated_rows == 4
    assert _grid(result.data)[1:] == [
        ["홍길동", "85.0점", "-"],
        ["성춘향", "90.5점", "-"],
        ["이몽룡", "70.0점", "-"],
        ["변학도", "60.0점", "전입"],
    ]
    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(path, {"학생": [{"이름": "홍길동"}]})
    assert caught.value.keys == ("학생.점수",)
    with pytest.raises(TemplateDataError, match="not a number"):
        render_template(path, {"학생": [{"이름": "홍길동", "점수": "결시"}]})


def test_a_formatted_mark_split_over_runs_takes_one_formatting(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    paragraph = doc.add_paragraph("")
    paragraph.add_run("금액 {{금액")
    paragraph.add_run("|comma", bold=True)
    paragraph.add_run("}} 원")
    path = tmp_path / "split.hwpx"
    doc.save(path)

    result = render_template(path, {"금액": 1234567})

    assert result.ok
    runs = _runs_with_text(result.data)
    assert "".join(text for text, _style in runs) == "금액 1,234,567 원"
    assert len({style for _text, style in runs}) == 1  # nothing of the value is bold


def test_render_many_fills_formatted_marks_and_reports_missing_ones(tmp_path: Path) -> None:
    path = _template(tmp_path, "{{이름}} {{금액|comma}}원 {{날|date:M월 D일}} {{비고|default:-}}")
    rows = [
        {"이름": "홍길동", "학교": "가나고", "금액": 1500000, "날": "2026-03-02", "비고": "면제"},
        {"이름": "성춘향", "학교": "가나고", "금액": None, "날": dt.date(2026, 12, 25)},
    ]

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_many(path, rows, output_dir=tmp_path / "strict")
    assert caught.value.keys == ("금액",) and caught.value.row_index == 2
    assert not (tmp_path / "strict").exists()

    report = render_many(path, rows, output_dir=tmp_path / "out", missing="blank")

    assert report["createdCount"] == 2 and report["rowsWithIssues"] == [2] and report["ok"] is False
    assert report["needsReview"][0]["missingKeys"] == ["금액"]
    assert report["needsReview"][0]["reasons"] == ["missing_required"]
    assert report["rows"][0]["ok"] is True and report["rows"][0]["unresolvedPlaceholders"] == []
    assert _texts(tmp_path / "out" / "001.hwpx")[0] == "홍길동 1,500,000원 3월 2일 면제"
    assert _texts(tmp_path / "out" / "002.hwpx")[0] == "성춘향 원 12월 25일 -"

    with pytest.raises(TemplateDataError, match=r"row 2.*not a number"):
        render_many(path, [rows[0], {**rows[0], "금액": "미정"}], output_dir=tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_a_formatted_value_that_makes_a_mark_is_refused(tmp_path: Path) -> None:
    path = _template(tmp_path, "{{a|default:{}}{{b}}")
    assert inspect_template(path)["keys"] == ["b", "학교"]  # a '{' cannot be written in a format

    path = _template(tmp_path, "{{a|default:-}}{{b}} {{학교}}")
    with pytest.raises(TemplateDataError, match="variable mark"):
        render_template(path, {"학교": "가나고", "a": "{{학교", "b": "}}"})


# -- stage 3: conditions and paragraph blocks -----------------------------------------------


def _doc(tmp_path: Path, lines: list[str], name: str = "blocks.hwpx") -> Path:
    doc = HwpxDocument.new()
    for line in lines:
        doc.add_paragraph(line)
    path = tmp_path / name
    doc.save(path)
    return path


def _body(source: Path | bytes) -> list[str]:
    doc = HwpxDocument.open(source)
    try:
        return [place.paragraph.text for place in doc.text.iter_paragraphs() if place.where == "body"]
    finally:
        doc.close()


def test_a_condition_inside_a_paragraph_keeps_or_drops_its_text(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{이름}}{{?전학}} ({{전학일|date:M월 D일}} 전입){{/전학}}{{^전학}} (재학){{/전학}}입니다."])

    moved = render_template(path, {"이름": "홍길동", "전학": True, "전학일": "2026-03-02"})
    stayed = render_template(path, {"이름": "성춘향", "전학": False})

    assert moved.ok and _body(moved.data)[-1] == "홍길동 (3월 2일 전입)입니다."
    # a variable under a condition that does not hold is not missing
    assert stayed.ok and stayed.missing_keys == () and _body(stayed.data)[-1] == "성춘향 (재학)입니다."


@pytest.mark.parametrize(
    ("value", "holds"),
    [(True, True), (1, True), ("예", True), ([1], True), ({"a": 1}, True), (0.5, True),
     (False, False), (0, False), ("", False), ("0", False), ("FALSE", False), ([], False), (None, False),
     (float("nan"), False)],
)
def test_what_counts_as_true(tmp_path: Path, value: object, holds: bool) -> None:
    result = render_template(_doc(tmp_path, ["가{{?값}}나{{/값}}{{^값}}다{{/값}}"]), {"값": value})

    assert _body(result.data)[-1] == ("가나" if holds else "가다")
    assert render_template(_doc(tmp_path, ["가{{?없음}}나{{/없음}}"]), {}).ok


def test_a_condition_around_a_whole_line_removes_the_line(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["앞", "{{?비고}}비고: {{비고}}{{/비고}}", "뒤"])

    assert _body(render_template(path, {"비고": "전입"}).data)[-3:] == ["앞", "비고: 전입", "뒤"]
    assert _body(render_template(path, {}).data)[-2:] == ["앞", "뒤"]


def test_a_condition_over_paragraphs_keeps_or_drops_them_with_their_table(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    for line in ["앞", "{{?상세}}", "상세 내용 {{설명}}"]:
        doc.add_paragraph(line)
    doc.add_table(1, 1).cell(0, 0).text = "{{표값}}"
    for line in ["{{/상세}}", "{{^상세}}", "상세 없음", "{{/상세}}", "뒤"]:
        doc.add_paragraph(line)
    path = tmp_path / "cond.hwpx"
    doc.save(path)

    shown = render_template(path, {"상세": 1, "설명": "가", "표값": "나"})
    hidden = render_template(path, {"상세": 0})

    assert shown.ok and [text for text in _body(shown.data) if text] == ["앞", "상세 내용 가", "뒤"]
    assert _grid(shown.data) == [["나"]]
    assert hidden.ok and hidden.missing_keys == () and [text for text in _body(hidden.data) if text] == ["앞", "상세 없음", "뒤"]
    doc = HwpxDocument.open(hidden.data)
    assert len(doc.tables.all) == 0
    doc.close()


def test_a_block_repeats_its_paragraphs_for_each_item(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{반}} 통지", "{{#학생}}", "{{학생.이름}} 학생", "점수 {{학생.점수|fixed:1}}점 ({{반}})", "{{/학생}}", "끝"])

    result = render_template(path, {"반": "3-1", "학생": STUDENTS})

    assert result.ok and result.repeated_blocks == 3 and result.to_dict()["repeatedBlocks"] == 3
    assert _body(result.data) == [
        "3-1 통지",
        "홍길동 학생", "점수 85.0점 (3-1)",
        "성춘향 학생", "점수 90.5점 (3-1)",
        "이몽룡 학생", "점수 70.0점 (3-1)",
        "끝",
    ]
    empty = render_template(path, {"반": "3-1", "학생": []})
    assert empty.ok and _body(empty.data) == ["3-1 통지", "끝"]


def test_a_block_at_the_very_start_keeps_the_page_setup_and_header(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    first = next(place.paragraph for place in doc.text.iter_paragraphs() if place.where == "body")
    first.insert_text(0, "{{#학생}}")
    doc.add_paragraph("{{학생.이름}}")
    doc.add_paragraph("{{/학생}}")
    doc.page.set_header(text="머리말 {{반}}")
    path = tmp_path / "start.hwpx"
    doc.save(path)

    result = render_template(path, {"반": "3-1", "학생": STUDENTS[:2]})

    assert result.ok and result.open_safety["ok"] is True
    assert _body(result.data) == ["홍길동", "성춘향"] and "머리말 3-1" in _texts(result.data)
    only = render_template(path, {"반": "3-1", "학생": []})
    assert only.ok and _body(only.data) == [""] and "머리말 3-1" in _texts(only.data)


def test_a_table_in_a_block_is_copied_and_its_rows_repeat_for_the_items_list(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    doc.add_paragraph("{{#학생}}")
    doc.add_paragraph("{{학생.이름}} 성적")
    table = doc.add_table(2, 2)
    table.cell(0, 0).text = "과목 ({{학생.이름}})"
    table.cell(0, 1).text = "점수"
    table.cell(1, 0).text = "{{학생.과목.이름}}"
    table.cell(1, 1).text = "{{학생.과목.점수|fixed:0}}"
    doc.add_paragraph("{{?학생.비고}}비고: {{학생.비고}}{{/학생.비고}}")
    doc.add_paragraph("{{/학생}}")
    path = tmp_path / "cards.hwpx"
    doc.save(path)
    data = {
        "학생": [
            {"이름": "홍길동", "과목": [{"이름": "국어", "점수": 90}, {"이름": "수학", "점수": 85.4}], "비고": "전입"},
            {"이름": "성춘향", "과목": [{"이름": "국어", "점수": 70}]},
        ]
    }

    result = render_template(path, data)

    assert result.ok and result.repeated_blocks == 2 and result.repeated_rows == 3
    assert [text for text in _body(result.data) if text] == ["홍길동 성적", "비고: 전입", "성춘향 성적"]
    assert _grid(result.data, 0) == [["과목 (홍길동)", "점수"], ["국어", "90"], ["수학", "85"]]
    assert _grid(result.data, 1) == [["과목 (성춘향)", "점수"], ["국어", "70"]]


def test_blocks_nest_and_conditions_read_the_item(tmp_path: Path) -> None:
    path = _doc(
        tmp_path,
        ["{{#반}}", "{{반.이름}}반", "{{#반.학생}}", "- {{반.학생.이름}}{{?반.학생.회장}} (회장){{/반.학생.회장}}", "{{/반.학생}}",
         "{{^반.학생}}", "학생 없음", "{{/반.학생}}", "{{/반}}"],
    )
    data = {"반": [{"이름": "1", "학생": [{"이름": "가", "회장": True}, {"이름": "나"}]}, {"이름": "2", "학생": []}]}

    result = render_template(path, data)

    assert result.ok and _body(result.data) == ["1반", "- 가 (회장)", "- 나", "2반", "학생 없음"]


def test_a_block_inside_a_table_cell_repeats_there(tmp_path: Path) -> None:
    doc = HwpxDocument.new()
    cell = doc.add_table(1, 1).cell(0, 0)
    cell.text = "{{#항목}}"
    cell.paragraphs[0].insert_after("- {{항목.이름}}").insert_after("{{/항목}}")
    path = tmp_path / "cell.hwpx"
    doc.save(path)

    result = render_template(path, {"항목": [{"이름": "가"}, {"이름": "나"}]})
    assert result.ok and _grid(result.data) == [["- 가\n- 나"]]
    empty = render_template(path, {"항목": []})
    assert empty.ok and _grid(empty.data) == [[""]]  # the cell keeps one, empty, paragraph


def test_missing_values_in_a_block_follow_the_policy(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{#학생}}", "{{학생.이름}} {{학생.점수}}", "{{/학생}}"])
    data = {"학생": [{"이름": "홍길동", "점수": 1}, {"이름": "성춘향"}]}

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(path, data)
    assert caught.value.keys == ("학생.점수",)
    assert _body(render_template(path, data, missing="blank").data) == ["홍길동 1", "성춘향 "]
    kept = render_template(path, data, missing="keep")
    assert _body(kept.data) == ["홍길동 1", "성춘향 {{학생.점수}}"] and kept.kept_placeholders == ("{{학생.점수}}",)
    with pytest.raises(TemplateMissingVariableError) as caught:
        render_template(path, {})
    assert caught.value.keys == ("학생",)
    assert _body(render_template(path, {}, missing="blank").data) == [""]


@pytest.mark.parametrize(
    ("lines", "said"),
    [
        (["{{#학생}}", "가"], "not closed"),
        (["가", "{{/학생}}"], "closes nothing"),
        (["{{#학생}}", "{{?a}}", "{{/학생}}", "{{/a}}"], "not closed"),
        (["{{?a}}가"], "not closed in its paragraph"),
        (["가{{/a}}"], "closes nothing"),
        (["{{#학생}}{{학생.이름}}{{/학생}}"], "paragraph of its own"),
    ],
)
def test_marks_that_do_not_pair_are_refused_and_inspect_names_them(tmp_path: Path, lines: list[str], said: str) -> None:
    path = _doc(tmp_path, lines)

    with pytest.raises(TemplateDataError, match=said):
        render_template(path, {"학생": [{"이름": "가"}], "a": 1}, output=tmp_path / "out.hwpx")
    assert not (tmp_path / "out.hwpx").exists()


def test_inspect_lists_blocks_and_unpaired_marks(tmp_path: Path) -> None:
    report = inspect_template(_doc(tmp_path, ["{{#학생}}", "{{학생.이름}}{{?학생.회장}}*{{/학생.회장}}", "{{/학생}}", "{{^끝}}"]))

    assert report["blocks"] == [
        {"token": "{{#학생}}", "kind": "repeat", "key": "학생"},
        {"token": "{{?학생.회장}}", "kind": "if", "key": "학생.회장"},
        {"token": "{{^끝}}", "kind": "unless", "key": "끝"},
    ]
    assert report["keys"] == ["학생.이름"] and report["roots"] == ["끝", "학생"]
    assert report["problems"] == [{"code": "template-block-unmatched", "text": "{{^끝}}"}]


def test_a_block_of_something_that_is_not_a_list_is_refused(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{#학생}}", "{{학생.이름}}", "{{/학생}}"])

    with pytest.raises(TemplateDataError, match="repeats for a list"):
        render_template(path, {"학생": {"이름": "가"}})
    with pytest.raises(TemplateDataError, match="must be mappings"):
        render_template(path, {"학생": ["가", "나"]})


def test_render_many_settles_conditions_and_blocks_in_each_document(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{반}}반", "{{?공지}}공지: {{공지}}{{/공지}}", "{{#학생}}", "{{학생.이름}} {{학생.점수|fixed:0}}점", "{{/학생}}"])
    rows = [
        {"반": "1", "공지": "소풍", "학생": STUDENTS[:2]},
        {"반": "2", "학생": [{"이름": "변학도", "점수": None}]},
    ]

    with pytest.raises(TemplateMissingVariableError) as caught:
        render_many(path, rows, output_dir=tmp_path / "strict")
    assert caught.value.keys == ("학생.점수",) and caught.value.row_index == 2 and caught.value.row_count == 1
    assert not (tmp_path / "strict").exists()

    report = render_many(path, rows, output_dir=tmp_path / "out", filename_pattern="{반}반.hwpx", missing="blank")

    assert report["createdCount"] == 2 and report["repeatedBlocks"] == 3 and report["rowsWithIssues"] == [2]
    assert report["rows"][0]["ok"] is True and report["rows"][0]["repeatedBlocks"] == 2
    assert report["needsReview"][0]["missingKeys"] == ["학생.점수"]
    assert _body(tmp_path / "out" / "1반.hwpx") == ["1반", "공지: 소풍", "홍길동 85점", "성춘향 91점"]
    assert _body(tmp_path / "out" / "2반.hwpx") == ["2반", "변학도 점"]


# -- stage 4: command line ------------------------------------------------------------------


def _cli(*arguments: object) -> tuple[int, str, str]:
    import io

    from hwpx_automation.office.agent import cli as hwpx_cli

    out, err = io.StringIO(), io.StringIO()
    code = hwpx_cli.main(["render-template", *map(str, arguments)], stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_cli_renders_one_document_from_a_json_file(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{이름}} {{금액|comma}}원"])
    data = tmp_path / "data.json"
    data.write_text(json.dumps({"이름": "홍길동", "금액": 1500000}), encoding="utf-8")

    code, out, err = _cli(path, data, "-o", tmp_path / "out.hwpx")
    assert (code, err) == (0, "") and "written:" in out and "홍길동" not in out
    assert _body(tmp_path / "out.hwpx") == ["홍길동 1,500,000원"]

    code, out, _err = _cli(path, data, "-o", tmp_path / "out2.hwpx", "--json")
    report = json.loads(out)
    assert code == 0 and report["ok"] is True and report["replacedCount"] == 2


def test_cli_missing_variable_exits_1_and_writes_nothing(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{이름}} {{금액}}"])
    data = tmp_path / "data.json"
    data.write_text(json.dumps({"이름": "홍길동"}), encoding="utf-8")

    code, out, err = _cli(path, data, "-o", tmp_path / "out.hwpx")
    assert code == 1 and out == "" and "금액" in err and not (tmp_path / "out.hwpx").exists()

    code, out, _err = _cli(path, data, "-o", tmp_path / "out.hwpx", "--json")
    error = json.loads(out)["error"]
    assert code == 1 and error["code"] == "missing_variables" and error["keys"] == ["금액"]

    code, _out, _err = _cli(path, data, "-o", tmp_path / "out.hwpx", "--missing", "blank")
    assert code == 0 and _body(tmp_path / "out.hwpx") == ["홍길동 "]


def test_cli_renders_one_document_per_row_of_a_csv(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{이름}} {{금액|comma}}원"])
    rows = tmp_path / "rows.csv"
    rows.write_text("이름,금액\n홍길동,1500000\n성춘향,\n", encoding="utf-8")

    code, out, _err = _cli(path, rows, "--output-dir", tmp_path / "strict")
    assert code == 1 and not (tmp_path / "strict").exists()

    code, out, _err = _cli(path, rows, "--output-dir", tmp_path / "out", "--filename-pattern", "{이름}.hwpx", "--missing", "blank")
    assert code == 1 and "2 of 2 documents" in out and "look at row 2: missing_required (금액)" in out
    assert _body(tmp_path / "out" / "홍길동.hwpx") == ["홍길동 1,500,000원"]


def test_cli_inspect_lists_the_form(tmp_path: Path) -> None:
    path = _doc(tmp_path, ["{{#학생}}", "{{학생.이름}} {{학생.점수|fixed:1}}", "{{/학생}}", "{{안닫힘"])

    code, out, _err = _cli(path, "--inspect")
    assert code == 1  # the form has a problem
    assert "variables (2): 학생.이름, 학생.점수" in out and "repeat: {{#학생}}" in out
    assert "format: {{학생.점수|fixed:1}}" in out and "problem [template-variable-unclosed]: {{안닫힘" in out
    code, out, _err = _cli(path, "--inspect", "--json")
    assert json.loads(out)["keys"] == ["학생.이름", "학생.점수"]


@pytest.mark.parametrize(
    ("with_data", "arguments"),
    [
        (False, []),
        (False, ["-o", "x.hwpx"]),
        (True, []),
        (True, ["--inspect", "-o", "x.hwpx"]),
        (True, ["--output-dir", "d", "--missing", "keep"]),
        (True, ["-o", "x.hwpx", "--zip", "z.zip"]),
        (True, ["--nope"]),
    ],
)
def test_cli_usage_errors_exit_2(tmp_path: Path, with_data: bool, arguments: list[str]) -> None:
    path = _doc(tmp_path, ["{{이름}}"])
    data = tmp_path / "data.json"
    data.write_text("{}", encoding="utf-8")

    code, out, err = _cli(path, *([data] if with_data else []), *arguments)
    assert code == 2 and out == "" and err
    assert _cli(tmp_path / "none.hwpx", "--inspect")[0] == 2
