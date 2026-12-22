# SPDX-License-Identifier: Apache-2.0
"""Read-only check of print legibility and picture quality in a saved document (#368)."""
from __future__ import annotations

import hashlib
import io
import json
import struct
import zlib
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.print_check import PrintPolicy, check_print, contrast_ratio, main


def _png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    rows = b"".join(b"\x00" + b"\x80\x80\x80" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _codes(report) -> list[str]:
    return [item["code"] for item in report.findings]


def _one(report, code: str) -> dict:
    (item,) = [item for item in report.findings if item["code"] == code]
    return item


def test_plain_black_text_is_clean() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("보통 본문입니다.")
    report = check_print(document)
    assert report.status == "clean" and report.ok and report.checked["textRuns"] == 1
    assert report.to_dict()["modifiesDocument"] is False


def test_an_empty_document_has_nothing_to_check() -> None:
    assert check_print(HwpxDocument.new()).status == "nothing_to_check"


def test_white_text_on_a_light_grey_cell_is_low_contrast() -> None:
    document = HwpxDocument.new()
    table = document.add_table(2, 2)
    table.set_cell_shading(0, 0, "#D9D9D9")
    table.cell(0, 0).paragraphs[0].add_run("흰 글자", color="#FFFFFF")
    table.cell(1, 1).paragraphs[0].add_run("검은 글자")
    finding = _one(check_print(document), "low_contrast")
    assert (finding["textColor"], finding["backgroundColor"]) == ("#FFFFFF", "#D9D9D9")
    assert finding["contrast"] < 1.5
    place = finding["location"]
    assert (place["where"], place["table"], place["row"], place["column"]) == ("cell", 0, 0, 0)
    assert place["excerpt"] == "흰 글자"


def test_white_text_on_a_dark_cell_passes() -> None:
    document = HwpxDocument.new()
    table = document.add_table(1, 1)
    table.set_cell_shading(0, 0, "#1F3864")
    table.cell(0, 0).paragraphs[0].add_run("머리글", color="#FFFFFF")
    assert check_print(document).status == "clean"


def test_a_nested_table_takes_the_outer_cell_fill() -> None:
    document = HwpxDocument.new()
    outer = document.add_table(1, 1)
    outer.set_cell_shading(0, 0, "#1F3864")
    inner = outer.cell(0, 0).add_table(1, 1)
    inner.cell(0, 0).paragraphs[0].add_run("짙은 바탕 위 검은 글자")
    finding = _one(check_print(document), "low_contrast")
    assert finding["backgroundColor"] == "#1F3864" and finding["location"]["table"] == 1


def test_red_on_white_passes_and_yellow_does_not() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("").add_run("붉은 안내문", color="#FF0000")
    document.add_paragraph("").add_run("노란 글자", color="#FFFF00")
    report = check_print(document)
    assert [item["location"]["excerpt"] for item in report.findings] == ["노란 글자"]
    assert contrast_ratio((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0)


def test_highlight_is_the_background_of_its_run() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("").add_run("노란 형광펜 위 흰 글자", color="#FFFFFF", highlight="#FFFF00")
    finding = _one(check_print(document), "low_contrast")
    assert finding["backgroundColor"] == "#FFFF00"


def test_small_real_text_is_reported_and_empty_paragraphs_are_not() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("").add_run("여섯 포인트 본문", size=6)
    document.add_paragraph("").add_run(" ", size=1)      # 간격용 빈 문단
    document.add_paragraph("").add_run("", size=1)
    report = check_print(document)
    assert _codes(report) == ["small_text"]
    assert report.findings[0]["sizePt"] == 6.0 and report.findings[0]["location"]["paragraph"] >= 0
    assert check_print(document, policy={"minFontPt": 6}).status == "clean"


def test_a_gradient_cell_is_unmeasured_not_passed() -> None:
    document = HwpxDocument.new()
    table = document.add_table(1, 1)
    table.set_cell_fill_gradient(0, 0, ["#FFFFFF", "#000000"])
    table.cell(0, 0).paragraphs[0].add_run("그러데이션 위 글자")
    report = check_print(document)
    assert report.status == "unverified" and report.ok and not report.findings
    assert report.unmeasured[0]["code"] == "background_unknown"
    assert report.unmeasured[0]["location"]["excerpt"] == "그러데이션 위 글자"


def test_fills_that_differ_in_colour_but_not_in_grey_are_reported() -> None:
    document = HwpxDocument.new()
    table = document.add_table(2, 3)
    table.set_cell_shading(0, 0, "#FF0000")
    table.set_cell_shading(0, 1, "#7F7FFF")
    table.set_cell_shading(1, 0, "#FF0000")
    table.set_cell_shading(1, 1, "#FFF2CC")   # 밝기가 뚜렷이 다른 색
    table.set_cell_shading(1, 2, "#FFEEEE")   # 흰색에 가까운 옅은 색
    report = check_print(document)
    finding = _one(report, "fills_alike_in_grayscale")
    assert [fill["color"] for fill in finding["fills"]] == ["#7F7FFF", "#FF0000"]
    assert finding["fills"][1]["cells"] == ["A1", "A2"] and finding["lightnessGap"] < 8


def test_shades_of_one_colour_are_not_reported() -> None:
    document = HwpxDocument.new()
    table = document.add_table(1, 2)
    table.set_cell_shading(0, 0, "#DDEBF7")
    table.set_cell_shading(0, 1, "#BDD7EE")
    assert "fills_alike_in_grayscale" not in _codes(check_print(document))


def test_fonts_actually_used_are_compared_with_the_allowed_list() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("").add_run("맑은 고딕으로 쓴 글", font="맑은 고딕")
    document.add_paragraph("").add_run(" ", font="궁서")          # 빈 문단의 글꼴은 쓰인 것이 아니다
    report = check_print(document)
    assert [entry["font"] for entry in report.fonts_used] == ["맑은 고딕"]
    assert "allowed" not in report.fonts_used[0] and report.status == "clean"

    allowed = check_print(document, policy=PrintPolicy(allowed_fonts=("맑은고딕",)))
    assert allowed.status == "clean" and allowed.fonts_used[0]["allowed"] is True

    refused = check_print(document, policy={"allowedFonts": ["함초롬바탕"]})
    finding = _one(refused, "font_not_allowed")
    assert finding["font"] == "맑은 고딕" and finding["locations"][0]["excerpt"] == "맑은 고딕으로 쓴 글"


def test_a_300_pixel_picture_placed_100_mm_wide_is_about_76_dpi() -> None:
    document = HwpxDocument.new()
    document.add_picture(_png(300, 200), "png", width_mm=100, height_mm=100 * 200 / 300)
    report = check_print(document)
    assert _codes(report) == ["image_low_resolution"]
    finding = report.findings[0]
    assert finding["effectiveDpi"] == pytest.approx(76.2, abs=0.2) and finding["pixels"] == [300, 200]
    assert report.images[0]["placedMm"][0] == pytest.approx(100, abs=0.1)
    assert check_print(document, policy={"minImageDpi": 72}).status == "clean"


def test_a_stretched_picture_is_reported_apart_from_resolution() -> None:
    document = HwpxDocument.new()
    document.add_picture(_png(600, 400), "png", width_mm=20, height_mm=30)
    report = check_print(document)
    assert _codes(report) == ["image_aspect_changed"]
    assert report.findings[0]["stretch"] == pytest.approx(0.444, abs=0.001)


def test_cropping_and_turning_are_not_taken_for_stretching() -> None:
    document = HwpxDocument.new()
    cropped = document.add_picture(_png(600, 400), "png", width_mm=30, height_mm=20)
    whole = cropped.original_size
    cropped.crop = (whole[0] // 4, 0, whole[0] // 4, 0)
    turned = document.add_picture(_png(600, 400), "png", width_mm=30, height_mm=20)
    turned.rotation = 90
    report = check_print(document)
    assert report.findings == ()
    assert report.images[0]["cropped"] is True and report.images[1]["cropped"] is False
    assert report.images[1]["rotation"] == 90
    # 자른 그림은 보이는 화소만 센다: 600 화소의 절반이 15mm 에 놓인다.
    assert report.images[0]["effectiveDpi"] == pytest.approx(300 / (15 / 25.4), rel=0.02)


def test_a_picture_whose_pixels_cannot_be_read_is_unmeasured() -> None:
    document = HwpxDocument.new()
    document.add_picture(_png(600, 400), "png", width_mm=30, height_mm=20)
    item = document.media.images[0]
    document.package.set_part(item.href, b"\x89PNG\r\n\x1a\n")  # 머리만 남은 그림
    report = check_print(document)
    assert report.status == "unverified" and report.unmeasured[0]["code"] == "image_size_unknown"
    assert report.images[0]["measured"] is False


def test_the_file_is_not_changed(tmp_path: Path) -> None:
    document = HwpxDocument.new()
    document.add_paragraph("").add_run("노란 글자", color="#FFFF00")
    path = tmp_path / "doc.hwpx"
    document.save(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    assert check_print(path).status == "findings"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


@pytest.mark.parametrize("policy", [{"minFont": 9}, {"minFontPt": "9"}, {"minImageDpi": -1},
                                    {"allowedFonts": "맑은 고딕"}, {"minContrast": True}])
def test_a_bad_policy_is_refused(policy: dict) -> None:
    with pytest.raises(ValueError):
        PrintPolicy.from_mapping(policy)


def test_cli_exit_status_and_json(tmp_path: Path) -> None:
    document = HwpxDocument.new()
    document.add_paragraph("").add_run("여섯 포인트", size=6)
    path = tmp_path / "doc.hwpx"
    document.save(path)

    out = io.StringIO()
    assert main(["check-print", str(path), "--json"], stdout=out) == 1
    payload = json.loads(out.getvalue())
    assert payload["schemaVersion"] == "hwpx.print-check.v1" and payload["status"] == "findings"
    assert payload["policy"]["minFontPt"] == 8.0 and payload["measurement"] == "document_formatting"

    out = io.StringIO()
    assert main([str(path), "--min-font-pt", "6"], stdout=out) == 0
    assert "clean" in out.getvalue()

    policy = tmp_path / "policy.json"
    policy.write_text('{"allowedFonts": ["없는 글꼴"]}', encoding="utf-8")
    out = io.StringIO()
    assert main([str(path), "--policy", str(policy), "--min-font-pt", "6", "--json"], stdout=out) == 1
    assert json.loads(out.getvalue())["findings"][0]["code"] == "font_not_allowed"


def test_cli_unverified_is_exit_3_and_errors_are_exit_2(tmp_path: Path) -> None:
    document = HwpxDocument.new()
    table = document.add_table(1, 1)
    table.set_cell_fill_gradient(0, 0, ["#FFFFFF", "#000000"])
    table.cell(0, 0).paragraphs[0].add_run("글자")
    path = tmp_path / "doc.hwpx"
    document.save(path)
    out, err = io.StringIO(), io.StringIO()
    assert main([str(path), "--json"], stdout=out, stderr=err) == 3

    out = io.StringIO()
    assert main([str(tmp_path / "none.hwpx"), "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "input_not_found"

    bad = tmp_path / "policy.json"
    bad.write_text('{"minFont": 1}', encoding="utf-8")
    out = io.StringIO()
    assert main([str(path), "--policy", str(bad), "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "policy_invalid"

    broken = tmp_path / "broken.hwpx"
    broken.write_bytes(b"not a zip")
    out = io.StringIO()
    assert main([str(broken), "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "input_unreadable"


def test_hwpx_command_delegates_check_print(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    document = HwpxDocument.new()
    document.add_paragraph("본문")
    path = tmp_path / "doc.hwpx"
    document.save(path)
    out = io.StringIO()
    assert hwpx_main(["check-print", str(path), "--json"], stdout=out) == 0
    assert json.loads(out.getvalue())["status"] == "clean"
