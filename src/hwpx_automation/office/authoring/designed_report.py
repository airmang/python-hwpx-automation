# SPDX-License-Identifier: Apache-2.0
"""Editable report compositions on top of python-hwpx's public authoring API.

Layout choices belong to automation. This module never changes the engine,
opens a donor document, edits raw XML or turns the document into an image.
Lengths in the design are millimetres; public HWPUNIT arguments are converted
at the boundary. Hancom still lays out the final document when it is opened.
"""
from __future__ import annotations

from decimal import Decimal
import math
from typing import Any, Mapping

from hwpx.document import HwpxDocument
from hwpx.objects import CellMargins, LineSpacing, LineSpacingType

from ...upstream import date_new_document, request_seed
from .report_design import (
    BAR_LABEL_MM, REPORT_WIDTH_MM, STEPS_GAP_MM, STEPS_MAX_HEIGHT_MM, STEPS_TOO_LONG,
    IMAGE_CAPTION_PT, IMAGE_GAP_MM, DesignOptions, answer_shares, bar_scale_maximum, estimate_lines as _lines, get_font_pack, get_palette,
    image_grid_geometry, image_grid_items, load_design_image, matrix_from_block, matrix_geometry,
    matrix_too_long, steps_geometry, table_cell_text, table_column_widths, table_row_heights,
    table_row_too_tall, value_difference,
)

__all__ = ["create_designed_report"]

#: A table up to this height moves to the next page whole. A taller one breaks between its rows:
#: kept whole it could leave a third of the page or more blank above it.
KEEP_WHOLE_MM = 80.0


def _mm(value: float) -> int:
    return round(value * 7200 / 25.4)


def _number(value: Any) -> str:
    number = Decimal(str(value))
    return f"{number:,.0f}" if number == number.to_integral_value() else f"{number:,f}".rstrip("0").rstrip(".")


class _Report:
    WIDTH = REPORT_WIDTH_MM

    def __init__(self, plan: Mapping[str, Any], design: DesignOptions):
        self.plan = plan
        self.design = design
        self.colors = get_palette(design.palette)
        self.fonts = get_font_pack(design.font_pack)
        self.brief = design.layout == "brief"
        self.doc = HwpxDocument.new(seed=request_seed(plan), inherit_style=False)
        date_new_document(self.doc)
        self.doc.page.setup(
            paper_size="A4", margin_left_mm=20, margin_right_mm=20,
            margin_top_mm=17, margin_bottom_mm=18,
            header_margin_mm=7, footer_margin_mm=8,
        )
        self._char_cache: dict[tuple, str] = {}
        self._para_cache: dict[tuple, str] = {}
        self._fill_cache: dict[tuple, str] = {}
        self._pending_break = False
        self._section = 0
        self._page = 1
        self._gap = 0.0  # a gap below a block, written only when something follows it

    def char(self, *, size=11.0, role="body", color=None, bold=False):
        font = getattr(self.fonts, role)
        color = color or self.colors.text
        key = (font, size, color, bold)
        if key not in self._char_cache:
            self._char_cache[key] = self.doc.styles.ensure_run(
                font=font, size=size, color=color, bold=bold,
            )
        return self._char_cache[key]

    def para(self, *, leading: float | None = 17.0, after: float = 0, before: float = 0, align="LEFT", keep=False,
             left_mm: float = 0, hanging_mm: float = 0, words=False):
        # leading=None: a paragraph that carries a table or drawing object. Hancom
        # does not grow a FIXED line around an inline object, so the next text
        # would be drawn over it; a PERCENT line takes the object's height.
        key = (leading, after, before, align, keep, left_mm, hanging_mm, words)
        spacing = (LineSpacing(LineSpacingType.PERCENT, 100) if leading is None
                   else LineSpacing(LineSpacingType.FIXED, round(leading * 100)))
        if key not in self._para_cache:
            self._para_cache[key] = self.doc.styles.ensure_paragraph_format(
                alignment=align,
                margins={"left": _mm(left_mm), "right": 0, "intent": -_mm(hanging_mm),
                         "prev": round(before * 100), "next": round(after * 100)},
                heading={"type": "NONE", "idRef": "0", "level": "0"},
                line_spacing=spacing,
                break_setting={"keep_with_next": keep, "keep_lines": keep,
                               "widow_orphan": True, "break_latin_word": "KEEP_WORD",
                               # Hancom breaks a line between any two Korean letters under
                               # KEEP_WORD and only between words under BREAK_WORD. Body text keeps
                               # its words whole; a narrow cell uses all of its width.
                               "break_non_latin_word": "BREAK_WORD" if words else "KEEP_WORD"},
            )
        return self._para_cache[key]

    def text(self, value, *, parent=None, first=False, size=11.0, role="body",
             color=None, bold=False, leading=None, after: float = 0, before: float = 0,
             align="LEFT", keep=False, left_mm: float = 0, hanging_mm: float = 0, host=False):
        parent = self.doc if parent is None else parent
        if parent is self.doc:
            self.flush_gap()
        cid = self.char(size=size, role=role, color=color, bold=bold)
        pid = self.para(leading=None if host else leading or size * 1.55, after=after, before=before,
                        align=align, keep=keep, left_mm=left_mm, hanging_mm=hanging_mm,
                        words=parent is self.doc)
        if first:
            p = parent.paragraphs[0]
            p.clear_text()
            p.para_pr_id_ref = pid
            p.style_id_ref = "0"
            for run in p.runs:
                run.char_pr_id_ref = cid
        else:
            p = parent.add_paragraph("", para_pr_id_ref=pid, char_pr_id_ref=cid)
        p.add_run(str(value), char_pr_id_ref=cid, expand_special_characters=True)
        if parent is self.doc and self._pending_break:
            p.page_break = True
            self._pending_break = False
        return p

    def break_paragraph(self):
        """An empty body paragraph that carries the pending page break."""
        assert self._pending_break
        self.text("", size=1, leading=1)

    def space(self, mm):
        """Leave *mm* below the block. A gap that nothing follows on the page is dropped:
        on a full page it alone would run over and leave an empty page."""
        self._gap += mm

    def flush_gap(self):
        mm, self._gap = self._gap, 0.0
        if mm and not self._pending_break:
            self.text("", size=1, leading=mm * 72 / 25.4)

    def fill(self, color=None, *, bottom=False, top=False, left=False, grid=False):
        key = (color, bottom, top, left, grid)
        if key not in self._fill_cache:
            sides: dict[str, Any] = {side: None for side in ("left", "right", "top", "bottom")}
            if grid:
                sides = {side: {"type": "SOLID", "width_mm": 0.1, "color": self.colors.line}
                         for side in sides}
            if bottom:
                sides["bottom"] = {"type": "SOLID", "width_mm": 0.12, "color": self.colors.line}
            if top:
                sides["top"] = {"type": "SOLID", "width_mm": 0.3, "color": self.colors.primary}
            if left:
                sides["left"] = {"type": "SOLID", "width_mm": 0.7, "color": self.colors.accent}
            self._fill_cache[key] = self.doc.styles.ensure_border_fill(sides=sides, fill_color=color)
        return self._fill_cache[key]

    def rule(self, *, color=None, weight=0.25, after_mm=2):
        p = self.text("", size=1, host=True)
        shape = self.doc.shapes.add_line(end_x=_mm(self.WIDTH), end_y=0, paragraph=p,
                                         line_color=color or self.colors.primary,
                                         line_width_mm=weight)
        shape.set_out_margins(left=0, right=0, top=0, bottom=0)
        shape.numbering_type = "NONE"
        if after_mm:
            self.space(after_mm)

    def grid(self, widths, heights, *, repeat=False, flow=False, keep=False):
        """A table. *keep* holds it on the page of the note below it. *flow* lets a table taller
        than ``KEEP_WHOLE_MM`` break between rows, so it does not leave most of a page blank."""
        flow = flow and sum(heights) > KEEP_WHOLE_MM
        p = self.text("", size=1, host=True, keep=keep and not flow)
        table = p.add_table(
            len(heights), len(widths), width=_mm(sum(widths)), height=_mm(sum(heights)),
            border_fill_id_ref=self.fill(), char_pr_id_ref=self.char(size=1, role="table"),
            in_margins=CellMargins(0, 0, 0, 0), treat_as_char=not flow, page_split="CELL",
        )
        table.set_column_widths(widths)
        table.set_row_heights([_mm(height) for height in heights])
        table.set_out_margins(left=0, right=0, top=0, bottom=0)
        if repeat:
            table.set_header_rows(1, repeat=True)
        return table

    def cell(self, cell, value, *, size=9.7, role="table", bold=False, color=None,
             fill=None, bottom=False, top=False, left=False, padding=(2, 2, 1.6, 1.6),
             align="LEFT", grid=False):
        for p in tuple(cell.paragraphs)[1:]:
            p.remove()
        cell.set_margins(left=_mm(padding[0]), right=_mm(padding[1]),
                         top=_mm(padding[2]), bottom=_mm(padding[3]))
        cell.vertical_alignment = "CENTER"
        cell.border_fill_id_ref = self.fill(fill, bottom=bottom, top=top, left=left, grid=grid)
        return self.text(value, parent=cell, first=True, size=size, role=role, bold=bold,
                         color=color, align=align, leading=size * 1.4)

    def header(self):
        meta = self.plan.get("metadata", {})
        left = str(meta.get("document_type", "검토자료"))
        right = "  ·  ".join(str(meta[k]) for k in ("date", "organization") if meta.get(k))
        self.text(left, size=8.3, role="caption", color=self.colors.primary, bold=True,
                  leading=11, after=3)
        self.text(self.plan["title"], size=22 if self.brief else 21,
                  role="title", color=self.colors.primary, bold=True,
                  leading=29, align="LEFT" if self.brief else "CENTER", after=6)
        if self.plan.get("subtitle"):
            self.text(self.plan["subtitle"], size=10, role="body", leading=15,
                      color=self.colors.muted, align="LEFT" if self.brief else "CENTER", after=4)
        if right:
            self.text(right, size=8.2, role="caption", color=self.colors.muted,
                      leading=12, align="RIGHT", after=4)
        self.rule(weight=0.5 if self.brief else 0.3, after_mm=4)

    def footer(self):
        footer = self.doc.page.set_page_number(target="footer", alignment="CENTER",
                                                control=False, prefix="— ", suffix=" —")
        for p in footer.paragraphs:
            p.para_pr_id_ref = self.para(leading=11, align="CENTER")
            for run in p.runs:
                run.char_pr_id_ref = self.char(size=8, role="caption", color=self.colors.muted)
        # The running head is deliberately small; body titles carry the hierarchy.
        head = self.doc.page.set_header(text=str(self.plan["title"]).replace("\n", " "))
        for p in head.paragraphs:
            p.para_pr_id_ref = self.para(leading=10, align="RIGHT")
            for run in p.runs:
                run.char_pr_id_ref = self.char(size=7.3, role="caption", color=self.colors.muted)

    def heading(self, block):
        level = int(block.get("level", 1))
        if level == 1:
            self._section += 1
            label = f"{self._section}.  {block['text']}"
        else:
            label = "□  " + block["text"]
        self.text(label, size=13 if level == 1 else 11.2, role="title", bold=True,
                  color=self.colors.primary, leading=19 if level == 1 else 17,
                  before=10 if level == 1 else 5, after=5, keep=True)

    def summary(self, block):
        title = str(block.get("title", "검토 요지" if self.brief else "추진 요지"))
        if self.brief:
            self.text(title, size=8.5, role="caption", bold=True, color=self.colors.accent,
                      leading=12, after=3, keep=True)
            self.text(block["text"], size=12.3, role="body", bold=True,
                      color=self.colors.primary, leading=19, after=5)
        else:
            height = 9 + _lines(block["text"], self.WIDTH - 12, 10.8) * 5.9
            table = self.grid([self.WIDTH], [height])
            cell = table.cell(0, 0)
            self.cell(cell, title, size=9, bold=True, color=self.colors.primary,
                      fill=self.colors.surface, left=True, padding=(4, 4, 2.5, 2.5))
            self.text(block["text"], parent=cell, size=10.8, role="body", leading=17, before=3)
        self.space(2)

    def metrics(self, block):
        items = block["items"]
        width = self.WIDTH / len(items)
        height = max(20, max(
            4 + _lines(str(item["label"]), width - 5, 8.5) * 4.2
            + _lines(str(item["value"]) + " " + str(item.get("unit", "")), width - 5, 17) * 8.5
            + (_lines(str(item["note"]), width - 5, 8) * 3.9 if item.get("note") else 0)
            for item in items
        ))
        table = self.grid([width] * len(items), [height])
        for index, item in enumerate(items):
            cell = table.cell(0, index)
            self.cell(cell, item["label"], size=8.5, color=self.colors.muted,
                      bottom=True, padding=(2, 2, 2, 2))
            self.text(str(item["value"]) + (" " + str(item.get("unit", ""))).rstrip(),
                      parent=cell, size=17, role="numbers", color=self.colors.primary,
                      bold=True, leading=24)
            if item.get("note"):
                self.text(item["note"], parent=cell, size=8, role="caption",
                          color=self.colors.muted, leading=11)
        self.space(2)

    def table(self, block):
        header, rows = block["header"], block["rows"]
        widths = table_column_widths(header, block.get("widths_mm"), rows)
        too_tall = table_row_too_tall(block)
        if too_tall is not None:
            raise ValueError(too_tall)
        heights = table_row_heights(header, rows, widths)
        table = self.grid(widths, heights, repeat=True, flow=True)
        for i, label in enumerate(header):
            self.cell(table.cell(0, i), label, size=9.3, bold=True,
                      color=self.colors.primary, fill=self.colors.surface,
                      top=True, bottom=True)
        for r, row in enumerate(rows, 1):
            for c, value in enumerate(row):
                numeric = isinstance(value, (float, int, Decimal)) and not isinstance(value, bool)
                self.cell(table.cell(r, c), table_cell_text(value),
                          size=9.5, bold=c == 0, bottom=True,
                          align="RIGHT" if numeric else "LEFT")
        self.space(2)

    def image_grid(self, block):
        """Photos with captions. Each row is one table Hancom keeps whole, and a photo shares its
        cell with its caption, so the two never part at a page end."""
        images, columns, requested = image_grid_items(block)
        loaded = [load_design_image(image["path"]) for image in images]
        captions = [image.get("caption", "") for image in images]
        columns = min(columns, len(images))
        cell_width, pictures, heights = image_grid_geometry(
            [size for _, _, size in loaded], captions, columns, requested)
        for row, start in enumerate(range(0, len(images), columns)):
            count = len(images[start:start + columns])
            widths: list[float] = []
            for index in range(count):
                if index:
                    widths.append(IMAGE_GAP_MM)
                widths.append(cell_width)
            table = self.grid(widths, [heights[row]])
            for index in range(count):
                if index:
                    self.cell(table.cell(0, index * 2 - 1), "", size=1, padding=(0, 0, 0, 0))
                data, kind, _ = loaded[start + index]
                width, height = pictures[start + index]
                cell = table.cell(0, index * 2)
                host = self.cell(cell, "", size=1, padding=(2, 2, 2, 2), align="CENTER")
                host.para_pr_id_ref = self.para(leading=None, align="CENTER")
                cell.vertical_alignment = "TOP"
                host.add_picture(self.doc.media.add_image(data, kind), width=_mm(width), height=_mm(height))
                if captions[start + index]:
                    self.text(captions[start + index], parent=cell, size=IMAGE_CAPTION_PT, role="caption",
                              color=self.colors.muted, align="CENTER", leading=12, before=3)
            self.space(2)

    image = image_grid

    def matrix(self, block):
        matrix = matrix_from_block(block)
        too_long = matrix_too_long(block)
        if too_long is not None:
            raise ValueError(too_long)
        if matrix.get("title"):
            self.text(matrix["title"], size=10.5, bold=True, color=self.colors.primary,
                      leading=15, after=3, keep=True)
        widths, heights, _ = matrix_geometry(matrix)
        x_axis, y_axis = matrix.get("x_axis"), matrix.get("y_axis")
        table = self.grid(widths, heights)
        top, left = (1 if x_axis else 0), (1 if y_axis else 0)
        if x_axis:
            if y_axis:
                self.cell(table.cell(0, 0), f"{y_axis['label']} ＼ {x_axis['label']}", size=8.3, role="caption",
                          color=self.colors.muted, fill=self.colors.surface, align="CENTER", grid=True)
            for index, value in enumerate(x_axis["values"]):
                label = value if y_axis else f"{x_axis['label']}: {value}"
                self.cell(table.cell(0, left + index), label, size=9.3, bold=True, color=self.colors.primary,
                          fill=self.colors.surface, align="CENTER", grid=True)
        if y_axis:
            for index, value in enumerate(y_axis["values"]):
                label = value if x_axis else f"{y_axis['label']}: {value}"
                self.cell(table.cell(top + index, 0), label, size=9.3, bold=True, color=self.colors.primary,
                          fill=self.colors.surface, align="CENTER", grid=True)
        for index, quadrant in enumerate(matrix["quadrants"]):
            cell = table.cell(top + index // 2, left + index % 2)
            self.cell(cell, quadrant["title"], size=10, bold=True, color=self.colors.primary,
                      padding=(3, 3, 2, 2), grid=True)
            cell.vertical_alignment = "TOP"
            for item in quadrant.get("items", ()):
                self.text("· " + item, parent=cell, size=9.5, leading=13.9, left_mm=3, hanging_mm=3)
        self.space(2)

    swot = matrix

    def steps(self, block):
        items = block["items"]
        gap = STEPS_GAP_MM
        # All text determines the height before shapes are drawn.
        width, height = steps_geometry(items)
        if height > STEPS_MAX_HEIGHT_MM:
            raise ValueError(STEPS_TOO_LONG)
        widths = []
        for index in range(len(items)):
            if index:
                widths.append(gap)
            widths.append(width)
        table = self.grid(widths, [height + 2])
        for index, item in enumerate(items):
            if index:
                self.cell(table.cell(0, index * 2 - 1), "→", size=9,
                          color=self.colors.muted, align="CENTER", padding=(0, 0, 0, 0))
            cell = table.cell(0, index * 2)
            self.cell(cell, "", size=1, padding=(0, 0, 0, 0))
            p = self.text("", parent=cell, first=True, size=1, host=True)
            shape = self.doc.shapes.add_rectangle(
                width=_mm(width - 0.5), height=_mm(height), paragraph=p,
                line_color=self.colors.line, line_width_mm=0.12,
                fill_color=self.colors.surface, treat_as_char=True,
            )
            shape.set_out_margins(left=0, right=0, top=0, bottom=0)
            shape.numbering_type = "NONE"
            draw = shape.set_draw_text("", editable=True, margin={k: _mm(3) for k in ("left", "right", "top", "bottom")},
                                       vertical_alignment="TOP")
            self.text(f"{index + 1:02d}", parent=draw, first=True, size=8, role="numbers",
                      color=self.colors.accent, bold=True, leading=11, after=2)
            self.text(item["label"], parent=draw, size=10, role="title", bold=True,
                      color=self.colors.primary, leading=14.5, after=3)
            self.text(item["detail"], parent=draw, size=9, role="body", leading=13.5)
        self.space(2)

    def gantt(self, block):
        rows = block["rows"]
        if block.get("title"):
            self.text(block["title"], size=9, role="caption", color=self.colors.muted, after=4, keep=True)
        label_width = 41.0
        width = (self.WIDTH - label_width) / 12
        heights = [6.5, 7.0] + [max(9.5, 3 + _lines(row["label"], label_width - 4, 8.8) * 4.7)
                                       for row in rows]
        table = self.grid([label_width] + [width] * 12, heights, keep=True)
        table.merge_cells(0, 0, 1, 0)
        self.cell(table.cell(0, 0), f"{block['year']}년 추진 과제", size=8.7, bold=True,
                  color=self.colors.primary, fill=self.colors.surface, top=True, bottom=True)
        for quarter in range(4):
            start = 1 + quarter * 3
            table.merge_cells(0, start, 0, start + 2)
            self.cell(table.cell(0, start), f"{quarter+1}분기", size=8, bold=True,
                      color=self.colors.primary, fill=self.colors.surface,
                      top=True, bottom=True, align="CENTER", padding=(0, 0, 1, 1))
        for month in range(1, 13):
            self.cell(table.cell(1, month), str(month), size=8, align="CENTER",
                      color=self.colors.muted, bottom=True, padding=(0, 0, 1, 1))
        for index, row in enumerate(rows, 2):
            self.cell(table.cell(index, 0), row["label"], size=8.8, bottom=True)
            for month in range(1, 13):
                active = row["start"] <= month <= row["end"]
                color = self.colors.series[int(row.get("group", 0))]
                value = "◆" if month in row.get("checkpoints", []) else ""
                rgb = tuple(int(color.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
                light = sum(rgb) > 510
                self.cell(table.cell(index, month), value, size=7.5, align="CENTER",
                          color=self.colors.text if light or not active else "#FFFFFF",
                          fill=color if active else None, grid=True, padding=(0, 0, 1, 1))
        self.text("■ 추진 기간    ◆ 검토·확정 시점",
                  size=7.5, role="caption", color=self.colors.muted, leading=11, before=4, after=3)

    def budget(self, block):
        items = block["items"]
        spent_mode = any("spent" in item for item in items)
        if spent_mode and not all("spent" in item for item in items):
            raise ValueError("budget.spent must be present on every item or on none")
        if block.get("title"):
            self.text(block["title"], size=9.5, role="caption", color=self.colors.muted, after=3, keep=True)
        self.text("단위: 만 원", size=8, role="caption", color=self.colors.muted, align="RIGHT", after=3,
                  keep=True)
        total = sum(Decimal(str(item["planned"])) for item in items)
        spent = sum(Decimal(str(item.get("spent", 0))) for item in items)
        rows = []
        for item in items:
            row = [item["label"], item["basis"], _number(Decimal(str(item["planned"])) / 10000)]
            if spent_mode:
                row.append(_number(Decimal(str(item["spent"])) / 10000))
            rows.append(row)
        widths = [38, 80, 26, 26] if spent_mode else [42, 101, 27]
        header = ["항목", "산출 근거", "계획액"] + (["집행액"] if spent_mode else [])
        rows.append(["합계", "", _number(total / 10000)] + ([_number(spent / 10000)] if spent_mode else []))
        heights = [8] + [max(8.5, 3 + max(_lines(str(value), widths[c] - 4, 9.2)
                                                for c, value in enumerate(row)) * 4.8) for row in rows]
        table = self.grid(widths, heights, repeat=True, flow=True, keep=spent_mode)
        for c, value in enumerate(header):
            self.cell(table.cell(0, c), value, size=9.2, bold=True, top=True, bottom=True,
                      color=self.colors.primary, fill=self.colors.surface, align="RIGHT" if c >= 2 else "LEFT")
        for r, row in enumerate(rows, 1):
            last = r == len(rows)
            for c, value in enumerate(row):
                self.cell(table.cell(r, c), value, size=9.2, bold=last or c == 0,
                          color=self.colors.primary if last else self.colors.text,
                          fill=self.colors.surface if last else None, bottom=True,
                          align="RIGHT" if c >= 2 else "LEFT")
        if spent_mode:
            ratio = spent / total * 100 if total else None
            rate = f"{ratio:.1f}%" if ratio is not None else "산정 제외(계획액 0)"
            self.text(f"집행률 {rate}  ·  잔액 {_number((total-spent)/10000)}만 원",
                      size=9, role="numbers", color=self.colors.primary, bold=True,
                      leading=14, before=4, after=3)
        else:
            self.space(2)

    def bar(self, paragraph, width, color, *, height=3.3):
        """One filled rectangle that sits in *paragraph* like a character."""
        shape = self.doc.shapes.add_rectangle(
            width=max(1, _mm(width)), height=_mm(height), paragraph=paragraph,
            line_color=color, line_width_mm=0, fill_color=color,
        )
        shape.set_out_margins(left=0, right=0, top=0, bottom=0)
        shape.numbering_type = "NONE"

    def block_title(self, block):
        if block.get("title"):
            self.text(block["title"], size=10, role="title", bold=True,
                      color=self.colors.primary, leading=15, before=5, after=4, keep=True)

    def comparison(self, block):
        items = block["items"]
        before_label = str(block.get("target_label", "목표"))
        after_label = str(block.get("actual_label", "실적"))
        if block.get("title"):
            self.text(block["title"], size=10, role="title", bold=True,
                      color=self.colors.primary, leading=15, after=4, keep=True)
        self.text(f"{before_label}: 연한색   {after_label}: 진한색    |    단위: {block.get('unit', '')}",
                  size=8, role="caption", color=self.colors.muted, leading=12, after=4, keep=True)
        maximum = max(float(item[key]) for item in items for key in ("target", "actual"))
        step = 10 ** math.floor(math.log10(maximum)) if maximum else 1
        maximum = math.ceil(maximum / step) * step
        table = self.grid([38, 104, 28], [8.5] * (len(items) * 2), keep=True)
        for index, item in enumerate(items):
            row = index * 2
            table.merge_cells(row, 0, row+1, 0)
            self.cell(table.cell(row, 0), item["label"], size=9.3, bold=True, bottom=True)
            for j, key in enumerate(("target", "actual")):
                cell = table.cell(row+j, 1)
                self.cell(cell, "", size=1, bottom=j == 1, padding=(2, 2, 1.5, 1.5))
                p = self.text("", parent=cell, first=True, size=1, host=True)
                value = float(item[key])
                if value:
                    self.bar(p, 98 * value / maximum, self.colors.line if j == 0 else self.colors.accent)
                else:
                    p.add_run("0", char_pr_id_ref=self.char(size=8, role="numbers"))
                self.cell(table.cell(row+j, 2), _number(item[key]), size=9.5, role="numbers",
                          color=self.colors.muted if j == 0 else self.colors.accent,
                          bold=j == 1, bottom=j == 1, align="RIGHT", padding=(2, 2, 1.5, 1.5))
        self.text(f"공통 눈금 0–{_number(maximum)} {block.get('unit', '')}",
                  size=7.6, role="caption", color=self.colors.muted, leading=11, before=3, after=4)

    def callout(self, block):
        """A box with an accent rule: what it is (참고·근거·유의), the text, then its source."""
        name, accent = {"note": ("참고", self.colors.surface), "evidence": ("근거", None),
                        "caution": ("유의", self.colors.series[2])}[block.get("tone", "note")]
        title = f"{name}  |  {block['title']}" if block.get("title") else name
        source = f"출처: {block['source']}" if block.get("source") else ""
        room = self.WIDTH - 12
        height = (6 + _lines(title, room, 9.3) * 4.8 + _lines(block["text"], room, 10.3) * 5.7
                  + (1 + _lines(source, room, 8.3) * 4.2 if source else 0))
        table = self.grid([self.WIDTH], [height])
        cell = table.cell(0, 0)
        self.cell(cell, title, size=9.3, bold=True, color=self.colors.primary, fill=accent,
                  left=True, bottom=accent is None, padding=(4, 4, 2.5, 2.5))
        self.text(block["text"], parent=cell, size=10.3, role="body", leading=16.2, before=2)
        if source:
            self.text(source, parent=cell, size=8.3, role="caption", color=self.colors.muted,
                      leading=12, before=3)
        self.space(2)

    def timeline(self, block):
        self.block_title(block)
        widths = [32.0, self.WIDTH - 32.0]
        heights = [max(9.0, 4 + max(_lines(event["when"], widths[0] - 6, 9.5) * 4.9,
                                    _lines(event["label"], widths[1] - 9, 10) * 5.2
                                    + (_lines(event["detail"], widths[1] - 9, 9.3) * 4.9
                                       if event.get("detail") else 0)))
                   for event in block["events"]]
        table = self.grid(widths, heights, flow=True)
        for row, event in enumerate(block["events"]):
            when, what = table.cell(row, 0), table.cell(row, 1)
            self.cell(when, event["when"], size=9.5, role="numbers", bold=True, color=self.colors.accent,
                      align="RIGHT", padding=(2, 4, 2, 2))
            self.cell(what, event["label"], size=10, bold=True, color=self.colors.primary, left=True,
                      padding=(5, 4, 2, 2))
            if event.get("detail"):
                self.text(event["detail"], parent=what, size=9.3, leading=13.9)
            when.vertical_alignment = what.vertical_alignment = "TOP"
        self.space(2)

    def scale_note(self, maximum, unit):
        self.text(f"공통 눈금 0–{_number(maximum)} {unit}".rstrip(), size=7.6, role="caption",
                  color=self.colors.muted, leading=11, before=3, after=4)

    def bars(self, block):
        items, unit = block["items"], block.get("unit", "")
        self.block_title(block)
        stressed = set(block.get("highlight", ()))
        maximum = bar_scale_maximum([item["value"] for item in items], block.get("scale_max"))
        widths = [BAR_LABEL_MM, 96.0, self.WIDTH - BAR_LABEL_MM - 96.0]
        table = self.grid(widths, [max(8.0, 3 + _lines(item["label"], widths[0] - 4, 9.3) * 4.8) for item in items],
                          keep=True)
        for row, item in enumerate(items):
            strong = not stressed or item["label"] in stressed
            color = self.colors.accent if strong else self.colors.series[1]
            self.cell(table.cell(row, 0), item["label"], size=9.3, bold=strong, bottom=True)
            cell = table.cell(row, 1)
            self.cell(cell, "", size=1, bottom=True, padding=(2, 2, 1.5, 1.5))
            if item["value"]:
                host = self.text("", parent=cell, first=True, size=1, host=True)
                self.bar(host, 91 * float(item["value"]) / maximum, color, height=4.0)
            self.cell(table.cell(row, 2), f"{_number(item['value'])} {unit}".rstrip(), size=9.5, role="numbers",
                      bold=strong, bottom=True, align="RIGHT", color=self.colors.primary)
        self.scale_note(maximum, unit)

    def shades(self, count):
        """*count* tints of the primary colour from light to dark, so order survives a mono print."""
        channels = [int(self.colors.primary[i:i + 2], 16) for i in (1, 3, 5)]
        steps = [0.16 + 0.84 * index / (count - 1) for index in range(count)]
        return ["#" + "".join(f"{round(255 - (255 - channel) * step):02X}" for channel in channels)
                for step in steps]

    def likert(self, block):
        scale, items = block["scale"], block["items"]
        self.block_title(block)
        shades = self.shades(len(scale))
        legend = self.text("", size=8, role="caption", color=self.colors.muted, leading=12, after=4, keep=True)
        for index, label in enumerate(scale):
            gap = "    " if index else ""
            legend.add_run(gap + "■", char_pr_id_ref=self.char(size=8, role="caption", color=shades[index]))
            legend.add_run(" " + label, char_pr_id_ref=self.char(size=8, role="caption", color=self.colors.muted))
        widths = [56.0, 98.0, self.WIDTH - 154.0]
        table = self.grid(widths, [max(12.5, 3 + _lines(item["label"], widths[0] - 4, 9.3) * 4.8) for item in items],
                          keep=True)
        for row, item in enumerate(items):
            shares = answer_shares(item["counts"])
            self.cell(table.cell(row, 0), item["label"], size=9.3, bold=True, bottom=True)
            cell = table.cell(row, 1)
            self.cell(cell, "", size=1, bottom=True, padding=(2, 2, 1.5, 1.5))
            host = self.text("", parent=cell, first=True, size=1, host=True)
            for share, shade in zip(shares, shades):
                if share:
                    self.bar(host, 93 * float(share) / 100, shade, height=4.2)
            # Every share is written out: a narrow segment has no room for its number.
            self.text(" · ".join(f"{share}%" for share in shares), parent=cell, size=8, role="numbers",
                      color=self.colors.text, leading=11, before=2)
            self.cell(table.cell(row, 2), f"n={_number(sum(item['counts']))}", size=8.3, role="numbers",
                      bottom=True, align="RIGHT", color=self.colors.muted, padding=(0, 1, 1.5, 1.5))
        self.text("비율은 문항마다 응답 수(n)를 100%로 계산. 숫자는 왼쪽부터 범례 순서", size=7.6, role="caption",
                  color=self.colors.muted, leading=11, before=3, after=4)

    def prepost(self, block):
        items, unit = block["items"], block.get("unit", "")
        labels = block.get("before_label", "사전"), block.get("after_label", "사후")
        self.block_title(block)
        maximum = bar_scale_maximum([item[key] for item in items for key in ("before", "after")],
                                    block.get("scale_max"))
        widths = [BAR_LABEL_MM, 16.0, 66.0, 20.0, 24.0]
        table = self.grid(widths, [8.0] + [7.5] * (len(items) * 2), repeat=True, keep=True)
        table.merge_cells(0, 1, 0, 2)
        for column, value, align in ((0, "구분", "LEFT"), (1, "측정", "LEFT"), (3, "값", "RIGHT"), (4, "차이", "RIGHT")):
            self.cell(table.cell(0, column), value, size=9, bold=True, top=True, bottom=True, align=align,
                      color=self.colors.primary, fill=self.colors.surface)
        for index, item in enumerate(items):
            row = 1 + index * 2
            table.merge_cells(row, 0, row + 1, 0)
            table.merge_cells(row, 4, row + 1, 4)
            self.cell(table.cell(row, 0), item["label"], size=9.3, bold=True, bottom=True)
            difference = value_difference(item["before"], item["after"])
            sign = "+" if difference > 0 else "−" if difference < 0 else ""
            self.cell(table.cell(row, 4), sign + _number(abs(difference)), size=10, role="numbers", bold=True,
                      bottom=True, align="RIGHT", color=self.colors.primary)
            for j, key in enumerate(("before", "after")):
                last = j == 1
                self.cell(table.cell(row + j, 1), labels[j], size=8, role="caption", bottom=last,
                          color=self.colors.muted, padding=(2, 0, 1, 1))
                cell = table.cell(row + j, 2)
                self.cell(cell, "", size=1, bottom=last, padding=(1, 1, 1, 1))
                if item[key]:
                    host = self.text("", parent=cell, first=True, size=1, host=True)
                    self.bar(host, 63 * float(item[key]) / maximum, self.colors.accent if last else self.colors.series[1])
                self.cell(table.cell(row + j, 3), _number(item[key]), size=9.5, role="numbers", bold=last,
                          bottom=last, align="RIGHT")
        self.scale_note(maximum, unit)

    def build(self):
        self.header()
        for block in self.plan["blocks"]:
            kind = block["type"]
            if kind == "page_break":
                # A break already waiting (consecutive breaks) gets its own empty
                # paragraph, so each requested break is a page-break paragraph.
                if self._pending_break:
                    self.break_paragraph()
                self._pending_break = True
                self._gap = 0.0  # the rest of the page is empty anyway
                self._page += 1
            elif kind == "heading":
                self.heading(block)
            elif kind == "paragraph":
                caption = block.get("role", "body") == "caption"
                self.text(block["text"], size=8.5 if caption else 10.8,
                          role="caption" if caption else "body",
                          color=self.colors.muted if caption else None,
                          leading=12.5 if caption else 17.3, after=5)
            elif kind == "bullets":
                for item in block["items"]:
                    self.text("○ " + item, size=10.6, leading=16.8, after=3,
                              left_mm=4, hanging_mm=4)
            else:
                getattr(self, kind)(block)
        if self._pending_break:  # a final break still starts the (empty) next page
            self.break_paragraph()
        self.footer()
        return self.doc


def create_designed_report(plan: Mapping[str, Any], *, design: DesignOptions) -> HwpxDocument:
    """Render a validated v1 design plan into an editable HWPX document.

    Use ``create_document_from_plan`` as the validated public entry point.
    ``table``, ``gantt`` and ``budget`` stay native tables. ``steps``,
    ``comparison``, ``bars``, ``likert`` and ``prepost`` use native shapes;
    changing a shape's text in Hancom does not recalculate its geometry.
    Regenerate from the plan after data changes.
    """
    return _Report(plan, design).build()
