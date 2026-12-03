# SPDX-License-Identifier: Apache-2.0
"""zip_replace_all.py replaces text nodes only (audit ENG-02 / ENG-35).

Attribute values (sizes, ids, font names) must survive any key, values are
escaped, and a line break in a value becomes ``hp:lineBreak``. Since #243 the
script hands the work to python-hwpx's ``replace_package_text``; these tests
check that what users get through the script keeps those properties. The
fixture is a complete package, so the open-safety check runs for real.
"""

import importlib.util
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "scripts" / "zip_replace_all.py"
spec = importlib.util.spec_from_file_location("zip_replace_all_text_nodes", SPEC)
zip_replace_all_module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(zip_replace_all_module)

_HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
_OPF = "http://www.idpf.org/2007/opf/"
_LINESEGS = (
    '<hp:linesegarray><hp:lineseg textpos="0" vertpos="100" vertsize="1000" textheight="1000" '
    'baseline="850" spacing="600" horzpos="0" horzsize="42520" flags="393216"/></hp:linesegarray>'
)


def _write_styled_package(path: Path) -> None:
    """A complete package python-hwpx writes, with what the tests look for put in.

    It passes the engine's open-safety check, so a replacement is really written: since
    python-hwpx 7.1 a package that fails the check gives back its source and reports nothing
    replaced (airmang/python-hwpx#871). The first paragraph carries a layout cache, the section
    ends with a comment holding the keys, and the package title is ``{NAME}``.
    """

    from hwpx import HwpxDocument

    document = HwpxDocument.new()
    document.add_paragraph("바탕 화면에 100원, {NAME} 귀하")
    document.add_paragraph("A & B <끝>")
    with zipfile.ZipFile(io.BytesIO(document.to_bytes())) as made:
        parts = [(info, made.read(info.filename)) for info in made.infolist()]
    with zipfile.ZipFile(path, "w") as archive:
        for info, data in parts:
            if info.filename == "Contents/section0.xml":
                xml = data.decode("utf-8")
                xml = xml.replace("귀하</hp:t></hp:run></hp:p>", "귀하</hp:t></hp:run>" + _LINESEGS + "</hp:p>", 1)
                xml = xml.replace("</hs:sec>", "<!-- 바탕 100 {NAME} --></hs:sec>")
                data = xml.encode("utf-8")
            elif info.filename == "Contents/content.hpf":
                xml = data.decode("utf-8").replace("<opf:title/>", "<opf:title>{NAME}</opf:title>", 1)
                xml = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "2026-01-02T03:04:05Z", xml)
                data = xml.encode("utf-8")
            archive.writestr(info, data)


def _attributes(xml: str) -> list[tuple[str, str, str]]:
    """Every attribute value outside the line-layout caches, which a changed part drops."""

    root = ET.fromstring(xml.encode("utf-8"))
    return sorted(
        (element.tag, name, value)
        for element in root.iter()
        for name, value in element.attrib.items()
        if "lineseg" not in element.tag.lower()
    )


def _text_of(xml: str) -> str:
    return "".join(ET.fromstring(xml.encode("utf-8")).itertext())


def _title(hpf: str) -> str | None:
    return ET.fromstring(hpf.encode("utf-8")).find(f"{{{_OPF}}}metadata/{{{_OPF}}}title").text


def _paragraph_texts(section: str) -> list[str]:
    return ["".join(element.itertext()) for element in ET.fromstring(section.encode("utf-8")).iter(f"{{{_HP}}}t")]


def _run(source: Path, target: Path, replacements: dict[str, str]) -> dict:
    return zip_replace_all_module.zip_replace_all(source, target, replacements)


def _read(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read(name).decode("utf-8")


def test_digit_key_leaves_sizes_ids_and_other_attribute_values_alone(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_styled_package(source)

    stats = _run(source, target, {"100": "999"})

    section = _read(target, "Contents/section0.xml")
    # height="1000" must not become "9990".
    assert _read(target, "Contents/header.xml") == _read(source, "Contents/header.xml")
    assert _read(target, "Contents/content.hpf") == _read(source, "Contents/content.hpf")
    assert _attributes(section) == _attributes(_read(source, "Contents/section0.xml"))
    assert "999원" in _text_of(section)
    assert "<!-- 바탕 100 {NAME} -->" in section
    assert "linesegarray" not in section
    assert stats["replacements"] == 1
    assert stats["changed_xml"] == 1
    assert stats["layout_caches_removed"] == 1


def test_word_inside_a_font_name_does_not_rename_the_font(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_styled_package(source)

    stats = _run(source, target, {"바탕": "기반"})

    header = _read(target, "Contents/header.xml")
    assert header == _read(source, "Contents/header.xml")
    assert "함초롬바탕" in re.findall(r'face="([^"]+)"', header)
    assert _text_of(_read(target, "Contents/section0.xml")).startswith("기반 화면에")
    assert stats["replacements"] == 1


def test_values_with_xml_special_characters_are_escaped(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_styled_package(source)

    stats = _run(
        source,
        target,
        {"{NAME}": "R&D <1팀>", "끝": "</hp:t><hp:t>주입"},
    )

    section = _read(target, "Contents/section0.xml")
    texts = _paragraph_texts(section)  # still well-formed
    assert texts == ["바탕 화면에 100원, R&D <1팀> 귀하", "A & B <</hp:t><hp:t>주입>"]
    assert "R&amp;D &lt;1팀&gt;" in section
    assert _title(_read(target, "Contents/content.hpf")) == "R&D <1팀>"
    assert stats["replacements"] == 3


def test_key_with_ampersand_matches_escaped_source_text(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_styled_package(source)

    stats = _run(source, target, {"A & B": "갑과 을"})

    assert stats["replacements"] == 1
    assert "갑과 을 &lt;끝&gt;" in _read(target, "Contents/section0.xml")


@pytest.mark.xfail(
    reason=(
        "python-hwpx의 replace_package_text가 줄바꿈 값을 아직 hp:lineBreak로 쓰지 않는다 "
        "(airmang/python-hwpx#826, python-hwpx 7.1에서 고친다). 스크립트는 core에 맡기므로 core가 고치면 통과한다."
    ),
    strict=False,
)
def test_newline_in_value_becomes_line_break_element_through_python_hwpx(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_styled_package(source)

    stats = _run(source, target, {"{NAME}": "홍길동\r\n2학년 3반\n담임"})

    section = _read(target, "Contents/section0.xml")
    assert "홍길동<hp:lineBreak/>2학년 3반<hp:lineBreak/>담임 귀하</hp:t>" in section
    root = ET.fromstring(section.encode("utf-8"))
    first = next(root.iter(f"{{{_HP}}}t"))
    assert "\n" not in "".join(first.itertext())
    assert len(first.findall(f"{{{_HP}}}lineBreak")) == 2
    # Outside a paragraph text element there is no lineBreak to write: it stays plain text.
    hpf = _read(target, "Contents/content.hpf")
    assert "lineBreak" not in hpf
    assert "홍길동\n2학년 3반\n담임" in hpf
    assert stats["replacements"] == 2


@pytest.mark.parametrize(
    "replacements",
    [{"100": "999"}, {"바탕": "기반"}, {"0": "9", "돋움": "X&<"}],
)
def test_real_document_keeps_every_attribute_value_and_font_name(
    tmp_path: Path, replacements: dict[str, str]
) -> None:
    """The audit case: digits and a font-name fragment on a Hangul-saved document."""

    source = ROOT / "demo" / "024-mixed-form" / "source.hwpx"
    with zipfile.ZipFile(source) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith((".xml", ".hpf"))]
        before = {name: archive.read(name).decode("utf-8") for name in names}

    target = tmp_path / "out.hwpx"
    _run(source, target, replacements)

    for name in names:
        assert _attributes(_read(target, name)) == _attributes(before[name]), name


def test_main_warns_when_nothing_matched(tmp_path: Path, monkeypatch, capsys) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_styled_package(source)
    result = zip_replace_all_module.main([str(source), str(target), "--replace", "1000=9990"])

    captured = capsys.readouterr()
    assert result == 0
    assert "replacements=0" in captured.out
    assert "no text matched" in captured.err
    assert _read(target, "Contents/header.xml") == _read(source, "Contents/header.xml")
