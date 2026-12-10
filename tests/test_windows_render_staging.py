# SPDX-License-Identifier: Apache-2.0
"""Windows renders must not stop at Hancom's file-access approval prompt.

Hancom asks the user to approve every automated open or save of a file outside
the user's temporary folder unless a file-path check module is registered, and
nobody answers that prompt in an automated run: the render waited out its
timeout and returned ``None``. ``WindowsComOracle`` therefore renders a copy
staged in a private temporary folder and moves only a finished PDF to the
requested path. The packaged scripts also register an installed module with
its module type, ``FilePathCheckDLL`` (#150).

Nothing here starts Hancom: ``subprocess.run`` is a fake that plays the
PowerShell backend.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from hwpx_automation.office.rendering.oracle import WindowsComOracle

ROOT = Path(__file__).resolve().parents[1]
RENDERING = ROOT / "src" / "hwpx_automation" / "office" / "rendering"
_PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


@pytest.mark.parametrize(
    "script",
    [
        RENDERING / "_render_hwpx.ps1",
        RENDERING / "_hancom_open_rate.ps1",
        ROOT / "scripts" / "m9_p0_box_render_probe.ps1",
        ROOT / "scripts" / "m9_p0_redline_text_probe.ps1",
    ],
    ids=lambda path: path.name,
)
def test_the_file_path_check_module_is_registered_with_its_module_type(script: Path) -> None:
    module_types = re.findall(r'RegisterModule\(\s*"([^"]*)"', script.read_text(encoding="utf-8"))
    assert module_types, "the script registers no file-path check module"
    assert set(module_types) == {"FilePathCheckDLL"}


def _fake_powershell(
    seen: list[dict[str, Any]], *, saved: bool = True, pdf: bytes = _PDF
) -> Any:
    """Play ``_render_hwpx.ps1``: read the job list, write each PDF, write the result."""

    def run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        jobs = json.loads(Path(cmd[cmd.index("-Jobs") + 1]).read_text(encoding="utf-8"))
        entries = []
        for job in jobs:
            seen.append(dict(job, staged_bytes=Path(job["src"]).read_bytes()))
            if saved:
                Path(job["pdf"]).write_bytes(pdf)
            entries.append(
                {"src": job["src"], "pdf": job["pdf"], "opened": True, "saved": saved,
                 "error": None, "registered": False}
            )
        # ConvertTo-Json writes a lone object for one job, and Set-Content a BOM.
        payload = entries[0] if len(entries) == 1 else entries
        Path(cmd[cmd.index("-ResultPath") + 1]).write_text(json.dumps(payload), encoding="utf-8-sig")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    return run


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(WindowsComOracle, "available", lambda self: True)


def _source(folder: Path, name: str = "원고.hwpx") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / name
    source.write_bytes(b"not a real package; the backend is a fake")
    return source


@pytest.mark.usefixtures("windows")
def test_hancom_opens_a_temporary_copy_and_the_pdf_lands_at_the_requested_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(subprocess, "run", _fake_powershell(seen))
    source = _source(tmp_path / "docs")
    out = tmp_path / "out" / "원고.pdf"
    out.parent.mkdir()

    assert WindowsComOracle().render_many([(str(source), str(out))]) == {str(source): str(out)}
    assert out.read_bytes() == _PDF

    [job] = seen
    staged, staged_pdf = Path(job["src"]), Path(job["pdf"])
    assert staged.name == source.name
    assert job["staged_bytes"] == source.read_bytes()
    assert staged.is_relative_to(Path(tempfile.gettempdir()))
    assert not staged.is_relative_to(tmp_path)
    assert staged_pdf.parent == staged.parent
    assert not staged.parent.exists()  # the staging folder is removed afterwards


@pytest.mark.usefixtures("windows")
def test_a_batch_keeps_each_source_apart(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(subprocess, "run", _fake_powershell(seen))
    first = _source(tmp_path / "a", "같은이름.hwpx")
    second = _source(tmp_path / "b", "같은이름.hwpx")
    pairs = [(str(first), str(tmp_path / "1.pdf")), (str(second), str(tmp_path / "2.pdf"))]

    assert WindowsComOracle().render_many(pairs) == dict(pairs)
    assert len({Path(job["src"]).parent for job in seen}) == 2


@pytest.mark.usefixtures("windows")
def test_a_failed_render_leaves_an_existing_output_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(subprocess, "run", _fake_powershell([], saved=False))
    source = _source(tmp_path)
    out = tmp_path / "out.pdf"
    out.write_bytes(b"previous render")

    assert WindowsComOracle().render_pdf(str(source), str(out)) is None
    assert out.read_bytes() == b"previous render"


@pytest.mark.usefixtures("windows")
def test_a_missing_source_never_reaches_hancom(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[Any] = []
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: calls.append(args))
    missing = tmp_path / "missing.hwpx"

    assert WindowsComOracle().render_many([(str(missing), str(tmp_path / "o.pdf"))]) == {
        str(missing): None
    }
    assert calls == []


@pytest.mark.usefixtures("windows")
def test_a_pdf_from_another_volume_is_copied_beside_the_target_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(subprocess, "run", _fake_powershell([]))
    source = _source(tmp_path / "docs")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    out = out_dir / "원고.pdf"
    real_replace = os.replace
    moves: list[tuple[str, str]] = []

    def replace(src: Any, dst: Any) -> None:
        moves.append((os.fspath(src), os.fspath(dst)))
        if len(moves) == 1:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)

    assert WindowsComOracle().render_many([(str(source), str(out))]) == {str(source): str(out)}
    assert out.read_bytes() == _PDF
    assert Path(moves[1][0]).parent == out_dir and moves[1][0].endswith(".part")
    assert sorted(path.name for path in out_dir.iterdir()) == [out.name]


@pytest.mark.usefixtures("windows")
def test_an_unwritable_output_folder_is_a_failed_render(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(subprocess, "run", _fake_powershell([]))
    source = _source(tmp_path)

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "no" / "such" / "o.pdf")) is None


@pytest.mark.usefixtures("windows")
def test_markpen_asks_the_backend_to_print_with_the_highlighter_option_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SaveAs PDF draws highlighter only when the user's Hancom print setting has it
    on; with ``markpen`` each job tells the backend to print with it set."""

    source = _source(tmp_path / "docs")
    for markpen, expected in ((None, None), (True, 1), (False, 0)):
        seen: list[dict[str, Any]] = []
        monkeypatch.setattr(subprocess, "run", _fake_powershell(seen))
        out = tmp_path / f"out-{markpen}.pdf"
        assert WindowsComOracle(markpen=markpen).render_many([(str(source), str(out))]) == {
            str(source): str(out)
        }
        [job] = seen
        assert job.get("markpen") == expected


def test_the_backend_prints_a_markpen_job_to_the_hancom_pdf_printer() -> None:
    script = (RENDERING / "_render_hwpx.ps1").read_text(encoding="utf-8")
    assert '$null -ne $job.markpen' in script
    assert '$print.PrinterName = "Hancom PDF"' in script
    assert "Name='Hancom PDF'" in script  # never falls through to a paper printer
    assert '$print.PrintMarkPen = $MarkPen' in script
    assert 'Wait-CompletePdf -Path $Path' in script  # printing returns before the file is written


# A PDF the printer stopped writing midway: header and the start of an object, no end.
_UNFINISHED_PDF = b"%PDF-1.7\n1 0 obj\n<<"


@pytest.mark.usefixtures("windows")
@pytest.mark.parametrize("markpen", [None, True], ids=["saveas", "print"])
def test_an_unfinished_pdf_never_replaces_an_existing_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, markpen: bool | None
) -> None:
    """Even when the backend reports the job saved, a PDF without its ``%%EOF``
    end marker is not moved over a good earlier render (review of #303)."""

    monkeypatch.setattr(subprocess, "run", _fake_powershell([], pdf=_UNFINISHED_PDF))
    source = _source(tmp_path / "docs")
    out = tmp_path / "out.pdf"
    out.write_bytes(_PDF)

    assert WindowsComOracle(markpen=markpen).render_many([(str(source), str(out))]) == {
        str(source): None
    }
    assert out.read_bytes() == _PDF


def _powershell() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


def _ps_function(script: str, name: str) -> str:
    match = re.search(rf"^function {name} \{{\n.*?^\}}\n", script, re.DOTALL | re.MULTILINE)
    assert match, name
    return match.group(0)


@pytest.mark.skipif(_powershell() is None, reason="needs PowerShell")
@pytest.mark.parametrize(
    ("payload", "expected"),
    [(_UNFINISHED_PDF, "False"), (b"not a pdf\n%%EOF\n", "False"), (_PDF, "True"),
     (_PDF + b"\r\n", "True")],
    ids=["unfinished", "no-header", "complete", "trailing-newline"],
)
def test_the_backend_waits_for_the_pdf_end_marker(
    tmp_path: Path, payload: bytes, expected: str
) -> None:
    """``Wait-CompletePdf`` judges a file that stopped growing by its PDF header and
    ``%%EOF``, not by its length alone; an unfinished file times out as not saved."""

    script = (RENDERING / "_render_hwpx.ps1").read_text(encoding="utf-8")
    pdf = tmp_path / "printed.pdf"
    pdf.write_bytes(payload)
    probe = tmp_path / "probe.ps1"
    probe.write_text(
        _ps_function(script, "Test-CompletePdf")
        + _ps_function(script, "Wait-CompletePdf")
        + "Write-Output (Wait-CompletePdf -Path $args[0] -Seconds 2)\n",
        encoding="utf-8-sig",
    )
    done = subprocess.run(
        [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-File", str(probe), str(pdf)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == expected


_START_PROBE = r"""
$token = "hwpx-" + [System.Guid]::NewGuid().ToString("N")
$line = Get-PrivateHancomCommand -Exe $args[0] -Token $token
$created = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $line }
$seen = $null
try {
    if ($created.ReturnValue -eq 0) {
        $seen = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $created.ProcessId)
    }
} finally {
    # Only the process started here, and only while it is still that program.
    if ($seen -and [string]$seen.ExecutablePath -eq $args[0]) {
        Stop-Process -Id $created.ProcessId -Force -ErrorAction SilentlyContinue
        Wait-Process -Id $created.ProcessId -Timeout 20 -ErrorAction SilentlyContinue
    }
}
$report = [ordered]@{
    token = $token; line = $line; returnValue = [int]$created.ReturnValue
    commandLine = [string]$seen.CommandLine; executable = [string]$seen.ExecutablePath
}
Set-Content -LiteralPath $args[1] -Value ($report | ConvertTo-Json -Compress) -Encoding UTF8
"""


@pytest.mark.skipif(sys.platform != "win32", reason="starts a process through Windows' own WMI")
def test_a_program_at_a_long_path_still_starts_under_the_runs_name(tmp_path: Path) -> None:
    """The run's name must not lengthen the path of the program it starts (#334).

    The name was once spelled into that path, 41 characters more, and Windows
    starts no program whose path reaches 260: a Hancom installed 219 characters
    deep or deeper never started. Here a stand-in program at a 254-character
    path with spaces is started with the very command line the backend builds,
    and its process's command line must end with the name, which is what the
    oracle looks for. No Hancom is started.
    """

    powershell = _powershell()
    stand_in = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
    if powershell is None or not stand_in.is_file():
        pytest.skip("needs PowerShell and cmd.exe")
    top = tmp_path / "long path"
    leaf = "stand-in.exe"
    folder = str(top)
    room = 254 - len(folder) - 1 - len(leaf)
    if room < 5:
        pytest.skip("the temporary folder is too deep already")
    while room:
        take = min(room, 60) if room - min(room, 60) not in range(1, 5) else room - 5
        folder += "\\p q" + "x" * (take - 4)
        room -= take
    exe = folder + "\\" + leaf
    assert len(exe) == 254 and " " in exe
    script = (RENDERING / "_render_hwpx.ps1").read_text(encoding="utf-8")
    probe = tmp_path / "probe.ps1"
    probe.write_text(_ps_function(script, "Get-PrivateHancomCommand") + _START_PROBE, encoding="utf-8-sig")
    report = tmp_path / "report.json"
    try:
        os.makedirs(folder)
        shutil.copyfile(stand_in, exe)
        done = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(probe), exe, str(report)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        assert done.returncode == 0, done.stderr
        seen = json.loads(report.read_text(encoding="utf-8-sig"))
    finally:
        shutil.rmtree(top, ignore_errors=True)
    assert not top.exists()
    assert seen["line"] == f'"{exe}" -Automation -Embedding -hwpxrun:{seen["token"]}'
    assert seen["returnValue"] == 0
    assert seen["executable"] == exe
    assert seen["commandLine"] == seen["line"]
    assert seen["commandLine"].endswith(f" -hwpxrun:{seen['token']}")
