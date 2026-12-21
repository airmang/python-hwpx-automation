<#
.SYNOPSIS
    Measure the real-Hancom (한글) OPEN rate of a set of .hwpx files via COM.

.DESCRIPTION
    The hardened open-only oracle primitive for the M9 open-rate apparatus
    (specs/007-open-rate). Cloned from scripts/hancom_com_open_verify.ps1 and
    hardened per FR-002:

      (a) SetMessageBoxMode(0x00020000) so corrupt-file / repair / save modals
          do NOT block a babysat batch.
      (b) Per-file checkpoint: each verdict record is APPENDED to --OutJsonl
          IMMEDIATELY after Open(), so a mid-batch crash loses at most one file.
      (c) RESUME (FR-002, this build): a re-run does NOT truncate the JSONL. On
          startup it reads the existing checkpoint and SKIPS every file with a
          FINAL verdict (a clean load, a clean refusal, or a completed retry). A
          not-yet-retried COM-EXCEPTION error is NOT final and is re-attempted, so a
          run killed mid-retry never freezes a clean file as a permanent failure.
          After a hang/kill the owner re-runs; already-cleared clean popups are not
          shown twice. To force a clean re-measure, delete --OutJsonl first.
      (d) A single retry pass over files that errored on THIS run's pass 1; the
          retried record (retried=$true) is appended and wins the basename join, so
          the aggregator treats a retry-only open as NON-clean (never inflates the
          opens-clean headline).
      (e) Text-scan watchdog: the GetPageText loop (the free "parsed" tier signal)
          is bounded by -OpenTimeoutSec so a pathological page scan cannot stall the
          batch.

    The script reuses ONE COM session for the common path (Hancom startup
    dominates) but re-creates the session after any COM exception.

    Open uses the fixed Hancom 2022 (v12) 3-arg signature Open(path,"","")
    (auto-detect format), matching src/hwpx/visual/_render_hwpx.ps1.

    *** LIMIT — a HUNG Open() ***
    Open() is a synchronous STA COM call; it CANNOT be interrupted in-process
    without killing the Hangul process (which would also kill an unrelated Hangul
    the owner may have open). This script does NOT auto-kill on an Open() hang.
    Mitigation relies on RESUME (c): if an Open() hangs, the babysitter kills the
    run (Ctrl-C / close Hangul), re-runs, and RESUME skips every already-judged
    file. A file that hangs Open() *persistently* is moved aside by the operator
    (it stays unjudged → the aggregator reports it as unverified, coverage-visible).
    An automatic per-file process-kill watchdog is deferred to the TARGET (unattended
    CI) build and must be validated on the box before it is trusted.

    *** BOX-VERIFICATION REQUIRED (FR-002, opens-clean tier) ***
    SetMessageBoxMode(0x00020000) suppresses the modal, but the SUPPRESSED DEFAULT
    ACTION must NOT be silent auto-repair. If Hancom's default answer to the
    "손상된 파일을 복구하시겠습니까?" dialog is "복구"(repair), a corrupt input would be
    auto-repaired and Open() would return $true — miscounting a broken file as
    opens-clean. This is a Windows/Hancom-build behaviour that CANNOT be checked on
    a Mac. The negative controls (FR-005) are the real check: the must_refuse
    ``synthetic_corrupt_section`` canary is a structurally valid package whose body
    is garbage — if it reports opened=$true, the default action is auto-repair and
    the harness is INVALID (corpus_open_rate.py fails closed). Open the negatives
    FIRST (spike gate) so a leak surfaces before the full sitting.

    Per-file signal: after a successful Open() the script records ``isModifiedProbe``
    (Hwp.IsModified). This is a BOX-UNVERIFIED auto-repair hint — a clean load
    should read $false. It is recorded for audit only; it is NOT mapped to the
    aggregator's ``repaired`` (non-clean) field until the box run confirms it reads
    $false for known-clean files (measure-first: an unverified property must never
    silently collapse the headline).

    Windows-only PowerShell (5.1-compatible). Syntactically validated off-box; the
    real run happens on the .161 box.

.PARAMETER Path
    One or more .hwpx file paths to open-check. Only one path reaches this
    parameter through "powershell -File" (a second one would bind to -MaxPages),
    so a caller with several paths passes -PathList.

.PARAMETER PathList
    A UTF-8 JSON file holding an array of .hwpx file paths to open-check, checked
    after any -Path.

.PARAMETER MaxPages
    Max pages to scan with GetPageText for the free "parsed" (textLength>0) signal.

.PARAMETER OutJsonl
    Per-file checkpoint JSONL. One JSON object per line is APPENDED after each
    Open(); a re-run resumes from it (skips already-judged files). Strongly
    recommended for real (babysat) batches.

.PARAMETER OutJson
    Optional path to write the final consolidated JSON array (prior + this run).

.PARAMETER OpenTimeoutSec
    Bounds the per-file GetPageText scan loop (seconds). Does NOT bound a hung
    Open() (see the LIMIT note above). Default 120.

.PARAMETER ProbeRepairMode
    When set (and starting fresh), records the queried SetMessageBoxMode value in a
    leading {"_meta":...} JSONL record for the receipt.

.PARAMETER PidPath
    Optional path to write the Hancom process this run created to, as JSON
    {"pid": N, "started": "<UTC start time>"}, each time it creates one. The
    caller ends that process, and only it, when the run outlives its timeout.
#>
param(
    [string[]] $Path = @(),

    [string] $PathList = "",

    [int] $MaxPages = 20,

    [string] $OutJsonl = "",

    [string] $OutJson = "",

    [int] $OpenTimeoutSec = 120,

    [switch] $ProbeRepairMode,

    [string] $PidPath = ""
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

# 0x00020000 = HWP_MESSAGE_BOX_MODE: auto-answer message boxes (suppress modals).
$MESSAGE_BOX_MODE = 0x00020000

function Resolve-InputPath {
    param([string] $InputPath)
    $resolved = Resolve-Path -LiteralPath $InputPath
    return $resolved.ProviderPath
}

function Copy-ToTrustedTemp {
    param([string] $InputPath)
    $name = [System.IO.Path]::GetFileName($InputPath)
    $dir = Join-Path $env:TEMP ("hwpx-open-rate-" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $target = Join-Path $dir $name
    Copy-Item -LiteralPath $InputPath -Destination $target -Force
    return @{ Directory = $dir; Path = $target }
}

function Write-OwnHancom {
    # Record the one automation Hwp.exe that appeared while the COM object was
    # created. Nothing is recorded when that is ambiguous.
    param([int[]] $Before, [string] $Path)
    $new = @(Get-Process -Name Hwp -ErrorAction SilentlyContinue | Where-Object { $Before -notcontains $_.Id })
    $mine = @()
    foreach ($process in $new) {
        try {
            $info = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $process.Id) -ErrorAction Stop
            if ([string]$info.CommandLine -match "-Automation") { $mine += $process }
        } catch {}
    }
    if ($mine.Count -ne 1) { return }
    $record = [ordered]@{
        pid     = $mine[0].Id
        started = $mine[0].StartTime.ToUniversalTime().ToString("o")
    }
    Set-Content -LiteralPath $Path -Value ($record | ConvertTo-Json -Compress) -Encoding UTF8
}

function Get-HancomProcessId {
    # The process the COM object lives in, from the window it owns; 0 when unknown.
    param($Hwp)
    try {
        if (-not ("HwpxHancomNative" -as [type])) {
            Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class HwpxHancomNative {
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("ole32.dll")] private static extern int GetRunningObjectTable(int reserved, out IRunningObjectTable table);
    [DllImport("ole32.dll")] private static extern int CreateBindCtx(int reserved, out IBindCtx context);
    public static int WindowProcess(long window) {
        uint processId = 0;
        GetWindowThreadProcessId(new IntPtr(window), out processId);
        return (int)processId;
    }
    public static object[] RunningHancoms() {
        List<object> found = new List<object>();
        IRunningObjectTable table; IBindCtx context; IEnumMoniker monikers;
        if (GetRunningObjectTable(0, out table) != 0 || CreateBindCtx(0, out context) != 0) return found.ToArray();
        table.EnumRunning(out monikers);
        IMoniker[] one = new IMoniker[1];
        while (monikers.Next(1, one, IntPtr.Zero) == 0) {
            try {
                string name; one[0].GetDisplayName(context, null, out name);
                if (name == null || name.IndexOf("HwpObject", StringComparison.OrdinalIgnoreCase) < 0) continue;
                object item;
                if (table.GetObject(one[0], out item) == 0 && item != null) found.Add(item);
            } catch (Exception) { }
        }
        return found.ToArray();
    }
}
"@
        }
        $window = [int64]$Hwp.XHwpWindows.Active_XHwpWindow.WindowHandle
        if ($window -eq 0) { return 0 }
        return [HwpxHancomNative]::WindowProcess($window)
    } catch {
        return 0
    }
}

function Get-HancomExe {
    # The Hwp.exe that COM starts for "HWPFrame.HwpObject", read from its
    # registration; $null when it cannot be told.
    try {
        $clsid = [string](Get-Item -LiteralPath "Registry::HKEY_CLASSES_ROOT\HWPFrame.HwpObject\CLSID" -ErrorAction Stop).GetValue("")
        if (-not $clsid) { return $null }
        foreach ($root in @("Registry::HKEY_CLASSES_ROOT\CLSID", "Registry::HKEY_CLASSES_ROOT\WOW6432Node\CLSID")) {
            try {
                $command = [string](Get-Item -LiteralPath ($root + "\" + $clsid + "\LocalServer32") -ErrorAction Stop).GetValue("")
            } catch { continue }
            $command = [System.Environment]::ExpandEnvironmentVariables($command)
            if ($command -match '^\s*"?([^"]+?\.exe)') {
                $exe = $Matches[1]
                if (Test-Path -LiteralPath $exe -PathType Leaf) { return $exe }
            }
        }
    } catch {}
    return $null
}

function New-OwnHancom {
    # A Hancom COM object in a process this script started, so that opening,
    # clearing and Quit() act on nothing else. The script starts that process
    # itself and records it at once (Start-PrivateHancom): asking COM for the
    # object instead starts Hancom somewhere inside a call that takes seconds,
    # and a run cut off during it left a hidden Hancom nobody had recorded.
    # COM is asked only when Hancom's program cannot be found or started that
    # way. When another program already runs an automation Hancom, COM returns
    # an object inside that process: its current document is that program's,
    # and Open, Clear(1) and Quit() would replace, empty and close it unsaved.
    # Such an object is let go untouched and a private Hancom is started
    # instead; when that cannot be done this throws and nothing is rendered.
    param([string] $PidPath)
    $before = @(Get-Process -Name Hwp -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $own = Get-HancomExe
    if ($own) {
        $null = Get-HancomProcessId $null   # loads HwpxHancomNative
        if ("HwpxHancomNative" -as [type]) {
            try { return (Start-PrivateHancom -Exe $own -PidPath $PidPath) } catch {}
        }
    }
    $hwp = New-Object -ComObject "HWPFrame.HwpObject"
    $owner = Get-HancomProcessId $hwp
    if ($owner -gt 0) {
        $shared = $before -contains $owner
    } else {
        # The owner is unknown: ours only if an automation Hancom appeared.
        $shared = $true
        foreach ($process in @(Get-Process -Name Hwp -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })) {
            try {
                $info = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $process.Id) -ErrorAction Stop
                if ([string]$info.CommandLine -match "-Automation") { $shared = $false }
            } catch {}
        }
    }
    if ($shared) {
        $exe = $null
        if ($owner -gt 0) {
            try { $exe = [string](Get-CimInstance Win32_Process -Filter ("ProcessId=" + $owner) -ErrorAction Stop).ExecutablePath } catch {}
        }
        # Letting go without Quit() leaves the other program's Hancom as it was.
        try { [System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($hwp) | Out-Null } catch {}
        $hwp = $null
        if (-not $exe -or -not ("HwpxHancomNative" -as [type])) {
            throw "another program's automation Hancom is running and a separate Hancom could not be started"
        }
        return (Start-PrivateHancom -Exe $exe -PidPath $PidPath)
    }
    if ($PidPath) {
        try { Write-OwnHancom -Before $before -Path $PidPath } catch {}
    }
    return $hwp
}

function Get-PrivateHancomCommand {
    # The command line a Hancom of our own is started with: COM's own, then the
    # run's name as one more switch. Hancom ignores a switch it does not know
    # (Hangul 2024 13.0.0.653) and the process's command line keeps it. The
    # name used to be spelled into the program's path instead; that made the
    # path 41 characters longer, and Windows refuses to start a program whose
    # path is 260 characters or more.
    param([string] $Exe, [string] $Token)
    return ('"' + $Exe + '" -Automation -Embedding -hwpxrun:' + $Token)
}

function Start-PrivateHancom {
    # Start a Hancom of our own and return its COM object. Asking COM for
    # "HWPFrame.HwpObject" cannot do this while another program's automation
    # Hancom runs: COM hands out that one (Hangul 2024 13.0.0.653), even after a
    # second Hwp.exe -Automation has started. Each automation Hancom lists its
    # object in the running object table; ours is the one whose window belongs to
    # the process started here. Throws, with that process ended, when none shows.
    param([string] $Exe, [string] $PidPath, [int] $Seconds = 30)
    # Started through WMI with COM's own command line, not as a child of this
    # script: a Hancom started with Start-Process inherits this script's
    # environment, and its print to "Hancom PDF" then stops at a "save PDF as"
    # dialog instead of writing the named file (Hangul 2024 13.0.0.653).
    # A name only this run knows goes on the command line too, by which the
    # caller can tell this run's Hancom from any other.
    $token = "hwpx-" + [System.Guid]::NewGuid().ToString("N")
    if ($PidPath) {
        # Said before the process exists, for a run cut off between its start
        # and the record below.
        try {
            $starting = [ordered]@{ token = $token }
            Set-Content -LiteralPath $PidPath -Value ($starting | ConvertTo-Json -Compress) -Encoding UTF8
        } catch {}
    }
    $created = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = (Get-PrivateHancomCommand -Exe $Exe -Token $token)
    } -ErrorAction Stop
    if ($created.ReturnValue -ne 0 -or -not $created.ProcessId) {
        throw "another program's automation Hancom is running and a separate Hancom could not be started"
    }
    $process = Get-Process -Id ([int]$created.ProcessId) -ErrorAction Stop
    # Holding its handle keeps $process this very process, whatever its id later names.
    $null = $process.Handle
    try {
        if ($PidPath) {
            # Recorded before anything else is done with it, from the process
            # itself: a run cut off from here on leaves a Hancom the caller can end.
            try {
                $record = [ordered]@{
                    pid     = $process.Id
                    started = $process.StartTime.ToUniversalTime().ToString("o")
                }
                # Written beside the file and swapped in: a run cut off while the
                # file is rewritten would leave it empty, and nothing would be ended.
                $next = $PidPath + ".next"
                Set-Content -LiteralPath $next -Value ($record | ConvertTo-Json -Compress) -Encoding UTF8
                if (Test-Path -LiteralPath $PidPath) {
                    # [NullString]: PowerShell 5.1 passes $null as "", which Replace refuses.
                    [System.IO.File]::Replace($next, $PidPath, [NullString]::Value)
                } else {
                    Move-Item -LiteralPath $next -Destination $PidPath
                }
            } catch {}
        }
        $deadline = (Get-Date).AddSeconds($Seconds)
        while ((Get-Date) -lt $deadline) {
            Start-Sleep -Milliseconds 100
            if ($process.HasExited) { break }
            $mine = $null
            foreach ($candidate in [HwpxHancomNative]::RunningHancoms()) {
                if ($null -eq $mine -and (Get-HancomProcessId $candidate) -eq $process.Id) {
                    $mine = $candidate
                } else {
                    try { [System.Runtime.InteropServices.Marshal]::ReleaseComObject($candidate) | Out-Null } catch {}
                }
            }
            if ($null -ne $mine) {
                $script:PrivateHancom = $process
                return $mine
            }
        }
    } catch {}
    try { if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force } } catch {}
    throw "another program's automation Hancom is running and a separate Hancom could not be started"
}

function Stop-PrivateHancom {
    # End the Hancom Start-PrivateHancom started, after Quit(). Quit() closes its
    # documents but that process usually keeps running, hidden (Hangul 2024
    # 13.0.0.653), and COM could hand it to the next program that asks.
    $process = $script:PrivateHancom
    $script:PrivateHancom = $null
    if ($null -eq $process) { return }
    try {
        # Its documents are closed and its output is written: a short wait is
        # enough, and a longer one added two seconds to most renders.
        if (-not $process.WaitForExit(300)) { $process.Kill() }
    } catch {}
}

function Register-FilePathCheck {
    # True when Hancom accepted a file-path check module. The module name is a
    # value name under HKCU\SOFTWARE\HNC\HwpAutomation\Modules:
    # HWPX_HANCOM_SECURITY_MODULE first, then Hancom's example name, then every
    # other value registered there. The module type is always "FilePathCheckDLL".
    param($Hwp)
    $names = New-Object System.Collections.Generic.List[string]
    if ($env:HWPX_HANCOM_SECURITY_MODULE) { $names.Add([string]$env:HWPX_HANCOM_SECURITY_MODULE) }
    if (-not $names.Contains("FilePathCheckerModuleExample")) { $names.Add("FilePathCheckerModuleExample") }
    try {
        $key = Get-Item -LiteralPath "HKCU:\SOFTWARE\HNC\HwpAutomation\Modules" -ErrorAction Stop
        foreach ($name in $key.GetValueNames()) {
            if ($name -and -not $names.Contains($name)) { $names.Add($name) }
        }
    } catch {}
    foreach ($name in $names) {
        try {
            if ([bool]$Hwp.RegisterModule("FilePathCheckDLL", $name)) { return $true }
        } catch {}
    }
    return $false
}

function New-HwpObject {
    # Each Hancom this run creates is recorded at -PidPath (the latest replaces the one before,
    # which Close-HwpObject quit): the caller ends that process, and only it, on a timeout.
    $hwp = New-OwnHancom -PidPath $PidPath
    # Inputs are opened from a copy in %TEMP% (Copy-ToTrustedTemp), which Hancom
    # opens without its access-approval prompt. A registered file-path check
    # module is used as well when there is one.
    $null = Register-FilePathCheck $hwp
    # FR-002a: suppress modal dialogs. The negative controls (FR-005) prove the
    # suppressed default action is NOT silent auto-repair.
    try { $null = $hwp.SetMessageBoxMode($MESSAGE_BOX_MODE) } catch {
        Write-Warning ("SetMessageBoxMode failed: " + $_.Exception.Message)
    }
    return $hwp
}

function Close-HwpObject {
    param([object] $Hwp)
    if ($null -ne $Hwp) {
        try { $Hwp.Quit() | Out-Null } catch {}
        try { [System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($Hwp) | Out-Null } catch {}
    }
    Stop-PrivateHancom
}

function Read-HwpText {
    param(
        [object] $Hwp,
        [int] $PageLimit,
        [int] $TimeoutSec
    )
    # Primary: GetTextFile("TEXT","") — the canonical whole-document text extractor.
    # Box finding 2026-07-01: GetPageText(n) returned 0 chars for ALL real produced
    # docs on the .161 Hancom build (it depends on page-render state), which would
    # collapse the parsed headline to 0%. GetTextFile does not depend on rendering.
    try {
        $whole = $Hwp.GetTextFile("TEXT", "")
        if ($null -ne $whole -and -not [string]::IsNullOrWhiteSpace([string]$whole)) {
            return [string]$whole
        }
    } catch {}
    # Fallback: per-page scan (older builds where GetTextFile is unavailable).
    $parts = New-Object System.Collections.Generic.List[string]
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    for ($page = 1; $page -le $PageLimit; $page++) {
        # (e) text-scan watchdog: stop scanning if the page loop overruns.
        if ($TimeoutSec -gt 0 -and $sw.Elapsed.TotalSeconds -gt $TimeoutSec) { break }
        try {
            $text = $Hwp.GetPageText($page)
        } catch {
            break
        }
        if ($null -eq $text -or [string]::IsNullOrWhiteSpace([string]$text)) {
            continue
        }
        $parts.Add([string]$text)
    }
    return ($parts -join "`n")
}

# Append one record as a single JSON line to the checkpoint file (FR-002b).
function Write-Checkpoint {
    param(
        [string] $JsonlPath,
        [object] $Record
    )
    if (-not $JsonlPath) { return }
    $line = ($Record | ConvertTo-Json -Depth 4 -Compress)
    Add-Content -LiteralPath $JsonlPath -Value $line -Encoding UTF8
}

# RESUME (FR-002c): basenames with a FINAL verdict in an existing checkpoint.
# FINAL = a clean load OR a clean refusal (error is null, opened true or false),
# OR a record from the single retry pass (retried=true). A COM-EXCEPTION error
# (error != null) with retried=false is NOT final — it is a to-be-retried state,
# so a resume RE-ATTEMPTS it. (Without this, a run killed mid-pass-2 would freeze a
# pass-1 exception as a permanent open_failure and silently DEFLATE the headline —
# a wrongly-low number is exactly as damaging as a wrongly-high one.) _meta probe
# lines have no sourcePath and are skipped.
function Get-JudgedBasenames {
    param([string] $JsonlPath)
    $set = @{}
    if (-not $JsonlPath -or -not (Test-Path -LiteralPath $JsonlPath)) { return $set }
    foreach ($line in (Get-Content -LiteralPath $JsonlPath -Encoding UTF8)) {
        $line = $line.Trim()
        if (-not $line) { continue }
        try { $rec = $line | ConvertFrom-Json } catch { continue }
        if ($rec.PSObject.Properties.Name -contains '_meta') { continue }
        if (-not $rec.sourcePath) { continue }
        $hasError = ($null -ne $rec.error) -and ([string]$rec.error -ne "")
        $retried = [bool]$rec.retried
        if ($hasError -and -not $retried) { continue }   # unretried exception -> re-attempt on resume
        $set[[System.IO.Path]::GetFileName([string]$rec.sourcePath)] = $true
    }
    return $set
}

# Prior verdicts (for the consolidated OutJson array).
function Read-ExistingRecords {
    param([string] $JsonlPath)
    $list = New-Object System.Collections.Generic.List[object]
    if (-not $JsonlPath -or -not (Test-Path -LiteralPath $JsonlPath)) { return $list }
    foreach ($line in (Get-Content -LiteralPath $JsonlPath -Encoding UTF8)) {
        $line = $line.Trim()
        if (-not $line) { continue }
        try { $rec = $line | ConvertFrom-Json } catch { continue }
        if ($rec.PSObject.Properties.Name -contains '_meta') { continue }
        $list.Add($rec)
    }
    return $list
}

# Open one file and return the verdict record. A COM exception is the watchdog
# trip: the caller re-creates the HwpObject when $record.error is non-null.
function Invoke-OpenCheck {
    param(
        [object] $Hwp,
        [string] $InputPath,
        [int] $PageLimit,
        [int] $TimeoutSec,
        [bool] $Retried
    )
    $trusted = Copy-ToTrustedTemp $InputPath
    $opened = $false
    $text = ""
    $errorMessage = $null
    $isModifiedProbe = $null
    $pageCount = $null
    try {
        # Hancom 2022 (v12): Open(path, format, arg); ("","") = auto-detect.
        # NOTE (box finding 2026-07-01): Open() returns $true even for container-
        # garbage (not-a-zip/empty/truncated), loading a BLANK doc with textLength=0.
        # So 'opened' alone is NOT the headline — the aggregator uses PARSED
        # (opened AND textLength>0). pageCount is a second "content really loaded"
        # probe captured here so the headline bar can be set from real data.
        $opened = [bool]$Hwp.Open($trusted.Path, "", "")
        if ($opened) {
            # BOX-UNVERIFIED auto-repair hint (recorded for audit; not headline).
            try { $isModifiedProbe = [bool]$Hwp.IsModified } catch { $isModifiedProbe = $null }
            try { $pageCount = [int]$Hwp.PageCount } catch { $pageCount = $null }
            $text = Read-HwpText -Hwp $Hwp -PageLimit $PageLimit -TimeoutSec $TimeoutSec
        }
    } catch {
        $errorMessage = $_.Exception.Message
    } finally {
        try { $Hwp.Clear(1) | Out-Null } catch {}
        Remove-Item -LiteralPath $trusted.Directory -Recurse -Force -ErrorAction SilentlyContinue
    }
    return [ordered]@{
        sourcePath = $InputPath
        opened     = $opened
        textLength = $text.Length
        pageCount  = $pageCount
        textPreview = if ($text.Length -gt 500) { $text.Substring(0, 500) } else { $text }
        error      = $errorMessage
        retried    = $Retried
        isModifiedProbe = $isModifiedProbe
    }
}

if ($PathList) {
    $listed = (Get-Content -LiteralPath $PathList -Raw -Encoding UTF8) | ConvertFrom-Json
    $all = New-Object System.Collections.Generic.List[string]
    foreach ($one in @($Path)) { if ($one) { $all.Add([string]$one) } }
    # foreach walks a JSON array of any length, and a lone string once.
    foreach ($one in $listed) { if ($one) { $all.Add([string]$one) } }
    $Path = $all.ToArray()
}
if (@($Path).Count -eq 0) { throw "no input: pass -Path or -PathList" }

# RESUME: load prior verdicts + the already-judged basename set. Do NOT truncate.
$judged = Get-JudgedBasenames $OutJsonl
$records = New-Object System.Collections.Generic.List[object]
foreach ($r in (Read-ExistingRecords $OutJsonl)) { $records.Add($r) }
$resuming = ($judged.Count -gt 0)
if ($resuming) {
    Write-Host ("RESUME: " + $judged.Count + " file(s) already judged in " + $OutJsonl + " — skipping those.")
}

if ($ProbeRepairMode -and -not $resuming) {
    # Record the queried message-box mode for the receipt (fresh run only).
    $probeHwp = $null
    $modeValue = $null
    $modeError = $null
    try {
        $probeHwp = New-OwnHancom -PidPath $PidPath
        try { $modeValue = $probeHwp.SetMessageBoxMode($MESSAGE_BOX_MODE) } catch { $modeError = $_.Exception.Message }
    } catch {
        $modeError = $_.Exception.Message
    } finally {
        Close-HwpObject $probeHwp
    }
    Write-Checkpoint -JsonlPath $OutJsonl -Record ([ordered]@{
        _meta = "repair-mode-probe"
        requestedMode = $MESSAGE_BOX_MODE
        previousModeReturned = $modeValue
        error = $modeError
        note = "Box must confirm suppressed default action is NOT auto-repair; the must_refuse negative controls (FR-005) are the real check."
    })
}

# Pass 1: open every not-yet-judged file, checkpoint immediately, re-create the
# session after any COM exception.
$thisRunErrorPaths = New-Object System.Collections.Generic.List[string]
$hwp = $null
try {
    $hwp = New-HwpObject
    foreach ($item in $Path) {
        $inputPath = Resolve-InputPath $item
        $base = [System.IO.Path]::GetFileName($inputPath)
        if ($judged.ContainsKey($base)) {
            Write-Host ("skip (already judged): " + $base)
            continue
        }
        $record = Invoke-OpenCheck -Hwp $hwp -InputPath $inputPath -PageLimit $MaxPages -TimeoutSec $OpenTimeoutSec -Retried $false
        Write-Checkpoint -JsonlPath $OutJsonl -Record $record
        $records.Add($record)
        $judged[$base] = $true
        if ($null -ne $record.error) {
            $thisRunErrorPaths.Add($inputPath)
            # Watchdog: a COM error may have poisoned the session — re-create it.
            Close-HwpObject $hwp
            $hwp = New-HwpObject
        }
    }
} finally {
    Close-HwpObject $hwp
    $hwp = $null
}

# Pass 2 (FR-002d): single retry over files that errored on THIS run's pass 1. A
# prior-run *unretried* exception is not treated as final — RESUME re-attempts it
# in pass 1 above (see Get-JudgedBasenames), so it flows here again if it re-errors.
# The retried record is appended and wins the aggregator's last-line basename join.
if ($thisRunErrorPaths.Count -gt 0) {
    $hwp = $null
    try {
        $hwp = New-HwpObject
        foreach ($inputPath in $thisRunErrorPaths) {
            $record = Invoke-OpenCheck -Hwp $hwp -InputPath $inputPath -PageLimit $MaxPages -TimeoutSec $OpenTimeoutSec -Retried $true
            Write-Checkpoint -JsonlPath $OutJsonl -Record $record
            $records.Add($record)
            if ($null -ne $record.error) {
                Close-HwpObject $hwp
                $hwp = New-HwpObject
            }
        }
    } finally {
        Close-HwpObject $hwp
        $hwp = $null
    }
}

# Final consolidated array (prior + this run), mirroring the legacy shape.
$json = $records | ConvertTo-Json -Depth 4
if ($OutJson) {
    Set-Content -LiteralPath $OutJson -Value $json -Encoding UTF8
} else {
    $json
}
