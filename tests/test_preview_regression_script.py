# SPDX-License-Identifier: Apache-2.0
"""scripts/preview_regression.py: pages that changed since a release are found and judged (#384)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PIL.Image")
pymupdf = pytest.importorskip("pymupdf")

from PIL import Image, ImageDraw

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "preview_regression.py"
spec = importlib.util.spec_from_file_location("preview_regression", SCRIPT)
assert spec is not None and spec.loader is not None
regression = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = regression
spec.loader.exec_module(regression)

SIZE = (400, 560)
LINES = [(40, 60), (40, 90), (40, 120)]


def _page(*, highlight: str | None = None, shift: int = 0, picture: bool = True) -> Image.Image:
    """A page of three bars standing for lines of text, with a picture and a highlight behind the second."""

    page = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(page)
    if highlight:
        draw.rectangle((40, 84, 300, 106), fill=highlight)
    for x, y in LINES:
        draw.rectangle((x + shift, y, x + shift + 200, y + 10), fill="black")
    if picture:
        draw.rectangle((100, 300, 250, 420), fill="#3060c0")
    return page


def _judge(before, now, hancom, tolerance: float = 0.0):
    return regression.judge(1, before, now, now, hancom, tolerance)


def test_a_page_printed_again_is_the_same() -> None:
    result = _judge(_page(), _page(), None)
    assert (result.status, result.changed) == ("same", 0.0)


def test_what_differs_between_two_printings_is_not_a_change() -> None:
    now, again = _page(), _page()
    again.paste("black", (0, 0, 20, 20))
    before = _page()
    before.paste("black", (0, 0, 10, 10))
    result = regression.judge(1, before, now, again, _page(), 0.0)
    assert result.status == "same"
    assert 0 < result.changed < result.noise


@pytest.mark.parametrize("lost", [{"highlight": None}, {"picture": False}], ids=["highlight", "picture"])
def test_a_lost_highlight_or_picture_is_found_with_every_line_in_place(lost: dict) -> None:
    good = {"highlight": "#ffff00", "picture": True}
    hancom, before, now = _page(**good), _page(**good), _page(**{**good, **lost})
    worse = _judge(before, now, hancom)
    assert worse.status == "worse"
    assert worse.before == 0.0 and worse.now > 0
    assert _judge(now, before, hancom).status == "better"


def test_a_change_without_hancoms_page_is_not_judged() -> None:
    result = _judge(_page(), _page(picture=False), None)
    assert (result.status, result.before, result.now) == ("unjudged", None, None)


def test_a_move_within_reach_of_hancoms_place_is_as_far_as_before() -> None:
    assert _judge(_page(), _page(shift=2), _page(shift=1)).status == "as-far"
    assert _judge(_page(), _page(shift=30), _page()).status == "worse"


def test_the_tolerance_lets_a_page_move_that_far() -> None:
    hancom = _page()
    moved = _judge(_page(), _page(shift=30), hancom)
    assert _judge(_page(), _page(shift=30), hancom, tolerance=moved.now).status == "as-far"


def test_a_page_hancom_has_is_missed_when_it_is_gone() -> None:
    assert _judge(_page(), None, _page()).status == "worse"
    assert _judge(None, _page(), _page()).status == "better"


@pytest.mark.parametrize(
    ("statuses", "error", "code"),
    [
        (["same", "better", "as-far"], None, 0),
        (["same", "worse"], None, 1),
        (["worse", "unjudged"], None, 1),
        (["same", "unjudged"], None, 2),
        (["same"], "candidate: ValueError", 2),
        ([], None, 2),
    ],
)
def test_the_exit_code_tells_a_regression_from_a_page_left_unverified(statuses, error, code) -> None:
    results = [regression.DocumentResult("a", [regression.PageResult(1, status) for status in statuses])]
    if error:
        results.append(regression.DocumentResult("b", error=error))
    assert regression.exit_code(results) == code


def test_a_missing_document_or_baseline_is_unverified_only_under_check(tmp_path: Path, capsys) -> None:
    arguments = [str(tmp_path), "--baseline-python", str(tmp_path / "no-python")]
    assert regression.main([*arguments, "--check"]) == 2
    assert "unverified: no .hwpx" in capsys.readouterr().out
    assert regression.main(arguments) == 0


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as running:
        for options in ({}, {"executable_path": "/opt/pw-browsers/chromium"}):
            try:
                opened = running.chromium.launch(**options)
                break
            except playwright.Error:
                continue
        else:
            pytest.skip("no Chromium")
        yield opened
        opened.close()


def _rendered(style: str = "") -> dict:
    html = (f"<!DOCTYPE html><style>p{{font:16px sans-serif;margin:40px}}{style}</style>"
            "<p>first line</p><p><b>second</b> line</p>")
    return {"pages": [{"html": html, "width_mm": 100, "height_mm": 140}]}


def test_printed_pages_are_compared_with_hancoms_pdf_and_kept(browser, tmp_path: Path) -> None:
    path = tmp_path / "doc.hwpx"
    marked = "b{background:#ffff00;font-weight:inherit}"
    tab = browser.new_page()
    tab.set_content(_rendered(marked)["pages"][0]["html"])
    tab.pdf(path=str(path.with_suffix(".pdf")), width="100mm", height="140mm", print_background=True)
    tab.close()

    out = tmp_path / "out"
    same = regression.compare_document(path, _rendered(marked), _rendered(marked), browser, tolerance=0.0, out=out)
    assert [page.status for page in same.pages] == ["same"]
    assert not out.exists()

    plain = "b{font-weight:inherit}"
    lost = regression.compare_document(path, _rendered(marked), _rendered(plain), browser, tolerance=0.0, out=out)
    assert [(page.page, page.status) for page in lost.pages] == [(1, "worse")]
    assert sorted(lost.pages[0].images) == sorted(file.name for file in out.iterdir())
    assert {name.split(".")[-2] for name in lost.pages[0].images} == {"before", "now", "hancom", "difference"}


def test_the_engine_of_this_checkout_is_compared_with_itself(browser, tmp_path: Path) -> None:
    from hwpx import HwpxDocument

    doc = HwpxDocument.new()
    doc.add_paragraph("미리보기 회귀 검사")
    doc.add_table(2, 2).set_cell_text(0, 0, "칸")
    doc.save(tmp_path / "doc.hwpx")
    out = tmp_path / "out"
    # apart from this process, where the fixture's browser is running
    done = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), "--baseline-python", sys.executable,
                           "--out", str(out), "--check"], check=False, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["conditions"]["baseline"] == report["conditions"]["candidate"]
    assert [page["status"] for page in report["documents"][0]["pages"]] == ["same"]
