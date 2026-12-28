# SPDX-License-Identifier: Apache-2.0
"""기본 양식 여섯 가지로 새 문서를 만든다: 운영 계획서, 결과 보고서, 회의록, 신청서, 행사 안내문, 1쪽 요약 보고.

내용은 JSON으로 적고 모양은 이름으로 고른다. 같은 내용으로 세 모양을 모두 만들 수 있다.

- ``standard`` (기본형): 회사, 동아리, 개인, 기관 누구나 쓰는 깔끔한 문서 모양
- ``design`` (디자인형): 홍보와 발표에 쓰는 편집 디자인 모양
- ``public`` (공공기관형): 관공서와 학교에서 결재받거나 제출하는 공공 문서의 익숙한 모양
- ``auto`` (추천): 양식마다 권하는 쪽. 행사 안내문은 디자인형, 나머지는 기본형

모양은 문서를 쓸 사람이 고른다. 부탁한 사람이 모양을 말하지 않았으면 만들기 전에 ``lookQuestion`` 을 한 번 묻고,
"알아서 해 줘"라고 하면 ``auto`` 로 만든다.

    from hwpx_automation.basic_documents import create_basic_document, document_frame, list_basic_documents

    list_basic_documents()                              # 고를 수 있는 양식, 권하는 모양, 물어볼 말
    content = document_frame("회의록")                  # 빈 내용 틀. <…> 를 채운다
    create_basic_document("회의록", content, look="디자인형").save("회의록.hwpx")

받은 양식을 채우는 일은 :mod:`hwpx_automation.forms` 와 :mod:`hwpx_automation.template` 이 맡는다.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import sys
from typing import TYPE_CHECKING, Any, Mapping, Sequence, TextIO

from .office.authoring.basic_document_content import (
    KINDS, SAMPLES, BasicDocumentError, DocumentKind, check_content, content_frame, find_kind,
)

if TYPE_CHECKING:
    from hwpx import HwpxDocument

__all__ = [
    "BASIC_DOCUMENT_COLORS", "BASIC_DOCUMENT_LOOKS", "BasicDocumentError", "create_basic_document",
    "document_frame", "document_schema", "list_basic_documents", "main", "sample_content", "write_basic_document",
]

BASIC_DOCUMENT_LOOKS = {"standard": "기본형", "design": "디자인형", "public": "공공기관형"}
BASIC_DOCUMENT_COLORS = {"blue": "파랑", "green": "초록", "orange": "주황", "violet": "보라", "ink": "먹색"}


_AUTO = {"auto", "추천"}


def _pick(value: str, names: Mapping[str, str], what: str) -> str:
    for key, name in names.items():
        if str(value).strip().lower() in {key, name}:
            return key
    raise BasicDocumentError(f"모르는 {what} {value!r}. 쓸 수 있는 {what}: "
                             + ", ".join(f"{key}({name})" for key, name in names.items()))


def _look(value: str, kind: DocumentKind) -> str:
    return kind.look if str(value).strip().lower() in _AUTO else _pick(value, BASIC_DOCUMENT_LOOKS, "모양")


def _look_question(kind: DocumentKind) -> str:
    """모양을 말하지 않은 사람에게 물어볼 말. 권하는 쪽을 함께 적는다."""
    uses = {"standard": "누구나 쓰는 깔끔한", "design": "홍보·발표용으로 세련된", "public": "관공서 결재·제출용"}
    choices = [f"{uses[key]} {name}{'(추천)' if key == kind.look else ''}" for key, name in BASIC_DOCUMENT_LOOKS.items()]
    return f"{kind.name}의 모습을 골라 주세요: {', '.join(choices)}"


def list_basic_documents() -> list[dict[str, Any]]:
    """고를 수 있는 양식: 키, 이름, 쓰임, 모양과 권하는 모양, 모양을 물어볼 말, 색."""
    return [{"kind": kind.key, "name": kind.name, "use": kind.use, "looks": dict(BASIC_DOCUMENT_LOOKS),
             "recommendedLook": kind.look, "lookQuestion": _look_question(kind), "colors": dict(BASIC_DOCUMENT_COLORS),
             "defaultColors": dict(zip(BASIC_DOCUMENT_LOOKS, kind.colors)), "onePage": kind.pages == 1}
            for kind in KINDS.values()]


def document_frame(kind: str) -> dict[str, Any]:
    """*kind* 의 빈 내용 틀. ``<…>`` 안내 글을 실제 내용으로 바꾸고, 필요 없는 항목은 지운다."""
    return content_frame(find_kind(kind))


def document_schema(kind: str) -> dict[str, Any]:
    """*kind* 의 내용이 지켜야 할 JSON Schema."""
    return find_kind(kind).model.model_json_schema()


def sample_content(kind: str) -> dict[str, Any]:
    """*kind* 의 완성 예시에 쓴 내용. 모두 지어낸 것이다."""
    return deepcopy(SAMPLES[find_kind(kind).key])


def create_basic_document(kind: str, content: Mapping[str, Any], *, look: str = "auto",
                          color: str | None = None) -> "HwpxDocument":
    """기본 양식으로 새 문서를 만들어 돌려준다. 저장은 부르는 쪽이 한다.

    *kind*, *look*, *color* 는 키나 한글 이름으로 고른다. *look* 이 ``auto`` 면 양식마다 권하는 모양으로 만든다. *color* 를 주지 않으면 양식마다 정한 색을 쓴다.
    내용이 틀에 맞지 않거나 채우지 않은 칸이 있으면 문서를 만들지 않고 :class:`BasicDocumentError` 를 낸다.
    """
    chosen = find_kind(kind)
    look = _look(look, chosen)
    color = _pick(color, BASIC_DOCUMENT_COLORS, "색") if color else chosen.colors[look == "design"]
    checked = check_content(chosen, content)
    from .line_tidy import tidy_lines
    from .markdown._import import settle_long_tables
    from .office.authoring import basic_document_design, basic_document_public, basic_document_standard

    builders = {"standard": basic_document_standard, "design": basic_document_design, "public": basic_document_public}[look]
    document = builders.BUILDERS[chosen.key](checked, color)
    tidy_lines(document)
    settle_long_tables(document)
    return document


def _estimated_pages(document: "HwpxDocument") -> int | None:
    from hwpx.experimental import estimate_layout

    try:
        return len(estimate_layout(document).pages) or None
    except Exception:  # noqa: BLE001 - 쪽수는 덤이다. 추정이 못 따라가도 문서는 나와야 한다
        return None


def write_basic_document(kind: str, content: Mapping[str, Any], output: str, *, look: str = "auto",
                         color: str | None = None) -> dict[str, Any]:
    """문서를 만들어 *output* 에 쓰고 결과를 돌려준다. *output* 이 이미 있으면 쓰지 않는다.

    ``estimatedPages`` 는 조판 추정으로 센 쪽수이고 한/글의 쪽수가 아니다.
    """
    from .workspace import publish_document_bytes

    chosen = find_kind(kind)
    look = _look(look, chosen)
    document = create_basic_document(kind, content, look=look, color=color)
    pages = _estimated_pages(document)
    warnings = []
    if chosen.pages and pages and pages > chosen.pages:
        warnings.append(f"{chosen.name}는 {chosen.pages}쪽 양식인데 {pages}쪽으로 추정됩니다. 내용을 줄이거나 한/글에서 확인해 주세요.")
    written = publish_document_bytes(str(output), document.to_bytes(), if_exists="refuse").path
    return {"ok": True, "kind": chosen.key, "look": look, "output": str(written),
            "estimatedPages": pages, "warnings": warnings}


# --- 명령줄 ------------------------------------------------------------------------------------
def _parser(prog: str | None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=f"{prog} basic-document" if prog else "basic-document", description=(
        "Make a new document from one of six built-in kinds: operating_plan, result_report, minutes, application, "
        "event_notice, one_page_brief. Exit status: 0 done, 2 usage or input error."))
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="the kinds, looks and colours to choose from")
    for name, text in (("frame", "the empty content frame as JSON; replace every <...> hint"),
                       ("sample", "the finished sample's content as JSON"), ("schema", "the content's JSON Schema")):
        actions.add_parser(name, help=text).add_argument("kind", metavar="KIND", help="a key such as minutes, or 회의록")
    create = actions.add_parser("create", help="make the document")
    create.add_argument("kind", metavar="KIND", help="a key such as minutes, or 회의록")
    source = create.add_mutually_exclusive_group(required=True)
    source.add_argument("--content", metavar="FILE", help="the filled content frame (JSON, UTF-8)")
    source.add_argument("--sample", action="store_true", help="use the finished sample's content")
    create.add_argument("--look", metavar="LOOK", help=(
        "required: standard(기본형), design(디자인형), public(공공기관형), or auto(추천) for the kind's recommended look. "
        "Ask the person once if they have not said which"))
    create.add_argument("--color", metavar="COLOR", help="blue, green, orange, violet or ink; default: the kind's own")
    create.add_argument("--out", required=True, metavar="FILE", help="the .hwpx to write; must not exist yet")
    return parser


def _run(args: argparse.Namespace) -> Any:
    if args.action == "list":
        return {"ok": True, "documents": list_basic_documents()}
    if args.action == "create":
        if args.look is None:
            raise BasicDocumentError("모양을 고르지 않았습니다.", [
                _look_question(find_kind(args.kind)),
                "기본형은 --look standard, 디자인형은 --look design, 공공기관형은 --look public, 맡긴다고 하면 --look auto 를 붙여 주세요."])
        if args.sample:
            content = sample_content(args.kind)
        else:
            with open(args.content, encoding="utf-8-sig") as stream:
                content = json.load(stream)
        return write_basic_document(args.kind, content, args.out, look=args.look, color=args.color)
    return {"frame": document_frame, "sample": sample_content, "schema": document_schema}[args.action](args.kind)


def _human(action: str, result: Mapping[str, Any]) -> str:
    if action == "list":
        lines = [f"{item['name']} ({item['kind']}): {item['use']}. 추천 {BASIC_DOCUMENT_LOOKS[item['recommendedLook']]}"
                 for item in result["documents"]]
        lines += ["", "모양: " + ", ".join(f"{name}({key})" for key, name in BASIC_DOCUMENT_LOOKS.items()),
                  "색: " + ", ".join(f"{name}({key})" for key, name in BASIC_DOCUMENT_COLORS.items())]
        return "\n".join(lines)
    if action == "create":
        pages = f" (추정 {result['estimatedPages']}쪽)" if result["estimatedPages"] else ""
        colors = ", ".join(BASIC_DOCUMENT_COLORS.values())
        return "\n".join([f"새 문서: {result['output']}{pages}, {BASIC_DOCUMENT_LOOKS[result['look']]}",
                          f"색은 --color 로 바꿀 수 있습니다: {colors}", *result["warnings"]])
    return json.dumps(result, ensure_ascii=False, indent=2)


def main(argv: Sequence[str] | None = None, *, prog: str | None = None,
         stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    """``hwpx basic-document list|frame|sample|schema|create``. 0 끝남, 2 사용법·입력 오류."""

    out, err = stdout or sys.stdout, stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["basic-document"]:
        arguments = arguments[1:]
    args = _parser(prog).parse_args(arguments)
    try:
        result = _run(args)
    except Exception as error:  # noqa: BLE001 - 읽을 수 없는 내용이거나 파일을 쓸 수 없다
        problems = list(error.problems) if isinstance(error, BasicDocumentError) else [str(error)]
        if args.json:
            out.write(json.dumps({"ok": False, "status": "error", "problems": problems}, ensure_ascii=False) + "\n")
        else:
            err.write("basic-document: " + "\n  ".join(problems) + "\n")
        return 2
    out.write((json.dumps(result, ensure_ascii=False) if args.json else _human(args.action, result)) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
