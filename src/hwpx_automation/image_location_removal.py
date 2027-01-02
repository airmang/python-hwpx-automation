# SPDX-License-Identifier: Apache-2.0
"""Write a copy of an HWPX whose pictures no longer carry location (GPS) metadata.

:mod:`hwpx_automation.image_metadata` says whether a picture still holds where it was taken;
this module removes it. The source file is never changed: the result is a new file, and an
existing file is never replaced.

Only the location goes. The pixels, the orientation tag, the camera and date tags and the
picture's byte length stay as they were, so nothing is decoded or compressed again and the
document looks the same. Every other part of the package is copied byte for byte.

A picture the scan cannot read (HEIC, a damaged file, an encrypted one, one over the size
limit), and a PNG whose location sits in compressed text, which cannot be blanked without changing
its length, is copied as it is and named in ``notCleaned``; the result is then ``partial``, never
reported as clean. Manufacturer notes inside EXIF are not read, so a location a camera keeps
only there is not found. As in the scan, no coordinate is decoded, returned or logged.

    from hwpx_automation.image_location_removal import remove_image_locations

    result = remove_image_locations("activity.hwpx", "activity-share.hwpx")
    result["status"]     # "removed" | "nothing_to_remove" | "partial"

Command line: ``hwpx remove-photo-location activity.hwpx --out activity-share.hwpx``.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import struct
import sys
import zipfile
import zlib
from typing import Any, Sequence, TextIO

from hwpx.opc.security import ArchiveReader

from .image_metadata import (
    LOCATION_PRESENT, NO_LOCATION, NOT_CHECKED, _NotRead, image_location_status, png_compressed_text, scan_image_location_metadata,
)

__all__ = [
    "IMAGE_LOCATION_REMOVAL_VERSION",
    "main",
    "remove_image_locations",
    "strip_image_location",
]

IMAGE_LOCATION_REMOVAL_VERSION = "image-location-removal-v1"

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_USAGE = 2

_GPS_IFD_POINTER = 0x8825
_XMP_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"
#: Bytes per value of each TIFF field type.
_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
_XMP_GPS = (
    re.compile(rb"<([\w.-]+:GPS\w+)\b[^<>]*(?<!/)>.*?</\1\s*>", re.S),
    re.compile(rb"<[\w.-]+:GPS\w+\b[^<>]*/>"),
    re.compile(rb"[\w.-]+:GPS\w+\s*=\s*(?:\"[^\"]*\"|'[^']*')"),
)


# --- one picture --------------------------------------------------------------------------------


def _clear_tiff(data: bytearray, base: int) -> None:
    """Take the GPS directory out of the TIFF structure at *base*, keeping its length.

    The scan has already walked this structure, so its offsets are inside *data*.
    """
    endian = "<" if data[base:base + 2] == b"II" else ">"
    first = base + struct.unpack_from(endian + "I", data, base + 4)[0]
    count = struct.unpack_from(endian + "H", data, first)[0]
    index = 0
    while index < count:
        entry = first + 2 + index * 12
        tag, _kind, _count, value = struct.unpack_from(endian + "HHII", data, entry)
        if tag != _GPS_IFD_POINTER:
            index += 1
            continue
        _blank_directory(data, base, base + value, endian)
        # Close the gap in IFD0: later entries and the next-directory offset move up by one entry.
        end = min(first + 2 + count * 12 + 4, len(data))
        data[entry:end] = data[entry + 12:end] + bytes(min(12, end - entry))
        count -= 1
        struct.pack_into(endian + "H", data, first, count)


def _blank_directory(data: bytearray, base: int, start: int, endian: str) -> None:
    count = struct.unpack_from(endian + "H", data, start)[0]
    for index in range(count):
        _tag, kind, length, value = struct.unpack_from(endian + "HHII", data, start + 2 + index * 12)
        size = _TYPE_SIZES.get(kind, 1) * length
        low = base + value
        if size > 4 and low + size <= len(data):  # the value sits outside the entry
            data[low:low + size] = bytes(size)
    data[start:start + 2 + count * 12] = bytes(2 + count * 12)


def _clear_xmp(payload: bytes) -> bytes:
    for pattern in _XMP_GPS:
        payload = pattern.sub(lambda match: b" " * len(match.group(0)), payload)
    return payload


def _clear_jpeg(data: bytearray) -> None:
    position = 2
    while position + 4 <= len(data):
        marker = data[position + 1]
        if marker == 0xFF:
            position += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            position += 2
            continue
        if marker in (0xDA, 0xD9):
            return
        start, end = position + 4, position + 2 + struct.unpack_from(">H", data, position + 2)[0]
        if marker == 0xE1:
            _clear_block(data, start, end)
        position = end


def _clear_block(data: bytearray, start: int, end: int) -> None:
    """One metadata block: EXIF with or without its ``Exif`` header, or XMP text."""
    block = data[start:end]
    if block.startswith(b"Exif\x00\x00"):
        _clear_tiff(block, 6)
    elif block[:4] in (b"II*\x00", b"MM\x00*"):
        _clear_tiff(block, 0)
    else:
        block = bytearray(_clear_xmp(bytes(block)))
    data[start:end] = block


def _clear_png(data: bytearray) -> None:
    position = 8
    while position + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, position)
        start, end = position + 8, position + 8 + length
        # Compressed text stays: the scan of the result still finds its location, so nothing is called clean.
        stored = kind in (b"eXIf", b"tEXt") or (
            kind == b"iTXt" and png_compressed_text(kind, bytes(data[start:end])) is None
        )
        if stored:
            _clear_block(data, start, end)
            struct.pack_into(">I", data, end, zlib.crc32(data[position + 4:end]))
        if kind == b"IEND":
            return
        position = end + 4


def _clear_webp(data: bytearray) -> None:
    position = 12
    while position + 8 <= len(data):
        kind, length = struct.unpack_from("<4sI", data, position)
        start, end = position + 8, position + 8 + length
        if kind in (b"EXIF", b"XMP "):
            _clear_block(data, start, end)
        position = end + (length & 1)


def strip_image_location(data: bytes) -> bytes | None:
    """*data* without its location tags, the same length; ``None`` when they could not be removed.

    A picture that holds none comes back unchanged. One that cannot be read gives ``None``.
    """
    status, kind = image_location_status(data)
    if status != LOCATION_PRESENT:
        return data if status == NO_LOCATION else None
    cleaned = bytearray(data)
    try:
        if kind == "jpeg":
            _clear_jpeg(cleaned)
        elif kind == "png":
            _clear_png(cleaned)
        elif kind == "webp":
            _clear_webp(cleaned)
        elif kind == "tiff":
            _clear_tiff(cleaned, 0)
        else:  # GIF: the only place is its XMP text
            cleaned = bytearray(_clear_xmp(data))
    except (struct.error, IndexError, _NotRead):
        return None
    result = bytes(cleaned)
    if len(result) != len(data) or image_location_status(result) != (NO_LOCATION, kind):
        return None
    return result


# --- the document -------------------------------------------------------------------------------


def _rewrite(source: str, parts: set[str]) -> tuple[bytes, list[str], list[str]]:
    """``(new package bytes, cleaned parts, parts that could not be cleaned)``."""
    cleaned: list[str] = []
    failed: list[str] = []
    stream = io.BytesIO()
    with ArchiveReader(source) as package, zipfile.ZipFile(stream, "w") as archive:
        for info in package.infos():  # the original order: mimetype stays first and stored
            data = package.read(info)
            if info.filename in parts:
                stripped = strip_image_location(data)
                (failed if stripped is None else cleaned).append(info.filename)
                data = data if stripped is None else stripped
            entry = zipfile.ZipInfo(info.filename, info.date_time)
            entry.compress_type = info.compress_type
            entry.external_attr = info.external_attr
            archive.writestr(entry, data)
    return stream.getvalue(), cleaned, failed


def remove_image_locations(source: str | os.PathLike[str], output: str | os.PathLike[str]) -> dict[str, Any]:
    """Write *source* to *output* with the location tags taken out of its pictures.

    ``status`` is ``removed`` (every picture is clean), ``partial`` (written, but the pictures in
    ``notCleaned`` could not be read or cleaned) or ``nothing_to_remove`` (no picture had a
    location and all were read; **no file is written**). ``output`` is ``None`` when nothing was
    written. Pictures left in the package that no page shows are cleaned too.

    Raises :class:`ValueError` when *source* is not an HWPX package, and the package's
    existing-output refusal when a file is already at *output*.
    """
    from .workspace import publish_document_bytes

    source_path, output_path = os.fspath(source), os.fspath(output)
    scan = scan_image_location_metadata(source_path)
    targets = {entry["part"] for entry in scan["images"] if entry["status"] == LOCATION_PRESENT}
    not_cleaned = [{"image": entry["image"], "part": entry["part"], "reason": entry["reason"]}
                   for entry in scan["images"] if entry["status"] in NOT_CHECKED]
    cleaned: list[str] = []
    written = None
    if targets:
        payload, cleaned, failed = _rewrite(source_path, targets)
        images = {entry["part"]: entry["image"] for entry in scan["images"]}
        not_cleaned.extend({"image": images[part], "part": part, "reason": "위치 정보를 지우지 못해 그대로 두었다."}
                           for part in failed)
        if cleaned:
            written = str(publish_document_bytes(output_path, payload, if_exists="refuse").path)
    status = "partial" if not_cleaned else "removed" if cleaned else "nothing_to_remove"
    return {
        "report_version": IMAGE_LOCATION_REMOVAL_VERSION,
        "ok": not not_cleaned,
        "status": status,
        "output": written,
        "imageCount": scan["imageCount"],
        "cleaned": [{"image": entry["image"], "part": entry["part"], "usedInDocument": entry["usedInDocument"]}
                    for entry in scan["images"] if entry["part"] in cleaned],
        "notCleaned": not_cleaned,
        "locationValuesReturned": False,
    }


# --- command line -------------------------------------------------------------------------------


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
        prog=f"{prog} remove-photo-location" if prog else "remove-photo-location",
        description="Write a copy of a .hwpx whose pictures no longer carry location (GPS) metadata.",
        epilog=(
            "Exit status: 0 every picture is clean (no file is written when there was nothing to remove), "
            "1 some pictures could not be read or cleaned, 2 usage error or unreadable input."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx document to read (never changed)")
    parser.add_argument("--out", metavar="FILE", required=True, help="the copy to write; must not exist yet")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def _human(result: dict[str, Any]) -> str:
    lines = [f"사진 위치 정보: 그림 {result['imageCount']}장 중 {len(result['cleaned'])}장에서 지웠습니다."]
    if result["output"]:
        lines.append(f"새 파일: {result['output']}")
    else:
        lines.append("지운 것이 없어 새 파일을 만들지 않았습니다.")
    lines.extend(f"- [확인 못 함] {item['part']}: {item['reason']}" for item in result["notCleaned"])
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run ``remove-photo-location`` and return its exit status."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["remove-photo-location"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"report_version": IMAGE_LOCATION_REMOVAL_VERSION, "ok": False, "status": "error",
                                  "error": {"code": code, "message": message}}, ensure_ascii=False) + "\n")
        else:
            err.write(human)
        return EXIT_USAGE

    try:
        args = build_parser(prog).parse_args(arguments)
    except _Usage as usage:
        return fail("usage", usage.message, f"{usage.usage}{usage.message}\n")
    if not os.path.isfile(args.input):
        message = f"no such file: {args.input}"
        return fail("input_not_found", message, f"remove-photo-location: {message}\n")
    if os.path.lexists(args.out):
        message = f"output already exists: {args.out}"
        return fail("output_exists", message, f"remove-photo-location: {message}\n")
    try:
        result = remove_image_locations(args.input, args.out)
    except Exception as error:  # not a package, or the copy could not be written
        message = f"cannot make the copy: {error}"
        return fail("failed", message, f"remove-photo-location: {message}\n")
    out.write(json.dumps(result, ensure_ascii=False) + "\n" if as_json else _human(result))
    return EXIT_OK if result["ok"] else EXIT_PARTIAL


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
