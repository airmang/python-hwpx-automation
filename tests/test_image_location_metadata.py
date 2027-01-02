# SPDX-License-Identifier: Apache-2.0
"""Privacy check: location (GPS) tags left in embedded pictures (#363).

The pictures are synthetic and the coordinates made up. No test reads a coordinate back: the
check reports presence only, and the tests assert the made-up values never appear in a result.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.image_metadata import (
    image_location_status, scan_image_location_metadata,
)
from hwpx_automation.server import scan_personal_info

#: Made-up degrees/minutes/seconds, chosen to be recognisable if they ever leaked into a result.
_LATITUDE = (77, 13, 4711)
_LONGITUDE = (166, 41, 9973)


def _tiff(*, gps: bool, version_only: bool = False, order: str = "<") -> bytes:
    """A minimal EXIF TIFF: IFD0 with Orientation and, optionally, a GPS directory."""
    mark = b"II" if order == "<" else b"MM"
    entries = [(0x0112, 3, 1, 1 if order == "<" else 1 << 16)]
    if gps or version_only:
        entries.append((0x8825, 4, 1, 0))  # offset patched below
    ifd0_size = 2 + 12 * len(entries) + 4
    gps_offset = 8 + ifd0_size
    body = mark + struct.pack(order + "HI", 42, 8) + struct.pack(order + "H", len(entries))
    for tag, kind, count, value in entries:
        body += struct.pack(order + "HHII", tag, kind, count, gps_offset if tag == 0x8825 else value)
    body += struct.pack(order + "I", 0)
    if version_only:
        body += struct.pack(order + "H", 1) + struct.pack(order + "HHI4s", 0, 1, 4, b"\x02\x03\x00\x00")
        body += struct.pack(order + "I", 0)
    elif gps:
        data_offset = gps_offset + 2 + 12 * 4 + 4
        body += struct.pack(order + "H", 4)
        body += struct.pack(order + "HHI4s", 1, 2, 2, b"N\x00\x00\x00")
        body += struct.pack(order + "HHII", 2, 5, 3, data_offset)
        body += struct.pack(order + "HHI4s", 3, 2, 2, b"E\x00\x00\x00")
        body += struct.pack(order + "HHII", 4, 5, 3, data_offset + 24)
        body += struct.pack(order + "I", 0)
        for value in (*_LATITUDE, *_LONGITUDE):
            body += struct.pack(order + "II", value, 1)
    return body


def _jpeg(exif: bytes | None = None, xmp: bytes | None = None) -> bytes:
    pillow = pytest.importorskip("PIL.Image")
    stream = io.BytesIO()
    pillow.new("RGB", (16, 12), "gray").save(stream, "JPEG")
    plain = stream.getvalue()
    extra = b""
    if exif is not None:
        payload = b"Exif\x00\x00" + exif
        extra += b"\xFF\xE1" + struct.pack(">H", len(payload) + 2) + payload
    if xmp is not None:
        payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp
        extra += b"\xFF\xE1" + struct.pack(">H", len(payload) + 2) + payload
    return plain[:2] + extra + plain[2:]


def _png(exif: bytes | None = None) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    body = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    if exif is not None:
        body += chunk(b"eXIf", exif)
    return body + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00")) + chunk(b"IEND", b"")


def _document(path: Path, pictures: dict[str, bytes], *, leftovers: dict[str, bytes] | None = None) -> Path:
    """A saved report whose body holds *pictures*; *leftovers* stay in the package unused."""
    document = HwpxDocument.new()
    document.add_paragraph("활동 사진")
    for name, data in pictures.items():
        document.add_picture(data, name.rsplit(".", 1)[1], width_mm=40, height_mm=30)
    for name, data in (leftovers or {}).items():
        document.media.add_image(data, name.rsplit(".", 1)[1])
    document.save(path)
    return path


def _leaks(result: object) -> bool:
    text = json.dumps(result, ensure_ascii=False, default=str)
    return any(str(value) in text for value in (4711, 9973, "166", "77,"))


@pytest.mark.parametrize("data, expected", [
    (lambda: _jpeg(_tiff(gps=True)), ("location_present", "jpeg")),
    (lambda: _jpeg(_tiff(gps=True, order=">")), ("location_present", "jpeg")),
    (lambda: _jpeg(_tiff(gps=False)), ("no_location", "jpeg")),
    (lambda: _jpeg(_tiff(gps=False, version_only=True)), ("no_location", "jpeg")),
    (lambda: _jpeg(), ("no_location", "jpeg")),
    (lambda: _jpeg(xmp=b'<x:xmpmeta><rdf:Description exif:GPSLatitude="77,13.0N"/></x:xmpmeta>'),
     ("location_present", "jpeg")),
    (lambda: _png(_tiff(gps=True)), ("location_present", "png")),
    (lambda: _png(), ("no_location", "png")),
    (lambda: _tiff(gps=True), ("location_present", "tiff")),
    (lambda: b"BM" + b"\x00" * 60, ("no_location", "bmp")),
    (lambda: _jpeg(_tiff(gps=True))[:40], ("damaged", "jpeg")),
    (lambda: _jpeg(b"II*\x00\xff\xff\xff\x7f"), ("damaged", "jpeg")),
    (lambda: _png(_tiff(gps=True))[:-20], ("damaged", "png")),
    (lambda: b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40, ("unsupported_format", "heic")),
    (lambda: b"<svg xmlns='http://www.w3.org/2000/svg'/>", ("unsupported_format", "")),
])
def test_each_picture_state_is_told_apart(data, expected: tuple[str, str]) -> None:
    assert image_location_status(data()) == expected


def test_pictures_in_use_and_left_in_the_package_are_told_apart(tmp_path: Path) -> None:
    tagged, clean = _jpeg(_tiff(gps=True)), _jpeg(_tiff(gps=False))
    path = _document(tmp_path / "report.hwpx", {"a.jpg": tagged, "b.jpg": clean},
                     leftovers={"c.jpg": _jpeg(_tiff(gps=True, order=">"))})
    with zipfile.ZipFile(path) as package:  # the saved file still holds the tags under test
        stored = [package.read(name) for name in package.namelist() if name.startswith("BinData/")]
    assert tagged in stored and len(stored) == 3
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = scan_image_location_metadata(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    by_status = {(entry["status"], entry["usedInDocument"]) for entry in report["images"]}
    assert by_status == {("location_present", True), ("no_location", True), ("location_present", False)}
    assert (report["imageCount"], report["withLocation"]) == (3, 2)
    assert (report["withLocationInUse"], report["withLocationUnused"], report["notChecked"]) == (1, 1, 0)
    assert all(entry["image"] and entry["part"].startswith("BinData/") for entry in report["images"])
    assert report["locationValuesReturned"] is False and not _leaks(report)


def test_the_privacy_scan_reports_presence_only(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with_tags = _document(tmp_path / "tagged.hwpx", {"a.jpg": _jpeg(_tiff(gps=True))})
    without = _document(tmp_path / "clean.hwpx", {"a.jpg": _jpeg(_tiff(gps=False))})
    before = hashlib.sha256(with_tags.read_bytes()).hexdigest()
    with caplog.at_level(logging.DEBUG):
        tagged = scan_personal_info(str(with_tags))
        clean = scan_personal_info(str(without))
    assert hashlib.sha256(with_tags.read_bytes()).hexdigest() == before
    # The body text is the same and has no personal data: only the picture differs.
    assert tagged["total"] == clean["total"] == 0
    assert tagged["imageMetadata"]["withLocation"] == 1 and clean["imageMetadata"]["withLocation"] == 0
    found = tagged["imageMetadata"]["imagesWithLocation"]
    assert [(entry["status"], entry["usedInDocument"]) for entry in found] == [("location_present", True)]
    assert set(found[0]) == {"image", "part", "format", "usedInDocument", "status"}
    assert clean["imageMetadata"]["imagesWithLocation"] == []
    assert not _leaks(tagged) and not any(str(value) in caplog.text for value in (4711, 9973))
    assert "imageMetadata" not in scan_personal_info(text="글만 검사")


def test_pictures_that_cannot_be_checked_are_not_reported_clean(tmp_path: Path) -> None:
    path = _document(tmp_path / "mixed.hwpx", {"a.jpg": _jpeg(_tiff(gps=False))})
    broken = _jpeg(_tiff(gps=True))[:40]
    with zipfile.ZipFile(path, "a") as package:
        package.writestr("BinData/broken.jpg", broken)
        package.writestr("BinData/photo.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40)
        package.writestr("BinData/big.jpg", _jpeg(_tiff(gps=True)) + b"\x00" * 4096)
        package.writestr("BinData/object.ole", b"\xD0\xCF\x11\xE0" + b"\x00" * 64)
    report = scan_image_location_metadata(path, max_image_bytes=2048)
    status = {entry["part"]: entry["status"] for entry in report["images"]}
    assert status["BinData/broken.jpg"] == "damaged"
    assert status["BinData/photo.heic"] == "unsupported_format"
    assert status["BinData/big.jpg"] == "limit_exceeded"
    assert "BinData/object.ole" not in status  # not a picture
    assert report["notChecked"] == 3 and report["withLocation"] == 0
    assert all("reason" in entry for entry in report["images"] if entry["status"] != "no_location")
    capped = scan_image_location_metadata(path, max_images=1)
    assert sum(entry["status"] == "limit_exceeded" for entry in capped["images"]) == len(capped["images"]) - 1

    scanned = scan_personal_info(str(path))
    assert scanned["imageMetadata"]["notChecked"] == 2  # the default size limit admits big.jpg
    assert scanned["imageMetadata"]["withLocation"] == 1
    reasons = [item["reason"] for item in scanned["notScanned"] if item["place"] == "image_metadata"]
    assert len(reasons) == 1 and "damaged" in reasons[0] and "unsupported_format" in reasons[0]
    assert not _leaks(scanned)


def test_a_file_that_is_not_a_package_is_refused_not_passed(tmp_path: Path) -> None:
    path = tmp_path / "old.hwp"
    path.write_bytes(b"\xD0\xCF\x11\xE0" + b"\x00" * 512)
    with pytest.raises(ValueError, match="not an HWPX"):
        scan_image_location_metadata(path)


# -- PNG text chunks, compressed or not (#405) ---------------------------------------------------------

_PNG_XMP = b'<rdf:Description exif:GPSLatitude="77,13.0N" exif:GPSLongitude="166,41E"/>'
_PNG_PLAIN = b'<rdf:Description tiff:Make="Cam"/>'


def png_with_text(*chunks: tuple[bytes, bytes], exif: bytes | None = None) -> bytes:
    plain = _png(exif)
    extra = b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        for kind, data in chunks
    )
    return plain[:33] + extra + plain[33:]  # after the signature and IHDR


def ztxt(text: bytes, *, method: int = 0) -> tuple[bytes, bytes]:
    return b"zTXt", b"XML:com.adobe.xmp\x00" + bytes([method]) + zlib.compress(text)


def itxt(text: bytes, *, compressed: bool, method: int = 0) -> tuple[bytes, bytes]:
    body = zlib.compress(text) if compressed else text
    return b"iTXt", b"XML:com.adobe.xmp\x00" + bytes([compressed, method]) + b"ko\x00\xec\x9c\x84\x00" + body


@pytest.mark.parametrize("chunk, status", [
    (ztxt(_PNG_XMP), "location_present"),
    (itxt(_PNG_XMP, compressed=True), "location_present"),
    (itxt(_PNG_XMP, compressed=False), "location_present"),
    (ztxt(_PNG_PLAIN), "no_location"),
    (itxt(_PNG_PLAIN, compressed=True), "no_location"),
    (itxt(_PNG_PLAIN, compressed=False), "no_location"),
    ((b"zTXt", ztxt(_PNG_XMP)[1][:-12]), "damaged"),  # the stream is cut short
    ((b"zTXt", b"k\x00\x00not zlib"), "damaged"),
    ((b"zTXt", b"no separator"), "damaged"),
    ((b"iTXt", b"k\x00\x01\x00only-language"), "damaged"),
    (ztxt(_PNG_XMP, method=9), "unsupported_format"),
    (ztxt(bytes(17 * 1024 * 1024)), "limit_exceeded"),
])
def test_png_text_is_read_or_told_as_not_read(chunk: tuple[bytes, bytes], status: str) -> None:
    assert image_location_status(png_with_text(chunk)) == (status, "png")


def test_png_text_limits_count_over_the_whole_picture() -> None:
    nine = ztxt(bytes(9 * 1024 * 1024))
    assert image_location_status(png_with_text(nine))[0] == "no_location"
    assert image_location_status(png_with_text(nine, nine))[0] == "limit_exceeded"
    assert image_location_status(png_with_text(*[ztxt(b"x")] * 257))[0] == "limit_exceeded"


def test_a_location_found_elsewhere_wins_over_text_that_was_not_read() -> None:
    bad = (b"zTXt", b"k\x00\x00not zlib")
    assert image_location_status(png_with_text(bad, ztxt(_PNG_XMP)))[0] == "location_present"
    assert image_location_status(png_with_text(bad, exif=_tiff(gps=True)))[0] == "location_present"


def test_unread_png_text_is_counted_as_not_checked(tmp_path: Path) -> None:
    path = _document(tmp_path / "d.hwpx", {"a.png": png_with_text((b"zTXt", b"k\x00\x00not zlib"))})
    result = scan_image_location_metadata(path)
    assert result["notChecked"] == 1 and result["withLocation"] == 0
