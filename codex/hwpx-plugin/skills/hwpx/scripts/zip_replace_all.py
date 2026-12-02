#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""zip_replace_all.py

Replace plain-text placeholders in the text of an HWPX container.

A thin command-line wrapper over python-hwpx's ``hwpx.patch.replace_package_text``
(python-hwpx 6.10.0 or newer), for template-style replacements where
placeholders sit anywhere in the package: body, table cells, headers and
footers, and ``content.hpf`` metadata. python-hwpx searches only the character
data of the ``.xml``/``.hpf`` parts (never element or attribute names,
attribute values, comments or CDATA), escapes keys and values, and drops the
line-layout cache of each paragraph whose text changed. A key split across two
elements (two runs, say) is not found. This script only reads the arguments,
refuses unsafe outputs and writes what python-hwpx returns; it never edits the
ZIP or the XML itself.

Usage:
  python3 scripts/zip_replace_all.py input.hwpx output.hwpx --replace "{A}=B"
  python3 scripts/zip_replace_all.py input.hwpx --inplace --backup --replace "{A}=B"
  python3 scripts/zip_replace_all.py input.hwpx output.hwpx --replace "{A}=B" --auto-fix-ns
"""

from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path
from typing import Mapping

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from fix_namespaces import (  # noqa: E402 - the sibling script is found through SCRIPT_DIR
    keep_backup,
    normalized_package,
    refuse_existing_hwp_output,
    validate_open_safety,
    write_atomically,
)


def _same_path(left: str | os.PathLike[str], right: str | os.PathLike[str]) -> bool:
    left_path = os.path.normcase(str(Path(left).resolve(strict=False)))
    right_path = os.path.normcase(str(Path(right).resolve(strict=False)))
    return left_path == right_path


def parse_replace_args(values: list[str]) -> dict[str, str]:
    replacements: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise ValueError(f"replacement must be OLD=NEW: {value!r}")
        old, new = value.split("=", 1)
        if not old:
            raise ValueError("replacement key must not be empty")
        replacements[old] = new
    if not replacements:
        raise ValueError("at least one replacement is required")
    return replacements


def warn_if_xml_like_keys(replacements: Mapping[str, str]) -> int:
    warnings = 0
    for old in replacements:
        if "<" in old or ">" in old:
            warnings += 1
            print(
                f"[WARN] replacement key looks like XML markup and is matched as plain text only: {old!r}",
                file=sys.stderr,
            )
    return warnings


def _engine_replace_package_text():
    try:
        from hwpx.patch import replace_package_text
    except Exception as exc:
        raise RuntimeError(
            "python-hwpx>=6.10.0 is required (hwpx.patch.replace_package_text)"
        ) from exc
    return replace_package_text


def replaced_package(source: bytes, replacements: Mapping[str, str]) -> tuple[bytes, dict]:
    """python-hwpx's text replacement of *source*, checked; raises when it is unsafe."""

    replace_package_text = _engine_replace_package_text()
    result = replace_package_text(source, dict(replacements))
    stats = {
        "parts": len(result.entries),
        "xml_parts": len(result.scanned_parts),
        "changed_xml": len(result.changed_parts),
        "replacements": int(result.replacements),
        "layout_caches_removed": int(result.layout_caches_removed),
        "decode_failed": len(result.undecodable_parts),
        "changed_parts": list(result.changed_parts),
        "undecodable_parts": list(result.undecodable_parts),
    }
    validate_open_safety(result.data)
    return result.data, stats


def zip_replace_all(
    in_hwpx: str | os.PathLike[str],
    out_hwpx: str | os.PathLike[str],
    replacements: Mapping[str, str],
) -> dict:
    """Replace plain text in the text nodes of the XML/HPF parts of an HWPX package.

    Nothing is written unless python-hwpx's result passes the open-safety check.
    """

    output_path = Path(out_hwpx)
    refuse_existing_hwp_output(output_path)
    data, stats = replaced_package(Path(in_hwpx).read_bytes(), replacements)
    write_atomically(output_path, data)
    return stats


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Replace plain-text placeholders in the text of a .hwpx package with python-hwpx "
            "(hwpx.patch.replace_package_text; text nodes only, attribute values such as font "
            "names and sizes are never changed). Use this for template-style global replacements, "
            "especially when table cells must be included."
        )
    )
    parser.add_argument("input_hwpx", help="Input .hwpx path")
    parser.add_argument(
        "output_hwpx",
        nargs="?",
        default=None,
        help="Output .hwpx path (omit when using --inplace)",
    )
    parser.add_argument(
        "--replace",
        nargs="+",
        required=True,
        metavar="OLD=NEW",
        help="One or more replacement pairs",
    )
    parser.add_argument(
        "--inplace",
        action="store_true",
        help="Write back to the input file (only after the result passed every check)",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="When overwriting the input file, keep <input>.bak (made only once the result passed every check)",
    )
    parser.add_argument(
        "--auto-fix-ns",
        action="store_true",
        help="Also normalize XML namespaces (scripts/fix_namespaces.py) before writing",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse_args(argv)

    try:
        replacements = parse_replace_args(args.replace)
    except ValueError as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2

    input_path = Path(args.input_hwpx).resolve()
    if not input_path.exists():
        print(f"[ERR] file not found: {input_path}", file=sys.stderr)
        return 2
    if not zipfile.is_zipfile(input_path):
        print(f"[ERR] not a ZIP file (invalid HWPX): {input_path}", file=sys.stderr)
        return 3

    if args.inplace and args.output_hwpx is not None:
        print("[ERR] do not pass output_hwpx with --inplace", file=sys.stderr)
        return 2
    if not args.inplace and args.output_hwpx is None:
        print("[ERR] output_hwpx is required unless --inplace is used", file=sys.stderr)
        return 2

    target_path = input_path if args.inplace else Path(args.output_hwpx).resolve()
    try:
        refuse_existing_hwp_output(target_path)
    except FileExistsError as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2
    if _same_path(input_path, target_path) and not args.inplace:
        print(f"[WARN] output path matches input: {target_path}", file=sys.stderr)
    if args.backup and not args.inplace:
        print("[WARN] --backup is ignored when output does not overwrite input", file=sys.stderr)

    warn_if_xml_like_keys(replacements)

    # Everything is worked out in memory and checked before anything is written.
    try:
        data, replace_stats = replaced_package(input_path.read_bytes(), replacements)
    except Exception as exc:
        print(f"[ERR] replacement failed: {exc}", file=sys.stderr)
        return 1
    ns_stats: dict | None = None
    if args.auto_fix_ns:
        try:
            data, ns_stats = normalized_package(data)
        except Exception as exc:
            print(f"[ERR] namespace fix failed: {exc}", file=sys.stderr)
            return 1

    try:
        if args.inplace and args.backup:
            print(f"[OK] backup: {keep_backup(input_path)}")
        write_atomically(target_path, data)
    except OSError as exc:
        print(f"[ERR] could not write {target_path}: {exc}", file=sys.stderr)
        return 1

    print(f"[OK] wrote: {target_path}")
    print(
        "[STATS] "
        f"parts={replace_stats['parts']} xml={replace_stats['xml_parts']} "
        f"changed_xml={replace_stats['changed_xml']} replacements={replace_stats['replacements']} "
        f"layout_caches_removed={replace_stats['layout_caches_removed']} "
        f"decode_failed={replace_stats['decode_failed']}"
    )
    if replace_stats["changed_parts"]:
        print("[CHANGED] " + ", ".join(replace_stats["changed_parts"]))
    if replace_stats["undecodable_parts"]:
        print(
            "[WARN] parts that are not UTF-8 were not searched: "
            + ", ".join(replace_stats["undecodable_parts"]),
            file=sys.stderr,
        )
    if not replace_stats["replacements"]:
        print(
            "[WARN] no text matched; only text nodes are searched (not attribute values, "
            "font names, or keys split across runs)",
            file=sys.stderr,
        )
    if ns_stats is not None:
        print(
            "[NS] "
            f"parts={ns_stats['total_parts']} xml={ns_stats['xml_parts']} "
            f"fixed={ns_stats['xml_fixed']} failed={ns_stats['xml_failed']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
