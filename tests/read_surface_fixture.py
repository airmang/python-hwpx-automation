# SPDX-License-Identifier: Apache-2.0
"""A synthetic document with one chosen text in every place a document can hold text.

Used by the read-surface tests: the scope test (#245) puts a unique ASCII marker in every place
and checks that a read tool either returns it or says the place was not read; the masking test
(#248) puts a different made-up phone number in every place and checks where raw numbers come
back. Nothing here comes from a real document.
"""
from __future__ import annotations

import warnings
from pathlib import Path

from hwpx.document import HwpxDocument
from hwpx.oxml.namespaces import HP
from lxml import etree

#: Place key -> the place name read tools use for it (core ``doc.text.iter_paragraphs()`` ``where``,
#: or ``document_info``/``preview_text``). Tracked insertions and deletions sit in body paragraphs.
PLACES = {
    "body": "body",
    "inserted": "body",
    "deleted": "body",
    "second_section": "body",
    "cell_a": "cell",
    "cell_b": "cell",
    "merged": "cell",
    "nested_a": "cell",
    "nested_b": "cell",
    "caption": "caption",
    "header": "header",
    "footer": "footer",
    "footnote": "footnote",
    "endnote": "endnote",
    "text_box": "text_box",
    "memo": "memo",
    "hidden_comment": "hidden_comment",
}

#: The seventeen markers of the scope test, one per place key (unique ASCII words).
MARKERS = {
    "body": "BODYONE",
    "inserted": "TRKINS",
    "deleted": "DELME",
    "second_section": "SECTWO",
    "cell_a": "CELLA",
    "cell_b": "CELLB",
    "merged": "MERGED",
    "nested_a": "NESTA",
    "nested_b": "NESTB",
    "caption": "CAPTXT",
    "header": "HEADTXT",
    "footer": "FOOTTXT",
    "footnote": "FNOTETXT",
    "endnote": "ENOTETXT",
    "text_box": "BOXTXT",
    "memo": "MEMOTXT",
    "hidden_comment": "HIDDENTXT",
}


def add_hidden_comment(paragraph, text: str) -> None:
    """숨은 설명(``hp:hiddenComment``)을 문단에 손으로 단다 (core 에 만드는 API 가 없다)."""

    run = paragraph.element.find(f"{HP}run")
    ctrl = etree.SubElement(run, f"{HP}ctrl")
    hidden = etree.SubElement(ctrl, f"{HP}hiddenComment")
    sub_list = etree.SubElement(
        hidden,
        f"{HP}subList",
        {
            "id": "",
            "textDirection": "HORIZONTAL",
            "lineWrap": "BREAK",
            "vertAlign": "TOP",
            "linkListIDRef": "0",
            "linkListNextIDRef": "0",
            "textWidth": "0",
            "textHeight": "0",
            "hasTextRef": "0",
            "hasNumRef": "0",
        },
    )
    inner = etree.SubElement(
        sub_list,
        f"{HP}p",
        {"id": "0", "paraPrIDRef": "0", "styleIDRef": "0", "pageBreak": "0", "columnBreak": "0", "merged": "0"},
    )
    inner_run = etree.SubElement(inner, f"{HP}run", {"charPrIDRef": "0"})
    etree.SubElement(inner_run, f"{HP}t").text = text


def build_document(path: Path, texts: dict[str, str], *, document_info: str | None = None, preview_text: str | None = None) -> Path:
    """Write a document holding ``texts[key]`` in the place of every key of :data:`PLACES`.

    The table is 3 x 3 with its first two columns of the first row merged (``merged``), two body
    cells (``cell_a``, ``cell_b``) and a 2 x 1 table inside a cell (``nested_a``, ``nested_b``).
    """

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        doc = HwpxDocument.new()
        body = doc.add_paragraph(f"{texts['body']} keep {texts['deleted']} tail")
        table = doc.add_table(3, 3)
        table.set_cell_text(0, 0, texts["merged"])
        table.set_cell_text(1, 0, texts["cell_a"])
        table.set_cell_text(1, 1, texts["cell_b"])
        table.set_cell_text(2, 0, "10")
        table.set_cell_text(2, 1, "20")
        table.merge_cells("A1:B1")
        inner = table.cell(2, 2).add_table(2, 1)
        inner.set_cell_text(0, 0, texts["nested_a"])
        inner.set_cell_text(1, 0, texts["nested_b"])
        table.set_caption(texts["caption"])
        doc.page.set_header(text=texts["header"])
        doc.page.set_footer(text=texts["footer"])
        doc.notes.add_footnote(texts["footnote"], paragraph=body)
        doc.notes.add_endnote(texts["endnote"], paragraph=body)
        doc.shapes.add_rectangle().set_draw_text(texts["text_box"])
        tracked = doc.add_paragraph("tracked base ")
        doc.tracking.insert(tracked, texts["inserted"])
        doc.tracking.delete(body, match=texts["deleted"])
        doc.notes.add_memo(texts["memo"], paragraph=tracked)
        holder = doc.add_paragraph("hidden holder")
        add_hidden_comment(holder, texts["hidden_comment"])
        holder.section.mark_dirty()
        section = doc.add_section()
        doc.add_paragraph(texts["second_section"], section=section)
        if document_info is not None:
            doc.parts.set_document_metadata(title=document_info)
        if preview_text is not None:
            doc.package.write("Preview/PrvText.txt", preview_text.encode("utf-8"))
        doc.save(path)
        doc.close()
    return path
