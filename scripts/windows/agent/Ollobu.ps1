#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('Menu','Install','Model','Pair','Run','Status','Stop','EnableStartup','DisableStartup','Unpair','Uninstall','Benchmark')]
    [string] $Action = 'Menu',
    [string] $Server,
    [string] $Device,
    [string] $PythonExe
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows est requis.' }
$Source = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
$Base = Join-Path $env:LOCALAPPDATA 'Ollobu\VoiceAgent'
$App = Join-Path $Base 'Runtime'
$Marker = Join-Path $App '.ollobu-owned'
$MarkerText = 'Ollobu.Windows.VoiceAgent.v1'
$Link = Join-Path $Base 'link.json'
$Py = Join-Path $App 'venv\Scripts\python.exe'
$Pyw = Join-Path $App 'venv\Scripts\pythonw.exe'
$Control = Join-Path $App 'control.py'
$Startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
$Shortcut = Join-Path $Startup 'Ollobu Voice Agent.lnk'
$LaunchArguments = '-I "' + $Control + '" run'

function Assert-OllobuFolder {
    param([string] $Path)
    if ([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Ce chemin utilise une jonction ou un lien. Installation interrompue.'
    }
}

function Assert-OllobuRuntime {
    if (-not (Test-Path -LiteralPath $Marker -PathType Leaf) -or [IO.File]::ReadAllText($Marker) -ne $MarkerText) {
        throw 'Installation Ollobu introuvable. Choisissez Installer.'
    }
    Assert-OllobuFolder $Base
    Assert-OllobuFolder $App
}

function Invoke-OllobuCli {
    param([string[]] $Arguments)
    # The agent reads credentials from the console itself. Never put them on the command line.
    Push-Location -LiteralPath $App
    try {
        & $Py -E -s -m scripts.pc_agent @Arguments
        if ($LASTEXITCODE -ne 0) { throw 'Commande refusée par le programme Ollobu.' }
    } finally { Pop-Location }
}

function Invoke-OllobuControl {
    param([string] $Operation)
    & $Py -I $Control $Operation
    if ($LASTEXITCODE -ne 0) { throw 'Vérifiez le statut de l''agent avant de poursuivre.' }
}

function Install-OllobuRuntime {
    if (Test-Path -LiteralPath $App) {
        throw 'Le dossier Runtime existe déjà. Aucun écrasement. Désinstallez la version précédente avant de la remplacer.'
    }
    $Files = @('scripts\__init__.py', 'scripts\pc_agent.py', 'engine\world-assets.json', 'requirements-pc.txt')
    foreach ($File in $Files) {
        if (-not (Test-Path -LiteralPath (Join-Path $Source $File) -PathType Leaf)) {
            throw 'Extrayez le dépôt complet de la branche avant de lancer cet assistant.'
        }
    }
    if ($PythonExe) {
        if (-not [IO.Path]::IsPathRooted($PythonExe) -or -not [IO.File]::Exists($PythonExe)) {
            throw 'Indiquez le chemin absolu de python.exe 3.12 x64.'
        }
        $Interpreter = $PythonExe
        $Version = @()
    } else {
        $Interpreter = (Get-Command py.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        $Version = @('-3.12')
    }
    & $Interpreter @Version -I -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) and sys.maxsize>2**32 else 1)'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 64 bits est requis.' }
    [void] [IO.Directory]::CreateDirectory($Base)
    Assert-OllobuFolder $Base
    New-Item -ItemType Directory -Path $App -ErrorAction Stop | Out-Null
    try {
        foreach ($Sub in @('engine','scripts')) { [void] [IO.Directory]::CreateDirectory((Join-Path $App $Sub)) }
        foreach ($File in $Files) {
            [IO.File]::Copy((Join-Path $Source $File), (Join-Path $App $File))
        }
        foreach ($Path in [IO.Directory]::GetFiles((Join-Path $Source 'engine'), '*.py')) {
            [IO.File]::Copy($Path, (Join-Path $App ('engine\' + [IO.Path]::GetFileName($Path))))
        }
        [IO.File]::Copy((Join-Path $PSScriptRoot 'control.py'), $Control)
        & $Interpreter @Version -I -m venv (Join-Path $App 'venv')
        if ($LASTEXITCODE -ne 0) { throw 'Création de l''environnement Python impossible.' }
        & $Py -I -m pip --isolated --disable-pip-version-check install '--only-binary=:all:' -r (Join-Path $App 'requirements-pc.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Installation des dépendances impossible.' }
        & $Py -I -m pip --isolated --disable-pip-version-check check
        if ($LASTEXITCODE -ne 0) { throw 'Dépendances incompatibles.' }
        Invoke-OllobuCli @('--help')
        [IO.File]::WriteAllText($Marker, $MarkerText)
        Write-Host 'Installation terminée. Aucun appareil associé ni démarrage automatique ajouté.'
    } catch {
        # This invocation created the dedicated runtime. Never delete its parent or credentials.
        Assert-OllobuFolder $App
        [IO.Directory]::Delete($App, $true)
        throw
    }
}

function Set-OllobuStartup {
    param([bool] $Enabled)
    if (-not $Enabled -and -not [IO.File]::Exists($Shortcut)) { return }
    if ($Enabled -and -not [IO.File]::Exists($Link)) { throw 'Associez ce PC en premier.' }
    if (-not [IO.Directory]::Exists($Startup)) { throw 'Dossier de démarrage utilisateur introuvable.' }
    $Shell = New-Object -ComObject WScript.Shell
    $Item = $Shell.CreateShortcut($Shortcut)
    if ([IO.File]::Exists($Shortcut) -and ($Item.TargetPath -ne $Pyw -or $Item.Arguments -ne $LaunchArguments)) {
        throw 'Le raccourci existant ne correspond pas à cette installation. Aucun changement.'
    }
    if ($Enabled) {
        $Item.TargetPath = $Pyw
        $Item.WorkingDirectory = $App
        $Item.Arguments = $LaunchArguments
        $Item.Description = 'Agent vocal Ollobu de cette session Windows'
        $Item.Save()
        Write-Host 'Démarrage à la prochaine ouverture de session activé.'
    } else {
        [IO.File]::Delete($Shortcut)
        Write-Host 'Démarrage automatique désactivé.'
    }
}

function Invoke-OllobuAction {
    param([string] $Choice)
    if ($Choice -eq 'Install') { Install-OllobuRuntime; return }
    Assert-OllobuRuntime
    switch ($Choice) {
        'Model' {
            $Ollama = (Get-Command ollama.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
            $OldHost = $env:OLLAMA_HOST
            try {
                $env:OLLAMA_HOST = 'http://127.0.0.1:11434'
                & $Ollama pull qwen3:0.6b
                if ($LASTEXITCODE -ne 0) { throw 'Préparation du modèle impossible.' }
            } finally { $env:OLLAMA_HOST = $OldHost }
        }
        'Pair' {
            if ([IO.File]::Exists($Link)) { throw 'Dissociez le PC avant de changer de compte.' }
            $Address = $Server
            $Name = $Device
            if (-not $Address) { $Address = Read-Host 'Adresse HTTPS du service vocal' }
            if (-not $Name) { $Name = Read-Host 'Nom public de ce PC, par exemple Bureau' }
            if ($Address -notmatch '^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?/?$' -or $Name -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}$') {
                throw 'Utilisez une origine HTTPS sans chemin ni clé et un nom court sans espaces.'
            }
            Invoke-OllobuCli @('pair','--server',$Address.TrimEnd('/'),'--device',$Name)
        }
        'Run' { Invoke-OllobuControl 'run' }
        'Benchmark' { Invoke-OllobuCli @('benchmark') }
        'Stop' { Invoke-OllobuControl 'stop' }
        'Status' {
            Invoke-OllobuControl 'state'
            Invoke-OllobuCli @('status')
            if ([IO.File]::Exists($Shortcut)) { Write-Host 'Un raccourci de démarrage existe.' }
        }
        'EnableStartup' { Set-OllobuStartup $true }
        'DisableStartup' { Set-OllobuStartup $false }
        { $_ -in @('Unpair','Uninstall') } {
            Set-OllobuStartup $false
            Invoke-OllobuControl 'stop'
            Invoke-OllobuCli @('unpair')
            if ([IO.File]::Exists($Link)) { throw 'Le lien existe encore. Désinstallation interrompue.' }
            if ($Choice -eq 'Uninstall') {
                Assert-OllobuRuntime
                [IO.Directory]::Delete($App, $true)
                Write-Host 'Agent désinstallé. Python, Ollama et ses modèles restent installés.'
            }
        }
    }
}

if ($Action -ne 'Menu') {
    Invoke-OllobuAction $Action
    return
}

$Options = @('Install','Model','Pair','Run','Status','Stop','EnableStartup','DisableStartup','Unpair','Uninstall','Benchmark')
while ($true) {
    Write-Host ''
    Write-Host 'Ollobu  |  Agent vocal Windows' -ForegroundColor Cyan
    Write-Host ' 1  Installer pour cette session utilisateur'
    Write-Host ' 2  Télécharger le modèle Qwen3 0.6B dans Ollama'
    Write-Host ' 3  Associer mon compte à ce PC'
    Write-Host ' 4  Démarrer maintenant au premier plan (Ctrl+C pour quitter)'
    Write-Host ' 5  Consulter le statut'
    Write-Host ' 6  Arrêter maintenant'
    Write-Host ' 7  Activer le démarrage à la connexion Windows'
    Write-Host ' 8  Désactiver le démarrage à la connexion Windows'
    Write-Host ' 9  Dissocier ce PC'
    Write-Host '10  Désinstaller et dissocier'
    Write-Host '11  Mesurer le modèle sur ce PC sans compte ni micro'
    Write-Host ' 0  Fermer ce menu'
    $Answer = Read-Host 'Choix'
    if ($Answer -eq '0') { break }
    if ($Answer -notmatch '^(11|10|[1-9])$') { continue }
    if ($Answer -in @('9','10') -and (Read-Host 'Effacer le lien sur ce PC ? Tapez OUI') -ne 'OUI') { continue }
    try { Invoke-OllobuAction $Options[[int]$Answer - 1] }
    catch { Write-Host $_.Exception.Message -ForegroundColor Yellow }
}
