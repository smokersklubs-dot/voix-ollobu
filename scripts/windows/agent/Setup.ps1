# Windows PowerShell 5.1 and PowerShell 7. No elevation or machine-wide state.
$DialogueModels = @('qwen3:0.6b','qwen3:1.7b','qwen3:4b-instruct')

function Find-OllobuPython {
    # Never invoke a Microsoft Store alias or ask the Python manager to install a runtime.
    if ($PythonExe) {
        if (-not [IO.Path]::IsPathRooted($PythonExe) -or -not [IO.File]::Exists($PythonExe)) {
            throw 'Indiquez le chemin absolu de python.exe 3.12 x64.'
        }
        $Candidates = @($PythonExe)
    } else {
        $Candidates = @(Get-Command -Name @('py.exe','python.exe') -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notmatch '\\WindowsApps\\' } |
            Select-Object -ExpandProperty Source -Unique)
    }
    foreach ($Candidate in $Candidates) {
        $Version = @()
        if ([IO.Path]::GetFileName($Candidate) -eq 'py.exe') { $Version = @('-3.12') }
        $OldInstall = $env:PYLAUNCHER_ALLOW_INSTALL
        try {
            $env:PYLAUNCHER_ALLOW_INSTALL = $null
            & $Candidate @Version -I -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) and sys.maxsize>2**32 else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { return @{ File=$Candidate; Args=$Version } }
        } catch { continue }
        finally { $env:PYLAUNCHER_ALLOW_INSTALL = $OldInstall }
    }
    return $null
}

function Get-OllobuHardware {
    # Keep only vendor flags, numeric memory capacity and prerequisite states.
    $Nvidia = $false
    $AMD = $false
    $MiB = 0
    $Ram = 0
    try {
        $Cards = Get-CimInstance -ClassName Win32_VideoController -Property Name -OperationTimeoutSec 4 -ErrorAction Stop
        foreach ($Card in $Cards) {
            if ($Card.Name -match 'NVIDIA') { $Nvidia = $true }
            if ($Card.Name -match 'AMD|Radeon') { $AMD = $true }
        }
        $Memory = Get-CimInstance -ClassName Win32_ComputerSystem -Property TotalPhysicalMemory -OperationTimeoutSec 4 -ErrorAction Stop
        $Ram = [int] [Math]::Round($Memory.TotalPhysicalMemory / 1073741824)
    } catch { }
    # Win32_VideoController.AdapterRAM can truncate capacities over 4 GiB.
    $Locations = @(
        (Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'),
        (Join-Path $env:ProgramFiles 'NVIDIA Corporation\NVSMI\nvidia-smi.exe')
    )
    foreach ($File in $Locations) {
        if (-not [IO.File]::Exists($File)) { continue }
        try {
            $Readings = & $File '--query-gpu=memory.total' '--format=csv,noheader,nounits' 2>$null
            if ($LASTEXITCODE -eq 0) {
                foreach ($Reading in $Readings) {
                    if ($Reading -match '^\s*\d{1,7}\s*$') { $MiB = [Math]::Max($MiB,[int] $Reading) }
                }
            }
        } catch { }
        if ($MiB -gt 0) { break }
    }
    $Kind = 'Non identifié'
    if ($AMD) { $Kind = 'AMD' }
    if ($Nvidia -or $MiB -gt 0) { $Kind = 'NVIDIA' }
    $HasPython = $null -ne (Find-OllobuPython)
    $HasOllama = $null -ne (Get-Command ollama.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1)
    return [PSCustomObject]@{
        Graphics=$Kind; NvidiaMiB=$MiB; RamGiB=$Ram
        Python312=[bool] $HasPython; Ollama=[bool] $HasOllama
        Installed=[IO.File]::Exists($Marker); Linked=[IO.File]::Exists($Link)
    }
}

function Get-OllobuSummary {
    param($Hardware)
    $Labels = @('GPU ' + $Hardware.Graphics)
    if ($Hardware.NvidiaMiB) { $Labels += "$($Hardware.NvidiaMiB) Mio de VRAM" }
    if ($Hardware.RamGiB) { $Labels += "$($Hardware.RamGiB) Gio de RAM" }
    if ($Hardware.Python312) { $Labels += 'Python 3.12 x64 présent' } else { $Labels += 'Python 3.12 x64 absent' }
    if ($Hardware.Ollama) { $Labels += 'Ollama trouvé' } else { $Labels += 'Ollama absent' }
    return $Labels -join '  ·  '
}

function Test-OllobuAddress {
    param([string] $Address, [string] $DeviceName)
    $Endpoint = $null
    return ($Address -cmatch '^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?/?$' -and
        [Uri]::TryCreate($Address,[UriKind]::Absolute,[ref]$Endpoint) -and $Endpoint.Port -gt 0 -and
        $DeviceName -cmatch '^[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}$')
}

function New-OllobuWizard {
    param($Hardware)
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $Form = New-Object System.Windows.Forms.Form
    $Form.Text = 'Ollobu  |  Agent vocal Windows'
    $Form.StartPosition = 'CenterScreen'
    $Form.Font = New-Object System.Drawing.Font('Segoe UI', 10)
    $Form.FormBorderStyle = 'FixedDialog'
    $Form.MaximizeBox = $false
    $Form.AutoScroll = $true
    if ([System.Windows.Forms.Screen]::PrimaryScreen) { $Form.MaximumSize = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea.Size }
    $Form.ClientSize = New-Object System.Drawing.Size(642,588)
    $Form.AutoScaleMode = 'Dpi'
    $Form.AutoScaleDimensions = New-Object System.Drawing.SizeF(96,96)
    function Add-OllobuField {
        param([string] $Kind, [string] $Text, [int] $X, [int] $Y, [int] $Width, [int] $Height)
        $Field = New-Object "System.Windows.Forms.$Kind"
        $Field.SetBounds($X,$Y,$Width,$Height)
        $Field.Text = $Text
        if ($Kind -eq 'ComboBox') { $Field.DropDownStyle = 'DropDownList' }
        $Form.Controls.Add($Field)
        return $Field
    }
    $Title = Add-OllobuField Label 'Configurer mon PC' 22 17 590 39
    $Title.Font = New-Object System.Drawing.Font('Segoe UI', 17)
    $null = Add-OllobuField Label (Get-OllobuSummary $Hardware) 24 61 593 47
    $null = Add-OllobuField Label '1   Modèle de dialogue' 24 116 201 29
    $Choice = Add-OllobuField ComboBox '' 231 113 376 30
    $Choice.Items.AddRange($DialogueModels)
    $Choice.SelectedIndex = 0
    $Choice.Enabled = $Hardware.Ollama
    $Pull = Add-OllobuField CheckBox 'Télécharger ce modèle depuis le registre Ollama' 231 148 397 30
    $Pull.Enabled = $Hardware.Ollama
    $null = Add-OllobuField Label 'Le serveur garde le dialogue sur CPU si le GPU ou Ollama est indisponible.' 24 184 595 40
    $null = Add-OllobuField Label '2   Audio sur mon PC' 24 232 201 29
    $Sound = Add-OllobuField ComboBox '' 231 229 376 30
    [void] $Sound.Items.Add('Désactivé')
    [void] $Sound.Items.Add('Installer et activer sur CPU')
    if ($Hardware.Graphics -eq 'NVIDIA') {
        [void] $Sound.Items.Add('Installer et activer avec CUDA pour la voix')
    }
    $Sound.SelectedIndex = 0
    $null = Add-OllobuField Label 'Téléchargement de 269 Mo de modèles et dépendances en plus. Le partage du son exige ton accord dans le studio.' 24 267 590 47
    $null = Add-OllobuField Label '3   Associer mon compte' 24 325 214 27
    $Hint = 'Facultatif. Indique ton serveur de confiance puis saisis le code masqué dans la console.'
    if ($Hardware.Linked) { $Hint = 'Une association existe déjà. Elle sera conservée.' }
    $null = Add-OllobuField Label $Hint 24 355 590 48
    $null = Add-OllobuField Label 'Adresse HTTPS' 24 412 118 26
    $Origin = Add-OllobuField TextBox '' 144 408 267 30
    $null = Add-OllobuField Label 'Nom' 426 412 54 26
    $Name = Add-OllobuField TextBox 'Bureau' 480 408 128 30
    $Origin.Enabled = $Name.Enabled = -not $Hardware.Linked
    $Start = Add-OllobuField CheckBox 'Démarrer maintenant après l''association' 24 445 583 32
    $Summary = 'Installation dans ta session Windows. Dépendances Python via PyPI.'
    if ($Hardware.Installed) { $Summary = 'Les réglages choisis remplaceront les réglages actuels de ce PC.' }
    $MissingPython = -not ($Hardware.Installed -or $Hardware.Python312)
    if ($MissingPython) {
        $Prerequisite = Add-OllobuField LinkLabel 'Installer Python 3.12 x64 depuis python.org puis rouvrir cet assistant' 24 489 590 46
        $Prerequisite.Add_LinkClicked({ Start-Process 'https://www.python.org/downloads/windows/' })
    } else {
        $null = Add-OllobuField Label $Summary 24 489 590 46
    }
    if (-not $Hardware.Ollama) {
        $DownloadApp = Add-OllobuField LinkLabel 'Obtenir Ollama pour Windows' 24 545 258 32
        $DownloadApp.Add_LinkClicked({ Start-Process 'https://ollama.com/download/windows' })
    }
    $Cancel = Add-OllobuField Button 'Annuler' 297 540 125 35
    $Cancel.DialogResult = 'Cancel'
    $Form.CancelButton = $Cancel
    $Confirm = Add-OllobuField Button 'Appliquer' 433 540 175 35
    $Confirm.Enabled = -not $MissingPython
    $Confirm.DialogResult = 'OK'
    return @{ Form=$Form; Apply=$Confirm; Model=$Choice; Download=$Pull; Sound=$Sound; Address=$Origin; Name=$Name; Start=$Start }
}

function Invoke-OllobuSetup {
    $Machine = Get-OllobuHardware
    Write-Host (Get-OllobuSummary $Machine)
    if ($Machine.Installed) {
        Assert-OllobuV16
        Invoke-OllobuControl 'idle'
    }
    $UI = New-OllobuWizard $Machine
    try {
        if ($UI.Form.ShowDialog() -ne 'OK') { return }
        $Pick = [string]$UI.Model.SelectedItem
        $Address = $UI.Address.Text.Trim()
        $Nick = $UI.Name.Text.Trim()
        $StartNow = $UI.Start.Checked
        $Download = $UI.Download.Checked
        $Sound = $UI.Sound.SelectedIndex
    } finally { $UI.Form.Dispose() }
    if ($Address -and -not (Test-OllobuAddress $Address $Nick)) {
        throw 'Utilisez l''origine HTTPS sans chemin ni clé et un nom court sans espaces.'
    }
    if ($StartNow -and -not ($Machine.Linked -or $Address)) {
        throw 'Renseignez le serveur pour associer le PC avant le démarrage.'
    }
    if (-not $Machine.Installed) { Install-OllobuRuntime }
    if ($Download) { Invoke-OllobuAction 'Model' -SelectedModel $Pick }
    $Allow = 'off'
    if ($Sound -eq 1) { Invoke-OllobuAction 'AudioCPU'; $Allow = 'on' }
    if ($Sound -eq 2) { Invoke-OllobuAction 'AudioCUDA'; $Allow = 'on' }
    Invoke-OllobuAction 'Configure' -SelectedModel $Pick -SelectedAudio $Allow
    if ($Address) { Invoke-OllobuAction 'Pair' -Origin $Address -Label $Nick }
    Write-Host 'Réglages enregistrés. Pour la suite, ouvrez scripts\windows\agent\Ollobu.cmd.'
    if ($StartNow) { Invoke-OllobuAction 'Run' }
}
