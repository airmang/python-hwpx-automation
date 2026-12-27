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


def _seat(shape, across: int, down: int) -> None:
    shape.set("textWrap", "IN_FRONT_OF_TEXT")
    position = shape.find(f"{_HP}pos")
    for name, value in (("vertRelTo", "PARA"), ("horzRelTo", "COLUMN"), ("vertAlign", "TOP"),
                        ("horzAlign", "LEFT"), ("horzOffset", str(across)), ("vertOffset", str(down))):
        position.set(name, value)


def _room(node) -> float:
    return sum(_mm(room, "width") for room in node.xpath(".//span[@class='hwpx-inline-room']"))


def test_equations_of_a_repeated_heading_row_are_drawn_on_every_page() -> None:
    document = HwpxDocument.new()
    table = document.add_table(80, 1)
    heading = table.cell(0, 0).paragraphs[0]
    heading.add_run("값 ")
    _equation(heading, "x = 1", height=900)
    table.element.set("repeatHeader", "1")
    table.cell(0, 0).element.set("header", "1")
    for row in range(1, 80):
        table.cell(row, 0).paragraphs[0].add_run(f"{row}")

    preview = render_layout_preview(document.to_bytes())

    assert len(preview.page_fragments) > 1
    places = []
    for fragment in preview.page_fragments:
        page = html.fromstring(fragment)
        assert page.get("data-layout-mode") == "positioned"
        box, = _boxes(page, "equation")
        row = page.xpath(".//div[@class='hwpx-engine-table']")[0]
        places.append((_mm(box, "left") - _mm(row, "left"), _mm(box, "top") - _mm(row, "top")))
    assert all(place == pytest.approx(places[0], abs=0.01) for place in places)


def test_an_equation_in_a_table_set_as_a_character_keeps_room_in_its_cell_alone() -> None:
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("앞 ")
    table = document.add_table(1, 1, width=9000)
    table.element.find(f"{_HP}pos").set("treatAsChar", "1")
    holder = table.element.getparent()
    holder.getparent().getparent().remove(holder.getparent())
    paragraph.element.append(holder)
    inner = table.cell(0, 0).paragraphs[0]
    inner.add_run("값 ")
    _equation(inner, "x", height=900)
    paragraph.add_run(" 뒤")

    page = _page(document)

    assert len(page.xpath(".//span[@class='hwpx-inline-room']")) == 1
    assert page.xpath(".//div[@class='hwpx-engine-cell']//span[@class='hwpx-inline-room']")


def test_text_after_an_equation_keeps_its_room_in_the_part_of_a_cell_on_the_next_page() -> None:
    document = HwpxDocument.new()
    first = document.add_table(1, 1).cell(0, 0).paragraphs[0]
    first.add_run("가나다라마바사 아자차카타파하 " * 200)
    _equation(first, "x = 1", height=900)
    first.add_run("이다.")

    preview = render_layout_preview(document.to_bytes())

    assert len(preview.page_fragments) == 2
    line = html.fromstring(preview.page_fragments[1]).xpath(".//span[@class='hwpx-inline-room']/..")
    assert len(line) == 1 and line[0].text_content().endswith("이다.")
    assert "".join(line[0].xpath("./span[@class='hwpx-inline-room']/following-sibling::*//text()")) == "이다."


def test_a_figure_in_a_column_of_unequal_width_stands_in_its_column() -> None:
    document = HwpxDocument.new()
    document.page.set_columns(2)
    columns, = document.sections[0].element.iter(f"{_HP}colPr")
    columns.set("sameSz", "0")
    for size in columns.findall(f"{_HP}colSz"):
        columns.remove(size)
    for width, gap in ((12000, 2268), (28252, 0)):
        columns.append(columns.makeelement(f"{_HP}colSz", {"width": str(width), "gap": str(gap)}))
    for number in range(60):
        holder = document.add_paragraph(f"{number}")
    _seat(document.shapes.add_rectangle(1000, 800, paragraph=holder, treat_as_char=False).element, 3000, 500)
    layout = experimental.estimate_layout(document.to_bytes())
    line, page = layout.paragraphs[-1].lines[0], layout.pages[0]
    assert line.position.column == 1 and page.column_areas[0].gap is None

    box, = _boxes(_page(document), "shape")

    left = page.body[0] + page.column_areas[0].widths[0] + page.column_areas[0].gaps[0]
    assert _mm(box, "left") == pytest.approx((left + 3000) / MM, abs=0.01)
    assert _mm(box, "top") == pytest.approx((line.top + 500) / MM, abs=0.01)


@pytest.mark.parametrize("saved", [True, False])
def test_equations_with_other_feet_share_the_foot_of_a_line_that_holds_them(saved) -> None:
    """Hancom saves a line tall enough for both; where the line is only as tall as each, they stay in it."""
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("앞 ")
    _equation(paragraph, "x^2", height=1200, baseline=88)
    _equation(paragraph, "x_2", height=1200, baseline=70)
    if saved:
        lines = paragraph.element.makeelement(f"{_HP}linesegarray", {})
        lines.append(lines.makeelement(f"{_HP}lineseg", {
            "textpos": "0", "vertpos": "0", "vertsize": "1416", "textheight": "1416", "baseline": "1056",
            "spacing": "600", "horzpos": "0", "horzsize": "42520", "flags": "393216",
        }))
        paragraph.element.append(lines)
    line = experimental.estimate_layout(document.to_bytes()).paragraphs[-1].lines[0]

    raised, lowered = _boxes(_page(document), "equation")

    feet = [_mm(box, "top") + _mm(box, "height") * part for box, part in ((raised, 0.88), (lowered, 0.70))]
    assert line.height == (1416 if saved else 1200)
    assert (feet[0] == pytest.approx(feet[1], abs=0.02)) is saved
    assert (raised.get("data-approx") is None) is saved
    for box in (raised, lowered):
        assert line.top / MM - 0.01 <= _mm(box, "top")
        assert _mm(box, "top") + _mm(box, "height") <= (line.top + line.height) / MM + 0.02


def test_a_fraction_beside_a_drawing_stays_off_the_next_line_and_the_next_row() -> None:
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("앞 ")
    table = document.add_table(2, 1)
    for holder in (paragraph, table.cell(0, 0).paragraphs[0]):
        document.shapes.add_rectangle(2600, 2600, paragraph=holder, treat_as_char=True)
        _equation(holder, "1 over 2", height=2600, baseline=65)
        holder.add_run(" 뒤")
    table.cell(1, 0).paragraphs[0].add_run("아래")

    page = _page(document)  # drawn over nothing: checked for every preview (preview_text_cover)

    boxes = _boxes(page, "equation")
    row, = page.xpath(".//div[@data-engine-row='1']")
    grid, = page.xpath(".//div[@class='hwpx-engine-table']")
    assert len(boxes) == 2
    assert _mm(boxes[1], "top") + _mm(boxes[1], "height") <= _mm(grid, "top") + _mm(row, "top") + 0.02


def test_an_equation_keeps_the_room_of_its_outer_margins_too() -> None:
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("앞")
    _equation(paragraph, "x", height=900)
    margin = paragraph.element.find(f".//{_HP}equation/{_HP}outMargin")
    margin.set("left", "300")
    margin.set("right", "700")
    paragraph.add_run("뒤")

    assert _room(_page(document)) == pytest.approx(4000 / MM, abs=0.01)


def test_tables_with_equations_keep_their_own_numbers() -> None:
    document = HwpxDocument.new()
    for _ in range(2):
        cell = document.add_table(1, 1).cell(0, 0)
        cell.paragraphs[0].add_run("하나")
        _equation(cell.add_paragraph("값 "), "x", height=900)
    layout = experimental.estimate_layout(document.to_bytes())

    tables = _page(document).xpath(".//div[@class='hwpx-engine-table']")

    assert [table.get("data-engine-table") for table in tables] == [str(table.table) for table in layout.tables]


@pytest.mark.parametrize("tag, name", [("equation", "baseUnit"), ("equation", "baseLine"), ("seg", "x2")])
def test_a_number_past_any_size_does_not_stop_the_preview(tag, name) -> None:
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("앞 ")
    _equation(paragraph, "1 over 2", height=2600)
    _equation(paragraph, "x", height=900)
    document.shapes.add_curve([(0, 0), (20, 10), (40, 0)], paragraph=document.add_paragraph(""), treat_as_char=True)
    for node in document.sections[0].element.iter(f"{_HP}{tag}"):
        node.set(name, "9" * 400)

    assert _boxes(_page(document), "equation")
