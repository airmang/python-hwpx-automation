"""채움본 잔존물 zero-체크 — 범용 form-fill goal Stage 3의 기계 게이트.

2026-07-06 평가계획 거짓 수렴(빨간 지시문 ~15곳·타과목 샘플·placeholder 잔존이
스코어 94.9를 통과)의 결함 유형을 **양식 불문 신호**로 검사한다. 도메인 어휘 없음:

- **삭제색 잔존**(ERROR): blank의 범례가 "삭제"로 선언한 색의 런 텍스트가
  produced에 남아 있음(예: 빨간 지시문).
- **미수정 샘플**(ERROR): 범례가 "수정"으로 선언한 색의 blank 런 텍스트가
  produced에 **그대로** 남아 있음 — 코드 없는 prose 샘플(음악 '연주', 한국사
  '전근대사' 등)을 잡는 일반 신호.
- **placeholder 잔존**: ◯◯◯·□□□(2연속 이상)=ERROR. 리터럴 ``**``는 각주
  표식("경비** 집행 불가")과 중의적이라 NEEDS_REVIEW(2026-07-07 신청서 실측).
- **고아 마커**(NEEDS_REVIEW): 텍스트가 목록 마커('-', '•', '가.' 류)뿐인 문단 —
  의도적으로 남긴 하위 항목 자리일 수 있어 사람 판단으로 넘긴다.

이 게이트는 필요조건이다 — 통과해도 "제출 가능" 확언은 렌더 PDF를 사람이 전
페이지 본 뒤에만 한다(철칙).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from pathlib import Path

from hwpx.document import HwpxDocument

from .guidance import _Walker, _color_family, scan_form_guidance

__all__ = ["ResidueFinding", "ResidueReport", "inspect_fill_residue"]

_PLACEHOLDER_RES = {
    "circle_blank": re.compile(r"[◯○〇]{2,}"),
    "square_blank": re.compile(r"□{2,}"),
}
# ``**``는 placeholder(**과목)일 수도, 각주 표식(경비**)일 수도 있어 사람 판단으로.
_AMBIGUOUS_RES = {
    "double_star": re.compile(r"\*\*"),
}
_MARKER_ONLY = re.compile(
    r"^\s*(?:[-•‧∙·]|[가나다라마바사아자차카타파하]\.|\(\d+\)|\d+\))\s*$"
)
_MIN_SAMPLE_LEN = 4  # 이보다 짧은 수정색 텍스트(숫자·기호 등)는 미수정 판정에서 제외


@dataclass(slots=True)
class ResidueFinding:
    kind: str  # delete_color_residue / unmodified_sample / placeholder / marker_only
    severity: str  # error / needs_review
    location: str
    text_preview: str
    signal: str


@dataclass(slots=True)
class ResidueReport:
    produced: str
    errors: list[ResidueFinding] = field(default_factory=list)
    needs_review: list[ResidueFinding] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    scanned: list[str] = field(default_factory=list)
    not_scanned: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        def d(f: ResidueFinding) -> dict:
            return {
                "kind": f.kind,
                "severity": f.severity,
                "location": f.location,
                "textPreview": f.text_preview,
                "signal": f.signal,
            }

        return {
            "ok": self.ok,
            "errors": [d(f) for f in self.errors],
            "needsReview": [d(f) for f in self.needs_review],
            "stats": self.stats,
            "scanned": list(self.scanned),
            "notScanned": list(self.not_scanned),
        }


#: 잔존물을 보는 자리 — core ``doc.text.iter_paragraphs()`` 의 모든 ``where``. 본문·표 칸·캡션·
#: 글상자는 색 정보와 함께 걷고(:func:`_scan_paragraphs`), 머리말·꼬리말·각주·미주·메모·바탕쪽·
#: 숨은 설명은 글로 본다(:func:`_story_paragraphs`).
SCANNED_PLACES = (
    "body",
    "cell",
    "text_box",
    "caption",
    "header",
    "footer",
    "footnote",
    "endnote",
    "memo",
    "master_page",
    "hidden_comment",
)

#: 잔존물을 보지 않는 자리와 까닭.
NOT_SCANNED_PLACES = (
    {"place": "document_info", "reason": "문서 정보(제목·만든 사람 등)는 보지 않는다."},
    {"place": "preview_text", "reason": "미리 보기 글(Preview/PrvText.txt)은 본문의 옛 사본이라 보지 않는다."},
    {"place": "form_object", "reason": "누름틀 안내문·양식 개체의 글은 보지 않는다."},
)


@dataclass(slots=True)
class _StoryParagraph:
    """A paragraph the colour walk does not reach (header, footer, note, memo, master page,
    hidden comment): its text only, located by where it sits."""

    where: str
    number: int
    text: str

    def location(self) -> str:
        return f"{self.where}#{self.number}"


def _local_name(element) -> str:
    tag = element.tag
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _story_paragraphs(doc: HwpxDocument) -> list[_StoryParagraph]:
    """The paragraphs :func:`_scan_paragraphs` does not walk: those under a control (header, footer,
    foot/end note, hidden comment, memo field), in a section's memo list, or on a master page."""

    found: list[_StoryParagraph] = []
    numbers: dict[str, int] = {}
    for place in doc.text.iter_paragraphs():
        element: Any = place.paragraph.element  # lxml element (getparent)
        reached = place.section is not None
        node = element.getparent()
        while reached and node is not None:
            if _local_name(node) in ("ctrl", "memogroup"):
                reached = False
            node = node.getparent()
        if reached:
            continue
        number = numbers.get(place.where, 0)
        numbers[place.where] = number + 1
        found.append(_StoryParagraph(place.where, number, place.paragraph.text or ""))
    return found


def _scan_paragraphs(source: str | Path | HwpxDocument):
    doc = source if isinstance(source, HwpxDocument) else HwpxDocument.open(str(source))
    chars = doc.styles.char_properties
    out = []
    for s_idx, section in enumerate(doc.sections):
        walker = _Walker(chars)
        for b_idx, p in enumerate(section.paragraphs):
            walker.walk_paragraph(p.element, s_idx, b_idx, None)
        out.extend(walker.out)
    return out


def _collect_blank_residue_texts(
    blank: str | Path,
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(blank_delete_texts, blank_modify_texts) -- (text, 위치 힌트) pairs from the
    blank's legend-declared delete/modify color families."""

    blank_report = scan_form_guidance(blank)
    delete_families = {b.family for b in blank_report.legend if b.action == "delete"}
    modify_families = {b.family for b in blank_report.legend if b.action == "modify"}
    blank_delete_texts: list[tuple[str, str]] = []
    blank_modify_texts: list[tuple[str, str]] = []
    for bp in _scan_paragraphs(blank):
        for _, hex_color, text in bp.spans:
            t = text.strip()
            if not t:
                continue
            fam = _color_family(hex_color)
            if fam in delete_families:
                blank_delete_texts.append((t, bp.location()))
            elif fam in modify_families and len(t) >= _MIN_SAMPLE_LEN:
                blank_modify_texts.append((t, bp.location()))
    return blank_delete_texts, blank_modify_texts


def _check_delete_color_residue(
    blank_delete_texts: list[tuple[str, str]], produced_text: str
) -> list[ResidueFinding]:
    """삭제색 잔존: blank의 삭제색 텍스트가 produced에 남음."""

    findings: list[ResidueFinding] = []
    seen: set[str] = set()
    for t, loc in blank_delete_texts:
        if t in seen:
            continue
        seen.add(t)
        if t in produced_text:
            findings.append(
                ResidueFinding(
                    "delete_color_residue",
                    "error",
                    loc,
                    t[:80],
                    "blank 범례가 '삭제'로 선언한 색의 텍스트가 잔존",
                )
            )
    return findings


def _check_unmodified_sample(
    blank_modify_texts: list[tuple[str, str]], produced_text: str
) -> list[ResidueFinding]:
    """미수정 샘플: 수정색 텍스트가 blank와 동일하게 잔존."""

    findings: list[ResidueFinding] = []
    seen: set[str] = set()
    for t, loc in blank_modify_texts:
        if t in seen:
            continue
        seen.add(t)
        if t in produced_text:
            findings.append(
                ResidueFinding(
                    "unmodified_sample",
                    "error",
                    loc,
                    t[:80],
                    "blank 범례가 '수정'으로 선언한 텍스트가 그대로 잔존(샘플 미교체)",
                )
            )
    return findings


def _check_placeholder_residue(
    paras: list,
) -> tuple[list[ResidueFinding], list[ResidueFinding]]:
    """placeholder 잔존 (errors, needs_review)."""

    errors: list[ResidueFinding] = []
    needs_review: list[ResidueFinding] = []
    for p in paras:
        text = p.text
        if not text.strip():
            continue
        for name, pat in _PLACEHOLDER_RES.items():
            if pat.search(text):
                errors.append(
                    ResidueFinding(
                        "placeholder",
                        "error",
                        p.location(),
                        text.strip()[:80],
                        f"placeholder:{name}",
                    )
                )
        for name, pat in _AMBIGUOUS_RES.items():
            if pat.search(text):
                needs_review.append(
                    ResidueFinding(
                        "placeholder_ambiguous",
                        "needs_review",
                        p.location(),
                        text.strip()[:80],
                        f"placeholder?:{name} — 각주 표식일 수 있음",
                    )
                )
        if _MARKER_ONLY.match(text):
            needs_review.append(
                ResidueFinding(
                    "marker_only",
                    "needs_review",
                    p.location(),
                    text.strip()[:20],
                    "목록 마커만 있는 문단 — 의도된 빈 자리인지 사람 판단",
                )
            )
    return errors, needs_review


def inspect_fill_residue(
    produced: str | Path,
    blank: str | Path | None = None,
) -> ResidueReport:
    """채움본(produced)의 잔존물을 검사한다. blank가 있으면 범례 기반 신호까지."""
    report = ResidueReport(produced=str(produced))
    doc = HwpxDocument.open(str(produced))
    paras = list(_scan_paragraphs(doc)) + _story_paragraphs(doc)
    produced_text = "\n".join(p.text for p in paras)

    blank_delete_texts: list[tuple[str, str]] = []
    blank_modify_texts: list[tuple[str, str]] = []
    if blank is not None:
        blank_delete_texts, blank_modify_texts = _collect_blank_residue_texts(blank)

    report.errors.extend(_check_delete_color_residue(blank_delete_texts, produced_text))
    report.errors.extend(_check_unmodified_sample(blank_modify_texts, produced_text))

    placeholder_errors, placeholder_needs_review = _check_placeholder_residue(paras)
    report.errors.extend(placeholder_errors)
    report.needs_review.extend(placeholder_needs_review)

    report.scanned = list(SCANNED_PLACES)
    report.not_scanned = [dict(entry) for entry in NOT_SCANNED_PLACES]
    report.stats = {
        "paragraphs": len(paras),
        "blankDeleteTexts": len({t for t, _ in blank_delete_texts}),
        "blankModifyTexts": len({t for t, _ in blank_modify_texts}),
        "errors": len(report.errors),
        "needsReview": len(report.needs_review),
    }
    return report
