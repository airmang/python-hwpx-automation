"""Build the preview's metrics font: the advances Hancom gives where a browser's fonts give others.

Hancom lays a space (and a no-break space) out half an em wide unless the character shape asks for the font's
own space, and the geometric symbols a school form fills its blanks with (○, □, △ ...) a whole em, as
python-hwpx's estimate counts them. An underscore (a blank to write in) is half an em here; the preview moves
each one to the advance Hancom gives the run's face with letter-spacing. A browser draws the face's own, narrower ones, so a spaced title comes out
squeezed and a ○ small. This font holds just those characters at Hancom's advances; it stands first in a run's
``font-family`` so the other characters still come from the run's own faces.

Its ascent and descent (0.85 and 0.15 of the em) set the baseline where Hancom sets it, at 85 % of a line as tall
as its characters. Run with fontTools installed; it rewrites ``src/hwpx_automation/preview/_metrics_font.py``.
"""

from __future__ import annotations

import base64
import io
import math
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

EM = 1000
MID = 330  # the middle of the symbols above the baseline, as Hancom's Korean faces draw them
R = 400  # half the symbols' size
STROKE = 56


def _poly(pen, points):
    pen.moveTo(points[0])
    for point in points[1:]:
        pen.lineTo(point)
    pen.closePath()


def _circle(r, clockwise=True, steps=48):
    points = [(round(500 + r * math.cos(2 * math.pi * i / steps)), round(MID + r * math.sin(2 * math.pi * i / steps)))
              for i in range(steps)]
    return points[::-1] if clockwise else points


def _shape(points_of, filled):
    def draw(pen):
        outer = points_of(R)
        _poly(pen, outer[::-1])  # TrueType outer contours run clockwise
        if not filled:
            _poly(pen, points_of(R - STROKE * 1.25))
    return draw


def _square(r):
    return [(500 - r, MID - r), (500 + r, MID - r), (500 + r, MID + r), (500 - r, MID + r)]


def _triangle(r, down=False):
    h = r * 0.95
    if down:
        return [(500 - r, MID + h), (500, MID - h), (500 + r, MID + h)][::-1]
    return [(500 - r, MID - h), (500 + r, MID - h), (500, MID + h)]


def _diamond(r):
    return [(500, MID - r), (500 + r, MID), (500, MID + r), (500 - r, MID)]


def _ring(pen):
    _poly(pen, _circle(R))
    _poly(pen, _circle(R - STROKE, clockwise=False))
    _poly(pen, _circle(R * 0.55))
    _poly(pen, _circle(R * 0.55 - STROKE, clockwise=False))


def _underscore(pen):
    # A low bar a little wider than its advance, so that underscores the preview sets closer or farther
    # apart (at the advance Hancom gives the run's face, by letter-spacing) still join into one rule.
    _poly(pen, [(-40, -150), (-40, -95), (580, -95), (580, -150)])


SYMBOLS = {
    "_": _underscore,
    "○": lambda pen: (_poly(pen, _circle(R)), _poly(pen, _circle(R - STROKE, clockwise=False))),
    "●": lambda pen: _poly(pen, _circle(R)),
    "◎": _ring,
    "□": _shape(_square, False),
    "■": _shape(_square, True),
    "△": _shape(_triangle, False),
    "▲": _shape(_triangle, True),
    "▽": _shape(lambda r: _triangle(r, True), False),
    "▼": _shape(lambda r: _triangle(r, True), True),
    "◇": _shape(_diamond, False),
    "◆": _shape(_diamond, True),
}


def build() -> bytes:
    names = [".notdef", "space", "nbspace"] + [f"uni{ord(ch):04X}" for ch in SYMBOLS]
    fb = FontBuilder(EM, isTTF=True)
    fb.setupGlyphOrder(names)
    cmap = {0x20: "space", 0xA0: "nbspace"} | {ord(ch): f"uni{ord(ch):04X}" for ch in SYMBOLS}
    fb.setupCharacterMap(cmap)
    glyphs = {}
    for name in (".notdef", "space", "nbspace"):
        glyphs[name] = TTGlyphPen(None).glyph()
    for ch, draw in SYMBOLS.items():
        pen = TTGlyphPen(None)
        draw(pen)
        glyphs[f"uni{ord(ch):04X}"] = pen.glyph()
    fb.setupGlyf(glyphs)
    half = {"space", "nbspace", "uni005F"}
    metrics = {name: (EM // 2 if name in half else EM, 0) for name in names}
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=850, descent=-150)
    fb.setupNameTable({"familyName": "HWPX Preview Metrics", "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=850, sTypoDescender=-150, sTypoLineGap=0, usWinAscent=850, usWinDescent=150,
                fsSelection=0x80, version=4)  # USE_TYPO_METRICS
    fb.setupPost()
    out = io.BytesIO()
    fb.save(out)
    return out.getvalue()


def main() -> None:
    data = base64.b64encode(build()).decode()
    lines = [data[i:i + 100] for i in range(0, len(data), 100)]
    body = "\n".join(f'    "{line}"' for line in lines)
    target = Path(__file__).resolve().parents[1] / "src/hwpx_automation/preview/_metrics_font.py"
    target.write_text(
        '"""The preview\'s metrics font (built by ``scripts/build_preview_metrics_font.py``; do not edit)."""\n\n'
        f"#: Characters it holds, at Hancom's advances.\nCHARACTERS = {''.join([' ', chr(0xA0), *SYMBOLS])!r}\n"
        f"#: The TrueType font, base64.\nTTF_BASE64 = (\n{body}\n)\n",
        encoding="utf-8",
    )
    print(target, len(data))


if __name__ == "__main__":
    main()
