#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('Menu','Install','Model','Pair','Run','Status','Stop','EnableStartup','DisableStartup','Unpair','Uninstall','Benchmark','Setup','Diagnose','Configure','Compare','Report','AudioCPU','AudioCUDA')]
    [string] $Action = 'Menu',
    [string] $Server,
    [string] $Device,
    [string] $PythonExe,
    [ValidateSet('qwen3:0.6b','qwen3:1.7b','qwen3:4b-instruct')]
    [string] $Model,
    [ValidateSet('off','on')]
    [string] $Audio,
    [switch] $ShowReport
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

. (Join-Path $PSScriptRoot 'Setup.ps1')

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

function Assert-OllobuV16 {
    Assert-OllobuRuntime
    if (-not [IO.File]::Exists((Join-Path $App 'scripts\pc_audio_install.py'))) {
        throw 'Version antérieure de l''agent. Désinstallez-la avec le choix 10 avant de réinstaller.'
    }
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

function Show-OllobuReport {
    param([string[]] $Names, [string[]] $Previous)
    if ($Names.Count -ne 1 -or $Previous -contains $Names[0]) {
        throw 'Aucun nouveau rapport GPU identifiable. Aucun ancien fichier ouvert.'
    }
    $Path = Join-Path $Base $Names[0]
    if (-not [IO.File]::Exists($Path)) { throw 'Fichier du diagnostic GPU introuvable.' }
    Assert-OllobuFolder $Path
    Write-Host "Rapport enregistré dans $Path" -ForegroundColor Cyan
    Write-Host 'Dans l''Atelier, ouvrez Performances (Mesures sur mobile) puis Importer le diagnostic RTX.'
    Write-Host 'Sélectionnez uniquement ce fichier gpu-*.json. Gardez link.json privé.'
    try {
        Start-Process -FilePath (Join-Path $env:SystemRoot 'explorer.exe') -ArgumentList ('/select,"' + $Path + '"')
    } catch {
        Write-Warning 'Explorateur indisponible. Retrouvez le rapport au chemin affiché ci-dessus.'
    }
}

function Install-OllobuRuntime {
    if (Test-Path -LiteralPath $App) {
        throw 'Le dossier Runtime existe déjà. Aucun écrasement. Désinstallez la version précédente avant de la remplacer.'
    }
    $Files = @('scripts\__init__.py', 'scripts\pc_agent.py', 'scripts\pc_report.py', 'scripts\pc_audio_install.py',
        'scripts\models.py', 'engine\world-assets.json', 'requirements-pc.txt',
        'requirements-pc-audio-common.txt', 'requirements-pc-audio.txt', 'requirements-pc-audio-cuda.txt')
    foreach ($File in $Files) {
        if (-not (Test-Path -LiteralPath (Join-Path $Source $File) -PathType Leaf)) {
            throw 'Extrayez le dépôt complet de la branche avant de lancer cet assistant.'
        }
    }
    $Runtime = Find-OllobuPython
    if (-not $Runtime) { throw 'Python 3.12 64 bits est requis.' }
    $Interpreter = $Runtime.File
    $Version = $Runtime.Args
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
    param(
        [string] $Choice,
        [string] $SelectedModel = $Model,
        [string] $SelectedAudio = $Audio,
        [string] $Origin = $Server,
        [string] $Label = $Device
    )
    if ($Choice -eq 'Setup') { Invoke-OllobuSetup; return }
    if ($Choice -eq 'Diagnose') { Get-OllobuHardware; return }
    if ($Choice -eq 'Install') { Install-OllobuRuntime; return }
    if ($Choice -eq 'Report' -and -not [IO.File]::Exists($Marker)) {
        throw 'Agent Windows introuvable. Ouvrez Install-Ollobu.cmd dans le dossier extrait pour le préparer.'
    }
    Assert-OllobuRuntime
    if ($Choice -in @('Compare','Report','Configure','AudioCPU','AudioCUDA')) {
        Assert-OllobuV16
        Invoke-OllobuControl 'idle'
    }
    if ($Choice -in @('Model','Configure')) {
        if (-not $SelectedModel -and $Action -eq 'Menu') {
            $Number = Read-Host 'Modèle  1 Qwen3 0.6B, 2 Qwen3 1.7B, 3 Qwen3 4B Instruct'
            if ($Number -notmatch '^[1-3]$') { throw 'Choix de modèle invalide.' }
            $SelectedModel = $DialogueModels[[int]$Number - 1]
        }
        if (-not $SelectedModel -and $Choice -eq 'Model') { $SelectedModel = $DialogueModels[0] }
        if (-not $DialogueModels.Contains($SelectedModel)) { throw 'Choisissez un modèle du catalogue.' }
    }
    switch ($Choice) {
        'Compare' { Invoke-OllobuCli @('compare') }
        'Report' {
            # Reuse an existing installation even when it predates the report.
            # Run the new module from the extracted sources in that case.
            $From = $App
            if (-not [IO.File]::Exists((Join-Path $App 'scripts\pc_report.py'))) {
                $From = $Source
            }
            if (-not [IO.File]::Exists((Join-Path $From 'scripts\pc_report.py'))) {
                throw 'Module de diagnostic absent. Extrayez le ZIP complet.'
            }
            $Reveal = $ShowReport -or $Action -eq 'Menu'
            if ($Reveal) {
                Write-Host 'Test des modèles présents dans Ollama. Texte uniquement, sans micro ni téléchargement.'
                $Previous = @([IO.Directory]::GetFiles($Base, 'gpu-*.json') | ForEach-Object { [IO.Path]::GetFileName($_) })
                $Names = @()
            }
            Push-Location -LiteralPath $From
            try {
                if ($Reveal) {
                    # Match the exact basename printed by this invocation, never the newest file by date.
                    $Info = New-Object System.Diagnostics.ProcessStartInfo
                    $Info.FileName = $Py
                    $Info.Arguments = '-E -s -X utf8 -m scripts.pc_report'
                    $Info.WorkingDirectory = $From
                    $Info.UseShellExecute = $false
                    $Info.RedirectStandardOutput = $true
                    $Info.StandardOutputEncoding = [Text.Encoding]::UTF8
                    $Process = [System.Diagnostics.Process]::Start($Info)
                    try {
                        while ($null -ne ($Line = $Process.StandardOutput.ReadLine())) {
                            Write-Host $Line
                            if ($Line -cmatch '%LOCALAPPDATA%\\Ollobu\\VoiceAgent\\(gpu-[0-9]{8}-[0-9]{6}-[a-f0-9]{8}\.json)$') {
                                $Names += $Matches[1]
                            }
                        }
                        $Process.WaitForExit()
                        $Status = $Process.ExitCode
                    } finally { $Process.Dispose() }
                } else {
                    & $Py -E -s -m scripts.pc_report
                    $Status = $LASTEXITCODE
                }
                if ($Status -notin @(0,2)) { throw 'Diagnostic GPU interrompu.' }
                if ($Reveal) { Show-OllobuReport -Names $Names -Previous $Previous }
                if ($Status -eq 2) { throw 'Bilan incomplet. Vérifiez Ollama, les modèles locaux et la mémoire GPU.' }
            } finally { Pop-Location }
        }
        'Configure' {
            if (-not $SelectedAudio -and $Action -eq 'Menu') {
                $SelectedAudio = Read-Host 'Audio local déjà installé, on pour activer ou off pour désactiver'
            }
            if (-not @('on','off').Contains($SelectedAudio)) { throw 'Choisissez on ou off pour le module audio.' }
            Invoke-OllobuCli @('configure','--model',$SelectedModel,'--audio',$SelectedAudio)
        }
        { $_ -in @('AudioCPU','AudioCUDA') } {
            $Options = @()
            if ($Choice -eq 'AudioCUDA') { $Options = @('--cuda') }
            Push-Location -LiteralPath $App
            try {
                & $Py -E -s -m scripts.pc_audio_install @Options
                if ($LASTEXITCODE -ne 0) { throw 'Module audio indisponible. Le serveur conserve le traitement.' }
            } finally { Pop-Location }
        }
        'Model' {
            $Ollama = (Get-Command ollama.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
            $OldHost = $env:OLLAMA_HOST
            try {
                $env:OLLAMA_HOST = 'http://127.0.0.1:11434'
                & $Ollama pull $SelectedModel
                if ($LASTEXITCODE -ne 0) { throw 'Préparation du modèle impossible.' }
            } finally { $env:OLLAMA_HOST = $OldHost }
        }
        'Pair' {
            if ([IO.File]::Exists($Link)) { throw 'Dissociez le PC avant de changer de compte.' }
            $Address = $Origin
            $Name = $Label
            if (-not $Address) { $Address = Read-Host 'Adresse HTTPS du service vocal' }
            if (-not $Name) { $Name = Read-Host 'Nom public de ce PC, par exemple Bureau' }
            if (-not (Test-OllobuAddress $Address $Name)) {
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

$Options = @('Install','Model','Pair','Run','Status','Stop','EnableStartup','DisableStartup','Unpair','Uninstall','Benchmark','Setup','Diagnose','AudioCPU','AudioCUDA','Compare','Configure','Report')
while ($true) {
    Write-Host ''
    Write-Host 'Ollobu  |  Agent vocal Windows' -ForegroundColor Cyan
    Write-Host ' 1  Installer pour cette session utilisateur'
    Write-Host ' 2  Télécharger un modèle Qwen3 dans Ollama'
    Write-Host ' 3  Associer mon compte à ce PC'
    Write-Host ' 4  Démarrer maintenant au premier plan (Ctrl+C pour quitter)'
    Write-Host ' 5  Consulter le statut'
    Write-Host ' 6  Arrêter maintenant'
    Write-Host ' 7  Activer le démarrage à la connexion Windows'
    Write-Host ' 8  Désactiver le démarrage à la connexion Windows'
    Write-Host ' 9  Dissocier ce PC'
    Write-Host '10  Désinstaller et dissocier'
    Write-Host '11  Mesurer le modèle sur ce PC sans compte ni micro'
    Write-Host '12  Ouvrir la configuration guidée' -ForegroundColor Cyan
    Write-Host '13  Détecter le matériel et les prérequis'
    Write-Host '14  Télécharger et installer le module audio CPU'
    Write-Host '15  Télécharger et installer le module audio CUDA'
    Write-Host '16  Comparer les modèles déjà téléchargés'
    Write-Host '17  Choisir le modèle et activer ou désactiver le module audio'
    Write-Host '18  Exporter le diagnostic GPU local (texte uniquement)' -ForegroundColor Cyan
    Write-Host ' 0  Fermer ce menu'
    $Answer = Read-Host 'Choix'
    if ($Answer -eq '0') { break }
    if ($Answer -notmatch '^(1[0-8]|[1-9])$') { continue }
    if ($Answer -in @('14','15') -and (Read-Host 'Télécharger les modèles audio et leurs dépendances ? Tapez OUI') -ne 'OUI') { continue }
    if ($Answer -in @('9','10') -and (Read-Host 'Effacer le lien sur ce PC ? Tapez OUI') -ne 'OUI') { continue }
    try { Invoke-OllobuAction $Options[[int]$Answer - 1] }
    catch { Write-Host $_.Exception.Message -ForegroundColor Yellow }
}
