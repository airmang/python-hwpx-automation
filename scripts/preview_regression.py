# SPDX-License-Identifier: Apache-2.0
"""Find the preview pages that look different from an earlier release, and say which got worse.

    python scripts/preview_regression.py DIR --baseline python-hwpx-automation==8.3.3 python-hwpx==7.4.0
    python scripts/preview_regression.py DIR --baseline-python /path/to/venv/bin/python --out REPORT --check

DIR holds ``name.hwpx``, each with or without ``name.pdf`` (the PDF exported from 한/글).  The earlier
release runs in an environment of its own and only hands over its page HTML; one Chromium prints the pages
of both releases, so browser, fonts, paper and resolution are the same on the two sides.  Unlike
``preview_fidelity.py``, which compares lines of text and their places, this compares the printed pages as
images: a lost highlight, another font, a missing space or picture shows even where every line starts at
the same place.

Each page is one of:

- ``same``: no pixel differs beyond what printing one release again gives (the noise, measured per page);
- ``better`` / ``worse`` / ``as-far``: it changed, and it is nearer to / farther from / as far from Hancom's
  page as before.  The distance is the share of pixels that find no like pixel of the other page within 1 mm;
- ``unjudged``: it changed and there is no Hancom page to hold it against.  This is not a pass.

``--check`` ends with 1 when a page got worse by more than ``--tolerance``, and with 2 when nothing did but
something went unverified: no Chromium, no baseline, no document, a document that could not be rendered, or a
changed page without Hancom's.  Without ``--check`` the script reports and ends with 0.

The preview is an estimate; a page called ``same`` is unchanged, not proven to look like Hancom's.

Needs ``pymupdf``, ``pillow`` and ``playwright`` (with a Chromium); not part of the package.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PIL.Image import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_fidelity import _PRINT_CSS

DPI = 100
#: How far apart (mm) two like pixels may stand when a page is held against Hancom's.
_REACH_MM = 1.0
#: A channel (0-255) that differs by more than this is seen; less is antialiasing.
_SEEN = 48
_ENGINES = ("python-hwpx-automation", "python-hwpx")

#: Runs in the environment of the release it measures: page HTML out, nothing else imported.
_WORKER = f"ENGINES = {_ENGINES!r}" + """
import json, sys
from importlib.metadata import version
from pathlib import Path
from hwpx_automation.preview import render_layout_preview
out = {"versions": {name: version(name) for name in ENGINES}, "documents": {}}
for path in sys.argv[2:]:
    try:
        preview = render_layout_preview(Path(path).read_bytes())
        out["documents"][path] = {"pages": [
            {"html": html, "width_mm": page.width_mm, "height_mm": page.height_mm}
            for html, page in zip(preview.page_html_documents(), preview.pages)]}
    except Exception as error:
        out["documents"][path] = {"error": f"{type(error).__name__}: {error}"}
Path(sys.argv[1]).write_text(json.dumps(out), encoding="utf-8")
"""


class Unverified(Exception):
    """The comparison could not be made; the message says what is missing."""


@dataclass
class PageResult:
    page: int
    status: str
    #: Share of pixels that differ between the releases, and between two printings of one release.
    changed: float = 0.0
    noise: float = 0.0
    #: Distance from Hancom's page before and now; ``None`` without Hancom's page.
    before: float | None = None
    now: float | None = None
    images: list[str] = field(default_factory=list)


@dataclass
class DocumentResult:
    name: str
    pages: list[PageResult] = field(default_factory=list)
    hancom_pages: int | None = None
    error: str | None = None
    #: Faces Chromium drew with, before and now: a fallback face shows here.
    fonts: dict[str, list[str]] = field(default_factory=dict)


def _install(requirements: list[str], where: Path) -> Path:
    python = where / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    uv = shutil.which("uv")
    commands = (
        [[uv, "venv", "-q", str(where)], [uv, "pip", "install", "-q", "--python", str(python), *requirements]]
        if uv else
        [[sys.executable, "-m", "venv", str(where)], [str(python), "-m", "pip", "install", "-q", *requirements]]
    )
    for command in commands:
        done = subprocess.run(command, check=False, capture_output=True, text=True)
        if done.returncode:
            raise Unverified(f"the baseline could not be installed: {done.stderr.strip()[-400:]}")
    return python


def render(python: Path | str, documents: list[Path], scratch: Path) -> dict[str, Any]:
    """The page HTML the release installed for *python* makes of *documents*."""

    out = scratch / "pages.json"
    out.unlink(missing_ok=True)
    try:
        # -I: neither this checkout nor PYTHONPATH may stand in for the release being measured
        done = subprocess.run([str(python), "-I", "-c", _WORKER, str(out), *map(str, documents)],
                              check=False, capture_output=True, text=True, cwd=scratch)
    except OSError as error:
        raise Unverified(f"{python} could not be run: {error}") from error
    if done.returncode or not out.exists():
        raise Unverified(f"{python} could not render: {done.stderr.strip()[-400:]}")
    return json.loads(out.read_text(encoding="utf-8"))


def _raster(page: Any) -> Image:
    from PIL import Image

    pixmap = page.get_pixmap(dpi=DPI, alpha=False)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def print_pages(pages: list[dict[str, Any]], browser: Any) -> tuple[list[Image], set[str]]:
    """Each page printed by *browser*, as an image, and the faces it was drawn with."""

    import pymupdf

    images, fonts = [], set()
    for page in pages:
        tab = browser.new_page()
        try:
            tab.set_content(page["html"], wait_until="load")
            tab.add_style_tag(content=_PRINT_CSS)
            data = tab.pdf(width=f"{page['width_mm']}mm", height=f"{page['height_mm']}mm",
                           print_background=True, page_ranges="1")
        finally:
            tab.close()
        with pymupdf.open(stream=data, filetype="pdf") as printed:
            images.append(_raster(printed[0]))
            fonts |= {font[3].split("+")[-1] for font in printed[0].get_fonts()}
    return images, fonts


def _same_size(one: Image, other: Image) -> tuple[Image, Image]:
    from PIL import Image

    size = (max(one.width, other.width), max(one.height, other.height))
    grown = []
    for image in (one, other):
        if image.size != size:
            page = Image.new("RGB", size, "white")
            page.paste(image, (0, 0))
            image = page
        grown.append(image)
    return grown[0], grown[1]


def _seen(difference: Image) -> Image:
    """White where any channel of *difference* is seen."""

    from PIL import ImageChops

    red, green, blue = difference.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 255 if v > _SEEN else 0)


def _share(mask: Image) -> float:
    return mask.histogram()[255] / (mask.width * mask.height)


def difference(one: Image, other: Image) -> tuple[float, Image]:
    """The share of pixels that differ between two pages, and where."""

    from PIL import ImageChops

    mask = _seen(ImageChops.difference(*_same_size(one, other)))
    return _share(mask), mask


def distance(page: Image, reference: Image) -> float:
    """How far *page* is from *reference*: the share of pixels, looking from each side, outside the range
    of colours the other has within ``_REACH_MM``."""

    from PIL import ImageChops, ImageFilter

    page, reference = _same_size(page, reference)
    window = 2 * round(_REACH_MM * DPI / 25.4) + 1
    shares = []
    for image, other in ((page, reference), (reference, page)):
        above = ImageChops.subtract(image, other.filter(ImageFilter.MaxFilter(window)))
        below = ImageChops.subtract(other.filter(ImageFilter.MinFilter(window)), image)
        shares.append(_share(_seen(ImageChops.lighter(above, below))))
    return sum(shares)


def judge(page: int, before: Image | None, now: Image | None, again: Image | None,
          hancom: Image | None, tolerance: float) -> PageResult:
    """One page of the two releases; ``None`` for a page a side does not have.  *again* is *now* printed
    a second time."""

    from PIL import Image

    noise = difference(now, again)[0] if now is not None and again is not None else 0.0
    if before is not None and now is not None:
        changed = difference(before, now)[0]
        if changed <= noise:
            return PageResult(page, "same", changed, noise)
    else:
        changed = 1.0
    if hancom is None:
        return PageResult(page, "unjudged", changed, noise)
    blank = Image.new("RGB", hancom.size, "white")
    was, is_now = distance(before or blank, hancom), distance(now or blank, hancom)
    # a page Hancom has and one side lacks is wrong whatever little it holds
    if (before is None) != (now is None):
        status = "worse" if now is None else "better"
    elif is_now > was + tolerance:
        status = "worse"
    else:
        status = "better" if is_now < was else "as-far"
    return PageResult(page, status, changed, noise, was, is_now)


def _keep(result: PageResult, sides: dict[str, Image | None], out: Path, name: str) -> None:
    before, now = sides["before"], sides["now"]
    pictures = {side: image for side, image in sides.items() if image is not None}
    if before is not None and now is not None:
        pictures["difference"] = difference(before, now)[1]
    out.mkdir(parents=True, exist_ok=True)
    for side, image in pictures.items():
        path = out / f"{name}.p{result.page}.{side}.png"
        image.save(path)
        result.images.append(path.name)


def compare_document(path: Path, before: dict[str, Any], now: dict[str, Any], browser: Any, *,
                     tolerance: float, out: Path | None) -> DocumentResult:
    import pymupdf

    result = DocumentResult(path.stem)
    for side, rendered in (("baseline", before), ("candidate", now)):
        if "error" in rendered:
            result.error = f"{side}: {rendered['error']}"
            return result
    old, old_fonts = print_pages(before["pages"], browser)
    new, new_fonts = print_pages(now["pages"], browser)
    again, _ = print_pages(now["pages"], browser)
    result.fonts = {"before": sorted(old_fonts), "now": sorted(new_fonts)}
    hancom: list[Image] = []
    if path.with_suffix(".pdf").exists():
        with pymupdf.open(path.with_suffix(".pdf")) as document:
            hancom = [_raster(page) for page in document]
        result.hancom_pages = len(hancom)

    def at(pages: list[Image], index: int) -> Image | None:
        return pages[index] if index < len(pages) else None

    for index in range(max(len(old), len(new))):
        sides = {"before": at(old, index), "now": at(new, index), "hancom": at(hancom, index)}
        if hancom and sides["hancom"] is None and (sides["before"] is None or sides["now"] is None):
            # a page past Hancom's last: new is one too many, gone is one fewer
            page = PageResult(index + 1, "worse" if sides["before"] is None else "better", 1.0)
        else:
            page = judge(index + 1, sides["before"], sides["now"], at(again, index), sides["hancom"], tolerance)
        if out is not None and page.status != "same":
            _keep(page, sides, out, path.stem)
        result.pages.append(page)
    return result


def exit_code(results: list[DocumentResult]) -> int:
    """What ``--check`` ends with: 1 for a page that got worse, 2 for anything left unverified, else 0."""

    statuses = {page.status for result in results for page in result.pages}
    if "worse" in statuses:
        return 1
    if not statuses or "unjudged" in statuses or any(result.error for result in results):
        return 2
    return 0


def _print(results: list[DocumentResult], conditions: dict[str, Any]) -> None:
    for side in ("baseline", "candidate"):
        print(f"{side:10} " + ", ".join(f"{name} {number}" for name, number in conditions[side].items()))
    print(f"{'browser':10} Chromium {conditions['chromium']}, {conditions['dpi']} dpi")
    for result in results:
        if result.error:
            print(f"{result.name}: unverified, {result.error}")
            continue
        counts = Counter(page.status for page in result.pages)
        print(f"{result.name}: " + ", ".join(f"{status} {count}" for status, count in counts.items())
              + ("" if result.hancom_pages is not None else " (no Hancom PDF)"))
        if result.fonts["before"] != result.fonts["now"]:
            print(f"    faces: {', '.join(result.fonts['before'])} -> {', '.join(result.fonts['now'])}")
        for page in result.pages:
            if page.status == "same":
                continue
            line = f"    p{page.page} {page.status}: {page.changed:.3%} of the page changed (noise {page.noise:.3%})"
            if page.before is not None and page.now is not None:
                line += f", from Hancom {page.before:.3%} -> {page.now:.3%}"
            print(line)
    compared = [result for result in results if not result.error]
    print(f"compared {len(compared)} documents, {sum(len(result.pages) for result in compared)} pages; "
          f"unverified {len(results) - len(compared)} documents, "
          f"{sum(page.status == 'unjudged' for result in compared for page in result.pages)} changed pages")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    baseline = parser.add_mutually_exclusive_group(required=True)
    baseline.add_argument("--baseline", nargs="+", metavar="REQUIREMENT",
                          help="the earlier release to install apart, e.g. python-hwpx-automation==8.3.3 "
                               "python-hwpx==7.4.0")
    baseline.add_argument("--baseline-python", help="the Python of an environment that has the earlier release")
    parser.add_argument("--candidate-python", default=sys.executable,
                        help="the Python of the environment to measure (default: this one)")
    parser.add_argument("--tolerance", type=float, default=0.0,
                        help="how much farther from Hancom (share of the page, 0.001 is 0.1%%) a page may move")
    parser.add_argument("--out", type=Path, help="write report.json and the images of the changed pages here")
    parser.add_argument("--check", action="store_true", help="end with 1 on a worse page, 2 on anything unverified")
    parser.add_argument("--chromium", help="a Chromium to use when Playwright has none of its own")
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except Unverified as missing:
        print(f"unverified: {missing}")
        return 2 if args.check else 0


def _run(args: argparse.Namespace) -> int:
    documents = sorted(path.resolve() for path in args.directory.glob("*.hwpx"))
    if not documents:
        raise Unverified(f"no .hwpx in {args.directory}")
    try:
        import PIL.Image  # noqa: F401
        import pymupdf  # noqa: F401
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise Unverified(f"{error.name} is not installed") from error

    with tempfile.TemporaryDirectory() as temporary:
        scratch = Path(temporary)
        python = args.baseline_python or _install(args.baseline, scratch / "baseline")
        before = render(python, documents, scratch)
        now = render(args.candidate_python, documents, scratch)
    results = []
    with sync_playwright() as playwright:
        try:
            try:
                browser = playwright.chromium.launch()
            except Error:  # a Chromium installed apart from this Playwright
                browser = playwright.chromium.launch(executable_path=args.chromium or "/opt/pw-browsers/chromium")
        except Error as error:
            raise Unverified(f"no Chromium: {str(error).splitlines()[0]}") from error
        conditions = {"baseline": before["versions"], "candidate": now["versions"],
                      "chromium": browser.version, "dpi": DPI, "tolerance": args.tolerance}
        for path in documents:
            results.append(compare_document(path, before["documents"][str(path)], now["documents"][str(path)],
                                            browser, tolerance=args.tolerance, out=args.out))
        browser.close()
    _print(results, conditions)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "report.json").write_text(
            json.dumps({"conditions": conditions, "documents": [asdict(result) for result in results]},
                       ensure_ascii=False, indent=1), encoding="utf-8")
    return exit_code(results) if args.check else 0


if __name__ == "__main__":
    sys.exit(main())
