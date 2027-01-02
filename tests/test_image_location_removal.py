# SPDX-License-Identifier: Apache-2.0
"""A copy whose pictures lost their location tags and nothing else. Coordinates are made up."""
from __future__ import annotations

import hashlib
import io
import json
import struct
import zipfile
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.image_location_removal import main, remove_image_locations, strip_image_location
from hwpx_automation.image_metadata import image_location_status, scan_image_location_metadata
from test_image_location_metadata import (
    _LATITUDE, _LONGITUDE, _document, _jpeg, _leaks, _png, _tiff, itxt, png_with_text, ztxt,
)

_XMP = (b'<x:xmpmeta><rdf:Description exif:GPSLatitude="77,13.0N" exif:GPSLongitude=\'166,41E\' tiff:Make="Cam">'
        b"<exif:GPSAltitude>12/1</exif:GPSAltitude></rdf:Description></x:xmpmeta>")


def _webp(*chunks: tuple[bytes, bytes]) -> bytes:
    body = b"".join(kind + struct.pack("<I", len(data)) + data + b"\x00" * (len(data) & 1) for kind, data in chunks)
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body


@pytest.mark.parametrize("picture", [
    lambda: _jpeg(_tiff(gps=True)), lambda: _jpeg(_tiff(gps=True, order=">")), lambda: _jpeg(xmp=_XMP),
    lambda: _jpeg(_tiff(gps=True), _XMP), lambda: _png(_tiff(gps=True)), lambda: _tiff(gps=True),
    lambda: _webp((b"EXIF", _tiff(gps=True)), (b"XMP ", _XMP)),
])
def test_the_location_goes_and_the_length_stays(picture) -> None:
    before = picture()
    assert image_location_status(before)[0] == "location_present"
    after = strip_image_location(before)
    assert after is not None and len(after) == len(before)
    assert image_location_status(after) == ("no_location", image_location_status(before)[1])
    for order in "<>":  # the numbers are gone from the bytes, not only the tag that pointed at them
        for value in (_LATITUDE[2], _LONGITUDE[2]):
            assert struct.pack(order + "II", value, 1) not in after
    assert b"77,13" not in after and b"166,41" not in after


@pytest.mark.parametrize("order", ["<", ">"])
def test_pixels_orientation_and_other_tags_stay(order: str) -> None:
    image = pytest.importorskip("PIL.Image")
    before = _jpeg(_tiff(gps=True, order=order), _XMP)
    after = strip_image_location(before)
    assert after is not None and b'tiff:Make="Cam"' in after
    old, new = image.open(io.BytesIO(before)), image.open(io.BytesIO(after))
    assert old.tobytes() == new.tobytes()
    assert old.getexif()[0x0112] == new.getexif()[0x0112] == 1
    assert dict(old.getexif().get_ifd(0x8825)) and not dict(new.getexif().get_ifd(0x8825))
    image.open(io.BytesIO(strip_image_location(_png(_tiff(gps=True))) or b"")).load()  # the PNG checksum still holds


def test_the_tag_after_the_gps_pointer_moves_up_intact() -> None:
    gps = struct.pack("<H", 1) + struct.pack("<HHI4s", 1, 2, 2, b"N\x00\x00\x00") + struct.pack("<I", 0)
    start = 8 + 2 + 36 + 4
    data = (b"II" + struct.pack("<HI", 42, 8) + struct.pack("<H", 3) + struct.pack("<HHII", 0x0112, 3, 1, 6)
            + struct.pack("<HHII", 0x8825, 4, 1, start) + struct.pack("<HHII", 0x9C9B, 4, 1, 1234)
            + struct.pack("<I", 777) + gps)
    after = strip_image_location(data)
    assert after is not None and struct.unpack_from("<H", after, 8)[0] == 2
    assert struct.unpack_from("<HHII", after, 10) == (0x0112, 3, 1, 6)
    assert struct.unpack_from("<HHIII", after, 22) == (0x9C9B, 4, 1, 1234, 777)
    assert after[start:start + 14] == bytes(14)


def test_pictures_without_location_or_unreadable_ones() -> None:
    clean = _jpeg(_tiff(gps=False))
    assert strip_image_location(clean) == clean
    assert strip_image_location(_jpeg(_tiff(gps=True))[:40]) is None
    assert strip_image_location(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40) is None


def test_the_copy_differs_only_in_the_tagged_pictures(tmp_path: Path) -> None:
    source, output = tmp_path / "report.hwpx", tmp_path / "share.hwpx"
    _document(source, {"a.jpg": _jpeg(_tiff(gps=True)), "b.jpg": _jpeg(_tiff(gps=False))},
              leftovers={"c.jpg": _jpeg(_tiff(gps=True, order=">"))})
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    result = remove_image_locations(source, output)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert (result["status"], result["ok"], result["output"]) == ("removed", True, str(output))
    assert sorted(entry["usedInDocument"] for entry in result["cleaned"]) == [False, True] and not _leaks(result)
    assert scan_image_location_metadata(output)["withLocation"] == 0
    changed = {entry["part"] for entry in result["cleaned"]}
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(output) as new:
        assert old.namelist() == new.namelist()
        assert [info.compress_type for info in old.infolist()] == [info.compress_type for info in new.infolist()]
        assert {name for name in old.namelist() if old.read(name) != new.read(name)} == changed
    with HwpxDocument.open(output) as reopened:
        assert "활동 사진" in [paragraph.text for paragraph in reopened.paragraphs]


def test_nothing_to_remove_writes_no_file(tmp_path: Path) -> None:
    source = _document(tmp_path / "clean.hwpx", {"a.jpg": _jpeg(_tiff(gps=False))})
    result = remove_image_locations(source, tmp_path / "out.hwpx")
    assert (result["status"], result["ok"], result["output"]) == ("nothing_to_remove", True, None)
    assert not (tmp_path / "out.hwpx").exists()


def test_a_picture_that_cannot_be_read_is_never_called_clean(tmp_path: Path) -> None:
    source = _document(tmp_path / "mixed.hwpx", {"a.jpg": _jpeg(_tiff(gps=True))},
                       leftovers={"b.jpg": _jpeg(_tiff(gps=True))[:40]})
    result = remove_image_locations(source, tmp_path / "out.hwpx")
    assert (result["status"], result["ok"], len(result["cleaned"]), len(result["notCleaned"])) == ("partial", False, 1, 1)
    assert result["notCleaned"][0]["reason"] and (tmp_path / "out.hwpx").exists()


def _run(*arguments: object) -> tuple[int, str]:
    out = io.StringIO()
    return main(["remove-photo-location", *map(str, arguments)], prog="hwpx", stdout=out, stderr=io.StringIO()), out.getvalue()


def test_the_command_never_replaces_a_file(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    source = _document(tmp_path / "report.hwpx", {"a.jpg": _jpeg(_tiff(gps=True))})
    before = source.read_bytes()
    code, text = _run(source, "--out", source, "--json")
    assert code == 2 and json.loads(text)["error"]["code"] == "output_exists" and source.read_bytes() == before
    assert hwpx_main(["remove-photo-location", str(source), "--out", str(tmp_path / "o.hwpx")],
                     stdout=io.StringIO(), stderr=io.StringIO()) == 0
    code, text = _run(source, "--out", tmp_path / "p.hwpx")
    assert code == 0 and "1장에서 지웠습니다" in text
    other = tmp_path / "other.hwp"
    other.write_bytes(b"not a package")
    for arguments, expected in (((tmp_path / "x.hwpx", "--out", tmp_path / "q.hwpx"), "input_not_found"),
                                ((other, "--out", tmp_path / "q.hwpx"), "failed"), ((source,), "usage")):
        code, text = _run(*arguments, "--json")
        assert code == 2 and json.loads(text)["error"]["code"] == expected


def test_png_text_stored_as_it_is_is_cleaned_and_compressed_text_is_left_and_told(tmp_path: Path) -> None:
    stored = png_with_text(itxt(_XMP, compressed=False), ztxt(b"note"))
    cleaned = strip_image_location(stored)
    assert cleaned is not None and len(cleaned) == len(stored)
    assert image_location_status(cleaned) == ("no_location", "png")
    assert ztxt(b"note")[1] in cleaned  # the other text is as it was

    for chunk in (ztxt(_XMP), itxt(_XMP, compressed=True)):
        assert strip_image_location(png_with_text(chunk)) is None
    assert strip_image_location(png_with_text((b"iTXt", b"broken"), exif=_tiff(gps=True))) is None

    source = _document(tmp_path / "in.hwpx", {"a.png": png_with_text(ztxt(_XMP))})
    result = remove_image_locations(source, tmp_path / "out.hwpx")
    assert result["ok"] is False and result["status"] == "partial"
    assert len(result["notCleaned"]) == 1 and result["output"] is None
