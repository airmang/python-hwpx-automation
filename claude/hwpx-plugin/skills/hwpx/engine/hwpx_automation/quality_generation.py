# SPDX-License-Identifier: Apache-2.0
"""Fallbacks for the proposal tools when the proposal preset is unavailable.

``create_proposal_document`` and the proposal quality inspection use these two
functions when :mod:`hwpx_automation.office.authoring.presets` cannot be
imported. The form-plus-brief generation workflow that used to live here
(``analyze_quality_generation`` / ``apply_quality_generation``) left the MCP
surface in 5.0 and its code is gone; ``create_document_from_plan`` with
``inspect_document_quality`` replaces it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .core.document import open_doc
from .upstream import new_document, request_seed, validate_document_path

try:  # python-hwpx >= proposal preset feature
    from .office.authoring.presets import (
        create_proposal_document,
        inspect_proposal_quality,
    )
except Exception:  # pragma: no cover - optional dependency compatibility
    create_proposal_document = None
    inspect_proposal_quality = None

# HWPX table sizes are stored in HWP units.  The upstream default is compact
# for generated form fragments, so use a near-page-width table for readable
# front-matter and budget tables in the fallback path.
_READABLE_TABLE_WIDTH = 95_000


def _bullet_shape(doc: Any) -> str:
    """Hancom's own bullet (a ``hh:bullet`` definition) for a list item, not a typed ``•``."""

    from .office.authoring import bullet_paragraph_shape

    return bullet_paragraph_shape(doc)


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _looks_like_heading(text: str) -> bool:
    return bool(re.match(r"^([0-9]+[.)]|[ⅠⅡⅢⅣⅤ]+[.]?|[가-하][.)]|[□■○●])\\s*", text)) or len(text) < 35


def _table_summaries(doc: Any) -> list[dict[str, Any]]:
    tables = []
    for paragraph in getattr(doc, "paragraphs", []):
        for table in getattr(paragraph, "tables", []):
            rows = getattr(table, "rows", [])
            sample_rows = []
            for row in rows[:3]:
                cells = [str(getattr(cell, "text", "") or "").strip() for cell in getattr(row, "cells", [])[:4]]
                sample_rows.append(cells)
            tables.append(
                {
                    "index": len(tables),
                    "rows": len(rows),
                    "cols": max((len(getattr(row, "cells", [])) for row in rows), default=0),
                    "sample_rows": sample_rows,
                }
            )
    return tables


def _style_summary(doc: Any) -> dict[str, Any]:
    used_ids: set[str] = set()
    # iter_runs/char_properties moved under doc.text/doc.styles (design
    # §2.4/§2.6) — drill through the namespace defensively, same as the
    # surrounding getattr(doc, ...) calls in this module, in case doc is a
    # duck-typed stand-in without the full namespace surface.
    text_ns = getattr(doc, "text", None)
    for run in getattr(text_ns, "runs", list)():
        style_id = getattr(run, "char_pr_id_ref", None)
        if style_id:
            used_ids.add(str(style_id))
    styles_ns = getattr(doc, "styles", {})
    return {
        "available_char_style_count": len(getattr(styles_ns, "char_properties", {})),
        "available_paragraph_style_count": len(styles_ns),
        "used_run_style_ids": sorted(used_ids),
        "used_run_style_count": len(used_ids),
    }


def _create_quality_document_fallback(content_spec: Mapping[str, Any]) -> Any:
    """Create a presentable document when proposal presets are unavailable."""

    doc = new_document(seed=request_seed(content_spec))
    title_style = doc.styles.ensure_run(bold=True)
    heading_style = doc.styles.ensure_run(bold=True, underline=True)
    body_style = doc.styles.ensure_run()
    table_header_style = doc.styles.ensure_run(bold=True)
    callout_style = doc.styles.ensure_run(bold=True)

    doc.add_paragraph(str(content_spec.get("title") or "운영계획서"), char_pr_id_ref=title_style)
    subtitle = str(content_spec.get("subtitle") or "")
    if subtitle:
        doc.add_paragraph(subtitle, char_pr_id_ref=callout_style)

    metadata = dict(content_spec.get("metadata") or {})
    for key in ("organization", "author", "date"):
        if content_spec.get(key):
            metadata.setdefault({"organization": "기관", "author": "작성", "date": "연도"}[key], str(content_spec[key]))
    if metadata:
        doc.add_paragraph("문서 정보", char_pr_id_ref=heading_style)
        for key, value in metadata.items():
            doc.add_paragraph(f"{key}: {value}", char_pr_id_ref=body_style)

    summary = str(content_spec.get("executive_summary") or "")
    if summary:
        doc.add_paragraph("핵심 요약", char_pr_id_ref=heading_style)
        doc.add_paragraph(summary, char_pr_id_ref=callout_style)

    for index, section in enumerate(content_spec.get("sections") or [], start=1):
        if not isinstance(section, Mapping):
            continue
        title = str(section.get("title") or f"섹션 {index}")
        doc.add_paragraph(f"{index}. {title}", char_pr_id_ref=heading_style)
        for paragraph in _string_list(section.get("paragraphs") or []):
            doc.add_paragraph(paragraph, char_pr_id_ref=body_style)
        for bullet in _string_list(section.get("bullets") or []):
            doc.add_paragraph(bullet, char_pr_id_ref=body_style, para_pr_id_ref=_bullet_shape(doc))

    budget_items = [item for item in content_spec.get("budget_items") or [] if isinstance(item, Mapping)]
    if budget_items:
        doc.add_paragraph("예산 및 자원 계획", char_pr_id_ref=heading_style)
        from .markdown._import import document_font_writer, draw_table

        rows = [["항목", "금액", "비고"]] + [
            [str(item.get("item", "")), str(item.get("amount", "")), str(item.get("note", ""))]
            for item in budget_items
        ]
        table = doc.add_table(len(rows), 3, width=_READABLE_TABLE_WIDTH)
        # The shared table look (8.0), in the document's own type.
        draw_table(doc, table, rows, header=True, style="report", write=document_font_writer(doc))

    outcomes = _string_list(content_spec.get("expected_outcomes") or [])
    if outcomes:
        doc.add_paragraph("기대 효과", char_pr_id_ref=heading_style)
        for outcome in outcomes:
            doc.add_paragraph(outcome, char_pr_id_ref=body_style, para_pr_id_ref=_bullet_shape(doc))

    closing = str(content_spec.get("closing") or "")
    if closing:
        doc.add_paragraph("마무리", char_pr_id_ref=heading_style)
        doc.add_paragraph(closing, char_pr_id_ref=body_style)

    # Keep an otherwise-unused style token visible in the package for quality
    # reports that expect a bounded semantic style vocabulary.
    del table_header_style
    return doc


def _inspect_quality_fallback(path: str) -> dict[str, Any]:
    doc = open_doc(path)
    try:
        texts = [(getattr(paragraph, "text", "") or "").strip() for paragraph in getattr(doc, "paragraphs", [])]
        joined = "\n".join(text for text in texts if text)
        tables = len(_table_summaries(doc))
        validation = validate_document_path(path)
        style_usage = _style_summary(doc)
    finally:
        close = getattr(doc, "close", None)
        if callable(close):
            close()

    required = {
        "title": bool(joined.strip()),
        "metadata": "문서 정보" in joined or tables >= 1,
        "executive_summary": "요약" in joined,
        "body_sections": sum(1 for text in texts if _looks_like_heading(text)) >= 4,
        "budget": "예산" in joined or "자원" in joined,
        "expected_outcomes": "기대 효과" in joined or "성과" in joined,
        "closing": "마무리" in joined or "추진" in joined,
    }
    style_count = int(style_usage.get("used_run_style_count", 0))
    scores = {
        "outline": 5.0 if required["body_sections"] else 2.5,
        "tables": 5.0 if tables >= 2 else (4.0 if tables == 1 else 2.0),
        "content": 5.0 * sum(required.values()) / len(required),
        "style_tokens": 5.0 if style_count >= 4 else (4.0 if style_count >= 3 else 3.0),
        "validation": 5.0 if validation.ok else 2.0,
    }
    average = round(sum(scores.values()) / len(scores), 2)
    failed = [name for name, present in required.items() if not present]
    return {
        "pass": average >= 4.0 and validation.ok and not failed,
        "report_version": "quality-generation-fallback-v1",
        "outline": {"required_sections_present": not failed, "required": required},
        "table_checks": {"table_count": tables, "has_structured_tables": tables >= 1},
        "style_token_usage": style_usage,
        "sample_match": {
            "average": average,
            "pass": average >= 4.0 and not failed,
            "visual_review_required": True,
            "dimensions": {},
        },
        "rubric_scores": scores,
        "rubric_average": average,
        "gaps": [f"missing required quality trait: {name}" for name in failed],
    }



# Compatibility helpers for MCP tools whose installed python-hwpx build may
# not yet include proposal presets.
create_quality_document_fallback = _create_quality_document_fallback
inspect_quality_fallback = _inspect_quality_fallback
