# SPDX-License-Identifier: Apache-2.0
"""A Windows render that outlives its timeout must not leave its Hancom running.

Hancom runs as a COM server, not as a child of the PowerShell backend, so
ending the backend at the timeout left ``Hwp.exe -Automation`` running, often
with a dialog open, and every later timed-out render added one more (#151).
The backend now records its own Hancom (PID and start time) as soon as it
starts it, and the oracle ends that process, and only while both still match,
when the run times out.

Nothing here starts or stops a process: ``subprocess.run`` is a fake.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from hwpx_automation.office.rendering.oracle import WindowsComOracle

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "src" / "hwpx_automation" / "office" / "rendering" / "_render_hwpx.ps1"
)
_STARTED = "2026-09-30T05:00:00.1234567Z"


def _backend(calls: list[list[str]], *, record: Any = None, finish: bool = False) -> Any:
    """Play the backend: optionally name its Hancom, then time out (or finish)."""

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(cmd)
        if "-Jobs" not in cmd:  # the follow-up that ends the recorded Hancom
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        if record is not None:
            Path(cmd[cmd.index("-PidPath") + 1]).write_text(json.dumps(record), encoding="utf-8-sig")
        if not finish:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout") or 0)
        jobs = json.loads(Path(cmd[cmd.index("-Jobs") + 1]).read_text(encoding="utf-8"))
        result = [{"src": job["src"], "pdf": job.get("out") or job["pdf"], "opened": True,
                   "saved": False, "error": None, "registered": False} for job in jobs]
        Path(cmd[cmd.index("-ResultPath") + 1]).write_text(json.dumps(result), encoding="utf-8-sig")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    return run


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(WindowsComOracle, "available", lambda self: True)
    path = tmp_path / "in.hwpx"
    path.write_bytes(b"x")
    return path


def test_a_timed_out_render_ends_its_own_hancom(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", _backend(calls, record={"pid": 4242, "started": _STARTED}))

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "out.pdf")) is None

    render, end = calls
    assert "-PidPath" in render
    script = end[end.index("-Command") + 1]
    assert "Get-Process -Id 4242" in script and "Stop-Process -Id 4242 -Force" in script
    assert "ProcessName -eq 'Hwp'" in script
    assert f"-eq '{_STARTED}'" in script


def test_a_timed_out_refresh_ends_its_own_hancom_too(
    monkeypatch: pytest.MonkeyPatch, source: Path
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", _backend(calls, record={"pid": 77, "started": _STARTED}))

    assert WindowsComOracle().refresh_document(str(source)) is False
    assert len(calls) == 2 and "Stop-Process -Id 77 -Force" in calls[1][-1]
    assert source.read_bytes() == b"x"


@pytest.mark.parametrize(
    "record",
    [
        None,  # the backend never named its Hancom
        {"pid": 4242, "started": "x'; Remove-Item -Recurse C:\\; '"},
        {"pid": "4242; Stop-Process -Name explorer", "started": _STARTED},
        {"pid": 0, "started": _STARTED},
        {"started": _STARTED},
    ],
    ids=["no-record", "odd-start-time", "odd-pid", "zero-pid", "no-pid"],
)
def test_without_a_trustworthy_record_nothing_is_ended(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path, record: Any
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", _backend(calls, record=record))

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "out.pdf")) is None
    assert len(calls) == 1


def test_a_render_that_finishes_ends_nothing(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess, "run", _backend(calls, record={"pid": 4242, "started": _STARTED}, finish=True)
    )

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "out.pdf")) is None
    assert len(calls) == 1


def test_the_backend_names_only_an_automation_hancom_it_started() -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    assert "[string] $PidPath" in script
    assert '-match "-Automation"' in script
    created = script.index('New-Object -ComObject "HWPFrame.HwpObject"')
    assert script.index("$before = @(Get-Process -Name Hwp") < created < script.index("Write-OwnHancom -Before")


_RENDERING = SCRIPT.parent
_COM_SCRIPTS = sorted(
    path for path in _RENDERING.glob("*.ps1") if '"HWPFrame.HwpObject"' in path.read_text(encoding="utf-8")
)
_OWN_HANCOM_FUNCTIONS = (
    "Get-HancomProcessId", "Get-HancomExe", "New-OwnHancom", "Get-PrivateHancomCommand",
    "Start-PrivateHancom", "Stop-PrivateHancom",
)


def _function(script: str, name: str) -> str:
    start = script.index(f"function {name} {{")
    return script[start:script.index("\n}\n", start)]


@pytest.mark.parametrize("path", _COM_SCRIPTS, ids=lambda path: path.name)
def test_a_com_script_only_uses_a_hancom_it_started(path: Path) -> None:
    """Another program's automation Hancom is never opened into, cleared or quit (#335).

    COM hands out an object inside an automation Hancom that already runs, so
    every object comes from ``New-OwnHancom``, which keeps one only when its
    window belongs to a process that was not there before.
    """

    script = path.read_text(encoding="utf-8")
    own = _function(script, "New-OwnHancom")
    assert script.count('New-Object -ComObject "HWPFrame.HwpObject"') == 1
    assert 'New-Object -ComObject "HWPFrame.HwpObject"' in own
    assert "$shared = $before -contains $owner" in own
    # A shared object is released, never quit, and replaced by a private Hancom.
    shared = own[own.index("if ($shared) {"):]
    assert "FinalReleaseComObject($hwp)" in shared and ".Quit()" not in own
    assert "Start-PrivateHancom -Exe $exe" in shared
    private = _function(script, "Start-PrivateHancom")
    # Started through WMI, not as a child of the script: a child's print to
    # "Hancom PDF" stops at a "save PDF as" dialog.
    assert "Invoke-CimMethod -ClassName Win32_Process -MethodName Create" in private
    assert "CommandLine = (Get-PrivateHancomCommand -Exe $Exe -Token $token)" in private
    assert "'\" -Automation -Embedding -hwpxrun:'" in _function(script, "Get-PrivateHancomCommand")
    assert "Start-Process -FilePath" not in private
    # Quit() usually leaves a private Hancom running; it alone is then ended.
    assert script.count("\n    Stop-PrivateHancom\n") == 1
    assert "(Get-HancomProcessId $candidate) -eq $process.Id" in private


@pytest.mark.parametrize("path", _COM_SCRIPTS, ids=lambda path: path.name)
def test_a_com_script_records_its_hancom_as_soon_as_it_starts_it(path: Path) -> None:
    """A run cut off while Hancom starts leaves no unrecorded Hancom behind (#334).

    Asking COM for the object starts Hancom inside a call that takes seconds, and
    the process could only be recorded after it returned: a timeout in between
    left a hidden ``Hwp.exe -Automation``. The script now starts the process
    itself, before asking COM, and records that very process before it waits
    for the COM object.
    """

    script = path.read_text(encoding="utf-8")
    own = _function(script, "New-OwnHancom")
    first = own.index("Start-PrivateHancom -Exe $own -PidPath $PidPath")
    assert own.index("$own = Get-HancomExe") < first < own.index('New-Object -ComObject "HWPFrame.HwpObject"')
    private = _function(script, "Start-PrivateHancom")
    created = private.index("Invoke-CimMethod -ClassName Win32_Process -MethodName Create")
    assert created < private.index("pid     = $process.Id") < private.index("RunningHancoms()")
    # The run's own name is recorded before the process exists, for a run cut
    # off in between, and the process is started under that name. The name is
    # one more switch after COM's own: the program's path stays as it is, since
    # a longer one may be past what Windows starts.
    assert private.index("$starting = [ordered]@{ token = $token }") < created
    assert "return ('\"' + $Exe + '\" -Automation -Embedding -hwpxrun:' + $Token)" in _function(
        script, "Get-PrivateHancomCommand"
    )
    assert "Split-Path" not in private
    # The record names the process that was started, not a guess from a process list.
    assert "Write-OwnHancom" not in private
    # The PID record replaces the time in one step: a file cut off half written
    # is empty, and an empty record ends nothing.
    assert "[System.IO.File]::Replace($next, $PidPath, [NullString]::Value)" in private
    # Hancom's program comes from its COM registration, never from a search.
    assert "HWPFrame.HwpObject\\CLSID" in _function(script, "Get-HancomExe")


def test_the_com_scripts_share_one_own_hancom_definition() -> None:
    assert len(_COM_SCRIPTS) >= 2
    for name in _OWN_HANCOM_FUNCTIONS:
        bodies = {_function(path.read_text(encoding="utf-8"), name) for path in _COM_SCRIPTS}
        assert len(bodies) == 1, name


# --------------------------------------------------------------------------- #
# open_check_many: every path reaches the script (#336)
# --------------------------------------------------------------------------- #

_OPEN_RATE = _RENDERING / "_hancom_open_rate.ps1"


def test_an_open_check_of_several_files_hands_every_path_to_the_script(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path
) -> None:
    """``powershell -File`` binds one value to ``-Path`` and the next to ``-MaxPages``.

    With two or more paths the script failed to start and every file came back
    unverified. The paths now travel in a JSON file named by ``-PathList``.
    """

    second = tmp_path / "한글 이름.hwpx"
    second.write_bytes(b"x")
    calls: list[list[str]] = []

    def run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(cmd)
        listed = json.loads(Path(cmd[cmd.index("-PathList") + 1]).read_text(encoding="utf-8"))
        records = [{"sourcePath": path, "opened": True, "textLength": 3, "error": None, "retried": False}
                   for path in listed]
        Path(cmd[cmd.index("-OutJson") + 1]).write_text(json.dumps(records), encoding="utf-8-sig")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", run)
    entries = WindowsComOracle().open_check_many([str(source), str(second)])

    (cmd,) = calls
    assert "-Path" not in cmd
    # Nothing follows the script's named arguments for PowerShell to bind by position.
    assert [word for word in cmd[cmd.index("-File") + 2:] if word.startswith("-")] == [
        "-OutJsonl", "-OutJson", "-PathList", "-PidPath"
    ]
    assert len(cmd[cmd.index("-File") + 2:]) == 8
    assert [(entry["path"], entry["status"]) for entry in entries] == [(str(source), "ok"), (str(second), "ok")]


def test_a_missing_file_does_not_cost_the_other_files_their_verdict(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path
) -> None:
    missing = tmp_path / "gone.hwpx"
    listed: list[list[str]] = []

    def run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        paths = json.loads(Path(cmd[cmd.index("-PathList") + 1]).read_text(encoding="utf-8"))
        listed.append(paths)
        records = [{"sourcePath": path, "opened": True, "textLength": 3, "error": None, "retried": False}
                   for path in paths]
        Path(cmd[cmd.index("-OutJson") + 1]).write_text(json.dumps(records), encoding="utf-8-sig")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", run)
    entries = WindowsComOracle().open_check_many([str(missing), str(source)])

    assert listed == [[str(source)]]
    assert [(entry["path"], entry["status"]) for entry in entries] == [
        (str(missing), "unverified"), (str(source), "ok")
    ]


_TOKEN = "hwpx-0123456789abcdef0123456789abcdef"


def test_a_run_cut_off_while_hancom_starts_ends_the_hancom_started_under_its_own_name(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path
) -> None:
    """Between starting Hancom and recording its PID only the run's name is on record (#334)."""

    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", _backend(calls, record={"token": _TOKEN}))

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "out.pdf")) is None

    _render, end = calls
    script = end[end.index("-Command") + 1]
    assert f"([string]$_.CommandLine).EndsWith(' -hwpxrun:{_TOKEN}')" in script
    assert "$_.Name -eq 'Hwp.exe'" in script


def _selected(script: str, processes: list[dict[str, Any]]) -> list[int]:
    """The processes the cleanup command ends, by the one test it applies."""

    needle = script[script.index(".EndsWith('") + len(".EndsWith('"):script.index("')", script.index(".EndsWith('"))]
    return [
        process["pid"] for process in processes
        if process["name"] == "Hwp.exe" and process["command"].endswith(needle)
    ]


@pytest.mark.parametrize("ours_started", [False, True], ids=["ours-never-started", "ours-started"])
def test_another_runs_hancom_is_never_ended_in_place_of_ours(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path, ours_started: bool
) -> None:
    """One candidate is not proof of ownership: only the run's own name is.

    This run was cut off before or after its Hancom started. Another run's
    Hancom, started the same way moments later under its own name, another
    program's and the user's are running. None of them is ended; ours is, when
    it exists.
    """

    exe = "C:\\Program Files (x86)\\Hnc\\Office 2024\\HOffice130\\Bin"
    other = "hwpx-" + "f" * 32
    processes = [
        {"pid": 11, "name": "Hwp.exe", "command": f'"{exe}\\Hwp.exe" -Automation -Embedding -hwpxrun:{other}'},
        {"pid": 12, "name": "Hwp.exe", "command": f'"{exe}\\Hwp.exe" -Automation -Embedding'},
        {"pid": 13, "name": "Hwp.exe", "command": f'"{exe}\\Hwp.exe" "D:\\ -hwpxrun:{_TOKEN}.hwpx"'},
        {"pid": 14, "name": "notepad.exe", "command": f"notepad -hwpxrun:{_TOKEN}"},
        # A name spelled into the program's path, as an earlier build did, is not ours either.
        {"pid": 16, "name": "Hwp.exe", "command": f'"{exe}\\{_TOKEN}\\..\\Hwp.exe" -Automation -Embedding'},
    ]
    if ours_started:
        processes.append(
            {"pid": 15, "name": "Hwp.exe", "command": f'"{exe}\\Hwp.exe" -Automation -Embedding -hwpxrun:{_TOKEN}'}
        )
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", _backend(calls, record={"token": _TOKEN}))

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "out.pdf")) is None

    script = calls[1][calls[1].index("-Command") + 1]
    assert _selected(script, processes) == ([15] if ours_started else [])
    # Nothing else narrows or widens the choice: no count, no start time, no parent.
    assert "Count" not in script and "CreationDate" not in script and "WmiPrvSE" not in script


@pytest.mark.parametrize(
    "record",
    [{"token": "x'; Remove-Item C:\\; '"}, {"token": "hwpx-short"}, {"token": 7}, {"starting": _STARTED}],
    ids=["odd-name", "short-name", "not-text", "time-only"],
)
def test_without_a_name_of_its_own_a_cut_off_start_ends_nothing(
    monkeypatch: pytest.MonkeyPatch, source: Path, tmp_path: Path, record: Any
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", _backend(calls, record=record))

    assert WindowsComOracle().render_pdf(str(source), str(tmp_path / "out.pdf")) is None
    assert len(calls) == 1
