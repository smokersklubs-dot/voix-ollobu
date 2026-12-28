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
    & $Installer -Action Install -PythonExe $Python
    if (-not [IO.File]::Exists($Py) -or [IO.File]::Exists($Link) -or [IO.File]::Exists($Shortcut)) {
        throw 'Installation either failed, paired itself, or enabled automatic startup without consent.'
    }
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
