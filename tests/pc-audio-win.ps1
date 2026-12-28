# Production installer on a temporary Windows profile. Public test sentences only.
#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows required' }
$Root = Join-Path ([IO.Path]::GetTempPath()) ('OllobuQA-' + [guid]::NewGuid().ToString('N').Substring(0,8))
$Installer = Join-Path $PSScriptRoot '..\scripts\windows\agent\Ollobu.ps1'
$Test = Join-Path $PSScriptRoot 'pc_native_voice.py'
$Python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$Original = @{ LOCALAPPDATA=$env:LOCALAPPDATA; APPDATA=$env:APPDATA }
[void][IO.Directory]::CreateDirectory($Root)
try {
    $env:LOCALAPPDATA = $Root
    $env:APPDATA = $Root
    $Runtime = Join-Path $Root 'Ollobu\VoiceAgent\Runtime'
    & $Installer -Action Install -PythonExe $Python
    & $Installer -Action AudioCPU
    Push-Location -LiteralPath $Runtime
    try {
        $Py = Join-Path $Runtime 'venv\Scripts\python.exe'
        & $Py -I $Test
        if ($LASTEXITCODE -ne 0) { throw 'Speech engine did not pass the two round trips.' }
    } finally { Pop-Location }
    & $Installer -Action Uninstall
    if ([IO.Directory]::Exists($Runtime)) { throw 'Runtime retained after uninstall' }
} finally {
    $env:LOCALAPPDATA = $Original.LOCALAPPDATA
    $env:APPDATA = $Original.APPDATA
    if ([IO.Directory]::Exists($Root)) { [IO.Directory]::Delete($Root,$true) }
}
