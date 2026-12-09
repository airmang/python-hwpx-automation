"""Pages drawn the way Hancom lays them out, for documents school tools make (exam papers, home letters).

- A table set as a character that the engine gives no origin (it is wider than its line, so Hancom
  shrinks the line's spaces to fit it) stands on the line the engine sets it on: its rows at the line's
  top and left edge. The page is drawn at the engine's coordinates instead of flowing, so the text after
  it stays in the column and on the page the engine sets it in: a two-column exam paper does not stack
  every question in its first column and spill past the page's foot.
- A picture in what is drawn the approximate way (a header drawn whole) shows its own image.
- Each run is drawn in its own Hangul and Latin faces (``hh:charPr/hh:fontRef``), then fonts of the
  same kind; a face name cannot break out of the style it stands in.

All documents are made in the tests; every test also runs the checks of ``preview_text_cover``.
"""

import re
from base64 import b64decode
from xml.etree import ElementTree as ET

import pytest
from hwpx import HwpxDocument, experimental
from lxml import html
from preview_text_cover import every_engine_preview_shows_the_text  # noqa: F401

from hwpx_automation.preview import layout_preview, render_layout_preview

pytestmark = pytest.mark.skipif(
    "AreaPlacement" not in getattr(experimental, "__all__", ()), reason="needs the core area placement API",
)

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
MM = 7200 / 25.4
PIXEL = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/qFUAAAAASUVORK5CYII=")
SEATED = ("table", "table set as a character stands on its engine line: its place in the line is derived")
UNMEASURED = ("table", "inline table origin not measured")


def _mm(element, name: str) -> float:
    found = re.search(rf"(?:^|;)\s*{re.escape(name)}:\s*(-?[\d.]+)mm", element.get("style") or "")
    assert found, f"{name} missing in {element.get('style')}"
    return float(found.group(1))


def _limitations(preview) -> dict[tuple[str, str], int]:
    return {(item["kind"], item["reason"]): item["count"] for item in preview.as_dict()["limitations"]}


def _exam_paper(questions: int = 70) -> bytes:
    """A two-column paper whose first paragraph holds the title table and the notice box, each set as a
    character and as wide as the column and a little more (as the school exam forms are), then questions."""
    document = HwpxDocument.new()
    document.page.set_columns(2, same_gap=1400)
    column = experimental.estimate_layout(document.to_bytes()).pages[0].column_areas[0].widths[0]
    first = document.paragraphs[0]
    title = first.add_table(2, 3, width=column + 2, treat_as_char=True)
    title.cell(0, 0).text = "2026학년도 1학기 정기시험"
    title.cell(0, 1).text = "정보"
    notice = first.add_table(1, 1, width=column + 2, treat_as_char=True)
    notice.cell(0, 0).text = "유의 사항이 들어가는 자리"
    for number in range(1, questions + 1):
        document.add_paragraph(f"{number}. 다음 설명으로 옳은 것은? " + "보기 " * 6)
    return document.to_bytes()


def test_tables_wider_than_their_line_stand_on_the_engine_lines_that_hold_them() -> None:
    payload = _exam_paper()
    layout = experimental.estimate_layout(payload)
    assert all(UNMEASURED[1] in table.unavailable for table in layout.tables)  # what this test is about
    preview = render_layout_preview(payload)
    limitations = _limitations(preview)
    assert limitations.get(SEATED) == 2
    assert UNMEASURED not in limitations
    first = html.fromstring(preview.page_fragments[0])
    assert "hwpx-engine-flow-page" not in first.get("class")
    tables = first.xpath('.//div[contains(@class, "hwpx-engine-table")]')
    assert len(tables) == 2
    lines = layout.paragraphs[0].lines
    for table, line in zip(tables, lines):
        assert _mm(table, "top") == pytest.approx(line.top / MM, abs=0.02)
        assert _mm(table, "top") + _mm(table, "height") <= (line.top + line.height) / MM + 0.02
        assert _mm(table, "left") == pytest.approx(layout.pages[0].body[0] / MM, abs=0.02)


def test_the_questions_after_them_keep_the_engine_columns_and_never_pass_the_foot() -> None:
    payload = _exam_paper()
    layout = experimental.estimate_layout(payload)
    page = layout.pages[0]
    foot = (page.body[1] + page.body[3]) / MM
    first = html.fromstring(render_layout_preview(payload).page_fragments[0])
    drawn = first.xpath('.//div[contains(@class, "hwpx-engine-line")]')
    by_place = {(int(line.get("data-column")), round(_mm(line, "top"), 2)) for line in drawn}
    engine = [line for placed in layout.paragraphs for line in placed.lines if line.position.page == 0 and line.text]
    assert {line.position.column for line in engine} == {0, 1}  # the questions run on into the second column
    for line in engine:
        assert (line.position.column, round(line.top / MM, 2)) in by_place
    assert all(_mm(line, "top") <= foot for line in drawn)
    assert not first.xpath('.//*[contains(@class, "hwpx-engine-column-area")]')  # not stacked as flow


def test_inline_places_count_controls_and_tabs_eight_and_characters_one() -> None:
    document = HwpxDocument.new()
    paragraph = document.add_paragraph("가나\t다")  # the section's first paragraph: its definitions come first
    table = paragraph.add_table(1, 1, treat_as_char=True)
    places = layout_preview._inline_places(paragraph.element)
    assert places[table.element] == 8 + 8 + 2 + 8 + 1  # secPr, the column control, 가나, the tab, 다


def test_a_picture_in_a_header_drawn_whole_shows_its_image() -> None:
    document = HwpxDocument.new()
    header = document.page.set_header(text="학교 이름")
    header.paragraphs[0].add_picture(
        document.media.add_image(PIXEL, "png"), width=6000, height=3000, treat_as_char=False,
        text_wrap="IN_FRONT_OF_TEXT",
    )
    document.add_paragraph("본문")
    preview = render_layout_preview(document.to_bytes())
    assert "⟦그림" not in preview.html
    image = html.fromstring(preview.page_fragments[0]).xpath('.//img[contains(@class, "hwpx-inline-picture")]')
    assert len(image) == 1
    assert image[0].get("src").startswith("data:image/png;base64,")
    assert _mm(image[0], "width") == pytest.approx(6000 / MM, abs=0.02)
    assert "position: absolute" in image[0].get("style")


def test_a_picture_without_its_bytes_keeps_its_marker() -> None:
    element = ET.fromstring(
        f'<hp:pic xmlns:hp="{HP[1:-1]}" xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core">'
        '<hc:img binaryItemIDRef="gone"/><hp:sz width="100" height="100"/></hp:pic>'
    )
    drawn = layout_preview._render_inline_object(element, layout_preview._ObjectCounter())
    assert "⟦그림 1⟧" in drawn


def _with_faces(hangul: str, latin: str) -> bytes:
    """A document whose every Hangul font is *hangul* and every Latin font *latin*."""
    document = HwpxDocument.new()
    document.add_paragraph("바탕 글자 Serif")
    opened = HwpxDocument.open(document.to_bytes())
    header = opened.package.get_part("Contents/header.xml").decode("utf-8")

    def faces(match: re.Match[str]) -> str:
        face = {"HANGUL": hangul, "LATIN": latin}.get(match.group(1))
        return match.group(0) if face is None else re.sub(r'face="[^"]*"', f'face="{face}"', match.group(0))

    header = re.sub(r'<hh:fontface lang="([A-Z]+)".*?</hh:fontface>', faces, header, flags=re.DOTALL)
    opened.package.set_part("Contents/header.xml", header.encode("utf-8"))
    return opened.to_bytes()


def test_runs_are_drawn_in_their_own_faces_then_fonts_of_the_same_kind() -> None:
    preview = render_layout_preview(_with_faces("함초롬바탕", "Times New Roman"))
    spans = html.fromstring(preview.page_fragments[0]).xpath('.//span[contains(@style, "font-family")]')
    assert spans
    family = re.search(r"font-family: ([^;]*)", spans[0].get("style")).group(1)
    assert family.startswith("'함초롬바탕', 'Times New Roman', ")
    assert family.endswith("serif") and "sans-serif" not in family


def test_a_face_name_cannot_leave_its_style() -> None:
    family = layout_preview._font_family("x'; background: url(//evil)\"><script>", None)
    assert family is not None
    assert "url(" not in family and "<" not in family and '"' not in family and ";" not in family
    assert family.startswith("'x background urlevilscript', ")
    assert layout_preview._font_family(None, None) is None


@pytest.mark.parametrize(
    ("kind", "style"), [("DOUBLE_SLIM", "double"), ("DASH", "dashed"), ("DOT", "dotted"), ("SOLID", "solid")],
)
def test_a_border_side_is_drawn_in_its_line_kind(kind: str, style: str) -> None:
    node = ET.fromstring(
        f'<hh:borderFill xmlns:hh="{HH[1:-1]}" id="9">'
        f'<hh:leftBorder type="{kind}" width="0.5 mm" color="#000000"/></hh:borderFill>'
    )
    left = layout_preview._parse_border_fill(node)["sides"]["left"]
    assert left.split()[1] == style
    if style == "double":  # wide enough for a browser to draw both lines
        assert float(left.split()[0][:-2]) >= 0.8


def test_a_centred_table_wider_than_its_line_starts_at_the_line_left_edge_after_its_margin() -> None:
    """Hancom's PDF of a minutes form: the title table (with 1 mm outer margins, wider than the body with
    them) in a centred paragraph starts 1 mm right of the body's left edge, not centred across the line."""
    document = HwpxDocument.new()
    column = experimental.estimate_layout(document.to_bytes()).pages[0].column_areas[0].widths[0]
    document.add_paragraph("머리 글")
    paragraph = document.add_paragraph("")
    paragraph.alignment = "CENTER"
    table = paragraph.add_table(1, 1, width=column - 100, treat_as_char=True)
    table.cell(0, 0).text = "회의록"
    margin = table.element.find(f"{HP}outMargin")
    for side in ("left", "right", "top", "bottom"):
        margin.set(side, "283")
    document.add_paragraph("다음 글")
    payload = document.to_bytes()
    layout = experimental.estimate_layout(payload)
    assert layout.tables[0].rows[0].x is None and layout.tables[0].rows[0].top is not None
    preview = render_layout_preview(payload)
    first = html.fromstring(preview.page_fragments[0])
    assert "hwpx-engine-flow-page" not in first.get("class")
    drawn = first.xpath('.//div[contains(@class, "hwpx-engine-table")]')[0]
    assert _mm(drawn, "left") == pytest.approx((layout.pages[0].body[0] + 283) / MM, abs=0.02)
    assert _mm(drawn, "top") == pytest.approx(layout.tables[0].rows[0].top / MM, abs=0.02)


def _numbered_title_table() -> bytes:
    """A one-column page whose first paragraph holds the section's definition, a page number and a title
    table set as a character a little wider than the line (as the school minutes form is), then text."""
    document = HwpxDocument.new()
    column = experimental.estimate_layout(document.to_bytes()).pages[0].column_areas[0].widths[0]
    first = document.paragraphs[0]
    title = first.add_table(2, 2, width=column + 2, treat_as_char=True)
    title.cell(0, 0).text = "2026학년도 학년협의회"
    run = first.element.find(f"{HP}run")
    control = ET.SubElement(run, f"{HP}ctrl")
    ET.SubElement(control, f"{HP}pageNum", {"pos": "BOTTOM_CENTER", "formatType": "DIGIT", "sideChar": "-"})
    for number in range(1, 6):
        document.add_paragraph(f"{number}. 협의 내용이 들어가는 자리")
    return document.to_bytes()


def test_a_title_table_after_the_section_and_a_page_number_stands_below_their_empty_line() -> None:
    payload = _numbered_title_table()
    layout = experimental.estimate_layout(payload)
    lines = layout.paragraphs[0].lines
    if len(lines) != 2 or lines[0].text is not None:
        pytest.skip("needs the core rule that puts the controls before the table on a line of their own")
    preview = render_layout_preview(payload)
    first = html.fromstring(preview.page_fragments[0])
    assert "hwpx-engine-flow-page" not in first.get("class")
    (table,) = first.xpath('.//div[contains(@class, "hwpx-engine-table")]')
    assert _mm(table, "top") >= lines[1].top / MM - 0.02
