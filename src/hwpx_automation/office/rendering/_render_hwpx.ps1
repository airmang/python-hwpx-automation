<#
.SYNOPSIS
    Render .hwpx files to PDF via the Hancom (한글) COM automation object.

.DESCRIPTION
    The COM backend for hwpx.visual.RenderOracle. Reads a JSON job list
    ([{ "src": "...", "pdf": "..." }, ...]) so many file paths (incl. Korean
    names) survive without argument-quoting issues, opens each through
    HWPFrame.HwpObject, exports to PDF, and writes a JSON result array.
    A job may name its output "out" instead of "pdf" and carry a SaveAs
    "format" other than "PDF" (WindowsComOracle.refresh_document saves
    "HWPX"); such a document is laid out before it is saved.

    A PDF job may carry "markpen": 1 or 0. SaveAs(path, "PDF", "") draws
    highlighter (hp:markpen) only when the user's Hancom print setting
    ([Print] > [Extended] > [Options] > [Highlighter], PrintMarkPen) is on,
    so its output depends on that PC. A job with "markpen" prints instead,
    to the "Hancom PDF" printer, with PrintMarkPen set as asked; the result
    then says "route": "print". Printing returns before the PDF is written,
    so the job waits until the file is complete (Hangul 2024 13.0.0.653).

    Hancom Office 2022 (v12) exposes Open with a fixed (filename, format, arg)
    signature -- the 1-arg form fails to bind, so pass ("", "") for auto-detect.
    SaveAs(path, "PDF", "") works as-is.

    File access: Hancom asks the user to approve every automated open or save
    of a file outside the user's temporary folder unless a file-path check
    module is registered. Nobody answers that prompt in an automated run, so
    the caller stages every job's "src" and "pdf" under a private folder in
    %TEMP% (WindowsComOracle does). A module registered under
    HKCU\SOFTWARE\HNC\HwpAutomation\Modules is registered here as well, with
    the module type "FilePathCheckDLL"; each result records whether that
    succeeded ("registered").

.PARAMETER Jobs
    Path to the JSON job-list file (UTF-8).

.PARAMETER ResultPath
    Optional path to write the JSON result array to; otherwise written to stdout.

.PARAMETER PidPath
    Optional path to write this render's own Hancom process to, as JSON
    {"pid": N, "started": "<UTC start time>"}, right after the COM object is
    created. The caller ends that process, and only it, when the render
    outlives its timeout: Hancom runs as a COM server, not as a child of this
    script, so ending the script leaves it running.

.NOTES
    The render uses a Hancom process of its own. While another program runs an
    automation Hancom, COM hands out an object inside that process, where Open,
    Clear(1) and Quit() would replace, empty and close that program's unsaved
    document; New-OwnHancom then starts a separate Hancom, or fails the run.
#>
param(
    [Parameter(Mandatory = $true)][string] $Jobs,
    [string] $ResultPath = "",
    [string] $PidPath = ""
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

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

function Test-CompletePdf {
    # True when the open stream starts with the PDF header and ends with %%EOF.
    # A file the printer stopped writing midway has no end marker.
    param([System.IO.Stream] $Stream)
    $head = New-Object byte[] 5
    if ($Stream.Read($head, 0, 5) -ne 5) { return $false }
    if ([System.Text.Encoding]::ASCII.GetString($head) -ne "%PDF-") { return $false }
    $count = [int][Math]::Min(1024, $Stream.Length)
    $null = $Stream.Seek(-$count, [System.IO.SeekOrigin]::End)
    $tail = New-Object byte[] $count
    $read = 0
    while ($read -lt $count) {
        $n = $Stream.Read($tail, $read, $count - $read)
        if ($n -le 0) { return $false }
        $read += $n
    }
    return [System.Text.Encoding]::ASCII.GetString($tail).TrimEnd().EndsWith("%%EOF")
}

function Wait-CompletePdf {
    # True once Path exists, keeps its length for half a second, can be opened
    # alone (the PDF printer has closed it) and is a complete PDF. A file that
    # stops growing without its end marker is waited on until Seconds pass.
    param([string] $Path, [int] $Seconds)
    $deadline = (Get-Date).AddSeconds($Seconds)
    $last = -1
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        if (-not (Test-Path -LiteralPath $Path)) { continue }
        $length = (Get-Item -LiteralPath $Path).Length
        if ($length -le 0 -or $length -ne $last) { $last = $length; continue }
        try {
            $stream = [System.IO.File]::Open($Path, "Open", "Read", "None")
            try {
                if (Test-CompletePdf -Stream $stream) { return $true }
            } finally {
                $stream.Close()
            }
        } catch {}
    }
    return $false
}

function Export-PrintedPdf {
    # Print the open document to the "Hancom PDF" printer with PrintMarkPen set
    # explicitly, then wait for the file. Other print options stay the user's.
    param($Hwp, [string] $Path, [int] $MarkPen)
    # Never fall through to another printer (a paper printer may be the default).
    $printer = @(Get-CimInstance Win32_Printer -Filter "Name='Hancom PDF'" -ErrorAction SilentlyContinue)
    if ($printer.Count -ne 1) { throw "the Hancom PDF printer is not installed" }
    if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Force }
    $print = $Hwp.HParameterSet.HPrint
    $null = $Hwp.HAction.GetDefault("Print", $print.HSet)
    $print.PrinterName = "Hancom PDF"
    $print.PrintToFile = 0
    $print.filename = $Path
    $print.Range = 0
    $print.NumCopy = 1
    $print.PrintMarkPen = $MarkPen
    if (-not [bool]$Hwp.HAction.Execute("Print", $print.HSet)) { return $false }
    return (Wait-CompletePdf -Path $Path -Seconds 120)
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
    # value name under the Modules key: HWPX_HANCOM_SECURITY_MODULE first, then
    # Hancom's example name, then every other value registered there.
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

$jobList = Get-Content -LiteralPath $Jobs -Raw -Encoding UTF8 | ConvertFrom-Json
$results = New-Object System.Collections.Generic.List[object]
$hwp = $null
try {
    $hwp = New-OwnHancom -PidPath $PidPath
    $registered = Register-FilePathCheck $hwp
    # Auto-dismiss modal dialogs so automation never blocks.
    try { $null = $hwp.SetMessageBoxMode(0x00020000) } catch {}

    foreach ($job in $jobList) {
        $src = [string]$job.src
        $pdf = [string]$job.pdf
        if ($job.out) { $pdf = [string]$job.out }
        $format = "PDF"
        if ($job.format) { $format = [string]$job.format }
        $route = "saveas"
        $opened = $false; $saved = $false; $err = $null
        try {
            $opened = [bool]$hwp.Open($src, "", "")
            if ($opened) {
                if ($format -ne "PDF") {
                    # A hidden automation window lays nothing out until asked, and
                    # an HWPX saved unlaid carries no line layout cache
                    # (hp:linesegarray). Asking for the page count lays it out.
                    $null = $hwp.PageCount
                }
                if ($format -eq "PDF" -and $null -ne $job.markpen) {
                    $route = "print"
                    $saved = Export-PrintedPdf -Hwp $hwp -Path $pdf -MarkPen ([int]$job.markpen)
                } else {
                    $saved = [bool]$hwp.SaveAs($pdf, $format, "")
                }
            }
        } catch {
            $err = $_.Exception.Message
        } finally {
            try { $hwp.Clear(1) | Out-Null } catch {}
        }
        $results.Add([ordered]@{
            src        = $src
            pdf        = $pdf
            opened     = $opened
            saved      = $saved
            error      = $err
            registered = $registered
            route      = $route
        })
    }
} finally {
    if ($null -ne $hwp) {
        try { $hwp.Quit() | Out-Null } catch {}
        try { [System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($hwp) | Out-Null } catch {}
    }
    Stop-PrivateHancom
}

$json = $results | ConvertTo-Json -Depth 5
if ($ResultPath) {
    Set-Content -LiteralPath $ResultPath -Value $json -Encoding UTF8
} else {
    $json
}
