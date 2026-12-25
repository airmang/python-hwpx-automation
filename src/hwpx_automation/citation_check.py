# SPDX-License-Identifier: Apache-2.0
"""인용 점검(citation check): 본문에 적은 인용과 참고문헌 목록이 서로 맞는지 읽기만 하고 본다.

본문의 ``(저자, 2025)``, ``(저자 외, 2025; 저자, 2026)``, ``저자(2025)는`` 을 참고문헌 목록과 견주어
다시 볼 곳을 위치와 함께 돌려준다. 파일은 열어 읽기만 한다.

* ``missing_reference``: 본문에서 인용했으나 목록에 그 저자가 없다.
* ``year_mismatch``: 저자는 목록에 있으나 연도가 다르다.
* ``uncited_reference``: 목록에 있으나 본문에서 부르지 않았다.
* ``unconfirmed``: ``[확인]``, ``[출처 확인]``, ``○○`` 처럼 나중에 채우려던 표시가 목록이나 인용에 남았다.

저자는 **첫 저자**만 견준다. 문헌이 실제로 있는지, 인용한 내용이 맞는지는 보지 않는다.

    from hwpx_automation.citation_check import check_citations

    report = check_citations("research.hwpx")
    report.status      # "clean" | "findings" | "nothing_to_check"
    report.to_dict()

명령줄: ``hwpx check-citations research.hwpx --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Iterator, Literal, Sequence, TextIO

__all__ = [
    "CITATION_CHECK_SCHEMA_VERSION",
    "CitationCheckReport",
    "CitationFinding",
    "Reference",
    "check_citations",
    "main",
]

CITATION_CHECK_SCHEMA_VERSION = "hwpx.citation-check.v1"

CitationStatus = Literal["clean", "findings", "nothing_to_check"]
FindingCode = Literal["missing_reference", "year_mismatch", "uncited_reference", "unconfirmed"]

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2

_YEAR = r"(?:19|20)\d{2}[a-z]?"
_HEADING = re.compile(
    r"^\s*(?:제?\s*[0-9ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+\s*[.)장절]?\s*|[□■◇◆○●▣【\[<]\s*)?"
    r"(참고\s*문헌|인용\s*문헌|참고\s*자료|References|Bibliography)\s*[】\]>]?\s*$", re.I)
_AFTER = re.compile(r"^\s*(?:[<\[【]?\s*(?:부\s*록|별\s*첨|붙\s*임|별\s*지)(?:\s|\d|$|[>\]】.:]))")
_ENTRY_MARKER = re.compile(r"^\s*(?:[-•·○●◦□■▪*]|\[?\d{1,3}[.)\]]|[①-⑳])\s*")
_ENTRY_YEAR = re.compile(rf"^(?P<author>[^()\n]{{1,120}}?)[\s.,]*[(]\s*(?P<year>{_YEAR})\b[^()]*[)]")
_ENTRY_PLAIN = re.compile(rf"^(?P<author>[^(),.\n]{{1,60}})[,.].*?(?<![\d.])(?P<year>{_YEAR})(?![\d년])")
_PARENTHESIS = re.compile(r"[(（]([^()（）\n]{3,300})[)）]")
_CITED_PART = re.compile(
    rf"^(?P<authors>.+?)\s*,\s*(?P<years>{_YEAR}(?:\s*,\s*{_YEAR})*)"
    r"(?:\s*[,:]\s*(?:pp?\.\s*)?\d+(?:\s*[-–~]\s*\d+)?\s*(?:쪽|면)?)?\s*$")
_UNCONFIRMED = re.compile(r"\[[^\]\n]{0,14}확인[^\]\n]{0,6}\]|[○◯]{2,}|OOO")
_ALSO = r"(?:\s*[·,&]\s*[가-힣A-Za-z.\s]{1,30}?|\s*[와과]\s*[가-힣]{2,10}|\s+and\s+[A-Za-z]+)"
_OTHERS = r"(?:\s*(?:외|등)(?:\s*\d+\s*(?:인|명))?|\s+et\s+al\.?)"
_SPLIT_AUTHORS = re.compile(r"\s*[·,&;]\s*|\s+외(?:\s|$|\d)|\s+등(?:\s|$|\d)|\s+et\s+al|\s+and\s+")
#: 목록에 없는 저자를 글 안에서 부른 꼴로 볼 만한 것만: ``김가람 외(2024)``, ``Smith(2020)``.
_NARRATIVE_UNKNOWN = re.compile(rf"(?<![가-힣A-Za-z])(?P<author>[가-힣]{{2,10}}(?={_OTHERS})|(?:[A-Z][A-Za-z.&-]*\s+){{0,4}}[A-Z][a-z]+)"
                                rf"{_OTHERS}?\s*[(](?P<year>{_YEAR})[)]")


@dataclass(frozen=True, slots=True)
class Reference:
    """참고문헌 목록의 한 줄."""

    author: str
    year: str
    text: str
    location: dict[str, Any]
    cited: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"author": self.author, "year": self.year, "text": self.text, "cited": self.cited,
                "location": dict(self.location)}


@dataclass(frozen=True, slots=True)
class CitationFinding:
    code: FindingCode
    #: 문서에 적힌 그대로의 인용이나 목록 한 줄.
    text: str
    location: dict[str, Any]
    #: ``year_mismatch`` 이면 목록에 있는 연도들.
    listed_years: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "text": self.text, "location": dict(self.location)}
        if self.listed_years:
            payload["listedYears"] = list(self.listed_years)
        return payload


@dataclass(frozen=True, slots=True)
class CitationCheckReport:
    status: CitationStatus
    #: 참고문헌 제목을 찾았는가.
    has_reference_list: bool = False
    references: tuple[Reference, ...] = ()
    #: 목록에 있으나 저자와 연도를 읽지 못한 줄(법령, 누리집 등). 판정하지 않는다.
    unread_references: tuple[dict[str, Any], ...] = ()
    findings: tuple[CitationFinding, ...] = ()
    citations: int = 0
    summary: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status != "findings"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": CITATION_CHECK_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "hasReferenceList": self.has_reference_list,
            "citationCount": self.citations,
            "summary": dict(self.summary),
            "findings": [item.to_dict() for item in self.findings],
            "references": [item.to_dict() for item in self.references],
            "unreadReferences": [dict(item) for item in self.unread_references],
        }


# ---------------------------------------------------------------------------
# 읽기
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Line:
    text: str
    location: dict[str, Any]


def _read_lines(document: Any) -> list[_Line]:
    from .wording_check import iter_located_paragraphs

    return [_Line(line, location) for place, location in iter_located_paragraphs(document)
            for line in str(getattr(place.paragraph, "text", "") or "").split("\n") if line.strip()]


def _first_author(authors: str) -> str:
    return _SPLIT_AUTHORS.split(authors.strip(), maxsplit=1)[0].strip(" .,")


def _split_reference_list(lines: Sequence[_Line]) -> tuple[list[_Line], list[_Line], bool]:
    """``(본문, 목록의 줄들, 목록이 있는가)``. 차례에도 제목이 나오므로 마지막 제목을 고른다."""

    start = None
    for index, line in enumerate(lines):
        if line.location["where"] in ("body", "cell") and _HEADING.match(line.text):
            start = index
    if start is None:
        return list(lines), [], False
    listed: list[_Line] = []
    body = list(lines[:start])
    inside = True
    for line in lines[start + 1:]:
        if line.location["where"] not in ("body", "cell"):
            body.append(line)  # 각주·머리말은 목록이 아니다
            continue
        inside = inside and not _AFTER.match(line.text)
        (listed if inside else body).append(line)
    return body, listed, True


def _parse_references(lines: Sequence[_Line]) -> tuple[list[Reference], list[dict[str, Any]]]:
    references, unread = [], []
    for line in lines:
        text = _ENTRY_MARKER.sub("", line.text).strip()
        match = _ENTRY_YEAR.match(text) or _ENTRY_PLAIN.match(text)
        author = _first_author(match.group("author")) if match else ""
        if match and author:
            references.append(Reference(author, match.group("year"), text, line.location))
        else:
            unread.append({"text": text, "location": dict(line.location)})
    return references, unread


# ---------------------------------------------------------------------------
# 본문의 인용
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Citation:
    author: str
    year: str
    text: str
    location: dict[str, Any]


def _parenthetical(line: _Line, known: set[str]) -> Iterator[_Citation]:
    for group in _PARENTHESIS.finditer(line.text):
        for part in re.split(r"\s*[;；]\s*", group.group(1)):
            match = _CITED_PART.match(part.strip())
            if match is None:
                continue
            # "(38%가 어려워함, 김가람 외, 2024)"처럼 설명이 앞에 붙을 수 있어, 목록에 있는 이름을 먼저 고른다.
            names = [_first_author(name) for name in match.group("authors").split(",")]
            names = [name for name in names if re.search(r"[가-힣A-Za-z]{2}", name)]
            if not names:
                continue
            author = next((name for name in names if name in known), names[0] if len(names) == 1 else names[-1])
            for year in re.findall(_YEAR, match.group("years")):
                yield _Citation(author, year, f"({part.strip()})", line.location)


def _narrative(line: _Line, known: set[str]) -> Iterator[_Citation]:
    seen = set()
    for author in sorted(known, key=len, reverse=True):
        pattern = rf"(?<![가-힣A-Za-z]){re.escape(author)}{_ALSO}{{0,4}}{_OTHERS}?\s*[(]({_YEAR}(?:\s*,\s*{_YEAR})*)[)]"
        for match in re.finditer(pattern, line.text):
            if match.end() in seen:
                continue
            seen.add(match.end())
            for year in re.findall(_YEAR, match.group(1)):
                yield _Citation(author, year, match.group(0), line.location)
    for match in _NARRATIVE_UNKNOWN.finditer(line.text):
        if match.end() not in seen:
            yield _Citation(match.group("author"), match.group("year"), match.group(0), line.location)


def _judge(citations: Sequence[_Citation], references: Sequence[Reference]) -> tuple[list[CitationFinding], set[tuple[str, str]]]:
    years: dict[str, set[str]] = {}
    for reference in references:
        years.setdefault(reference.author, set()).add(reference.year)
    findings, cited = [], set()
    for citation in citations:
        listed = years.get(citation.author)
        if listed is None:
            findings.append(CitationFinding("missing_reference", citation.text, citation.location))
        elif citation.year in listed:
            cited.add((citation.author, citation.year))
        else:
            findings.append(CitationFinding("year_mismatch", citation.text, citation.location, tuple(sorted(listed))))
    return findings, cited


def check_citations(source: Any) -> CitationCheckReport:
    """저장된 HWPX(경로) 또는 열린 문서의 본문 인용과 참고문헌 목록을 견준다. 문서는 바꾸지 않는다."""

    from hwpx import HwpxDocument

    opened_here = not hasattr(source, "paragraphs")
    document = HwpxDocument.open(os.fspath(source)) if opened_here else source
    try:
        lines = _read_lines(document)
    finally:
        if opened_here:
            document.close()

    body, listed, has_list = _split_reference_list(lines)
    references, unread = _parse_references(listed)
    known = {reference.author for reference in references}
    citations = [citation for line in body for found in (_parenthetical, _narrative) for citation in found(line, known)]
    findings, cited = _judge(citations, references)
    # 연도만 다른 인용이 있는 문헌은 year_mismatch 로 이미 알렸다.
    wrong_year = {citation.author for citation in citations if (citation.author, citation.year) not in cited}
    references = [Reference(item.author, item.year, item.text, item.location, (item.author, item.year) in cited)
                  for item in references]
    findings.extend(CitationFinding("uncited_reference", item.text, item.location) for item in references
                    if not item.cited and item.author not in wrong_year)
    findings.extend(CitationFinding("unconfirmed", line.text.strip(), line.location) for line in listed
                    if _UNCONFIRMED.search(line.text))
    findings.extend(CitationFinding("unconfirmed", item.text, item.location) for item in citations
                    if _UNCONFIRMED.search(item.text))

    codes: tuple[FindingCode, ...] = ("missing_reference", "year_mismatch", "uncited_reference", "unconfirmed")
    summary: dict[str, int] = {code: sum(item.code == code for item in findings) for code in codes}
    status: CitationStatus = "findings" if findings else "clean" if citations or references else "nothing_to_check"
    return CitationCheckReport(status, has_list, tuple(references), tuple(unread), tuple(findings), len(citations), summary)


# ---------------------------------------------------------------------------
# 명령줄
# ---------------------------------------------------------------------------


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
        prog=f"{prog} check-citations" if prog else "check-citations",
        description=(
            "Compare the citations in a saved .hwpx, such as (author, 2025) and author(2025), with its list of "
            "references (참고문헌), by first author and year. Read-only."
        ),
        epilog="Exit status: 0 nothing to report, 1 something to look at, 2 usage error or unreadable input.",
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx document to read")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


_LABELS = {"missing_reference": "목록에 없음", "year_mismatch": "연도 다름", "uncited_reference": "본문에서 부르지 않음",
           "unconfirmed": "확인 표시 남음"}


def _human(report: CitationCheckReport) -> str:
    if report.status == "nothing_to_check":
        return "인용 점검: 인용과 참고문헌 목록을 찾지 못했습니다.\n"
    lines = [f"인용 점검: 본문 인용 {report.citations}건, 참고문헌 {len(report.references)}건, "
             f"다시 볼 것 {len(report.findings)}건"]
    if not report.has_reference_list:
        lines.append("- 참고문헌 목록을 찾지 못했습니다.")
    for item in report.findings:
        years = f" (목록에는 {', '.join(item.listed_years)}년)" if item.listed_years else ""
        lines.append(f"- [{_LABELS[item.code]}] {item.text}{years}")
    if report.unread_references:
        lines.append(f"- 저자와 연도를 읽지 못해 견주지 않은 목록 {len(report.unread_references)}줄")
        lines.extend(f"    {item['text']}" for item in report.unread_references)
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``check-citations`` 를 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["check-citations"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": CITATION_CHECK_SCHEMA_VERSION, "ok": False, "status": "error",
                                  "error": {"code": code, "message": message}}, ensure_ascii=False) + "\n")
        else:
            err.write(human)
        return EXIT_USAGE

    try:
        args = build_parser(prog).parse_args(arguments)
    except _Usage as usage:
        return fail("usage", usage.message, f"{usage.usage}{usage.message}\n")
    source = os.fspath(args.input)
    if not os.path.isfile(source):
        message = f"no such file: {source}"
        return fail("input_not_found", message, f"check-citations: {message}\n")
    try:
        report = check_citations(source)
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"check-citations: {message}\n")
    out.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n" if as_json else _human(report))
    return EXIT_CLEAN if report.ok else EXIT_FINDINGS


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
