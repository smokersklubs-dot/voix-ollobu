#Requires -Version 5.1
# Run in Windows PowerShell or pwsh after actions/setup-python 3.12 x64.
# No model, personal account, GPU or remote Ollobu service required.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows required' }
$Installer = Join-Path $PSScriptRoot '..\scripts\windows\agent\Ollobu.ps1'
$Original = @{ LOCALAPPDATA=$env:LOCALAPPDATA; APPDATA=$env:APPDATA }
$Python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$Root = Join-Path ([IO.Path]::GetTempPath()) ('Ollobu win ' + [guid]::NewGuid().ToString('N').Substring(0,8))
$Local = Join-Path $Root 'local'
$Roaming = Join-Path $Root 'roaming'
$Startup = Join-Path $Roaming 'Microsoft\Windows\Start Menu\Programs\Startup'
$Shortcut = Join-Path $Startup 'Ollobu Voice Agent.lnk'
$Base = Join-Path $Local 'Ollobu\VoiceAgent'
$App = Join-Path $Base 'Runtime'
$Py = Join-Path $App 'venv\Scripts\python.exe'
$Control = Join-Path $App 'control.py'
$Link = Join-Path $Base 'link.json'
$Keep = Join-Path $Base 'unrelated.txt'
$Worker = $null

function Assert-Refused {
    param([string] $Choice)
    $Refused = $false
    try { & $Installer -Action $Choice } catch { $Refused = $true }
    if (-not $Refused) { throw "Expected rejection for $Choice" }
}

try {
    [void] [IO.Directory]::CreateDirectory($Base)
    [void] [IO.Directory]::CreateDirectory($Startup)
    [IO.File]::WriteAllText($Keep, 'keep')
    $env:LOCALAPPDATA = $Local
    $env:APPDATA = $Roaming
    $Report = & $Installer -Action Diagnose -PythonExe $Python
    if (-not $Report.Python312 -or $Report.Linked -or $Report.Installed) { throw 'Incorrect prerequisite report' }
    $Allowed = 'Graphics','NvidiaMiB','RamGiB','Python312','Ollama','Installed','Linked'
    foreach ($Field in $Report.PSObject.Properties.Name) {
        if ($Field -notin $Allowed) { throw 'Unexpected hardware data in report' }
    }
    if ($Report.Graphics -notin @('AMD','NVIDIA',('Non identifi' + [char]233)) -or
        $Report.NvidiaMiB -lt 0 -or $Report.RamGiB -lt 0) { throw 'Incorrect hardware data' }
    if ([IO.Directory]::Exists($App) -or [IO.File]::Exists($Link)) { throw 'Diagnosis altered the profile' }
    $Top = Join-Path $PSScriptRoot '..\Install-Ollobu.cmd'
    if (-not [IO.File]::ReadAllText($Top).Contains('-Action Setup')) { throw 'Missing setup launcher' }
    # Launch the ZIP entry point in a disposable profile with no installed agent.
    $GpuLauncher = Join-Path $PSScriptRoot '..\Diagnostic-GPU.cmd'
    if (-not [IO.File]::ReadAllText($GpuLauncher).Contains('-Action Report -ShowReport')) {
        throw 'Missing local GPU launcher'
    }
    $Info = New-Object System.Diagnostics.ProcessStartInfo
    $Info.FileName = $env:ComSpec
    $Info.WorkingDirectory = [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($GpuLauncher))
    $Info.Arguments = '/d /c Diagnostic-GPU.cmd'
    $Info.UseShellExecute = $false
    $Info.RedirectStandardInput = $true
    $Proc = [System.Diagnostics.Process]::Start($Info)
    try {
        $Proc.StandardInput.WriteLine('x')
        $Proc.StandardInput.Close()
        if (-not $Proc.WaitForExit(20000)) { $Proc.Kill(); throw 'GPU launcher blocked' }
        if ($Proc.ExitCode -eq 0 -or [IO.Directory]::Exists($App) -or [IO.File]::Exists($Link)) {
            throw 'GPU launcher must report a missing installation without creating one'
        }
    } finally { $Proc.Dispose() }
    # Build genuine Forms controls without showing a dialog on the runner.
    . (Join-Path $PSScriptRoot '..\scripts\windows\agent\Setup.ps1')
    if (-not (Test-OllobuAddress 'https://voice.example.org:443' 'Bureau')) { throw 'HTTPS address rejected' }
    foreach ($Bad in @('https://user@host','https://server/path','http://server','https://server?code=x','https://server:99999')) {
        if (Test-OllobuAddress $Bad 'Bureau') { throw 'Unsafe association URL' }
    }
    foreach ($Variant in @('NVIDIA','AMD')) {
        $Report.Graphics = $Variant
        $Report.Ollama = ($Variant -eq 'NVIDIA')
        $Ui = New-OllobuWizard $Report
        try {
            if ($Ui.Start.Checked -or $Ui.Download.Checked -or $Ui.Sound.SelectedIndex -ne 0 -or $Ui.Address.Text) {
                throw 'No upload, start, download, or association by default'
            }
            if ($Ui.Sound.Items.Count -ne (2 + [int]$Report.Ollama) -or $Ui.Model.Items.Count -ne 3 -or
                $Ui.Download.Enabled -ne $Report.Ollama -or $Ui.Model.Enabled -ne $Report.Ollama) {
                throw 'Wrong hardware-specific setup controls'
            }
        } finally { $Ui.Form.Dispose() }
    }
    $Report.Python312 = $false
    $Ui = New-OllobuWizard $Report
    try {
        if ($Ui.Apply.Enabled) { throw 'Installation offered without Python' }
    } finally { $Ui.Form.Dispose() }
    & $Installer -Action Install -PythonExe $Python
    if (-not [IO.File]::Exists($Py) -or [IO.File]::Exists($Link) -or [IO.File]::Exists($Shortcut)) {
        throw 'Installation either failed, paired itself, or enabled automatic startup without consent.'
    }
    foreach ($File in @('scripts\pc_audio_install.py','scripts\pc_report.py','scripts\models.py','requirements-pc-audio-common.txt',
          'requirements-pc-audio.txt','requirements-pc-audio-cuda.txt','engine\pc_audio.py')) {
        if (-not [IO.File]::Exists((Join-Path $App $File))) { throw "Missing $File" }
    }
    & $Installer -Action Configure -Model 'qwen3:1.7b' -Audio off
    if (-not [IO.File]::Exists((Join-Path $App 'compute.json')) -or [IO.File]::Exists($Link)) {
        throw 'Model choice should work before pairing'
    }
    $Settings = [IO.File]::ReadAllText((Join-Path $App 'compute.json')) | ConvertFrom-Json
    if ($Settings.model -ne 'qwen3:1.7b' -or $Settings.audio -ne $false) { throw 'Wrong default settings' }
    & $Installer -Action Configure -Model 'qwen3:4b-instruct' -Audio on
    $Settings = [IO.File]::ReadAllText((Join-Path $App 'compute.json')) | ConvertFrom-Json
    if ($Settings.model -ne 'qwen3:4b-instruct' -or $Settings.audio -ne $true) { throw 'Wrong audio settings' }
    & $Installer -Action Configure -Model 'qwen3:0.6b' -Audio off
    & $Installer -Action Status
    & $Py -I -c 'import importlib.util as v,sys;sys.exit(1 if any(v.find_spec(name) for name in sys.argv[1:]) else 0)' numpy babel espeakng_loader
    if ($LASTEXITCODE -ne 0) { throw 'The Windows package must not require the VPS model stack.' }
    Assert-Refused Install
    Assert-Refused EnableStartup
    Assert-Refused Run
    & $Installer -Action Stop
    & $Installer -Action Unpair
    Push-Location -LiteralPath $App
    try {
        & $Py -E -s -m scripts.pc_report --help
        if ($LASTEXITCODE -ne 0) { throw 'GPU diagnostic module unavailable without optional packages' }
        # The real CLI must reject an unpaired start, before any model download.
        # Keep the original process handle even on Windows PowerShell 5.
        $Info = New-Object System.Diagnostics.ProcessStartInfo
        $Info.FileName = $Py
        $Info.Arguments = '-E -s -m scripts.pc_agent run'
        $Info.UseShellExecute = $false
        $Info.WorkingDirectory = $App
        $Proc = [System.Diagnostics.Process]::Start($Info)
        if (-not $Proc.WaitForExit(10000)) {
            $Proc.Kill()
            throw 'Unpaired CLI did not return promptly'
        }
        if ($Proc.ExitCode -ne 2) { throw "Unexpected exit $($Proc.ExitCode) for CLI run without a link" }
        $DPAPITest = @'
import pathlib
import secrets
from scripts.pc_agent import path, load, save

target = path()
assert target == pathlib.Path.cwd().parent / "link.json"
assert not target.exists()
data = dict(name="Test", pcId=secrets.token_hex(16), expires=9999999999,
            token=secrets.token_urlsafe(32), server="https://test.invalid")
save(target, data)
persisted = target.read_bytes()
assert data["token"].encode() not in persisted and b"test.invalid" not in persisted
assert load(target) == data
target.write_bytes(persisted[:-1])
try:
    load(target)
except (ValueError, OSError):
    pass
else:
    raise RuntimeError("Corrupt pairing accepted")
target.unlink()
'@
        [IO.File]::WriteAllText((Join-Path $App 'test_link.py'), $DPAPITest)
        & $Py -E -s -m test_link
        if ($LASTEXITCODE -ne 0) { throw 'DPAPI roundtrip failed' }
    } finally { Pop-Location }

    # Exercise the report launcher without touching Ollama on the runner.
    $Reporter = Join-Path $App 'scripts\pc_report.py'
    $SavedReporter = [IO.File]::ReadAllBytes($Reporter)
    $Probe = Join-Path $App 'report-args'
    try {
        $Recorder = @'
import sys
from pathlib import Path
Path('report-args').write_text(repr(sys.argv[1:]), encoding='ascii')
'@
        [IO.File]::WriteAllText($Reporter, $Recorder)
        & $Installer -Action Report
        if ([IO.File]::ReadAllText($Probe) -ne '[]' -or [IO.File]::Exists($Link)) {
            throw 'GPU report must run without account arguments or pairing'
        }
        [IO.File]::WriteAllText($Reporter, 'raise SystemExit(2)')
        Assert-Refused Report
        # A fake text provider keeps these tests independent of the installed
        # models. Intercept Explorer requests in this scope only.
        $Recorder = @'
from pathlib import Path
name, save, code = Path("report-args").read_text(encoding="ascii").split()
if save == "create":
    (Path.cwd().parent / name).write_bytes(b"{}")
print("Report %LOCALAPPDATA%\\Ollobu\\VoiceAgent\\" + name)
raise SystemExit(int(code))
'@
        [IO.File]::WriteAllText($Reporter, $Recorder)
        $Before = [IO.File]::ReadAllText((Join-Path $App 'compute.json'))
        & {
            $ExplorerCalls = [Collections.Generic.List[string]]::new()
            function Start-Process {
                param([string] $FilePath, [string] $ArgumentList)
                $ExplorerCalls.Add($FilePath)
                $ExplorerCalls.Add($ArgumentList)
            }
            function Test-ReportSelection {
                param([string] $Name, [string] $Save, [int] $Code, [bool] $ShouldReveal)
                $ExplorerCalls.Clear()
                [IO.File]::WriteAllText($Probe, "$Name $Save $Code")
                $Failed = $false
                try { & $Installer -Action Report -ShowReport } catch { $Failed = $true }
                if ($Failed -ne ($Code -ne 0 -or -not $ShouldReveal)) { throw "Wrong result for $Name" }
                if ($ShouldReveal) {
                    if ($ExplorerCalls.Count -ne 2 -or $ExplorerCalls[0] -ne (Join-Path $env:SystemRoot 'explorer.exe') -or
                        $ExplorerCalls[1] -ne ('/select,"' + (Join-Path $Base $Name) + '"')) {
                        throw "Wrong Explorer selection for $Name"
                    }
                } elseif ($ExplorerCalls.Count) { throw 'Unexpected Explorer launch' }
            }
            Test-ReportSelection 'gpu-20261229-123456-abcd1234.json' create 0 $true
            Test-ReportSelection 'gpu-20261229-123456-abcd1234.json' old 0 $false
            Test-ReportSelection 'gpu-20261229-123456-1234abcd.json' create 2 $true
            Test-ReportSelection 'gpu-20261229-123456-abcdefgh.json' create 0 $false
            Test-ReportSelection 'gpu-20261229-123456-ffffffff.json' missing 0 $false
            Test-ReportSelection 'gpu-20261229-123456-cccccccc.json' create 1 $false
            Test-ReportSelection 'link.json' missing 0 $false
        }
        if ([IO.File]::ReadAllText((Join-Path $App 'compute.json')) -ne $Before -or [IO.File]::Exists($Link)) {
            throw 'Diagnostic changed agent settings or credentials'
        }
    } finally { [IO.File]::WriteAllBytes($Reporter, $SavedReporter) }

    # Route optional binary downloads to a local fixture. No weights or user profiles involved.
    $AudioCli = Join-Path $App 'scripts\pc_audio_install.py'
    $SavedAudio = [IO.File]::ReadAllBytes($AudioCli)
    $Probe = Join-Path $App 'audio-args'
    try {
        $Recorder = @'
import sys
from pathlib import Path
Path('audio-args').write_text(repr(sys.argv[1:]), encoding='ascii')
'@
        [IO.File]::WriteAllText($AudioCli, $Recorder)
        & $Installer -Action AudioCPU
        if ([IO.File]::ReadAllText($Probe) -ne '[]') { throw 'Unexpected CPU install arguments' }
        & $Installer -Action AudioCUDA
        if ([IO.File]::ReadAllText($Probe) -ne "['--cuda']") { throw 'Unexpected CUDA install arguments' }
    } finally { [IO.File]::WriteAllBytes($AudioCli, $SavedAudio) }

    # Exercise the native event and shortcut in the disposable profile with
    # a no-op coroutine. Use no bearer/DPAPI material or actual startup folder.
    $Cli = Join-Path $App 'scripts\pc_agent.py'
    $Saved = [IO.File]::ReadAllBytes($Cli)
    $StandIn = @'
import asyncio
from pathlib import Path
async def run_agent():
    Path('ready').touch()
    try:
        await asyncio.Event().wait()
    finally:
        Path('stopped').touch()
'@
    [IO.File]::WriteAllText($Cli, $StandIn)
    [IO.File]::WriteAllText($Link, '{}')
    try {
        & $Installer -Action EnableStartup
        if (-not [IO.File]::Exists($Shortcut)) { throw 'Missing shortcut' }
        $Item = (New-Object -ComObject WScript.Shell).CreateShortcut($Shortcut)
        if ($Item.TargetPath -ne (Join-Path $App 'venv\Scripts\pythonw.exe') -or $Item.Arguments -ne ('-I "' + $Control + '" run')) {
            throw 'Incorrect startup identity'
        }
        $Worker = Start-Process -FilePath $Item.TargetPath -WorkingDirectory $Item.WorkingDirectory -ArgumentList $Item.Arguments -PassThru
        for ($i=0; $i -lt 100 -and -not [IO.File]::Exists((Join-Path $App 'ready')); $i++) {
            Start-Sleep -Milliseconds 100
        }
        if ($Worker.HasExited -or -not [IO.File]::Exists((Join-Path $App 'ready'))) { throw 'Worker did not start' }
        Assert-Refused Run
        Assert-Refused Configure
        Assert-Refused Compare
        Assert-Refused Report
        & $Installer -Action Stop
        if (-not $Worker.WaitForExit(5000) -or -not [IO.File]::Exists((Join-Path $App 'stopped'))) {
            throw 'Worker shutdown did not finish cleanup'
        }
        & $Installer -Action DisableStartup
        if ([IO.File]::Exists($Shortcut)) { throw 'Shortcut retained' }
    } finally {
        if ($null -ne $Worker -and -not $Worker.HasExited) { $Worker.Kill(); $Worker.WaitForExit() }
        [IO.File]::Delete($Link)
        [IO.File]::WriteAllBytes($Cli, $Saved)
    }
    # A corrupt record must be removed locally without contacting a remote service.
    [IO.File]::WriteAllText($Link, 'invalid')
    & $Installer -Action Uninstall
    if ([IO.Directory]::Exists($App) -or [IO.File]::Exists($Link) -or [IO.File]::ReadAllText($Keep) -ne 'keep') {
        throw 'Uninstall incomplete or unrelated data removed.'
    }
    [void] [IO.Directory]::CreateDirectory($App)
    Assert-Refused Uninstall
    if (-not [IO.Directory]::Exists($App)) { throw 'Unowned folder removed.' }
    Write-Host "Ollobu Windows installation, CLI, startup, single instance, cleanup OK on PowerShell $($PSVersionTable.PSVersion)"
} finally {
    $env:LOCALAPPDATA = $Original.LOCALAPPDATA
    $env:APPDATA = $Original.APPDATA
    if ([IO.Directory]::Exists($Root)) { [IO.Directory]::Delete($Root,$true) }
}
