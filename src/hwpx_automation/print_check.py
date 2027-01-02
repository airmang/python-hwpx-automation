# SPDX-License-Identifier: Apache-2.0
"""인쇄 점검(print check): 저장된 문서가 종이에서 읽히는지와 그림이 선명하게 나오는지를 읽기만 하고 본다.

화면 캡처를 보는 :mod:`hwpx_automation.office.rendering.page_qa` 와 달리 한/글 없이 문서에 적힌
서식만으로 계산한다.

* 글자: 실제 글이 든 런마다 글자색·바탕색·크기를 구해 명도 대비가 낮은 글(``low_contrast``)과 너무
  작은 글(``small_text``)을 알린다. 빈 문단과 공백만 든 런은 보지 않는다. 바탕을 확정할 수 없으면
  (글상자·도형 안, 그러데이션·그림 채우기) 통과시키지 않고 ``unmeasured`` 로 돌려준다.
* 표 채우기: 한 표 안에서 색은 다른데 흑백으로 찍으면 밝기가 거의 같은 채우기 쌍
  (``fills_alike_in_grayscale``).
* 글꼴: 실제 글에 쓰인 글꼴만 모으고, 허용 목록을 주면 그 밖의 글꼴(``font_not_allowed``)을 알린다.
* 그림: 놓인 크기 기준 해상도(``image_low_resolution``)와 원본과 달라진 가로세로 비율
  (``image_aspect_changed``)을 따로 알린다. 자르기는 보이는 부분만 계산에 넣고, 회전은 비율 변경으로
  보지 않는다.

임계값은 :class:`PrintPolicy` 로 바꾼다.

    from hwpx_automation.print_check import check_print

    report = check_print("notice.hwpx")
    report.status      # "clean" | "findings" | "unverified" | "nothing_to_check"
    report.to_dict()

명령줄: ``hwpx check-print notice.hwpx --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field, fields, replace
from itertools import combinations
from typing import Any, Literal, Mapping, Sequence, TextIO

__all__ = [
    "PRINT_CHECK_SCHEMA_VERSION",
    "PrintCheckReport",
    "PrintPolicy",
    "check_print",
    "main",
]

PRINT_CHECK_SCHEMA_VERSION = "hwpx.print-check.v1"

PrintStatus = Literal["clean", "findings", "unverified", "nothing_to_check"]

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_UNVERIFIED = 3

_HWPUNIT_PER_INCH = 7200
_HWPUNIT_PER_MM = 7200 / 25.4
_MAX_ITEMS = 200
_PAGE = "#FFFFFF"
_HEX = re.compile(r"#?([0-9A-Fa-f]{6})$")
#: 인쇄되지 않는 글(메모, 숨은 설명)은 보지 않는다.
_NOT_PRINTED = frozenset({"memo", "hidden_comment"})


@dataclass(frozen=True, slots=True)
class PrintPolicy:
    """판정 기준. JSON 에서는 ``minFontPt`` 처럼 낙타 표기로 쓴다."""

    #: 이보다 작은 글을 알린다(pt).
    min_font_pt: float = 8.0
    #: 글자색과 바탕색의 명도 대비(WCAG 대비율, 1~21)가 이보다 낮으면 알린다. 흰 바탕의 빨강(4.0)과
    #: 파랑은 지나가고 노랑·하늘색·옅은 회색 글자가 걸리는 값이다.
    min_contrast: float = 3.0
    #: 놓인 크기 기준 해상도가 이보다 낮은 그림을 알린다(dpi).
    min_image_dpi: float = 150.0
    #: 가로세로 비율이 원본과 이 비율보다 더 다르면 알린다(0.03 = 3%).
    aspect_tolerance: float = 0.03
    #: 색이 다른 두 채우기의 밝기(L*, 0~100) 차이가 이보다 작으면 흑백에서 구별하기 어렵다고 본다.
    grayscale_lightness_gap: float = 8.0
    #: 허용 글꼴 이름들. ``None`` 이면 글꼴은 쓰인 목록만 돌려주고 판정하지 않는다.
    allowed_fonts: tuple[str, ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {_camel(item.name): (list(value) if isinstance(value := getattr(self, item.name), tuple) else value)
                for item in fields(self)}

    @classmethod
    def from_mapping(cls, source: Mapping[str, Any]) -> "PrintPolicy":
        """``{"minFontPt": 9, "allowedFonts": [...]}`` 를 기준으로 바꾼다. 모르는 키·잘못된 값은 ValueError."""

        names = {_camel(item.name): item.name for item in fields(cls)}
        unknown = sorted(set(source) - set(names))
        if unknown:
            raise ValueError(f"unknown policy keys: {', '.join(unknown)}")
        values: dict[str, Any] = {}
        for key, value in source.items():
            if key == "allowedFonts":
                if value is not None and (isinstance(value, str) or not isinstance(value, Sequence)
                                          or not all(isinstance(font, str) and font.strip() for font in value)):
                    raise ValueError("allowedFonts must be a list of font names")
                values["allowed_fonts"] = None if value is None else tuple(value)
            elif isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise ValueError(f"{key} must be a number of 0 or more")
            else:
                values[names[key]] = float(value)
        return replace(cls(), **values)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.title() for part in rest)


@dataclass(frozen=True, slots=True)
class PrintCheckReport:
    status: PrintStatus
    policy: PrintPolicy
    #: 알릴 자리들: ``{"code", "message", "location" 또는 "image", ...}``.
    findings: tuple[dict[str, Any], ...] = ()
    #: 판정하지 못한 자리와 사유: ``{"code", "reason", ...}``.
    unmeasured: tuple[dict[str, Any], ...] = ()
    #: 실제 글에 쓰인 글꼴과 글자 수.
    fonts_used: tuple[dict[str, Any], ...] = ()
    #: 그림마다 화소·놓인 크기·해상도·자르기·회전.
    images: tuple[dict[str, Any], ...] = ()
    checked: dict[str, int] = field(default_factory=dict)
    #: 한도를 넘어 싣지 않은 항목 수.
    omitted: int = 0

    @property
    def ok(self) -> bool:
        return self.status != "findings"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": PRINT_CHECK_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "measurement": "document_formatting",
            "findings": [dict(item) for item in self.findings],
            "unmeasured": [dict(item) for item in self.unmeasured],
            "fontsUsed": [dict(item) for item in self.fonts_used],
            "images": [dict(item) for item in self.images],
            "checked": dict(self.checked),
            "omitted": self.omitted,
            "policy": self.policy.to_dict(),
            "modifiesDocument": False,
        }


# ---------------------------------------------------------------------------
# 색
# ---------------------------------------------------------------------------


def _rgb(value: Any) -> tuple[int, int, int] | None:
    match = _HEX.match(str(value or "").strip())
    if match is None:
        return None
    digits = match.group(1)
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def _luminance(rgb: tuple[int, int, int]) -> float:
    def channel(value: int) -> float:
        scaled = value / 255
        return scaled / 12.92 if scaled <= 0.04045 else ((scaled + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(value) for value in rgb)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
    """두 색의 명도 대비(WCAG): 같으면 1, 검정과 흰색이면 21. 흑백 인쇄에서 남는 것이 이 차이다."""

    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _lightness(rgb: tuple[int, int, int]) -> float:
    """밝기 L*(0 검정 ~ 100 흰색)."""

    y = _luminance(rgb)
    return 116 * y ** (1 / 3) - 16 if y > 216 / 24389 else y * 24389 / 27


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


# ---------------------------------------------------------------------------
# 글자
# ---------------------------------------------------------------------------


class _Collector:
    def __init__(self, policy: PrintPolicy) -> None:
        self.policy = policy
        self.findings: list[dict[str, Any]] = []
        self.unmeasured: list[dict[str, Any]] = []
        self.omitted = 0
        self.checked = {"textRuns": 0, "tables": 0, "images": 0}
        self.fonts: dict[str, int] = {}
        self.font_places: dict[str, list[dict[str, Any]]] = {}
        self._seen: set[tuple[Any, ...]] = set()

    def _add(self, target: list[dict[str, Any]], key: tuple[Any, ...], item: dict[str, Any]) -> None:
        if key in self._seen:
            return
        self._seen.add(key)
        if len(target) >= _MAX_ITEMS:
            self.omitted += 1
        else:
            target.append(item)

    def find(self, key: tuple[Any, ...], item: dict[str, Any]) -> None:
        self._add(self.findings, ("finding", item["code"], *key), item)

    def hold(self, key: tuple[Any, ...], item: dict[str, Any]) -> None:
        self._add(self.unmeasured, ("unmeasured", item["code"], *key), item)


def _fill(border_fill: Any) -> tuple[str, tuple[int, int, int] | None]:
    """칸 채우기: ``("none" | "color" | "unknown", 색)``."""

    if border_fill is None:
        return "none", None
    kinds = tuple(getattr(border_fill, "fill_kinds", ()) or ())
    if any(kind != "color" for kind in kinds):
        return "unknown", None
    color = _rgb(getattr(border_fill, "fill", None))
    if color is None:
        return ("unknown", None) if kinds else ("none", None)
    return "color", color


def _local(node: Any) -> str:
    tag = getattr(node, "tag", None)
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _container_background(paragraph: Any, document: Any) -> tuple[tuple[int, int, int] | None, str]:
    """문단이 놓인 자리의 바탕색, 모르면 ``None`` 과 그 까닭.

    문단에서 바깥으로 나가며 처음 만나는 채워진 칸이 바탕이다. 채우기 없는 칸은 그 바깥(중첩 표라면
    바깥 칸)을 따르고, 끝까지 없으면 쪽이다. 글상자·도형 안이면 그 개체의 채우기를 읽지 않으므로 모른다.
    """

    node = getattr(paragraph, "element", None)
    node = node.getparent() if node is not None else None
    while node is not None:
        name = _local(node)
        if name == "tc":
            kind, color = _fill(document.styles.border_fill(node.get("borderFillIDRef")))
            if kind == "color":
                return color, ""
            if kind == "unknown":
                return None, "칸의 채우기가 단색이 아니거나 읽을 수 없습니다(그러데이션·그림·무늬)."
        elif name == "drawText":
            return None, "글상자·도형 안의 글이라 그 개체의 채우기를 알아야 합니다."
        node = node.getparent()
    return _rgb(_PAGE), ""


def _run_background(run: Any, container: tuple[int, int, int] | None) -> tuple[int, int, int] | None:
    """런의 형광펜·글자 음영이 있으면 그것이 바탕이다."""

    highlight = _rgb(getattr(run, "highlight", None))
    if highlight is not None:
        return highlight
    style = getattr(run, "style", None)
    shade = _rgb((getattr(style, "attributes", None) or {}).get("shadeColor"))
    return shade if shade is not None else container


def _faces(run: Any, text: str) -> dict[str, int]:
    """글자가 실제로 쓰는 글꼴: 한글은 한글 글꼴, 영문·숫자는 영문 글꼴."""

    fonts = getattr(run, "fonts", None)
    hangul = getattr(fonts, "hangul", None) or getattr(run, "font", None)
    latin = getattr(fonts, "latin", None) or hangul
    used: dict[str, int] = {}
    for char in text:
        if char.isspace():
            continue
        face = latin if char.isascii() and char.isalnum() else hangul
        if face:
            used[face] = used.get(face, 0) + 1
    return used


def _check_run(out: _Collector, run: Any, text: str, location: dict[str, Any],
               container: tuple[int, int, int] | None, reason: str) -> None:
    policy = out.policy
    out.checked["textRuns"] += 1
    excerpt = text.strip()[:40]
    where = tuple(sorted(location.items()))
    for face, count in _faces(run, text).items():
        out.fonts[face] = out.fonts.get(face, 0) + count
        places = out.font_places.setdefault(face, [])
        if len(places) < 5 and location not in [{k: v for k, v in place.items() if k != "excerpt"} for place in places]:
            places.append({**location, "excerpt": excerpt})

    size = getattr(run, "size", None)
    if isinstance(size, (int, float)) and 0 < size < policy.min_font_pt:
        out.find((where, size), {
            "code": "small_text", "location": {**location, "excerpt": excerpt}, "sizePt": float(size),
            "minFontPt": policy.min_font_pt,
            "message": f"글자 크기 {size:g}pt 는 기준 {policy.min_font_pt:g}pt 보다 작습니다.",
        })

    color = _rgb(getattr(run, "color", None))
    background = _run_background(run, container)
    if color is None or background is None:
        out.hold((where, reason), {
            "code": "background_unknown" if color is not None else "text_color_unknown",
            "location": {**location, "excerpt": excerpt},
            "reason": reason if color is not None else "글자색을 읽지 못했습니다.",
        })
        return
    ratio = contrast_ratio(color, background)
    needed = policy.min_contrast
    if ratio < needed:
        out.find((where, color, background), {
            "code": "low_contrast", "location": {**location, "excerpt": excerpt},
            "textColor": _hex(color), "backgroundColor": _hex(background),
            "contrast": round(ratio, 2), "minContrast": needed,
            "message": (f"글자색 {_hex(color)} 과 바탕색 {_hex(background)} 의 명도 대비가 {ratio:.2f} 로 "
                        f"기준 {needed:g} 보다 낮습니다."),
        })


def _check_text(out: _Collector, document: Any) -> None:
    from .wording_check import iter_located_paragraphs

    for place, location in iter_located_paragraphs(document):
        if place.where in _NOT_PRINTED:
            continue
        runs = [(run, text) for run in place.paragraph.runs if (text := str(getattr(run, "text", "") or "")).strip()]
        if not runs:
            continue  # 빈 문단은 크기가 1pt 여도 읽을 글이 없다
        container, reason = _container_background(place.paragraph, document)
        for run, text in runs:
            _check_run(out, run, text, location, container, reason)


def _check_fonts(out: _Collector) -> tuple[dict[str, Any], ...]:
    allowed = out.policy.allowed_fonts
    normalized = None if allowed is None else {"".join(font.split()).casefold() for font in allowed}
    used = []
    for face, count in sorted(out.fonts.items(), key=lambda item: (-item[1], item[0])):
        entry: dict[str, Any] = {"font": face, "characters": count}
        if normalized is not None:
            entry["allowed"] = "".join(face.split()).casefold() in normalized
            if not entry["allowed"]:
                out.find((face,), {
                    "code": "font_not_allowed", "font": face, "characters": count,
                    "locations": out.font_places.get(face, []),
                    "message": f"허용 목록에 없는 글꼴 '{face}' 이(가) 실제 글 {count}자에 쓰였습니다.",
                })
        used.append(entry)
    return tuple(used)


# ---------------------------------------------------------------------------
# 표 채우기
# ---------------------------------------------------------------------------


def _cell_ref(row: int, column: int) -> str:
    letters, number = "", column + 1
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(65 + remainder) + letters
    return f"{letters}{row + 1}"


def _table_fills(table: Any) -> dict[tuple[int, int, int], list[str]]:
    fills: dict[tuple[int, int, int], list[str]] = {}
    for position in table.iter_grid():
        if not position.is_anchor:
            continue
        kind, color = _fill(getattr(position.cell, "border_fill", None))
        if kind == "color" and color is not None:
            fills.setdefault(color, []).append(_cell_ref(position.row, position.column))
    return fills


def _check_table_fills(out: _Collector, document: Any) -> None:
    gap = out.policy.grayscale_lightness_gap
    for index, table in enumerate(document.tables.with_nested):
        try:
            fills = _table_fills(table)
        except Exception:
            out.hold((index,), {"code": "table_unreadable", "table": index,
                                "reason": "표의 병합 구조를 읽지 못해 채우기를 비교하지 못했습니다."})
            continue
        out.checked["tables"] += 1
        for first, second in combinations(sorted(fills), 2):
            # 눈에 다른 색으로 보이는 쌍만 본다: 같은 계열의 옅고 짙음은 밝기로 이미 구별된다.
            if max(abs(a - b) for a, b in zip(first, second)) < 48:
                continue
            difference = abs(_lightness(first) - _lightness(second))
            if difference < gap:
                out.find((index, first, second), {
                    "code": "fills_alike_in_grayscale", "table": index,
                    "fills": [{"color": _hex(color), "cells": fills[color][:8], "cellCount": len(fills[color])}
                              for color in (first, second)],
                    "lightnessGap": round(difference, 1), "minLightnessGap": gap,
                    "message": (f"채우기 {_hex(first)} 과 {_hex(second)} 는 색은 다르지만 흑백으로 찍으면 밝기 "
                                f"차이가 {difference:.1f} 로 구별하기 어렵습니다."),
                })


# ---------------------------------------------------------------------------
# 그림
# ---------------------------------------------------------------------------


def _pixel_size(data: bytes) -> tuple[int, int] | None:
    if data[:2] == b"BM" and len(data) >= 26:
        return int.from_bytes(data[18:22], "little"), abs(int.from_bytes(data[22:26], "little", signed=True))
    from .office.authoring.report_design import image_pixel_size

    return image_pixel_size(data)


def _drawn_size(picture: Any) -> tuple[int, int]:
    """그려지는 크기(HWPUNIT). 돌린 그림의 ``width``·``height`` 는 둘러싼 상자라 ``hp:curSz`` 를 먼저 본다."""

    element = getattr(picture, "element", None)
    if element is not None:
        for child in element:
            if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1] == "curSz":
                try:
                    width, height = int(child.get("width") or 0), int(child.get("height") or 0)
                except ValueError:
                    break
                if width > 0 and height > 0:
                    return width, height
    return int(picture.width or 0), int(picture.height or 0)


def _visible_fraction(picture: Any) -> tuple[float, float]:
    whole = picture.original_size
    left, top, right, bottom = picture.crop
    if not whole or not (left or top or right or bottom):
        return 1.0, 1.0
    return max(0.0, 1 - (left + right) / whole[0]), max(0.0, 1 - (top + bottom) / whole[1])


def _check_images(out: _Collector, document: Any) -> tuple[dict[str, Any], ...]:
    policy = out.policy
    parts = {item.item_id: item.href for item in document.media.images}
    entries: list[dict[str, Any]] = []
    for index, picture in enumerate(document.media.pictures):
        item_id = picture.item_id
        entry: dict[str, Any] = {"index": index, "image": item_id}
        width, height = _drawn_size(picture)
        try:
            data = document.package.get_part(parts[item_id]) if item_id in parts else None
            pixels = _pixel_size(bytes(data)) if data else None
        except Exception:
            pixels = None
        if pixels is None or min(pixels) < 1 or width <= 0 or height <= 0:
            out.hold((index,), {"code": "image_size_unknown", "index": index, "image": item_id,
                                "reason": "그림의 화소 수나 놓인 크기를 읽지 못했습니다(지원 형식: PNG, JPEG, GIF, BMP)."})
            entries.append({**entry, "measured": False})
            continue
        out.checked["images"] += 1
        fraction = _visible_fraction(picture)
        shown = (pixels[0] * fraction[0], pixels[1] * fraction[1])
        dpi = (shown[0] / (width / _HWPUNIT_PER_INCH), shown[1] / (height / _HWPUNIT_PER_INCH))
        entry.update({
            "measured": True,
            "pixels": list(pixels),
            "placedMm": [round(width / _HWPUNIT_PER_MM, 1), round(height / _HWPUNIT_PER_MM, 1)],
            "effectiveDpi": round(min(dpi), 1),
            "cropped": fraction != (1.0, 1.0),
            "rotation": int(getattr(picture, "rotation", 0) or 0),
        })
        entries.append(entry)
        if min(dpi) < policy.min_image_dpi:
            out.find((index, "dpi"), {
                "code": "image_low_resolution", "index": index, "image": item_id,
                "effectiveDpi": entry["effectiveDpi"], "minImageDpi": policy.min_image_dpi,
                "pixels": entry["pixels"], "placedMm": entry["placedMm"],
                "message": (f"그림 {index} 은 {entry['placedMm'][0]:g}×{entry['placedMm'][1]:g}mm 로 놓여 해상도가 "
                            f"약 {min(dpi):.0f}dpi 입니다(기준 {policy.min_image_dpi:g}dpi)."),
            })
        if min(shown) > 0:
            stretch = (width / height) / (shown[0] / shown[1])
            if abs(stretch - 1) > policy.aspect_tolerance:
                out.find((index, "aspect"), {
                    "code": "image_aspect_changed", "index": index, "image": item_id,
                    "stretch": round(stretch, 3), "aspectTolerance": policy.aspect_tolerance,
                    "cropped": entry["cropped"], "rotation": entry["rotation"],
                    "message": (f"그림 {index} 의 가로세로 비율이 보이는 원본보다 가로로 {stretch:.2f}배입니다. "
                                "자르기와 회전은 계산에 넣은 값입니다."),
                })
    return tuple(entries)


# ---------------------------------------------------------------------------
# 점검
# ---------------------------------------------------------------------------


def check_print(source: Any, *, policy: PrintPolicy | Mapping[str, Any] | None = None) -> PrintCheckReport:
    """저장된 HWPX(경로) 또는 열린 문서의 인쇄 가독성과 그림 품질을 본다. 문서는 바꾸지 않는다."""

    from hwpx import HwpxDocument

    if policy is None:
        policy = PrintPolicy()
    elif not isinstance(policy, PrintPolicy):
        policy = PrintPolicy.from_mapping(policy)

    opened_here = not hasattr(source, "paragraphs")
    document = HwpxDocument.open(os.fspath(source)) if opened_here else source
    try:
        out = _Collector(policy)
        _check_text(out, document)
        fonts_used = _check_fonts(out)
        _check_table_fills(out, document)
        images = _check_images(out, document)
    finally:
        if opened_here:
            close = getattr(document, "close", None)
            if callable(close):
                close()
    status: PrintStatus
    if out.findings:
        status = "findings"
    elif out.unmeasured:
        status = "unverified"
    elif out.checked["textRuns"] or out.checked["images"]:
        status = "clean"
    else:
        status = "nothing_to_check"
    return PrintCheckReport(status, policy, tuple(out.findings), tuple(out.unmeasured), fonts_used, images,
                            dict(out.checked), out.omitted)


def small_text(document: Any) -> dict[str, Any]:
    """열린 문서에서 :func:`check_print` 의 ``small_text`` 자리만. 색·표·그림은 보지 않는다."""

    out = _Collector(PrintPolicy())
    _check_text(out, document)
    found = [item for item in out.findings if item["code"] == "small_text"]
    return {"findings": found, "omitted": out.omitted}


def newly_small_text(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """채우기 전후의 :func:`small_text` 를 견주어 **이번에 쓴** 작은 글만 낸다. 글 내용은 싣지 않는다.

    원래 작던 각주·주석은 전후가 같아 나오지 않는다. 한도를 넘어 다 보지 못했으면 ``not_checked`` 다.
    """

    def key(item: Mapping[str, Any]) -> tuple[Any, ...]:
        return tuple(sorted(item["location"].items())), item["sizePt"]

    known = {key(item) for item in before["findings"]}
    found = [
        {"location": {name: value for name, value in item["location"].items() if name != "excerpt"},
         "sizePt": item["sizePt"], "minFontPt": item["minFontPt"]}
        for item in after["findings"] if key(item) not in known
    ]
    status = "found" if found else "not_checked" if before["omitted"] or after["omitted"] else "none"
    return {"status": status, "findings": found}


# ---------------------------------------------------------------------------
# 명령줄
# ---------------------------------------------------------------------------


class _Usage(Exception):
    def __init__(self, message: str, usage: str) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise _Usage(message, self.format_usage())


def build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = _Parser(
        prog=f"{prog} check-print" if prog else "check-print",
        description=(
            "Report text that will be hard to read on paper (low contrast, too small), table fills that look "
            "alike in grayscale, fonts outside an allowed list, and pictures placed larger than their pixels "
            "allow or with a changed aspect ratio. Computed from the saved .hwpx alone; read-only."
        ),
        epilog=(
            "Exit status: 0 nothing to report, 1 findings, 2 usage error or unreadable input, "
            "3 nothing wrong was found but some places could not be measured."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx document to read")
    parser.add_argument("--policy", metavar="JSON", help="policy file: minFontPt, minContrast, minImageDpi, ...")
    parser.add_argument("--min-font-pt", type=float, metavar="PT", help="smallest acceptable text size")
    parser.add_argument("--min-image-dpi", type=float, metavar="DPI", help="lowest acceptable picture resolution")
    parser.add_argument("--allowed-font", action="append", metavar="NAME", default=[],
                        help="a font the document may use (repeatable)")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def _policy_from_args(args: argparse.Namespace) -> PrintPolicy:
    source: dict[str, Any] = {}
    if args.policy:
        with open(args.policy, encoding="utf-8") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, dict):
            raise ValueError("the policy must be a JSON object")
        source.update(loaded)
    if args.min_font_pt is not None:
        source["minFontPt"] = args.min_font_pt
    if args.min_image_dpi is not None:
        source["minImageDpi"] = args.min_image_dpi
    if args.allowed_font:
        source["allowedFonts"] = [*(source.get("allowedFonts") or []), *args.allowed_font]
    return PrintPolicy.from_mapping(source)


def _human(report: PrintCheckReport) -> str:
    lines = [f"인쇄 점검: {report.status}"]
    lines.extend(f"- {item['message']}" for item in report.findings)
    lines.extend(f"- [미측정] {item['reason']}" for item in report.unmeasured)
    if report.omitted:
        lines.append(f"(그 밖에 {report.omitted}건은 싣지 않았습니다.)")
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``check-print`` 를 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["check-print"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": PRINT_CHECK_SCHEMA_VERSION, "ok": False, "status": "error",
                                  "error": {"code": code, "message": message}}, ensure_ascii=False) + "\n")
        else:
            err.write(human)
        return EXIT_USAGE

    try:
        args = build_parser(prog).parse_args(arguments)
    except _Usage as usage:
        return fail("usage", usage.message, f"{usage.usage}{usage.message}\n")
    source = os.fspath(args.input)
    if not os.path.isfile(source):
        message = f"no such file: {source}"
        return fail("input_not_found", message, f"check-print: {message}\n")
    try:
        policy = _policy_from_args(args)
    except (OSError, ValueError) as error:
        message = f"cannot use the policy: {error}"
        return fail("policy_invalid", message, f"check-print: {message}\n")
    try:
        report = check_print(source, policy=policy)
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"check-print: {message}\n")
    out.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n" if as_json else _human(report))
    if report.status == "unverified":
        return EXIT_UNVERIFIED
    return EXIT_CLEAN if report.ok else EXIT_FINDINGS


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
