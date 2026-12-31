#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""fix_namespaces.py

Normalize the namespace declarations of the XML parts inside a .hwpx.

A thin command-line wrapper over python-hwpx's
``hwpx.tools.repair.normalize_package_namespaces`` (python-hwpx 6.10.0 or
newer). python-hwpx parses and re-serializes every ``.xml`` part; section and
header roots get the full namespace surface Hancom declares. This script only
reads the arguments, refuses unsafe outputs, and writes what python-hwpx
returns. It never edits the ZIP or the XML itself.

Usage:
  python3 scripts/fix_namespaces.py input.hwpx
  python3 scripts/fix_namespaces.py input.hwpx --out fixed.hwpx
  python3 scripts/fix_namespaces.py input.hwpx --inplace --backup

Exit codes:
  0 success
  1 python-hwpx refused or failed (nothing written)
  2 invalid arguments / file not found / an existing .hwp output
  3 not a valid HWPX zip
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import zipfile
from pathlib import Path


def fix_namespaces(in_hwpx: str, out_hwpx: str) -> dict:
    """Normalize namespace declarations with python-hwpx and write the result to *out_hwpx*.

    Nothing is written unless the result passes the open-safety check and every XML part
    parsed. Returns stats::

      {"total_parts": int, "xml_parts": int, "xml_fixed": int, "xml_failed": int,
       "fixed_parts": [names], "failed_parts": [names]}
    """

    final_hwpx = os.path.abspath(out_hwpx)
    refuse_existing_hwp_output(final_hwpx)
    data, stats = normalized_package(Path(in_hwpx).read_bytes())
    write_atomically(final_hwpx, data)
    return stats


def normalized_package(source: bytes) -> tuple[bytes, dict]:
    """python-hwpx's namespace normalization of *source*, checked; raises when it is unsafe."""

    normalize_package_namespaces = _engine_normalize_package_namespaces()
    result = normalize_package_namespaces(source)
    stats = {
        "total_parts": len(result.entries),
        "xml_parts": len(result.xml_parts),
        "xml_fixed": len(result.normalized_parts),
        "xml_failed": len(result.unparsed_parts),
        "fixed_parts": list(result.normalized_parts),
        "failed_parts": list(result.unparsed_parts),
    }
    if result.unparsed_parts:
        raise RuntimeError(
            "XML parts that do not parse were not normalized: " + ", ".join(result.unparsed_parts)
        )
    validate_open_safety(result.data)
    return result.data, stats


def _engine_normalize_package_namespaces():
    try:
        from hwpx.tools.repair import normalize_package_namespaces
    except Exception as exc:
        raise RuntimeError(
            "python-hwpx>=6.10.0 is required (hwpx.tools.repair.normalize_package_namespaces)"
        ) from exc
    return normalize_package_namespaces


def validate_open_safety(source: str | os.PathLike[str] | bytes) -> None:
    """Raise when a generated HWPX should not replace an editor-openable file."""

    try:
        from hwpx.tools.package_validator import validate_editor_open_safety
    except Exception as exc:
        raise RuntimeError(
            "python-hwpx>=2.10.3 is required for HWPX open-safety validation"
        ) from exc

    report = validate_editor_open_safety(source)
    if not report.ok:
        raise RuntimeError(
            "generated HWPX failed open-safety validation: " + report.summary
        )


def refuse_existing_hwp_output(path: str | os.PathLike[str]) -> None:
    """Refuse an output naming an ``.hwp`` that is already there.

    These scripts write an HWPX package. Written over an ``.hwp`` it would replace a file
    Hancom Office saved with ZIP bytes under an ``.hwp`` name.
    """

    if str(path).lower().endswith(".hwp") and os.path.lexists(path):
        raise FileExistsError(
            f"이미 있는 .hwp 파일은 덮어쓰지 않습니다: {path} (.hwpx 이름으로 저장하세요)"
        )


def write_atomically(path: str | os.PathLike[str], data: bytes) -> None:
    """Put *data* at *path* through a temporary file beside it, so *path* is never half written."""

    target = os.path.abspath(path)
    directory = os.path.dirname(target) or os.getcwd()
    os.makedirs(directory, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix="hwpx-out-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def keep_backup(path: str | os.PathLike[str]) -> str:
    """Keep the bytes of *path* as ``<path>.bak`` (called once the new bytes passed every check)."""

    backup = os.fspath(path) + ".bak"
    write_atomically(backup, Path(path).read_bytes())
    return backup


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Normalize XML namespaces inside a .hwpx with python-hwpx "
            "(hwpx.tools.repair.normalize_package_namespaces). "
            "Useful after ZIP-level string replacement."
        )
    )
    p.add_argument("hwpx", help="Input .hwpx path")
    p.add_argument(
        "--out",
        dest="out",
        default=None,
        help="Output .hwpx path (default: <input>.fixed.hwpx)",
    )
    p.add_argument(
        "--inplace",
        action="store_true",
        help="Write back to the input file (only after the result passed every check)",
    )
    p.add_argument(
        "--backup",
        action="store_true",
        help="When using --inplace, keep <input>.bak (made only once the result passed every check)",
    )
    return p.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse_args(argv)

    in_hwpx = os.path.abspath(args.hwpx)
    if not os.path.exists(in_hwpx):
        print(f"[ERR] file not found: {in_hwpx}", file=sys.stderr)
        return 2
    if not in_hwpx.lower().endswith(".hwpx"):
        print(f"[WARN] input does not end with .hwpx: {in_hwpx}", file=sys.stderr)

    if not zipfile.is_zipfile(in_hwpx):
        print(f"[ERR] not a ZIP file (invalid HWPX): {in_hwpx}", file=sys.stderr)
        return 3

    final_hwpx = in_hwpx if args.inplace else os.path.abspath(args.out or (in_hwpx + ".fixed.hwpx"))
    try:
        refuse_existing_hwp_output(final_hwpx)
    except FileExistsError as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2

    try:
        data, stats = normalized_package(Path(in_hwpx).read_bytes())
    except Exception as e:
        print(f"[ERR] failed: {e}", file=sys.stderr)
        return 1

    try:
        if args.inplace and args.backup:
            print(f"[OK] backup: {keep_backup(in_hwpx)}")
        write_atomically(final_hwpx, data)
    except OSError as e:
        print(f"[ERR] could not write {final_hwpx}: {e}", file=sys.stderr)
        return 1
    print(f"[OK] wrote{' (inplace)' if args.inplace else ''}: {final_hwpx}")

    print(
        "[STATS] "
        f"parts={stats['total_parts']} xml={stats['xml_parts']} "
        f"fixed={stats['xml_fixed']} failed={stats['xml_failed']}"
    )
    if stats["fixed_parts"]:
        print("[FIXED] " + ", ".join(stats["fixed_parts"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
