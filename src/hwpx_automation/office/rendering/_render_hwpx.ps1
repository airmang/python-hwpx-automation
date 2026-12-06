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
    $before = @(Get-Process -Name Hwp -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $hwp = New-Object -ComObject "HWPFrame.HwpObject"
    if ($PidPath) {
        try { Write-OwnHancom -Before $before -Path $PidPath } catch {}
    }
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
}

$json = $results | ConvertTo-Json -Depth 5
if ($ResultPath) {
    Set-Content -LiteralPath $ResultPath -Value $json -Encoding UTF8
} else {
    $json
}
