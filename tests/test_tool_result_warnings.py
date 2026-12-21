# SPDX-License-Identifier: Apache-2.0
"""python-hwpx's warnings reach the tool result (#244).

python-hwpx says some things only in a Python warning. The MCP call gate
(``runtime._strict_call_tool_handler``) records the warnings raised while a tool runs and puts
them in the result's ``warnings``. This is the contract test: every ``warnings.warn`` in
python-hwpx is listed below with the tool path that reaches it (and a test here), or why no tool
reaches it. A new warning in python-hwpx fails the count until it is listed.

Synthetic documents only.
"""

from __future__ import annotations

import asyncio
import inspect
import re
import warnings
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import mcp.types as mcp_types
import pytest

import hwpx
from hwpx._document import persistence
from hwpx.errors import ERROR_CODES
from hwpx.hwp5.errors import Hwp5ConversionReport
from hwpx.opc import package
import hwpx_automation.server as server
from hwpx_automation import quality as quality_contract
from hwpx_automation.upstream import HwpxDocument

#: Each python-hwpx source file with ``warnings.warn`` calls: how many, and how a tool reaches them.
CORE_WARNING_SITES: dict[str, tuple[int, str]] = {
    "document.py": (2, "opening an .hwp: content not converted / damage read past -- every tool that opens .hwp (test_hwp_conversion_*)"),
    "opc/package.py": (3, "a package notice on open (any tool opening it); doc.package.save -- no tool calls it"),
    "oxml/section.py": (1, "a section holding more than one hp:secPr (the first is used; Hancom saves one) -- set_page_setup, set_page_number on such a document"),
    "oxml/paragraph.py": (2,"add_shape/add_control producing what Hancom refuses -- no tool adds raw shapes or controls"),
    "patch.py": (2, "byte patch: refused ops with partial (DeprecationWarning, not forwarded) and the write notice -- byte_preserving_patch, apply_body_ops"),
    "tools/archive_cli.py": (2, "the hwpx-archive command line -- no tool"),
    "_document/layout.py": (1, "a header/footer that replaces a page number or text -- set_header_footer (test_a_footer_that_drops_the_page_number_says_so)"),
    "_document/ns/page.py": (1, "page settings without a section on a document of several -- set_page_setup (test_page_setup_on_two_sections_says_only_the_last_changed)"),
    "_document/ns/text.py": (1, "doc.text.replace that matched nothing in its default scope -- no tool calls doc.text.replace"),
    "_document/persistence.py": (4, "every save: experimental .hwp writer, a name/format note, a table taller than the page, section settings moved (7.1.x; gone after python-hwpx#912, which keeps them) -- every writing tool"),
    "_document/save_checks.py": (2, "every save of an edited part: a line cache its text outgrew dropped, header definitions out of their places -- every writing tool"),
    "__init__.py": (1, "a removed public name (DeprecationWarning, not forwarded)"),
}


CORE_PICTURE_ASPECT = "keep_aspect" in inspect.signature(HwpxDocument.add_picture).parameters

#: Whether the running python-hwpx reports the damage an .hwp reader read past (7.1:
#: ``conversion_report.damaged`` and its warning). The released 7.0.3 does not.
CORE_REPORTS_HWP_DAMAGE = "damaged" in getattr(Hwp5ConversionReport, "__dataclass_fields__", {})

#: The released core 7.0.3 has fewer sites (the CI release job tests against it). Exact too:
#: the core 7.1 sites above are the ones added since.
CORE_703_WARNING_COUNTS: dict[str, int] = {
    "document.py": 1,
    "opc/package.py": 1,
    "oxml/paragraph.py": 2,
    "tools/archive_cli.py": 1,
    "_document/layout.py": 1,
    "_document/ns/page.py": 1,
    "_document/ns/text.py": 1,
    "_document/persistence.py": 3,
    "__init__.py": 1,
}


def _core_warning_counts() -> dict[str, int]:
    root = Path(hwpx.__file__).resolve().parent
    counts: dict[str, int] = {}
    for path in sorted(root.rglob("*.py")):
        found = len(re.findall(r"\bwarnings\.warn\(", path.read_text(encoding="utf-8")))
        if found:
            counts[path.relative_to(root).as_posix()] = found
    return counts


def test_every_python_hwpx_warning_is_listed_with_the_tool_that_reaches_it() -> None:
    if not CORE_REPORTS_HWP_DAMAGE:
        assert _core_warning_counts() == CORE_703_WARNING_COUNTS
        return
    expected = {name: count for name, (count, _how) in CORE_WARNING_SITES.items()}
    if hasattr(persistence, "_later_section_settings_notices"):  # python-hwpx#912: the save keeps the settings
        expected["_document/persistence.py"] -= 1
    if hasattr(package, "PASSWORD_DROPPED_NOTICE"):
        # Both doc.save and package.save warn on writing a password-opened
        # document without encryption. Only doc.save is used by writing tools.
        expected["opc/package.py"] += 1
        expected["_document/persistence.py"] += 1
    if "ref-text-range-unsupported" in ERROR_CODES:
        # set_table_cell_text and paragraph writes can replace or empty a memo selection.
        expected["oxml/_reference_text.py"] = 1
    if CORE_PICTURE_ASPECT:  # python-hwpx#995 added both picture warnings
        # insert_picture forwards omitted dimensions to doc.add_picture.
        expected["_document/media.py"] = 1
        # Only direct paragraph.add_picture with omitted height can reach this.
        # Both the blueprint and the seal provide explicit dimensions.
        expected["oxml/objects.py"] = 1
    if hasattr(hwpx.errors, "UnknownNameWarning"):
        # A misspelled Python object attribute is assigned directly. Tools use
        # known attributes and never bind user-supplied Python attribute names.
        expected["oxml/utils.py"] = 1
    assert _core_warning_counts() == expected


def _call(name: str, arguments: dict[str, Any]) -> Any:
    request = SimpleNamespace(params=SimpleNamespace(name=name, arguments=arguments))
    return asyncio.run(server._strict_call_tool_handler(request))


def _structured(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    response = _call(name, arguments)
    assert not isinstance(response, mcp_types.ErrorData), response
    return response.root.structuredContent


def _two_sections(path: Path) -> str:
    with HwpxDocument.new() as document:
        document.sections[0].paragraphs[0].text = "첫 구역"
        document.add_section()
        document.add_paragraph("둘째 구역")
        document.save(path)
    return str(path)


def test_page_setup_on_two_sections_says_only_the_last_changed(tmp_path: Path) -> None:
    result = _structured("set_page_setup", {"filename": _two_sections(tmp_path / "two.hwpx"), "orientation": "landscape"})

    assert any("마지막 구역만" in line for line in result["warnings"]), result.get("warnings")
    assert all(line.startswith("UserWarning: ") for line in result["warnings"])


def test_a_footer_that_drops_the_page_number_says_so(tmp_path: Path) -> None:
    target = tmp_path / "footer.hwpx"
    with HwpxDocument.new() as document:
        document.sections[0].paragraphs[0].text = "본문"
        document.save(target)
    _structured("set_page_number", {"filename": str(target), "target": "footer"})

    result = _structured("set_header_footer", {"filename": str(target), "kind": "footer", "text": "합성 꼬리말"})

    assert any("쪽 번호" in line and "지워집니다" in line for line in result["warnings"]), result.get("warnings")


def test_the_text_of_a_result_carries_the_warnings_too(tmp_path: Path) -> None:
    response = _call("set_page_setup", {"filename": _two_sections(tmp_path / "two.hwpx"), "orientation": "landscape"})
    texts = [item.text for item in response.root.content if isinstance(item, mcp_types.TextContent)]

    assert any("마지막 구역만" in text for text in texts)


def test_a_call_without_warnings_carries_none(tmp_path: Path) -> None:
    target = tmp_path / "plain.hwpx"
    with HwpxDocument.new() as document:
        document.sections[0].paragraphs[0].text = "본문"
        document.save(target)

    result = _structured("add_paragraph", {"filename": str(target), "text": "추가"})

    assert "warnings" not in result and "coreWarnings" not in result


@pytest.fixture
def lossy_hwp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A synthetic .hwp whose conversion reports content it did not convert and damage it read past."""

    source = tmp_path / "lossy.hwp"
    with HwpxDocument.new() as document:
        document.sections[0].paragraphs[0].text = "합성 한글 문서"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            document.save(source)

    import hwpx.hwp5.package as hwp5_package

    convert = hwp5_package.convert

    def lossy(data: bytes) -> Any:
        converted = convert(data)
        report = SimpleNamespace(unconverted={"ole-object": 1}, dropped={}, damaged={"malformed-controls": 2})
        return SimpleNamespace(files=converted.files, report=report)

    monkeypatch.setattr(hwp5_package, "convert", lossy)
    return source


def test_hwp_conversion_losses_reach_a_read_tool(lossy_hwp: Path) -> None:
    result = _structured("get_document_info", {"filename": str(lossy_hwp)})

    lines = result.get("warnings") or result.get("coreWarnings")
    assert any(line.startswith("Hwp5ConversionWarning: HWP content not converted") for line in lines), result
    if CORE_REPORTS_HWP_DAMAGE:
        assert any("damage the reader read past" in line for line in lines), result


def test_hwp_conversion_report_is_kept_on_the_text_snapshot(lossy_hwp: Path) -> None:
    from hwpx_automation.hwp_support import extract_hwp_text

    snapshot = extract_hwp_text(lossy_hwp)

    assert snapshot.conversion == {
        "unconverted": {"ole-object": 1},
        "dropped": {},
        # A core without damage reporting leaves the key present and empty.
        "damaged": {"malformed-controls": 2} if CORE_REPORTS_HWP_DAMAGE else {},
    }


def test_warning_lines_carry_no_paths() -> None:
    # 작업 PC 꼴 경로를 저장소에 그대로 두지 않으려고(공개 위생 검사) 조각으로 잇는다.
    windows_path = "C:" + "\\" + "Users" + r"\someone\docs\a.hwpx"
    posix_path = "/" + "home" + "/someone/docs/b.hwpx"
    message = f"could not keep {windows_path} and {posix_path}"
    record = warnings.WarningMessage(message, UserWarning, hwpx.__file__, 1)

    (line,) = quality_contract.tool_warning_lines([record])

    assert line == "UserWarning: could not keep <path> and <path>"


def test_warnings_from_elsewhere_and_deprecations_stay_out() -> None:
    records = [
        warnings.WarningMessage("third party", UserWarning, "/somewhere/else/lib.py", 1),
        warnings.WarningMessage("old name", DeprecationWarning, hwpx.__file__, 1),
    ]

    assert quality_contract.tool_warning_lines(records) == []


def test_overlapping_calls_keep_their_own_warnings() -> None:
    """Calls may overlap on the event loop; each call's warnings go to that call only."""

    with quality_contract.capture_tool_warnings() as first:
        with quality_contract.capture_tool_warnings() as second:
            warnings.warn("inner", UserWarning)
        warnings.warn("outer", UserWarning)

    assert [str(item.message) for item in second] == ["inner"]
    assert [str(item.message) for item in first] == ["outer"]


@pytest.mark.skipif("ref-text-range-unsupported" not in ERROR_CODES, reason="core before reference mapping")
@pytest.mark.parametrize(("text", "warning"), [("새 제목", "memo-range-replaced"), ("앞  뒤", "memo-range-empty")])
def test_cell_memo_selection_change_reaches_the_tool_result(tmp_path: Path, text: str, warning: str) -> None:
    target = tmp_path / "memo.hwpx"
    with HwpxDocument.new() as document:
        cell = document.add_table(1, 1).cell(0, 0)
        cell.text = "앞 대상 뒤"
        document.notes.add_memo("검토", paragraph=cell.paragraphs[0], match="대상")
        document.save(target)

    result = _structured("set_table_cell_text", {
        "filename": str(target), "table_index": 0, "row": 0, "col": 0, "text": text,
    })
    assert any(warning in message for message in result.get("warnings", [])), result


def test_text_mirror_keeps_omitted_nulls_and_independent_blocks() -> None:
    import json
    from hwpx_automation import runtime

    blocks = ['{"ok":true,"rows":[{"n":1}]}', 'summary', '{"ok":false}', '{"ok":true,"other":1}']
    structured = {"ok": True, "rows": [{"n": 1, "note": None}], "error": None, "warnings": None}
    result = mcp_types.CallToolResult(
        structuredContent=structured,
        content=[mcp_types.TextContent(type="text", text=body) for body in blocks],
    )
    updated = runtime._structured_with_warnings(result, ["review"])
    assert json.loads(updated.content[0].text) == {**json.loads(blocks[0]), "warnings": ["review"]}
    assert [item.text for item in updated.content[1:]] == blocks[1:]
    assert updated.structuredContent == {**structured, "warnings": ["review"]}


def test_insert_picture_reports_the_square_fallback(tmp_path: Path) -> None:
    # Runs on every core (the edit-compatibility job allows no skipped test): a core
    # without the picture warnings (before python-hwpx#995) must report nothing.
    path = tmp_path / "image.hwpx"
    with HwpxDocument.new() as document:
        document.save(path)
    # A synthetic 2-by-1 GIF. With height omitted the default size is square.
    result = _structured("insert_picture", {
        "filename": str(path),
        "image_format": "gif",
        "image_base64": "R0lGODdhAgABAIAAAAAAAAAAACwAAAAAAgABAAAIBQABAAgIADs=",
    })
    reported = any("using the width as height" in line for line in result.get("warnings") or [])
    assert reported is CORE_PICTURE_ASPECT
