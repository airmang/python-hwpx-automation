"""An exam sheet's page: equations in the lines of the text and of a table's cells, and a figure of separate
drawings in front of the text, each at the place its line or its own offsets give.

The engine leaves out where an object lower than its line stands in it, and where an object placed from its
paragraph stands; both follow from the lines it does give.
"""

import re

import pytest
from hwpx import HwpxDocument, experimental
from lxml import html
from preview_text_cover import every_engine_preview_shows_the_text  # noqa: F401

from hwpx_automation.preview import render_layout_preview
from hwpx_automation.preview.equation_render import render_equation

_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
MM = 7200 / 25.4


def _mm(element, name: str) -> float:
    found = re.search(rf"(?:^|;)\s*{re.escape(name)}:\s*(-?[\d.]+)mm", element.get("style") or "")
    assert found, f"{name} missing in {element.get('style')}"
    return float(found.group(1))


def _page(document: HwpxDocument):
    preview = render_layout_preview(document.to_bytes())
    page = html.fromstring(preview.page_fragments[0])
    assert page.get("data-layout-mode") == "positioned"
    return page


def _equation(paragraph, script: str, *, height: int, baseline: int = 86) -> None:
    element = paragraph.add_equation(script).element
    element.set("baseLine", str(baseline))
    element.find(f"{_HP}sz").set("height", str(height))
    element.find(f"{_HP}sz").set("width", "3000")


def _boxes(page, kind: str):
    return page.xpath(f".//div[@data-object-kind='{kind}']")


def test_equations_of_two_heights_share_the_foot_of_their_line() -> None:
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("앞 ")
    _equation(paragraph, "1 over 2", height=2600, baseline=65)
    paragraph.add_run(" 가운데 ")
    _equation(paragraph, "x", height=1000)
    paragraph.add_run(" 뒤")

    page = _page(document)

    tall, low = _boxes(page, "equation")
    feet = [_mm(box, "top") + _mm(box, "height") * part for box, part in ((tall, 0.65), (low, 0.86))]
    assert feet[0] == pytest.approx(feet[1], abs=0.02)
    assert _mm(tall, "left") + _mm(tall, "width") < _mm(low, "left")
    assert len(page.xpath(".//span[@class='hwpx-inline-room']")) == 2
    assert not page.xpath(".//*[@data-approx]")


def test_equations_in_a_cell_stand_in_their_own_lines_and_keep_the_page_at_coordinates() -> None:
    document = HwpxDocument.new()
    cell = document.add_table(1, 1).cell(0, 0)
    first = cell.paragraphs[0]
    first.add_run("ㄱ. 축은 ")
    _equation(first, "x = 1", height=900)
    first.add_run("이다.")
    second = cell.add_paragraph("ㄴ. 최솟값은 ")
    _equation(second, "- 1", height=900)
    second.add_run("이다.")

    page = _page(document)

    one, two = _boxes(page, "equation")
    table, = page.xpath(".//div[@class='hwpx-engine-table']")
    lines = [line for line in table.xpath(".//div[@class='hwpx-engine-cell-line']") if line.text_content()]
    for box, line in zip((one, two), lines, strict=True):
        top = _mm(table, "top") + _mm(line, "top")
        assert top - 0.01 <= _mm(box, "top") and _mm(box, "top") + _mm(box, "height") <= top + _mm(line, "height") + 0.3
        assert line.xpath("./span[@class='hwpx-inline-room']")
    assert _mm(one, "top") < _mm(two, "top")


def test_a_figure_in_front_of_the_text_stands_at_its_offsets_from_its_paragraph() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("앞 문단")
    holder = document.add_paragraph("도형 문단")
    for across, down in ((3000, 500), (9000, 2500), (2**32 - 700, 0)):
        shape = document.shapes.add_rectangle(1000, 800, paragraph=holder, treat_as_char=False).element
        shape.set("textWrap", "IN_FRONT_OF_TEXT")
        position = shape.find(f"{_HP}pos")
        for name, value in (("vertRelTo", "PARA"), ("horzRelTo", "COLUMN"), ("vertAlign", "TOP"),
                            ("horzAlign", "LEFT"), ("horzOffset", str(across)), ("vertOffset", str(down))):
            position.set(name, value)
    layout = experimental.estimate_layout(document.to_bytes())
    line = layout.paragraphs[-1].lines[0]
    left = layout.pages[0].body[0]

    boxes = _boxes(_page(document), "shape")

    for box, (across, down) in zip(boxes, ((3000, 500), (9000, 2500), (-700, 0)), strict=True):
        assert _mm(box, "left") == pytest.approx((left + across) / MM, abs=0.01)
        assert _mm(box, "top") == pytest.approx((line.top + down) / MM, abs=0.01)
        assert box.get("data-overlay") == "front" and box.get("data-approx") is None


def test_a_curve_is_drawn_through_its_points_and_a_dashed_line_dashed() -> None:
    document = HwpxDocument.new()
    curve = document.shapes.add_curve(
        [(0, 0), (20, 10), (40, 0)], paragraph=document.add_paragraph(""), treat_as_char=True,
    ).element
    curve.find(f"{_HP}lineShape").set("style", "DASH")
    box = document.shapes.add_rectangle(3000, 2000, paragraph=document.add_paragraph(""), treat_as_char=True).element
    box.find(f"{_HP}lineShape").set("style", "DOT")

    preview = render_layout_preview(document.to_bytes())
    page = html.fromstring(preview.page_fragments[0])

    path, = page.xpath(".//path")
    numbers = [float(number) for number in re.findall(r"-?[\d.]+", path.get("d"))]
    assert path.get("d").count("C") == 2 and path.get("stroke-dasharray")
    width, height = map(float, path.getparent().get("viewbox").split()[2:])
    assert numbers[:2] == [0, 0] and numbers[-2:] == [width, 0]
    assert numbers[6:8] == pytest.approx([width / 2, height], abs=1)
    assert "dotted" in _boxes(page, "shape")[1].get("style")
    assert not [item for item in preview.as_dict()["limitations"] if item["kind"] == "shape"]


@pytest.mark.parametrize("script, tag", [
    ("lim from {n -> inf} n", "<munder>"), ("sum from {k=1} to n k", "<munderover>"), ("int from 0 to 1 x", "<msubsup>"),
])
def test_limits_stand_over_and_under_the_signs_hancom_sets_them_at(script, tag) -> None:
    pytest.importorskip("latex2mathml")
    assert tag in render_equation(script).html
