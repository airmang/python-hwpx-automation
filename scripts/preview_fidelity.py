# SPDX-License-Identifier: Apache-2.0
"""Measure how close the layout preview comes to Hancom: compare it with the PDF Hancom saves.

    python scripts/preview_fidelity.py DIR [--json out.json] [--keep]

DIR holds pairs ``name.hwpx`` + ``name.pdf`` (the PDF exported from 한/글). Each preview page is
printed to PDF by Chromium (Playwright) at the paper's size, and the text lines of both PDFs are read
the same way (PyMuPDF), so the two sides are compared like for like:

- pages: the page counts are equal;
- lines: the share of Hancom's text lines (whitespace ignored, 2+ characters) that the preview draws
  as one line with the same text on the same page -- a line broken elsewhere, moved to another page
  or column, or missing counts against it;
- place: of the lines matched one to one (text unique on the page on both sides), the share whose
  top and left edge stand within 1.0 mm and 1.5 mm of Hancom's; the median and worst offsets.

Needs ``pymupdf`` and ``playwright`` (with a Chromium); not part of the package.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

PT_PER_MM = 72 / 25.4
#: Pieces closer than this (mm) on one baseline are one line: a justified line's widest spaces, not a tab
#: stop or the next table cell.
_JOIN_GAP_MM = 4.0
_PRINT_CSS = """
html, body { background: #fff !important; margin: 0 !important; padding: 0 !important; }
.hwpx-preview-page { margin: 0 !important; box-shadow: none !important; }
.hwpx-engine-page-status, .hwpx-engine-overflow, .hwpx-engine-spill-label { display: none !important; }
[data-approx] { outline: none !important; }
@page { margin: 0; }
"""


@dataclass
class Line:
    page: int
    text: str
    x: float  # mm
    y: float  # mm


@dataclass
class Report:
    name: str
    hancom_pages: int
    preview_pages: int
    lines: int = 0
    lines_matched: int = 0
    placed: int = 0
    placed_within: int = 0
    dy_median: float | None = None
    dy_worst: float | None = None
    dx_median: float | None = None
    missing: list[str] = field(default_factory=list)

    @property
    def line_rate(self) -> float:
        return self.lines_matched / self.lines if self.lines else 1.0

    @property
    def place_rate(self) -> float:
        return self.placed_within / self.placed if self.placed else 1.0


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def _columns(hwpx: Path) -> dict[int, list[float]]:
    """The x (mm) where each column after the first starts, per page, from the engine's column areas; the
    last two numbers of a page's list are its body's top and foot (mm): a header or footer has no columns."""
    from hwpx import experimental

    layout = experimental.estimate_layout(hwpx.read_bytes())
    starts: dict[int, list[float]] = {}
    for page in layout.pages:
        for area in page.column_areas:
            left = page.body[0]
            for width in area.widths[:-1]:
                left += width + (area.gap or 0)
                starts.setdefault(page.page, []).append(left / (7200 / 25.4))
        if page.page in starts:
            starts[page.page] += [page.body[1] / (7200 / 25.4), (page.body[1] + page.body[3]) / (7200 / 25.4)]
    return starts


def _natural_spaces(span: dict) -> bool:
    """Whether *span* is spaces alone at their own width (half an em each): a piece of its line (see
    :func:`_word_end`)."""
    text = span["text"]
    width = span["bbox"][2] - span["bbox"][0]
    return bool(text) and not text.strip() and 0 < width <= len(text) * span["size"] * 0.55 + 0.5


def _word_end(group: list[tuple]) -> float:
    """Where the text of a line's pieces ends: a space set apart at its own width does not move it on, so the
    gap a stretched space leaves is measured from the word before it, as in Hancom's PDF (spaces that touch the
    pieces on both sides join them, however wide they are, as spaces inside a piece do)."""
    words = [piece[2] for piece in group if _norm(piece[4])]
    return max(words) if words else group[-1][2]


def pdf_lines(path: Path, columns: dict[int, list[float]] | None = None, *, spaces: bool = False
              ) -> tuple[int, list[Line]]:
    """The text lines of a PDF: pieces standing on one baseline in one column are one line (a justified
    line's stretched spaces split it into pieces in Hancom's PDF). With *spaces*, a span of spaces alone is a
    piece too (the preview sets its spaces in a font of their own, and Chromium writes them as spans)."""
    import pymupdf

    lines: list[Line] = []
    with pymupdf.open(path) as document:
        for number, page in enumerate(document):
            pieces = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", ()):
                    for span in line["spans"]:
                        if _norm(span["text"]) or spaces and _natural_spaces(span):
                            x0, _, x1, _ = span["bbox"]
                            baseline = span["origin"][1]
                            top = span["bbox"][1]
                            pieces.append((baseline / PT_PER_MM, x0 / PT_PER_MM, x1 / PT_PER_MM, top / PT_PER_MM,
                                           span["text"]))
            given = (columns or {}).get(number, [])
            edges, (top, foot) = (sorted(given[:-2]), given[-2:]) if given else ([], (0.0, 0.0))

            def column(piece: tuple) -> int:
                if not top <= piece[0] <= foot:
                    return 0
                return sum(1 for edge in edges if piece[1] >= edge - 1.0)

            groups: list[list[tuple]] = []
            for piece in sorted(pieces, key=lambda p: (column(p), round(p[0], 0), p[1])):
                last = groups[-1][-1] if groups else None
                if (last is not None and column(last) == column(piece) and abs(last[0] - piece[0]) < 0.8
                        and (piece[1] - _word_end(groups[-1]) < _JOIN_GAP_MM
                             or piece[1] - last[2] < 0.3 and not (_norm(last[4]) and _norm(piece[4])))):
                    groups[-1].append(piece)
                else:
                    groups.append([piece])
            for group in groups:
                group = sorted((p for p in group if _norm(p[4])), key=lambda p: p[1])
                if not group:
                    continue
                text = " ".join(p[4] for p in group)
                lines.append(Line(number, text, group[0][1], min(p[3] for p in group)))
        return document.page_count, lines


def preview_pdf(hwpx: Path, out: Path, browser) -> int:
    import pymupdf

    from hwpx_automation.preview import render_layout_preview

    preview = render_layout_preview(hwpx.read_bytes())
    merged = pymupdf.open()
    with tempfile.TemporaryDirectory() as scratch:
        for index, (document, page) in enumerate(zip(preview.page_html_documents(), preview.pages)):
            tab = browser.new_page()
            tab.set_content(document, wait_until="load")
            tab.add_style_tag(content=_PRINT_CSS)
            part = Path(scratch) / f"{index}.pdf"
            tab.pdf(path=str(part), width=f"{page.width_mm}mm", height=f"{page.height_mm}mm",
                    print_background=True, page_ranges="1")
            tab.close()
            with pymupdf.open(part) as printed:
                merged.insert_pdf(printed)
    merged.save(out)
    return len(preview.pages)


def compare(name: str, hancom: list[Line], hancom_pages: int, preview: list[Line], preview_pages: int) -> Report:
    report = Report(name, hancom_pages, preview_pages)
    theirs = Counter((line.page, _norm(line.text)) for line in hancom)
    ours = Counter((line.page, _norm(line.text)) for line in preview)
    places = {(line.page, _norm(line.text)): line for line in preview}
    offsets = []
    for line in hancom:
        key = (line.page, _norm(line.text))
        if len(key[1]) < 2:
            continue
        report.lines += 1
        if ours[key]:
            report.lines_matched += 1
            if theirs[key] == 1 and ours[key] == 1:
                other = places[key]
                dy, dx = other.y - line.y, other.x - line.x
                report.placed += 1
                report.placed_within += abs(dy) <= 1.0 and abs(dx) <= 1.5
                offsets.append((dy, dx))
        else:
            report.missing.append(f"p{line.page + 1} y={line.y:.1f}mm: {line.text.strip()[:40]}")
    if offsets:
        report.dy_median = round(statistics.median(dy for dy, _ in offsets), 2)
        report.dy_worst = round(max((dy for dy, _ in offsets), key=abs), 2)
        report.dx_median = round(statistics.median(dx for _, dx in offsets), 2)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--chromium", help="a Chromium to use when Playwright has none of its own")
    parser.add_argument("--keep", action="store_true", help="keep the preview PDFs as name.preview.pdf")
    args = parser.parse_args(argv)
    from playwright.sync_api import sync_playwright

    reports = []
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception:  # noqa: BLE001 - a Chromium installed apart from this Playwright
            browser = playwright.chromium.launch(executable_path=args.chromium or "/opt/pw-browsers/chromium")
        for hwpx in sorted(args.directory.glob("*.hwpx")):
            pdf = hwpx.with_suffix(".pdf")
            if not pdf.exists():
                continue
            out = hwpx.with_suffix(".preview.pdf")
            preview_pages = preview_pdf(hwpx, out, browser)
            columns = _columns(hwpx)
            hancom_pages, hancom = pdf_lines(pdf, columns)
            _, preview = pdf_lines(out, columns, spaces=True)
            if not args.keep:
                out.unlink()
            reports.append(compare(hwpx.stem, hancom, hancom_pages, preview, preview_pages))
        browser.close()
    print(f"{'document':34} {'pages':>9} {'lines':>16} {'place<=1mm':>16} {'dy med/worst':>14}")
    for r in reports:
        pages = f"{r.preview_pages}/{r.hancom_pages}" + ("" if r.preview_pages == r.hancom_pages else " ✗")
        print(f"{r.name[:34]:34} {pages:>9} {r.lines_matched:>4}/{r.lines:<4} {r.line_rate:5.0%} "
              f"{r.placed_within:>4}/{r.placed:<4} {r.place_rate:5.0%} "
              f"{r.dy_median if r.dy_median is not None else '-':>6}/{r.dy_worst if r.dy_worst is not None else '-'}")
    if args.json:
        args.json.write_text(json.dumps([asdict(r) | {"line_rate": r.line_rate, "place_rate": r.place_rate}
                                         for r in reports], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
