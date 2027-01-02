# SPDX-License-Identifier: Apache-2.0
"""Whether the pictures inside an HWPX package still carry location (GPS) metadata.

A photo taken on a phone keeps where it was taken in its EXIF block, and inserting the photo
into a document keeps that block. This module reads the package as stored, never changes it,
and answers for each embedded picture only **whether** location tags are present. The
coordinates themselves are never decoded, returned, logged or put in an error message.

It is not face recognition or OCR, and it removes nothing.

Formats read without any picture decoder: JPEG (EXIF and XMP), PNG (``eXIf`` and XMP text,
compressed or not), WebP, TIFF and GIF (XMP). BMP, WMF and EMF cannot carry location tags. A picture in a format this
module does not read (HEIC, AVIF, SVG …), a damaged one, an encrypted one, and one over the
size limit are each reported as such, never as clean.
"""
from __future__ import annotations

import os
import re
import struct
import zipfile
import zlib
from pathlib import PurePosixPath
from typing import Any

from hwpx.opc.security import ArchiveReader

__all__ = [
    "IMAGE_LOCATION_SCAN_VERSION",
    "MAX_IMAGE_BYTES",
    "MAX_IMAGES",
    "image_location_status",
    "scan_image_location_metadata",
]

IMAGE_LOCATION_SCAN_VERSION = "image-location-scan-v1"

#: A picture larger than this is not read (``limit_exceeded``).
MAX_IMAGE_BYTES = 64 * 1024 * 1024
#: Pictures past this many are not read (``limit_exceeded``).
MAX_IMAGES = 2000
_MAX_XML_BYTES = 64 * 1024 * 1024
_MAX_IFD_ENTRIES = 4096
_MAX_CHUNKS = 100_000
#: Compressed PNG text past these, counted over one picture, is not inflated (``limit_exceeded``).
_MAX_INFLATED_TEXT_BYTES = 16 * 1024 * 1024
_MAX_COMPRESSED_TEXTS = 256

LOCATION_PRESENT = "location_present"
NO_LOCATION = "no_location"
UNSUPPORTED_FORMAT = "unsupported_format"
DAMAGED = "damaged"
LIMIT_EXCEEDED = "limit_exceeded"
ENCRYPTED = "encrypted"

#: Statuses that mean "this picture was not checked".
NOT_CHECKED = frozenset({UNSUPPORTED_FORMAT, DAMAGED, LIMIT_EXCEEDED, ENCRYPTED})

_GPS_IFD_POINTER = 0x8825
_GPS_VERSION_ID = 0
_XMP_LOCATION = re.compile(rb"GPS(?:Latitude|Longitude|Altitude|DestLatitude|DestLongitude)")
_PICTURE_EXTENSIONS = frozenset({
    "jpg", "jpeg", "jpe", "jfif", "png", "gif", "bmp", "dib", "tif", "tiff", "webp", "heic", "heif", "avif",
    "wmf", "emf", "svg", "ico", "jp2", "jxl", "pcx", "psd", "raw", "dng", "cr2", "nef", "arw",
})


class _Damaged(Exception):
    """The picture's own structure is broken where the metadata would be."""


class _NotRead(Exception):
    """A part of the picture that may hold a location was not read; ``status`` says why."""

    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


def _tiff_has_location(data: bytes, base: int) -> bool:
    """Whether the TIFF structure at *base* has a GPS directory holding more than its version."""
    if len(data) < base + 8:
        raise _Damaged
    order = data[base:base + 2]
    if order == b"II":
        endian = "<"
    elif order == b"MM":
        endian = ">"
    else:
        raise _Damaged
    if struct.unpack_from(endian + "H", data, base + 2)[0] != 42:
        raise _Damaged

    def entries(offset: int) -> list[tuple[int, int, int, int]]:
        start = base + offset
        if offset < 8 or start + 2 > len(data):
            raise _Damaged
        count = struct.unpack_from(endian + "H", data, start)[0]
        if count > _MAX_IFD_ENTRIES or start + 2 + count * 12 > len(data):
            raise _Damaged
        return [struct.unpack_from(endian + "HHII", data, start + 2 + index * 12) for index in range(count)]

    first = struct.unpack_from(endian + "I", data, base + 4)[0]
    for tag, _kind, _count, value in entries(first):
        if tag == _GPS_IFD_POINTER:
            return any(gps_tag != _GPS_VERSION_ID for gps_tag, *_ in entries(value))
    return False


def _jpeg(data: bytes) -> bool:
    position = 2
    found = False
    while position + 4 <= len(data):
        if data[position] != 0xFF:
            raise _Damaged
        marker = data[position + 1]
        if marker == 0xFF:  # fill byte
            position += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            position += 2
            continue
        if marker in (0xDA, 0xD9):  # image data begins, or the image ends: no metadata after
            return found
        length = struct.unpack_from(">H", data, position + 2)[0]
        if length < 2 or position + 2 + length > len(data):
            raise _Damaged
        payload = data[position + 4:position + 2 + length]
        if marker == 0xE1:
            if payload.startswith(b"Exif\x00\x00"):
                found = _tiff_has_location(payload, 6) or found
            elif payload.startswith(b"http://ns.adobe.com/xap/1.0/\x00") and _XMP_LOCATION.search(payload):
                found = True
        position += 2 + length
    raise _Damaged  # ran out before the image data


def png_compressed_text(kind: bytes, payload: bytes) -> bytes | None:
    """The zlib stream of a PNG text chunk; None when its text is stored as it is."""
    _keyword, mark, rest = payload.partition(b"\x00")
    if kind == b"zTXt":
        if not mark or not rest:
            raise _NotRead(DAMAGED)
        method = rest[0]
        stream = rest[1:]
    elif kind == b"iTXt":
        if not mark or len(rest) < 2 or rest[0] > 1:
            raise _NotRead(DAMAGED)
        if rest[0] == 0:
            return None
        method = rest[1]
        parts = rest[2:].split(b"\x00", 2)  # language, translated keyword, text
        if len(parts) != 3:
            raise _NotRead(DAMAGED)
        stream = parts[2]
    else:
        return None
    if method != 0:
        raise _NotRead(UNSUPPORTED_FORMAT)
    return stream


def _inflate(stream: bytes, limit: int) -> bytes:
    """The whole text of *stream*, when it is at most *limit* bytes."""
    inflater = zlib.decompressobj()
    try:
        text = inflater.decompress(stream, limit + 1)
    except zlib.error:
        raise _NotRead(DAMAGED) from None
    if len(text) > limit:
        raise _NotRead(LIMIT_EXCEEDED)
    if not inflater.eof:
        raise _NotRead(DAMAGED)
    return text


def _png(data: bytes) -> bool:
    position = 8
    found = False
    not_read: _NotRead | None = None
    inflated = compressed = 0
    for _ in range(_MAX_CHUNKS):
        if position + 8 > len(data):
            raise _Damaged
        length, kind = struct.unpack_from(">I4s", data, position)
        end = position + 8 + length
        if end + 4 > len(data):
            raise _Damaged
        payload = data[position + 8:end]
        if kind == b"eXIf":
            found = _tiff_has_location(payload, 0) or found
        elif kind in (b"iTXt", b"tEXt", b"zTXt"):
            try:
                stream = png_compressed_text(kind, payload)
                if stream is not None:
                    compressed += 1
                    if compressed > _MAX_COMPRESSED_TEXTS:
                        raise _NotRead(LIMIT_EXCEEDED)
                    payload = _inflate(stream, _MAX_INFLATED_TEXT_BYTES - inflated)
                    inflated += len(payload)
            except _NotRead as problem:  # a location found elsewhere in the picture still counts
                not_read = not_read or problem
            else:
                found = found or _XMP_LOCATION.search(payload) is not None
        elif kind == b"IEND":
            if not found and not_read is not None:
                raise not_read
            return found
        position = end + 4
    raise _Damaged


def _webp(data: bytes) -> bool:
    position = 12
    found = False
    for _ in range(_MAX_CHUNKS):
        if position + 8 > len(data):
            return found
        kind, length = struct.unpack_from("<4sI", data, position)
        end = position + 8 + length
        if end > len(data):
            raise _Damaged
        payload = data[position + 8:end]
        if kind == b"EXIF":
            found = _tiff_has_location(payload, 6 if payload.startswith(b"Exif\x00\x00") else 0) or found
        elif kind == b"XMP " and _XMP_LOCATION.search(payload):
            found = True
        position = end + (length & 1)
    raise _Damaged


_MAGIC = (
    (0, b"\xFF\xD8", "jpeg"),
    (0, b"\x89PNG\r\n\x1a\n", "png"),
    (0, b"GIF87a", "gif"),
    (0, b"GIF89a", "gif"),
    (0, b"II*\x00", "tiff"),
    (0, b"MM\x00*", "tiff"),
    (0, b"BM", "bmp"),
    (0, b"\xD7\xCD\xC6\x9A", "wmf"),
    (0, b"\x01\x00\x09\x00", "wmf"),
    (40, b" EMF", "emf"),
    (8, b"WEBP", "webp"),
)
_ISO_BRANDS = {
    b"avif": "avif", b"avis": "avif", b"heic": "heic", b"heix": "heic", b"hevc": "heic", b"hevx": "heic",
    b"mif1": "heic", b"msf1": "heic", b"heim": "heic", b"heis": "heic",
}


def _sniff(data: bytes) -> str:
    """The picture format by its first bytes ('' when unknown)."""
    if data[4:8] == b"ftyp":
        return _ISO_BRANDS.get(data[8:12], "")
    for offset, magic, kind in _MAGIC:
        if data[offset:offset + len(magic)] == magic:
            return kind
    return ""


def image_location_status(data: bytes) -> tuple[str, str]:
    """``(status, format)`` for one picture's bytes. The location itself is never decoded."""
    kind = _sniff(data)
    try:
        if kind == "jpeg":
            present = _jpeg(data)
        elif kind == "png":
            present = _png(data)
        elif kind == "webp":
            present = _webp(data)
        elif kind == "tiff":
            present = _tiff_has_location(data, 0)
        elif kind == "gif":
            present = _XMP_LOCATION.search(data) is not None
        elif kind in ("bmp", "wmf", "emf"):
            present = False  # these formats have no place for location tags
        else:
            return UNSUPPORTED_FORMAT, kind
    except (_Damaged, struct.error):
        return DAMAGED, kind
    except _NotRead as problem:
        return problem.status, kind
    return (LOCATION_PRESENT if present else NO_LOCATION), kind


_REFERENCE = re.compile(rb"binaryItemIDRef\s*=\s*[\"']([^\"']+)[\"']")
_MANIFEST_ITEM = re.compile(rb"<[^<>]*\bitem\b[^<>]*>")
_ATTRIBUTE = re.compile(rb"\b(id|href|full-path)\s*=\s*[\"']([^\"']*)[\"']")
_ENCRYPTED_ENTRY = re.compile(rb"<[^<>]*file-entry\b[^<>]*full-path\s*=\s*[\"']([^\"']+)[\"'][^<>]*>\s*<[^<>]*encryption-data")

_REASONS = {
    UNSUPPORTED_FORMAT: "이 형식의 그림 메타데이터는 읽지 못한다.",
    DAMAGED: "그림 파일의 구조가 깨져 메타데이터를 읽지 못했다.",
    LIMIT_EXCEEDED: "크기 또는 개수 한도를 넘어 읽지 않았다.",
    ENCRYPTED: "암호화된 그림이라 읽지 못했다.",
}


def _read_limited(package: ArchiveReader, info: zipfile.ZipInfo, limit: int) -> bytes | None:
    """The entry's bytes, or None when it is more than *limit*.

    The read goes through core's archive reader, which also counts every member against the
    archive's own total; a member it refuses or cannot inflate raises.
    """
    if info.file_size > limit:
        return None
    return package.read(info, limit=limit)


def _package_references(
    package: ArchiveReader, infos: list[zipfile.ZipInfo],
) -> tuple[set[str], dict[str, str], set[str]]:
    """(item ids the document's XML refers to, item id by part path, encrypted part paths)."""
    references: set[bytes] = set()
    id_of_part: dict[str, str] = {}
    encrypted: set[str] = set()
    for info in infos:
        lowered = info.filename.lower()
        if not lowered.endswith((".xml", ".hpf")):
            continue
        try:
            text = _read_limited(package, info, _MAX_XML_BYTES)
        except Exception:  # an XML part that cannot be read names no reference
            text = None
        if text is None:
            continue
        if lowered == "meta-inf/manifest.xml":
            encrypted.update(match.group(1).decode("utf-8", "replace").lstrip("/")
                             for match in _ENCRYPTED_ENTRY.finditer(text))
            continue
        references.update(match.group(1) for match in _REFERENCE.finditer(text))
        if lowered.endswith(".hpf"):
            for item in _MANIFEST_ITEM.finditer(text):
                attributes = dict(_ATTRIBUTE.findall(item.group(0)))
                if b"id" in attributes and b"href" in attributes:
                    href = attributes[b"href"].decode("utf-8", "replace").lstrip("/")
                    id_of_part[href] = attributes[b"id"].decode("utf-8", "replace")
    return {reference.decode("utf-8", "replace") for reference in references}, id_of_part, encrypted


def _is_candidate(part: str) -> bool:
    """A part that may be a picture: anything under BinData/, or a picture extension elsewhere."""
    pure = PurePosixPath(part)
    top = pure.parts[0].lower() if pure.parts else ""
    if top == "preview":
        return False  # the package's own thumbnail, drawn by the editor
    in_bin_data = len(pure.parts) >= 2 and top == "bindata"
    return in_bin_data or pure.suffix.lower().lstrip(".") in _PICTURE_EXTENSIONS


def _stored_status(package: ArchiveReader, info: zipfile.ZipInfo, limit: int) -> tuple[str, str] | None:
    """``(status, format)`` of one stored part; None when it is not a picture at all."""
    try:
        data = _read_limited(package, info, limit)
    except Exception:  # a broken entry, or one past the archive's limits; no content is reported
        return DAMAGED, ""
    if data is None:
        return LIMIT_EXCEEDED, ""
    status, kind = image_location_status(data)
    extension = PurePosixPath(info.filename).suffix.lower().lstrip(".")
    if status == UNSUPPORTED_FORMAT and not kind and extension not in _PICTURE_EXTENSIONS:
        return None  # an OLE object or other non-picture binary
    return status, kind


def scan_image_location_metadata(
    path: str | os.PathLike[str],
    *,
    max_image_bytes: int = MAX_IMAGE_BYTES,
    max_images: int = MAX_IMAGES,
) -> dict[str, Any]:
    """Report, for each picture stored in the HWPX at *path*, whether it carries location tags.

    Read-only. Each entry names the picture (``image`` is its item id, ``part`` its path in the
    package), whether the document uses it (``usedInDocument``; ``False`` for a picture left in
    the package that no page shows) and its ``status``: ``location_present``, ``no_location``,
    or one of the not-checked states ``unsupported_format``, ``damaged``, ``limit_exceeded``,
    ``encrypted``. No coordinate is ever part of the result.

    Raises :class:`ValueError` when *path* is not a ZIP package (a ``.hwp`` file, for one).
    """
    try:
        package = ArchiveReader(os.fspath(path))
    except zipfile.BadZipFile:
        raise ValueError("not an HWPX (ZIP) package; picture metadata was not read") from None
    images: list[dict[str, Any]] = []
    with package:
        infos = package.infos()
        used, id_of_part, encrypted = _package_references(package, infos)
        for info in infos:
            part = info.filename
            if not _is_candidate(part):
                continue
            pure = PurePosixPath(part)
            item_id = id_of_part.get(part) or pure.stem
            if part in encrypted:
                judged: tuple[str, str] | None = (ENCRYPTED, "")
            elif len(images) >= max_images:
                judged = (LIMIT_EXCEEDED, "")
            else:
                judged = _stored_status(package, info, max_image_bytes)
            if judged is None:
                continue
            status, kind = judged
            entry: dict[str, Any] = {
                "image": item_id,
                "part": part,
                "format": kind or pure.suffix.lower().lstrip("."),
                "usedInDocument": bool({item_id, pure.stem, pure.name} & used),
                "status": status,
            }
            if status in NOT_CHECKED:
                entry["reason"] = _REASONS[status]
            images.append(entry)

    with_location = [entry for entry in images if entry["status"] == LOCATION_PRESENT]
    return {
        "report_version": IMAGE_LOCATION_SCAN_VERSION,
        "images": images,
        "imageCount": len(images),
        "withLocation": len(with_location),
        "withLocationInUse": sum(1 for entry in with_location if entry["usedInDocument"]),
        "withLocationUnused": sum(1 for entry in with_location if not entry["usedInDocument"]),
        "notChecked": sum(1 for entry in images if entry["status"] in NOT_CHECKED),
        "locationValuesReturned": False,
    }
