#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Assemble the README gallery images from Hancom page renders.

Render each HWPX from ``build.py`` first, one folder per document:
    hwpx render-pdf out/design_showcase/annual_plan.hwpx out/render/annual_plan.pdf \
        --png out/render/annual_plan/page --dpi 200 --backend mac --json
Then run from the repository root:
    python examples/design_showcase/compose_gallery.py out/render --out docs/assets

Pages are only resized and placed on a neutral background; their contents are not
retouched. The font comparison is a crop of the same body section from two pages.
Needs Pillow and a Korean UI font (Noto Sans KR, or Apple SD Gothic Neo on macOS).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BG, INK, MUTED = "#EBEEF1", "#1F2B37", "#5F6B78"
MARGIN, GAP, TOP = 48, 30, 215
FOOTER = "실제 HWPX를 한컴오피스 한글(macOS)로 렌더 · 모든 내용은 가상 예시"
FONT_CANDIDATES = (
    Path.home() / "Library/Fonts/NotoSansKR.ttf",
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
)


def _font(size, bold=False):
    for path in FONT_CANDIDATES:
        if path.is_file():
            font = ImageFont.truetype(str(path), size)
            try:
                font.set_variation_by_name("Bold" if bold else "Regular")
            except (OSError, ValueError):
                if bold and path.suffix == ".ttc":
                    font = ImageFont.truetype(str(path), size, index=6)
            return font
    raise SystemExit("No Korean UI font found; install Noto Sans KR")


def _canvas(width, height, title, subtitle):
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    draw.text((MARGIN, 30), title, font=_font(44, True), fill=INK)
    draw.text((MARGIN, 92), subtitle, font=_font(22), fill=MUTED)
    draw.text((MARGIN, height - 44), FOOTER, font=_font(18), fill=MUTED)
    return image, draw


def _card(image, page, box):
    x, y, w, h = box
    shadow = Image.new("L", image.size, 0)
    ImageDraw.Draw(shadow).rectangle((x + 2, y + 4, x + w + 2, y + h + 4), fill=70)
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    image.paste(Image.new("RGB", image.size, "#B9C1CA"), (0, 0), shadow)
    image.paste(page.resize((w, h), Image.LANCZOS), (x, y))


def _columns(renders, out, name, title, subtitle, items, width, page_width):
    page_height = round(page_width * 297 / 210)
    image, draw = _canvas(width, TOP + page_height + 72, title, subtitle)
    for index, (label, note, png) in enumerate(items):
        x = MARGIN + index * (page_width + GAP)
        draw.text((x, 150), label, font=_font(26, True), fill=INK)
        draw.text((x, 186), note, font=_font(17), fill=MUTED)
        _card(image, Image.open(renders / png).convert("RGB"), (x, TOP, page_width, page_height))
    image.save(out / name, optimize=True)


def _fonts(renders, out):
    # The "1. 추진 배경" section of the baseline page, as fractions of an A4 page.
    crop = (0.085, 0.290, 0.915, 0.425)
    pages = [Image.open(renders / f"fonts_{name}/page-001.png").convert("RGB")
             for name in ("hancom_serif", "hancom_sans")]
    width, column = 2160, (2160 - 2 * MARGIN - GAP) // 2
    sample = pages[0].crop(tuple(round(v * s) for v, s in zip(crop, pages[0].size * 2)))
    height = round(sample.height * column / sample.width)
    image, draw = _canvas(width, TOP + height + 72, "font_pack 옵션 비교",
                          "문서에 지정한 함초롬 글꼴 그대로 한컴오피스가 그린 본문 비교입니다.")
    labels = (("함초롬바탕 본문", "hancom_serif · 제목 함초롬돋움"),
              ("함초롬돋움 본문", "hancom_sans · 제목 함초롬돋움"))
    for index, (page, (label, note)) in enumerate(zip(pages, labels)):
        x = MARGIN + index * (column + GAP)
        draw.text((x, 150), label, font=_font(26, True), fill=INK)
        draw.text((x, 186), note, font=_font(17), fill=MUTED)
        box = tuple(round(v * s) for v, s in zip(crop, page.size * 2))
        _card(image, page.crop(box), (x, TOP, column, height))
    image.save(out / "design-fonts.png", optimize=True)


def compose(renders, out):
    out.mkdir(parents=True, exist_ok=True)
    three, two = 666, 836
    _columns(renders, out, "design-showcase.png", "JSON 스펙으로 생성한 한/글 문서",
             "일정·예산·실적 데이터를 넣으면 한컴오피스에서 바로 편집 가능한 HWPX를 만듭니다.", [
                 ("추진계획", "standard · 배경과 업무 절차", "annual_plan/page-001.png"),
                 ("월별 일정과 예산", "12개월 간트 · 점검 시점 · 산출 근거", "annual_plan/page-002.png"),
                 ("운영성과 보고", "brief · 핵심 요약과 전후 비교", "results_report/page-001.png"),
             ], 2160, three)
    _columns(renders, out, "design-baselines.png", "layout 옵션 비교 (standard vs brief)",
             "같은 JSON 입력에서 layout 값만 바꾼 실제 렌더 결과입니다.", [
                 ("기본형 (standard)", "중앙 제목 · 박스 요약",
                  "baseline_standard/page-001.png"),
                 ("브리프형 (brief)", "좌측 제목 · 열린 요약",
                  "baseline_brief/page-001.png"),
             ], 2 * MARGIN + 2 * two + GAP, two)
    _columns(renders, out, "design-palettes.png", "palette 옵션 비교",
             "제목, 표, 구분선, 일정과 도형 색상을 한 번에 전환합니다.", [
                 ("청색", "ink_blue", "palette_ink_blue/page-001.png"),
                 ("청록", "teal", "palette_teal/page-001.png"),
                 ("무채색", "mono", "palette_mono/page-001.png"),
             ], 2160, three)
    _fonts(renders, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("renders", type=Path, help="folder with <document>/page-NNN.png")
    parser.add_argument("--out", type=Path, default=Path("docs/assets"))
    args = parser.parse_args()
    compose(args.renders, args.out)


if __name__ == "__main__":
    main()
