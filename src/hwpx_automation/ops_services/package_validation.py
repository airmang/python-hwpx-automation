# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import dataclasses
import logging
from ..utils.helpers import compile_safe_regex
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, cast
from xml.etree import ElementTree as ET

from ..upstream import (
    ValidationReport,
    create_text_extractor,
    open_package,
    validate_document_path,
)

from ..storage import LocalDocumentStorage
from ..workspace import publish_document_file
from .context import DocumentContext

logger = logging.getLogger("hwpx_automation.hwpx_ops")

_MAX_REPAIR_ENTRY_SIZE = 64 * 1024 * 1024
_MAX_REPAIR_TOTAL_SIZE = 512 * 1024 * 1024
_MAX_REPAIR_SOURCE_SIZE = 128 * 1024 * 1024


def _clamp_repair_limit(value: int, *, name: str, ceiling: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return min(value, ceiling)


class PackageValidationService:
    def __init__(self, context: DocumentContext) -> None:
        self._context = context

    def package_parts(self, path: str) -> Dict[str, Any]:
        resolved = self._context._resolve_path(path)
        package = open_package(resolved)
        parts = sorted(package.part_names())
        return {"parts": parts}

    def package_get_text(
        self, path: str, part_name: str, encoding: str | None = None
    ) -> Dict[str, Any]:
        resolved = self._context._resolve_path(path)
        package = open_package(resolved)
        text = package.get_text(part_name, encoding=encoding or "utf-8")
        return {"text": text}

    def repair_hwpx(
        self,
        source: str,
        output: str,
        *,
        recover: bool = False,
        overwrite: bool = False,
        max_entry_size: int = 64 * 1024 * 1024,
        max_total_size: int = 512 * 1024 * 1024,
        max_source_size: int = 128 * 1024 * 1024,
    ) -> Dict[str, Any]:
        effective_entry_size = _clamp_repair_limit(
            max_entry_size, name="max_entry_size", ceiling=_MAX_REPAIR_ENTRY_SIZE
        )
        effective_total_size = _clamp_repair_limit(
            max_total_size, name="max_total_size", ceiling=_MAX_REPAIR_TOTAL_SIZE
        )
        effective_source_size = _clamp_repair_limit(
            max_source_size, name="max_source_size", ceiling=_MAX_REPAIR_SOURCE_SIZE
        )
        try:
            from hwpx.tools.package_validator import validate_editor_open_safety
            from hwpx.tools.package_validator import validate_package
            from hwpx.tools.repair import repair_from_recovered, repair_repack
        except Exception as exc:  # pragma: no cover - depends on installed python-hwpx
            raise self._context._new_error(
                "REPAIR_UNAVAILABLE",
                "python-hwpx repair support is not available; install a python-hwpx build with hwpx.tools.repair",
                hint="Upgrade python-hwpx to a version that includes hwpx.tools.repair and hwpx.tools.recover.",
            ) from exc

        source_path = self._context._resolve_path(source)
        output_path = self._context.storage.resolve_output_path(output)
        # Core's repair writes HWPX bytes; with overwrite it would replace an .hwp already there.
        self._context._refuse_existing_hwp_output(output_path)
        # Core's repair writes into a private folder; the repaired package reaches output_path
        # through the publish module (a document already there stays as .bak). Without
        # overwrite an output already there is refused by core as before (nothing written).
        with tempfile.TemporaryDirectory(prefix="hwpx-repair-") as folder:
            staged = Path(folder) / (output_path.name or "repaired.hwpx")
            storage = self._context.storage
            resolver = storage.workspace if isinstance(storage, LocalDocumentStorage) else None
            if output_path.exists() and not overwrite:
                staged = output_path  # core refuses it: FileExistsError, nothing written
            if recover:
                result = repair_from_recovered(
                    source_path,
                    staged,
                    overwrite=overwrite,
                    max_entry_size=effective_entry_size,
                    max_total_size=effective_total_size,
                    max_source_size=effective_source_size,
                )
            else:
                result = repair_repack(
                    source_path,
                    staged,
                    overwrite=overwrite,
                    max_entry_size=effective_entry_size,
                    max_total_size=effective_total_size,
                )
            if staged != output_path:
                publish_document_file(
                    output_path,
                    staged,
                    resolver=resolver,
                    if_exists="backup" if overwrite else "refuse",
                )
        validation = validate_package(output_path)
        open_safety = validate_editor_open_safety(output_path)
        return {
            "outputPath": self._context._relative_path(output_path),
            "entries": list(result.entries),
            "entryCount": len(result.entries),
            "reordered": result.reordered,
            "crcOk": result.crc_ok,
            "recovered": result.recovered,
            "validatePackage": {
                "ok": validation.ok,
                "errors": [str(issue) for issue in validation.errors],
                "warnings": [str(issue) for issue in validation.warnings],
            },
            "openSafety": open_safety.to_dict(),
        }

    def list_master_pages_histories_versions(self, path: str) -> Dict[str, Any]:
        document, _ = self._context._open_document(path)
        master_pages = [
            getattr(page, "part_name", None) for page in document.parts.master_pages
        ]
        histories = [
            getattr(history, "part_name", None) for history in document.parts.histories
        ]
        version = document.parts.version
        version_info = (
            asdict(cast(Any, version)) if version and dataclasses.is_dataclass(version) else None
        )
        return {
            "masterPages": master_pages,
            "histories": histories,
            "versions": version_info,
        }

    def validate_structure(self, path: str, level: str = "basic") -> Dict[str, Any]:
        resolved = self._context._resolve_path(path)
        report: ValidationReport = validate_document_path(resolved)
        issues = [
            {"part": issue.part_name, "message": issue.message, "severity": issue.severity}
            for issue in report.issues
        ]
        # python-hwpx's schema warnings do not fail a document; only its errors do.
        return {"ok": report.ok, "issues": issues}

    def lint_text_conventions(
        self,
        path: str,
        *,
        max_line_len: Optional[int] = None,
        forbid_patterns: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        resolved = self._context._resolve_path(path)
        patterns = [compile_safe_regex(pat) for pat in (forbid_patterns or [])]
        warnings: List[Dict[str, Any]] = []
        with self._context._open_text_source(resolved) as source:
            with create_text_extractor(source) as extractor:
                for paragraph in extractor.iter_document_paragraphs():
                    text = paragraph.text()
                    if max_line_len is not None and len(text) > max_line_len:
                        warnings.append(
                            {
                                "paragraphIndex": paragraph.index,
                                "message": f"Paragraph exceeds {max_line_len} characters",
                            }
                        )
                    for pattern in patterns:
                        if pattern.search(text):
                            warnings.append(
                                {
                                    "paragraphIndex": paragraph.index,
                                    "message": f"Pattern '{pattern.pattern}' found",
                                }
                            )
        return {"warnings": warnings}

    def package_get_xml(self, path: str, part_name: str) -> Dict[str, Any]:
        resolved = self._context._resolve_path(path)
        package = open_package(resolved)
        element = package.get_xml(part_name)

        xml_string = ET.tostring(element, encoding="unicode")
        return {"xmlString": xml_string}
