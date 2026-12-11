# SPDX-License-Identifier: Apache-2.0
"""Template engine stage 1 (``hwpx_automation.template``, #342)."""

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
