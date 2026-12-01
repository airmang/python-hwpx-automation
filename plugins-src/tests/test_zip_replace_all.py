# SPDX-License-Identifier: Apache-2.0
"""scripts/zip_replace_all.py is a thin wrapper over python-hwpx (#243, hwpx-plugins#62).

What the text replacement does (text nodes only, escaping, layout caches) is python-hwpx's
``hwpx.patch.replace_package_text`` and is tested there. These tests cover the wrapper: it
hands the bytes to python-hwpx, writes only output that passed the open-safety check, keeps
``--inplace``/``--backup`` (the backup only once the result passed), and refuses an ``.hwp``.
Every package here is synthetic.
"""

import ast
import importlib.util
import zipfile
from pathlib import Path

import pytest

SPEC = Path(__file__).resolve().parents[1] / "scripts" / "zip_replace_all.py"
spec = importlib.util.spec_from_file_location("zip_replace_all", SPEC)
zip_replace_all_module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(zip_replace_all_module)

def _write_package(path: Path, text: str = "OLD") -> None:
    from hwpx import HwpxDocument

    with HwpxDocument.new() as document:
        document.add_paragraph(text)
        document.save(path)


def _section(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("Contents/section0.xml").decode("utf-8")


def test_the_script_writes_no_zip_and_edits_no_xml_itself() -> None:
    tree = ast.parse(SPEC.read_text(encoding="utf-8"))
    names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert "ZipFile" not in names and "lineSegArray" not in SPEC.read_text(encoding="utf-8")


def test_replacement_is_python_hwpx_replace_package_text(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    calls: list[dict[str, str]] = []
    from hwpx.patch import replace_package_text as real

    def recording(data, replacements):
        assert isinstance(data, bytes)
        calls.append(dict(replacements))
        return real(data, replacements)

    monkeypatch.setattr(zip_replace_all_module, "_engine_replace_package_text", lambda: recording)

    stats = zip_replace_all_module.zip_replace_all(source, target, {"OLD": "NEW TEXT"})

    assert calls == [{"OLD": "NEW TEXT"}]
    assert "NEW TEXT" in _section(target)
    assert stats["replacements"] == 1 and stats["changed_parts"] == ["Contents/section0.xml"]


def test_an_engine_without_the_api_is_refused_and_nothing_is_written(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)

    def missing():
        raise RuntimeError("python-hwpx>=6.10.0 is required (hwpx.patch.replace_package_text)")

    monkeypatch.setattr(zip_replace_all_module, "_engine_replace_package_text", missing)
    assert zip_replace_all_module.main([str(source), str(target), "--replace", "OLD=NEW"]) == 1
    assert not target.exists()


def test_zip_replace_all_public_api_does_not_accept_open_safety_bypass(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="verify_open_safety"):
        zip_replace_all_module.zip_replace_all(
            tmp_path / "a.hwpx", tmp_path / "b.hwpx", {"OLD": "NEW"}, verify_open_safety=False
        )


def _unsafe(monkeypatch) -> None:
    def refuse(_source):
        raise RuntimeError("unsafe")

    monkeypatch.setattr(zip_replace_all_module, "validate_open_safety", refuse)


def test_zip_replace_all_function_preserves_existing_output_when_open_safety_fails(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    target.write_bytes(b"existing output")
    _unsafe(monkeypatch)

    with pytest.raises(RuntimeError, match="unsafe"):
        zip_replace_all_module.zip_replace_all(source, target, {"OLD": "NEW"})

    assert target.read_bytes() == b"existing output"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx", "target.hwpx"]


def test_main_preserves_existing_output_when_open_safety_validation_fails(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    target.write_bytes(b"existing output")
    _unsafe(monkeypatch)

    assert zip_replace_all_module.main([str(source), str(target), "--replace", "OLD=NEW"]) == 1
    assert target.read_bytes() == b"existing output"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx", "target.hwpx"]


def test_main_preserves_inplace_source_and_makes_no_backup_when_open_safety_fails(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    _write_package(source)
    original = source.read_bytes()
    _unsafe(monkeypatch)

    result = zip_replace_all_module.main([str(source), "--inplace", "--backup", "--replace", "OLD=NEW"])

    assert result == 1
    assert source.read_bytes() == original
    # The backup comes only after the result passed: a refused run leaves the folder as it was.
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx"]


def test_main_inplace_backup_keeps_the_input_and_writes_the_result(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    _write_package(source)
    original = source.read_bytes()

    assert zip_replace_all_module.main([str(source), "--inplace", "--backup", "--replace", "OLD=NEW"]) == 0

    assert (tmp_path / "source.hwpx.bak").read_bytes() == original
    assert "NEW" in _section(source)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx", "source.hwpx.bak"]


def test_main_auto_fix_ns_normalizes_with_python_hwpx_before_writing(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)

    assert zip_replace_all_module.main([str(source), str(target), "--replace", "OLD=NEW", "--auto-fix-ns"]) == 0

    section = _section(target)
    assert "NEW" in section and "xmlns:hp10=" in section
