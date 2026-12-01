# SPDX-License-Identifier: Apache-2.0
"""scripts/fix_namespaces.py is a thin wrapper over python-hwpx (#243, hwpx-plugins#62).

The normalization itself is ``hwpx.tools.repair.normalize_package_namespaces`` and is tested in
python-hwpx. These tests cover the wrapper: python-hwpx does the work, only output that passed
the open-safety check is written, a part that does not parse is a failure (not a quiet
"wrote"), ``--inplace --backup`` makes the backup only after the result passed, and the script
itself writes no ZIP. Every package here is synthetic.
"""

import ast
import builtins
import importlib.util
import zipfile
from pathlib import Path

import pytest

SPEC = Path(__file__).resolve().parents[1] / "scripts" / "fix_namespaces.py"
spec = importlib.util.spec_from_file_location("fix_namespaces", SPEC)
fix_namespaces_module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(fix_namespaces_module)


def _write_package(path: Path) -> None:
    from hwpx import HwpxDocument

    with HwpxDocument.new() as document:
        document.add_paragraph("본문")
        document.save(path)


def _read(path: Path, name: str) -> bytes:
    with zipfile.ZipFile(path) as archive:
        return archive.read(name)


def test_the_script_writes_no_zip_and_parses_no_xml_itself() -> None:
    text = SPEC.read_text(encoding="utf-8")
    tree = ast.parse(text)
    names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert "ZipFile" not in names
    assert "lxml" not in text and "etree" not in names


def test_fix_namespaces_normalizes_hwpml_root_namespace_surface(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)

    stats = fix_namespaces_module.fix_namespaces(str(source), str(target))

    assert stats["xml_failed"] == 0 and stats["xml_parts"] >= 2
    for name in ("Contents/header.xml", "Contents/section0.xml"):
        payload = _read(target, name)
        assert b"standalone='yes'" in payload or b'standalone="yes"' in payload
        assert b"xmlns:ha=" in payload
        assert b"xmlns:hp10=" in payload


def test_the_work_is_python_hwpx_normalize_package_namespaces(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    from hwpx.tools.repair import normalize_package_namespaces as real
    calls: list[bytes] = []

    def recording(data):
        calls.append(data)
        return real(data)

    monkeypatch.setattr(fix_namespaces_module, "_engine_normalize_package_namespaces", lambda: recording)
    fix_namespaces_module.fix_namespaces(str(source), str(target))
    assert calls == [source.read_bytes()]


def test_a_part_that_does_not_parse_is_a_failure_and_nothing_is_written(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("Contents/broken.xml", "<not-closed>")

    assert fix_namespaces_module.main([str(source), "--out", str(target)]) == 1
    assert not target.exists()


def test_fix_namespaces_public_api_does_not_accept_open_safety_bypass(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="verify_open_safety"):
        fix_namespaces_module.fix_namespaces(
            str(tmp_path / "a.hwpx"), str(tmp_path / "b.hwpx"), verify_open_safety=False
        )


def _unsafe(monkeypatch) -> None:
    def refuse(_source):
        raise RuntimeError("unsafe")

    monkeypatch.setattr(fix_namespaces_module, "validate_open_safety", refuse)


def test_fix_namespaces_function_preserves_existing_output_when_open_safety_fails(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    target.write_bytes(b"existing output")
    _unsafe(monkeypatch)

    with pytest.raises(RuntimeError, match="unsafe"):
        fix_namespaces_module.fix_namespaces(str(source), str(target))

    assert target.read_bytes() == b"existing output"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx", "target.hwpx"]


def test_validate_open_safety_fails_closed_when_editor_safety_validator_is_missing(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    _write_package(source)
    original_import = builtins.__import__

    def fail_editor_safety_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "hwpx.tools.package_validator" and "validate_editor_open_safety" in (fromlist or ()):
            raise ImportError("old python-hwpx")
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fail_editor_safety_import)

    with pytest.raises(RuntimeError, match=r"python-hwpx>=2\.10\.3"):
        fix_namespaces_module.validate_open_safety(str(source))


def test_main_preserves_existing_output_when_open_safety_validation_fails(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    target = tmp_path / "target.hwpx"
    _write_package(source)
    target.write_bytes(b"existing output")
    _unsafe(monkeypatch)

    assert fix_namespaces_module.main([str(source), "--out", str(target)]) == 1
    assert target.read_bytes() == b"existing output"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx", "target.hwpx"]


def test_main_preserves_inplace_source_and_makes_no_backup_when_open_safety_fails(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.hwpx"
    _write_package(source)
    original = source.read_bytes()
    _unsafe(monkeypatch)

    assert fix_namespaces_module.main([str(source), "--inplace", "--backup"]) == 1
    assert source.read_bytes() == original
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx"]


def test_main_inplace_backup_keeps_the_input(tmp_path: Path) -> None:
    source = tmp_path / "source.hwpx"
    _write_package(source)
    original = source.read_bytes()

    assert fix_namespaces_module.main([str(source), "--inplace", "--backup"]) == 0
    assert (tmp_path / "source.hwpx.bak").read_bytes() == original
    assert sorted(path.name for path in tmp_path.iterdir()) == ["source.hwpx", "source.hwpx.bak"]
