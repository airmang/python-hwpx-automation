# SPDX-License-Identifier: Apache-2.0
"""새로 만든 문서의 줄 끝 다듬기.

두 가지를 한다. 어디서 줄이 바뀌는지는 python-hwpx의 조판 추정(``estimate_layout``)으로 본다.

* **갈라진 날짜·단위 묶기** — ``2026. 10. 1.``, ``30 명`` 이 줄 끝에서 갈라지면 그 빈칸을 묶음
  빈칸으로 바꾼다. 묶음 빈칸은 글을 찾아 바꿀 때 보통 빈칸과 다른 글자라서, 갈라지는 곳만 바꾼다.
* **꼬리 줄 당기기** — 마지막 줄에 한두 글자만 남은 문단의 자간을 조금 조여 윗줄로 올린다. 줄 수가
  실제로 줄지 않으면 자간을 되돌린다.

추정이 한/글과 다르면 효과가 없을 수 있다. 글의 내용은 바꾸지 않는다. 표 칸 안의 글은 보지 않는다.
방금 만든 문서에만 쓴다: 받은 문서의 자간은 그 문서를 만든 사람의 것이다.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
import re
import sys
from typing import Any, Iterator, Sequence, TextIO

__all__ = ["LineTidy", "tidy_lines", "tidy_new_document", "main"]

#: 자간을 이보다 더 조이지 않는다(%). 이보다 조이면 옆 문단과 빽빽함이 눈에 띄게 다르다.
MAX_SQUEEZE = 5
#: 마지막 줄에 이 글자 수까지 남으면 꼬리 줄로 본다.
MAX_TAIL_CHARS = 2
_NBSP = "\u00a0"
_BIND_ROUNDS = 3
#: ``11월 3일``, ``2026년 11월 3일``: 묶음 빈칸으로 바꾸는 엔진 규칙은 점으로 적은 날짜만 안다.
_MONTH_DAY = re.compile(r"(?<!\d)(?:\d{4}년[ \u00a0])?\d{1,2}월[ \u00a0]\d{1,2}일")


@dataclass(frozen=True)
class LineTidy:
    """다듬은 결과. *bound* 는 묶은 빈칸 수, *pulled* 는 꼬리 줄을 올린 문단 수."""

    bound: int = 0
    pulled: int = 0
    #: 추정이 문서를 따라가지 못해 아무것도 하지 않은 까닭. 다듬었으면 ``None``.
    skipped: str | None = None

    @property
    def changed(self) -> bool:
        return bool(self.bound or self.pulled)

    def to_dict(self) -> dict[str, Any]:
        return {"bound": self.bound, "pulled": self.pulled, "skipped": self.skipped}


def _text_runs(paragraph: Any) -> list[Any]:
    """문단의 글 런. 글 사이나 뒤에 다른 것이 섞였으면 빈 목록이다.

    앞머리의 글 없는 런은 괜찮다: 문서의 첫 문단은 쪽 설정이 든 런으로 시작한다."""

    runs = list(paragraph.runs)
    while runs and not runs[0].is_plain_text and not runs[0].text:
        runs.pop(0)
    return runs if all(run.is_plain_text for run in runs) else []


def _placed(document: Any) -> Iterator[tuple[tuple[int, int], Any, list[str]]]:
    """줄이 둘 이상이고 글만 든 본문 문단과 그 줄들의 글."""

    from hwpx.experimental import estimate_layout

    sections = [list(section.paragraphs) for section in document.sections]
    for placed in estimate_layout(document).paragraphs:
        lines = [line.text for line in placed.lines if not line.hidden]
        if len(lines) < 2 or any(text is None for text in lines):
            continue
        paragraph = sections[placed.section][placed.paragraph]
        if "".join(lines) != paragraph.text or not _text_runs(paragraph):
            continue  # 도형·쪽 번호 따위가 섞였거나 줄의 글을 문단의 글에 맞춰 볼 수 없다
        yield (placed.section, placed.paragraph), paragraph, lines


def _kept(text: str) -> str:
    """묶을 자리를 묶음 빈칸으로 바꾼 글. 점으로 적은 날짜와 숫자·단위는 python-hwpx 7.4부터 묶는다."""

    try:
        from hwpx.experimental import keep_together
    except ImportError:
        pass
    else:
        text = keep_together(text)
    return _MONTH_DAY.sub(lambda found: found.group().replace(" ", _NBSP), text)


def _split_spaces(text: str, lines: Sequence[str]) -> list[int]:
    """줄이 바뀌면서 날짜나 숫자와 단위를 가른 빈칸의 자리."""

    kept = _kept(text)
    ends: list[int] = []
    at = 0
    for line in lines[:-1]:
        at += len(line)
        ends.append(at)
    return [end - 1 for end in ends if text[end - 1] == " " and kept[end - 1] == _NBSP]


def _bind(paragraph: Any, spots: Sequence[int]) -> None:
    """*spots* 의 빈칸을 묶음 빈칸(``hp:nbSpace``)으로 바꾼다. 글자 모양은 그대로다."""

    text = paragraph.text
    kept = _kept(text)
    chars = list(text)
    for spot in spots:
        # 가른 빈칸이 든 묶음 전체: "2026. 10. 1."은 한 곳만 묶으면 다음 줄 끝에서 다시 갈라진다.
        first = last = spot
        while (before := text.rfind(" ", 0, first)) >= 0 and kept[before] == _NBSP and first - before <= 4:
            first = before
        while (after := text.find(" ", last + 1)) >= 0 and kept[after] == _NBSP and after - last <= 4:
            last = after
        for index in range(first, last + 1):
            if kept[index] == _NBSP:
                chars[index] = _NBSP
    pieces: list[tuple[str, Any]] = []
    at = 0
    runs = _text_runs(paragraph)
    for run in runs:
        size = len(run.text or "")
        pieces.append(("".join(chars[at:at + size]), run.char_pr_id_ref))
        at += size
    for run in runs:
        run.remove()
    for piece, shape in pieces:
        paragraph.add_run(piece, char_pr_id_ref=shape, expand_special_characters=True)


def _tail_paragraphs(document: Any, max_tail_chars: int) -> dict[tuple[int, int], tuple[Any, int]]:
    found = {}
    for key, paragraph, lines in _placed(document):
        tail = lines[-1].strip()
        if tail and len(tail) <= max_tail_chars and not lines[-2].endswith(("\n", "\r", "\u2028")):
            found[key] = (paragraph, len(lines))
    return found


def _pull_tails(document: Any, max_squeeze: int, max_tail_chars: int) -> int:
    waiting = _tail_paragraphs(document, max_tail_chars)
    before = {key: [run.char_pr_id_ref for run in _text_runs(paragraph)] for key, (paragraph, _count) in waiting.items()}
    spacing = {key: [run.letter_spacing or 0 for run in _text_runs(paragraph)] for key, (paragraph, _count) in waiting.items()}
    pulled = 0
    try:
        for squeeze in range(1, max_squeeze + 1):
            if not waiting:
                break
            for key, (paragraph, _count) in waiting.items():
                for run, own in zip(_text_runs(paragraph), spacing[key]):
                    run.letter_spacing = own - squeeze
            counts = {key: len(lines) for key, _paragraph, lines in _placed(document)}
            for key in [key for key, (_paragraph, count) in waiting.items() if counts.get(key, 1) < count]:
                # 추정과 한/글의 글자 폭이 조금 달라도 올라가도록, 한도 안에서 1%를 더 조인다.
                if squeeze < max_squeeze:
                    for run, own in zip(_text_runs(waiting[key][0]), spacing[key]):
                        run.letter_spacing = own - squeeze - 1
                del waiting[key]
                pulled += 1
    finally:  # 올라가지 않은 문단은 자간을 되돌린다. 추정이 도중에 멈춰도 같다.
        for key, (paragraph, _count) in waiting.items():
            for run, shape in zip(_text_runs(paragraph), before[key]):
                run.char_pr_id_ref = shape
    return pulled


def tidy_lines(document: Any, *, max_squeeze: int = MAX_SQUEEZE, max_tail_chars: int = MAX_TAIL_CHARS) -> LineTidy:
    """새로 만든 *document* 의 줄 끝을 다듬는다(문서를 바로 고친다).

    *max_squeeze* 는 자간을 조이는 한도(%, 0이면 꼬리 줄을 두고 날짜·단위만 묶는다), *max_tail_chars* 는
    꼬리 줄로 볼 글자 수다. 추정이 따라가지 못하는 문서는 그대로 두고 까닭을 ``skipped`` 에 적는다.
    """

    for name, value, least, most in (("max_squeeze", max_squeeze, 0, 10), ("max_tail_chars", max_tail_chars, 1, 10)):
        if isinstance(value, bool) or not isinstance(value, int) or not least <= value <= most:
            raise ValueError(f"{name} must be an integer from {least} to {most}")
    bound = pulled = 0
    try:
        for _round in range(_BIND_ROUNDS):
            split = [(paragraph, spots) for _key, paragraph, lines in _placed(document)
                     if (spots := _split_spaces(paragraph.text, lines))]
            if not split:
                break
            for paragraph, spots in split:
                _bind(paragraph, spots)
                bound += len(spots)
        if max_squeeze:
            pulled = _pull_tails(document, max_squeeze, max_tail_chars)
    except Exception as error:  # noqa: BLE001 - 다듬기는 덤이다. 추정이 못 따라가도 문서는 나와야 한다
        return LineTidy(bound, pulled, str(error))
    return LineTidy(bound, pulled)


def tidy_new_document(source: str | os.PathLike[str], output: str | os.PathLike[str], *,
                      max_squeeze: int = MAX_SQUEEZE) -> dict[str, Any]:
    """새로 만든 문서 *source* 를 다듬은 사본을 *output* 에 쓴다. *output* 이 이미 있으면 쓰지 않는다."""

    from hwpx import HwpxDocument

    from .workspace import publish_document_bytes

    with HwpxDocument.open(os.fspath(source)) as document:
        result = tidy_lines(document, max_squeeze=max_squeeze)
        payload = document.to_bytes()
    written = publish_document_bytes(os.fspath(output), payload, if_exists="refuse").path
    return {"ok": result.skipped is None, **result.to_dict(), "output": str(written)}


def main(argv: Sequence[str] | None = None, *, prog: str | None = None,
         stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    """``hwpx tidy-lines FILE --out OUT``. 0 다듬음, 1 추정이 따라가지 못함, 2 사용법·입력 오류."""

    out, err = stdout or sys.stdout, stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["tidy-lines"]:
        arguments = arguments[1:]
    parser = argparse.ArgumentParser(prog=f"{prog} tidy-lines" if prog else "tidy-lines", description=(
        "Write a copy of a newly made .hwpx with its line ends tidied: a date, or a number and its unit, stays on one "
        "line, and a last line of one or two characters is pulled up by tightening the letter spacing. Line breaks are "
        "the layout estimate's, not Hancom's. Exit status: 0 tidied, 1 the estimate does not follow the document, "
        "2 usage or input error."))
    parser.add_argument("input", metavar="FILE", help="the .hwpx document to read (never changed)")
    parser.add_argument("--out", metavar="FILE", required=True, help="the copy to write; must not exist yet")
    parser.add_argument("--max-squeeze", type=int, default=MAX_SQUEEZE, metavar="P",
                        help=f"tighten letter spacing by at most P percent (0 to 10, default {MAX_SQUEEZE})")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    args = parser.parse_args(arguments)
    try:
        result = tidy_new_document(args.input, args.out, max_squeeze=args.max_squeeze)
    except Exception as error:  # noqa: BLE001 - 열 수 없는 파일이거나 사본을 쓸 수 없다
        if args.json:
            out.write(json.dumps({"ok": False, "status": "error", "message": str(error)}, ensure_ascii=False) + "\n")
        else:
            err.write(f"tidy-lines: {error}\n")
        return 2
    if args.json:
        out.write(json.dumps(result, ensure_ascii=False) + "\n")
    elif result["skipped"]:
        out.write(f"줄을 어림하지 못해 더 다듬지 않았습니다: {result['skipped']}\n새 파일: {result['output']}\n")
    else:
        out.write(f"날짜·단위 {result['bound']}곳을 묶고 꼬리 줄 {result['pulled']}곳을 올렸습니다.\n"
                  f"새 파일: {result['output']}\n")
    return 0 if result["ok"] else 1
