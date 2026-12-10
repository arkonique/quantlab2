#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$Quiet,
    [switch]$NoLaunch,
    [switch]$NoShortcuts,
    [switch]$NoStartMenu,
    [switch]$NoDesktopShortcut,
    [switch]$SkipSolver,
    [switch]$InstallIBKR,
    [switch]$SkipIBKR,
    [string]$InstallRoot,
    [string]$StateDirectory,
    [string]$ApiConfig,
    [string]$Archive,
    [string]$Python,
    [int]$CpuThreads = 0,
    [int]$MaxMemoryMB = 0,
    [ValidateSet('auto','gpu','cpu_only')][string]$GpuMode = 'auto',
    [int]$GpuDevice = -1,
    [switch]$InstallCython,
    [switch]$ListenerAutostart,
    [switch]$NoListenerAutostart
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function ConvertTo-ProcessArgument([string]$Value) {
    # Windows argv quoting, including quotes and trailing backslashes.
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    $result = [System.Text.StringBuilder]::new()
    [void]$result.Append('"')
    $slashes = 0
    foreach ($character in $Value.ToCharArray()) {
        if ($character -eq '\') { $slashes++; continue }
        if ($character -eq '"') {
            [void]$result.Append(('\' * ($slashes * 2 + 1)))
            [void]$result.Append('"')
        } else {
            [void]$result.Append(('\' * $slashes))
            [void]$result.Append($character)
        }
        $slashes = 0
    }
    [void]$result.Append(('\' * ($slashes * 2)))
    [void]$result.Append('"')
    return $result.ToString()
}

function New-InstallerProcess([string]$Executable, [string[]]$Arguments) {
    $info = [System.Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Executable
    $info.Arguments = [string]::Join(' ', @($Arguments | ForEach-Object { ConvertTo-ProcessArgument $_ }))
    $info.WorkingDirectory = $PSScriptRoot
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $info.StandardErrorEncoding = [System.Text.UTF8Encoding]::new($false)
    $info.EnvironmentVariables['PYTHONUTF8'] = '1'
    $info.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $info
    return $process
}

function Find-InstallerArchive {
    if ($Archive) {
        $candidate = [System.IO.Path]::GetFullPath($Archive)
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { throw 'The selected release archive does not exist.' }
        return $candidate
    }
    foreach ($directory in @($PSScriptRoot, (Join-Path $PSScriptRoot 'releases'))) {
        if (-not (Test-Path -LiteralPath $directory -PathType Container)) { continue }
        $candidates = @(Get-ChildItem -LiteralPath $directory -Filter 'QuantLab2-*-windows-x64.zip' -File | ForEach-Object {
            if ($_.Name -match '^QuantLab2-(\d+\.\d+\.\d+(?:\.\d+)?)-windows-x64\.zip$') {
                [pscustomobject]@{ Version = [version]$Matches[1]; File = $_.FullName }
            }
        } | Sort-Object Version -Descending)
        if ($candidates.Count) { return $candidates[0].File }
    }
    throw 'Place a QuantLab2 Windows release ZIP beside this installer, or supply -Archive.'
}

function Find-InstallerHelper {
    foreach ($candidate in @((Join-Path $PSScriptRoot 'scripts\install_user.py'), (Join-Path $PSScriptRoot 'install_user.py'))) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    throw 'The installer helper is missing. Download the complete QuantLab2 installer.'
}

function Find-InstallerPython {
    $candidates = [System.Collections.Generic.List[object]]::new()
    if ($Python) {
        $command = Get-Command -Name $Python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $command) { throw 'The selected Python executable could not be found.' }
        $prefix = @()
        if ([System.IO.Path]::GetFileNameWithoutExtension($command.Path) -eq 'py') { $prefix = @('-3') }
        $candidates.Add([pscustomobject]@{ Path = $command.Path; Prefix = $prefix })
    } else {
        foreach ($name in @('py.exe', 'python.exe', 'python3.exe')) {
            $command = Get-Command -Name $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($command) {
                $prefix = @()
                if ($name -eq 'py.exe') { $prefix = @('-3') }
                $candidates.Add([pscustomobject]@{ Path = $command.Path; Prefix = $prefix })
            }
        }
    }
    $probe = 'import json,sys;print(json.dumps({"executable":sys.executable}));sys.exit(0 if sys.version_info >= (3,12) else 1)'
    foreach ($candidate in $candidates) {
        $process = New-InstallerProcess $candidate.Path (@($candidate.Prefix) + @('-c', $probe))
        try {
            [void]$process.Start()
            $stdout = $process.StandardOutput.ReadToEndAsync()
            $stderr = $process.StandardError.ReadToEndAsync()
            if (-not $process.WaitForExit(10000)) { $process.Kill(); $process.WaitForExit(); continue }
            $output = $stdout.GetAwaiter().GetResult()
            [void]$stderr.GetAwaiter().GetResult()
            if ($process.ExitCode -eq 0) {
                $resolved = $output | ConvertFrom-Json
                if ($resolved.executable -and (Test-Path -LiteralPath $resolved.executable -PathType Leaf)) { return [string]$resolved.executable }
            }
        } catch {
            # Try the next local interpreter. Probes do not modify Python or PATH.
        } finally { $process.Dispose() }
    }
    throw 'Python 3.12 or later is required. Install it from python.org, then run setup again, or supply -Python with its executable path.'
}

function Invoke-InstallerHelper([string]$Executable, [string]$Helper, [string]$ReleaseArchive,
    [string]$Destination, [string]$DataDirectory, [string]$ConfigFile, [bool]$InstallSolver,
    [scriptblock]$Progress, [bool]$PumpMessages = $false,
    [ValidateSet('install','disabled','keep')][string]$IBKRMode = 'keep',
    [int]$Threads = 0, [int]$MemoryMB = 0, [string]$SelectedGpuMode = 'auto',
    [int]$SelectedGpuDevice = -1, [string]$SelectedGpuName = 'Auto', [bool]$WithCython = $false,
    [bool]$AddStartMenu = $true, [bool]$AddDesktopShortcut = $true,
    [ValidateSet('enable','disable','keep')][string]$ListenerStartupMode = 'keep') {
    $arguments = @($Helper, '--archive', $ReleaseArchive, '--install-root', $Destination, '--state-directory', $DataDirectory)
    if ($ConfigFile) { $arguments += @('--api-config', [System.IO.Path]::GetFullPath($ConfigFile)) }
    if (-not $InstallSolver) { $arguments += '--skip-solver' }
    if ($WithCython) { $arguments += '--install-cython' }
    if ($NoLaunch) { $arguments += '--no-launch' }
    if ($NoShortcuts -or (-not $AddStartMenu -and -not $AddDesktopShortcut)) { $arguments += '--no-shortcuts' }
    else {
        if (-not $AddStartMenu) { $arguments += '--no-start-menu' }
        if (-not $AddDesktopShortcut) { $arguments += '--no-desktop-shortcut' }
    }
    $arguments += @('--ibkr', $IBKRMode, '--listener-autostart', $ListenerStartupMode)
    if ($Threads -gt 0) { $arguments += @('--cpu-threads', [string]$Threads) }
    if ($MemoryMB -ge 256) { $arguments += @('--max-memory-mb', [string]$MemoryMB) }
    if ($SelectedGpuMode) { $arguments += @('--gpu-mode', $SelectedGpuMode) }
    $arguments += @('--gpu-device', [string]$SelectedGpuDevice)
    if ($SelectedGpuName) { $arguments += @('--gpu-name', $SelectedGpuName) }
    $process = New-InstallerProcess $Executable $arguments
    try {
        [void]$process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $lineTask = $process.StandardError.ReadLineAsync()
        $errorsEnded = $false
        while (-not $process.HasExited -or -not $errorsEnded) {
            if (-not $errorsEnded -and $lineTask.IsCompleted) {
                $line = $lineTask.GetAwaiter().GetResult()
                if ($null -eq $line) { $errorsEnded = $true }
                else { if ($Progress) { & $Progress $line }; $lineTask = $process.StandardError.ReadLineAsync() }
            }
            if ($PumpMessages) { [System.Windows.Forms.Application]::DoEvents() }
            [System.Threading.Thread]::Sleep(60)
        }
        $process.WaitForExit()
        return [pscustomobject]@{ ExitCode = $process.ExitCode; Output = $stdout.GetAwaiter().GetResult() }
    } finally { $process.Dispose() }
}

function Get-InstallerIBKRChoice([string]$Executable, [string]$Helper, [string]$DataDirectory) {
    if (-not (Test-Path -LiteralPath $DataDirectory)) {
        return [pscustomobject]@{ existing = $false; enabled = $false; readable = $true }
    }
    $code = 'import json,runpy,sys;print(json.dumps(runpy.run_path(sys.argv[1])["ibkr_choice"](sys.argv[2])))'
    $process = New-InstallerProcess $Executable @('-I', '-c', $code, $Helper, $DataDirectory)
    try {
        [void]$process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(10000)) { $process.Kill(); $process.WaitForExit(); throw 'Choice read timed out' }
        $output = $stdout.GetAwaiter().GetResult()
        [void]$stderr.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) { throw 'Choice read failed' }
        $choice = $output | ConvertFrom-Json
        foreach ($name in @('existing','enabled','readable')) {
            if ($choice.$name -isnot [bool]) { throw 'Invalid choice report' }
        }
        return $choice
    } catch {
        return [pscustomobject]@{ existing = $true; enabled = $false; readable = $false }
    } finally { $process.Dispose() }
}

function Get-InstallerResult($Run) {
    try { $result = $Run.Output | ConvertFrom-Json }
    catch { throw 'The installer did not return a valid completion report. Review the setup progress and retry.' }
    if ($null -eq $result -or $result -is [array] -or $result -is [string]) { throw 'The installer did not return a valid completion report. Review the setup progress and retry.' }
    if ($Run.ExitCode -ne 0 -or ($result.PSObject.Properties.Name -contains 'ok' -and $result.ok -eq $false)) {
        if ($result.PSObject.Properties.Name -contains 'error' -and $result.error) { throw [string]$result.error }
        throw 'Installation failed. Review the setup progress and retry.'
    }
    return $result
}

function Get-InstallerStateDirectory([string]$Root) {
    $preference = Join-Path $Root 'quantlab-user-paths.json'
    $settings = $null
    $schema = 'quantlab2.user-paths.v1'
    if (Test-Path -LiteralPath $preference) { $settings = $preference }
    else {
        $apps = Join-Path $Root 'app'
        if (Test-Path -LiteralPath $apps -PathType Container) {
            $versions = @(Get-ChildItem -LiteralPath $apps -Directory | Where-Object { $_.Name -match '^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9][A-Za-z0-9.-]*)?$' } | Sort-Object { [version](($_.Name -split '[-+]')[0]) } -Descending)
            foreach ($version in $versions) {
                $candidate = Join-Path $version.FullName 'quantlab-installed.json'
                if (Test-Path -LiteralPath $candidate) { $settings = $candidate; $schema = 'quantlab2.installed.v1'; break }
            }
        }
    }
    if ($settings) {
        try {
            $file = Get-Item -LiteralPath $settings
            if ($file.PSIsContainer -or $file.Length -gt 16384 -or ($file.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) { throw 'Invalid settings file' }
            $document = Get-Content -LiteralPath $settings -Raw -Encoding UTF8 | ConvertFrom-Json
            $selected = $document.state_directory
            if ($document.schema -ne $schema -or $selected -isnot [string] -or -not $selected -or $selected -match '[\x00-\x1f]' -or -not [System.IO.Path]::IsPathRooted($selected)) { throw 'Invalid settings path' }
            return [System.IO.Path]::GetFullPath($selected)
        } catch { throw 'Saved user-folder settings are invalid. Choose the user-content folder with -StateDirectory.' }
    }
    return Join-Path $env:LOCALAPPDATA 'QuantLab2\state'
}

try {
    if ($InstallIBKR -and $SkipIBKR) { throw 'Choose either -InstallIBKR or -SkipIBKR, not both.' }
    if ($ListenerAutostart -and $NoListenerAutostart) { throw 'Choose either -ListenerAutostart or -NoListenerAutostart, not both.' }
    $ibkrMode = if ($InstallIBKR) { 'install' } elseif ($SkipIBKR) { 'disabled' } else { 'keep' }
    $listenerStartupMode = if ($ListenerAutostart) { 'enable' } elseif ($NoListenerAutostart) { 'disable' } else { 'keep' }
    if (-not $env:LOCALAPPDATA -and (-not $InstallRoot -or -not $StateDirectory)) { throw 'The current Windows user has no local application-data directory.' }
    if (-not $InstallRoot) { $InstallRoot = Join-Path $env:LOCALAPPDATA 'QuantLab2' }
    if (-not $StateDirectory) { $StateDirectory = Get-InstallerStateDirectory $InstallRoot }
    if (-not $Quiet -and -not $ApiConfig -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'QuantLab2.api-config.json') -PathType Leaf)) {
        $ApiConfig = Join-Path $PSScriptRoot 'QuantLab2.api-config.json'
    }
    $releaseArchive = Find-InstallerArchive
    $helperPath = Find-InstallerHelper
    if ($Quiet) {
        $pythonPath = Find-InstallerPython
        $run = Invoke-InstallerHelper $pythonPath $helperPath $releaseArchive ([System.IO.Path]::GetFullPath($InstallRoot)) ([System.IO.Path]::GetFullPath($StateDirectory)) $ApiConfig (-not $SkipSolver) { param($line) [Console]::Error.WriteLine($line) } -IBKRMode $ibkrMode -Threads $CpuThreads -MemoryMB $MaxMemoryMB -SelectedGpuMode $GpuMode -SelectedGpuDevice $GpuDevice -WithCython ([bool]$InstallCython) -AddStartMenu (-not $NoStartMenu -and -not $NoShortcuts) -AddDesktopShortcut (-not $NoDesktopShortcut -and -not $NoShortcuts) -ListenerStartupMode $listenerStartupMode
        [Console]::Out.WriteLine($run.Output.TrimEnd())
        exit $run.ExitCode
    }

    if ([System.Threading.Thread]::CurrentThread.GetApartmentState() -ne [System.Threading.ApartmentState]::STA) {
        $shell = Join-Path $PSHOME 'powershell.exe'
        if (-not (Test-Path -LiteralPath $shell)) { $shell = Join-Path $PSHOME 'pwsh.exe' }
        $arguments = @('-NoProfile', '-STA', '-File', $PSCommandPath, '-InstallRoot', $InstallRoot, '-StateDirectory', $StateDirectory, '-Archive', $releaseArchive)
        if ($ApiConfig) { $arguments += @('-ApiConfig', $ApiConfig) }
        if ($Python) { $arguments += @('-Python', $Python) }
        if ($NoLaunch) { $arguments += '-NoLaunch' }
        if ($NoShortcuts) { $arguments += '-NoShortcuts' }
        if ($SkipSolver) { $arguments += '-SkipSolver' }
        if ($InstallIBKR) { $arguments += '-InstallIBKR' }
        if ($SkipIBKR) { $arguments += '-SkipIBKR' }
        if ($ListenerAutostart) { $arguments += '-ListenerAutostart' }
        if ($NoListenerAutostart) { $arguments += '-NoListenerAutostart' }
        $info = [System.Diagnostics.ProcessStartInfo]::new()
        $info.FileName = $shell
        $info.Arguments = [string]::Join(' ', @($arguments | ForEach-Object { ConvertTo-ProcessArgument $_ }))
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $child = [System.Diagnostics.Process]::Start($info)
        try { $child.WaitForExit(); exit $child.ExitCode } finally { $child.Dispose() }
    }

    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()
    $form = [System.Windows.Forms.Form]::new()
    $form.Text = 'QuantLab2 Desktop Setup'
    $form.ClientSize = [System.Drawing.Size]::new(700, 990)
    $icoFile = Join-Path $PSScriptRoot 'desktop\quantlab2.ico'
    if (Test-Path -LiteralPath $icoFile -PathType Leaf) { try { $form.Icon = [System.Drawing.Icon]::new($icoFile) } catch {} }
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#111626')
    $form.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#eef2ff')
    $form.Font = [System.Drawing.Font]::new('Segoe UI', 9)

    function Add-InstallerLabel([string]$Text, [int]$Top) {
        $label = [System.Windows.Forms.Label]::new()
        $label.Text = $Text; $label.AutoSize = $true; $label.Location = [System.Drawing.Point]::new(24, $Top)
        $form.Controls.Add($label)
        return $label
    }
    function Add-InstallerPath([string]$Text, [int]$Top, [string]$Value) {
        [void](Add-InstallerLabel $Text $Top)
        $input = [System.Windows.Forms.TextBox]::new()
        $input.Location = [System.Drawing.Point]::new(24, ($Top + 23)); $input.Size = [System.Drawing.Size]::new(514, 26); $input.Text = $Value
        $browse = [System.Windows.Forms.Button]::new()
        $browse.Text = 'Browse...'; $browse.Location = [System.Drawing.Point]::new(547, ($Top + 21)); $browse.Size = [System.Drawing.Size]::new(89, 28)
        $form.Controls.AddRange(@($input, $browse))
        return [pscustomobject]@{ Input = $input; Browse = $browse }
    }
    function Select-InstallerFolder($InputControl) {
        $picker = [System.Windows.Forms.FolderBrowserDialog]::new()
        try {
            $picker.Description = 'Choose a QuantLab2 folder'
            if (Test-Path -LiteralPath $InputControl.Text -PathType Container) { $picker.SelectedPath = $InputControl.Text }
            if ($picker.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) { $InputControl.Text = $picker.SelectedPath }
        } finally { $picker.Dispose() }
    }

    $title = Add-InstallerLabel 'QuantLab2' 17
    $title.Font = [System.Drawing.Font]::new('Georgia', 23)
    $title.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#6ee7f9')
    [void](Add-InstallerLabel ([System.IO.Path]::GetFileName($releaseArchive)) 63)
    $locationField = Add-InstallerPath 'Install location' 91 $InstallRoot
    $stateField = Add-InstallerPath 'User data folder (saves, cache, custom nodes, workflows, listeners, .env)' 154 $StateDirectory
    $stateHelp = Add-InstallerLabel 'Defaults to Windows AppData. Updates keep this folder; existing files stay put.' 208
    $stateHelp.Font = [System.Drawing.Font]::new('Segoe UI', 8)
    $configField = Add-InstallerPath 'API config JSON (optional; copied privately into your user data folder)' 232 $ApiConfig

    # Hardware detection for C++20 / OpenMP / DirectCompute GPU compute budget
    $detectedCores = [Math]::Max(1, [Environment]::ProcessorCount)
    $detectedRamMB = 8192
    try {
        $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cs -and $cs.TotalPhysicalMemory) { $detectedRamMB = [Math]::Max(1024, [int]($cs.TotalPhysicalMemory / 1MB)) }
    } catch {}
    $detectedGpus = @()
    try {
        $detectedGpus = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name } | ForEach-Object { [string]$_.Name })
    } catch {}
    $defaultThreadsVal = if ($CpuThreads -gt 0) { [Math]::Min($CpuThreads, $detectedCores) } elseif ($detectedCores -gt 4) { $detectedCores - 1 } else { $detectedCores }
    $defaultMemVal = if ($MaxMemoryMB -ge 512) { [Math]::Min($MaxMemoryMB, $detectedRamMB) } else { [Math]::Max(1024, [int]($detectedRamMB * 0.65)) }

    $hwGroup = [System.Windows.Forms.GroupBox]::new()
    $hwGroup.Text = "Compute Engine Budget ($detectedCores logical cores · $([Math]::Round($detectedRamMB / 1024, 1)) GB RAM)"
    $hwGroup.Location = [System.Drawing.Point]::new(24, 292)
    $hwGroup.Size = [System.Drawing.Size]::new(630, 118)
    $hwGroup.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#c4b5fd')
    $form.Controls.Add($hwGroup)

    $lblThreads = [System.Windows.Forms.Label]::new(); $lblThreads.Text = 'Max CPU Threads'; $lblThreads.AutoSize = $true; $lblThreads.Location = [System.Drawing.Point]::new(14, 28)
    $numThreads = [System.Windows.Forms.NumericUpDown]::new(); $numThreads.Location = [System.Drawing.Point]::new(14, 48); $numThreads.Size = [System.Drawing.Size]::new(120, 25); $numThreads.Minimum = 1; $numThreads.Maximum = [Math]::Max($detectedCores, 1); $numThreads.Value = $defaultThreadsVal
    $lblMem = [System.Windows.Forms.Label]::new(); $lblMem.Text = 'Max Memory (MB)'; $lblMem.AutoSize = $true; $lblMem.Location = [System.Drawing.Point]::new(152, 28)
    $numMem = [System.Windows.Forms.NumericUpDown]::new(); $numMem.Location = [System.Drawing.Point]::new(152, 48); $numMem.Size = [System.Drawing.Size]::new(140, 25); $numMem.Minimum = 512; $numMem.Maximum = [Math]::Max($detectedRamMB, 1024); $numMem.Increment = 512; $numMem.Value = $defaultMemVal
    $lblGpu = [System.Windows.Forms.Label]::new(); $lblGpu.Text = 'GPU Acceleration (DirectCompute)'; $lblGpu.AutoSize = $true; $lblGpu.Location = [System.Drawing.Point]::new(310, 28)
    $cmbGpu = [System.Windows.Forms.ComboBox]::new(); $cmbGpu.Location = [System.Drawing.Point]::new(310, 48); $cmbGpu.Size = [System.Drawing.Size]::new(304, 25); $cmbGpu.DropDownStyle = 'DropDownList'
    [void]$cmbGpu.Items.Add('Auto (Best DirectCompute GPU)')
    for ($gi = 0; $gi -lt $detectedGpus.Count; $gi++) { [void]$cmbGpu.Items.Add("GPU ${gi}: $($detectedGpus[$gi])") }
    [void]$cmbGpu.Items.Add('CPU Only (Disable GPU)')
    if ($GpuMode -eq 'cpu_only') { $cmbGpu.SelectedIndex = $cmbGpu.Items.Count - 1 }
    elseif ($GpuDevice -ge 0 -and ($GpuDevice + 1) -lt ($cmbGpu.Items.Count - 1)) { $cmbGpu.SelectedIndex = $GpuDevice + 1 }
    else { $cmbGpu.SelectedIndex = 0 }
    $hwNote = [System.Windows.Forms.Label]::new(); $hwNote.Text = 'Native C++20 Core: Eigen 3.4, Boost.Math, TA-Lib, OpenCV 4.12, LightGBM 4.7, ONNX Runtime (auto-installed).'; $hwNote.AutoSize = $true; $hwNote.Font = [System.Drawing.Font]::new('Segoe UI', 8); $hwNote.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#94a3b8'); $hwNote.Location = [System.Drawing.Point]::new(14, 86)
    $hwGroup.Controls.AddRange(@($lblThreads, $numThreads, $lblMem, $numMem, $lblGpu, $cmbGpu, $hwNote))

    # Prerequisites & Toolchain detection with official download links
    $hasPython = $false
    try { [void](Find-InstallerPython); $hasPython = $true } catch {}
    $hasCpp = $false
    $vsWherePath = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path -LiteralPath $vsWherePath) {
        try {
            $vcInst = & $vsWherePath -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
            if ($vcInst) { $hasCpp = $true }
        } catch {}
    }
    $hasWebView2 = $false
    foreach ($regPath in @(
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
        'HKCU:\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    )) {
        if (Test-Path -LiteralPath $regPath) { $hasWebView2 = $true; break }
    }
    $reqGroup = [System.Windows.Forms.GroupBox]::new()
    $reqGroup.Text = 'Required & Optional Toolchains (click links to download latest versions)'
    $reqGroup.Location = [System.Drawing.Point]::new(24, 418)
    $reqGroup.Size = [System.Drawing.Size]::new(650, 128)
    $reqGroup.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#6ee7f9')
    $form.Controls.Add($reqGroup)

    function Add-ReqLink([string]$LabelText, [bool]$Present, [string]$LinkText, [string]$Url, [int]$Y) {
        $st = [System.Windows.Forms.Label]::new()
        $st.Text = $LabelText + $(if ($Present) { ' [Installed]' } else { ' [Download required]' })
        $st.AutoSize = $true; $st.Location = [System.Drawing.Point]::new(14, $Y)
        $st.ForeColor = [System.Drawing.ColorTranslator]::FromHtml($(if ($Present) { '#6ee7b7' } else { '#fbbf24' }))
        $lk = [System.Windows.Forms.LinkLabel]::new()
        $lk.Text = $LinkText; $lk.AutoSize = $true; $lk.Location = [System.Drawing.Point]::new(340, $Y)
        $lk.LinkColor = [System.Drawing.ColorTranslator]::FromHtml('#7dd3fc')
        $lk.ActiveLinkColor = [System.Drawing.ColorTranslator]::FromHtml('#f472b6')
        $lk.Tag = $Url
        $lk.Add_LinkClicked({ param($s, $e) Start-Process ([string]$s.Tag) })
        $reqGroup.Controls.AddRange(@($st, $lk))
    }
    Add-ReqLink 'Python 3.12+ (Interface & Scripting)' $hasPython 'Download latest Python' 'https://www.python.org/downloads/windows/' 24
    Add-ReqLink 'MSVC C++20 Build Tools (Native Engine & Compiler)' $hasCpp 'Download VS C++ Build Tools' 'https://visualstudio.microsoft.com/visual-cpp-build-tools/' 48
    Add-ReqLink 'Microsoft Edge WebView2 (Desktop Runtime)' $hasWebView2 'Download WebView2 Runtime' 'https://developer.microsoft.com/en-us/microsoft-edge/webview2/' 72

    $cythonBox = [System.Windows.Forms.CheckBox]::new()
    $cythonBox.Text = 'Install Cython (optional: accelerates dynamic Python custom nodes into C++)'
    $cythonBox.AutoSize = $true; $cythonBox.Location = [System.Drawing.Point]::new(14, 98)
    $cythonBox.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#e2e8f0')
    $cythonBox.Checked = [bool]$InstallCython
    $cythonLink = [System.Windows.Forms.LinkLabel]::new()
    $cythonLink.Text = 'cython.org'; $cythonLink.AutoSize = $true; $cythonLink.Location = [System.Drawing.Point]::new(520, 99)
    $cythonLink.LinkColor = [System.Drawing.ColorTranslator]::FromHtml('#c4b5fd')
    $cythonLink.Add_LinkClicked({ Start-Process 'https://cython.org/' })
    $reqGroup.Controls.AddRange(@($cythonBox, $cythonLink))

    $locationField.Browse.Add_Click({ Select-InstallerFolder $locationField.Input })
    $stateField.Browse.Add_Click({ Select-InstallerFolder $stateField.Input })
    $configField.Browse.Add_Click({
        $picker = [System.Windows.Forms.OpenFileDialog]::new()
        try {
            $picker.Title = 'Import API config'; $picker.Filter = 'QuantLab2 API config (*.json)|*.json'; $picker.CheckFileExists = $true
            if ($picker.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) { $configField.Input.Text = $picker.FileName }
        } finally { $picker.Dispose() }
    })
    $startMenuBox = [System.Windows.Forms.CheckBox]::new()
    $startMenuBox.Text = 'Add QuantLab2 to the Start Menu'
    $startMenuBox.AutoSize = $true; $startMenuBox.Location = [System.Drawing.Point]::new(24, 554)
    $startMenuBox.Checked = (-not $NoShortcuts) -and (-not $NoStartMenu)
    $desktopBox = [System.Windows.Forms.CheckBox]::new()
    $desktopBox.Text = 'Create a Desktop shortcut (launches QuantLab2.exe directly)'
    $desktopBox.AutoSize = $true; $desktopBox.Location = [System.Drawing.Point]::new(280, 554)
    $desktopBox.Checked = (-not $NoShortcuts) -and (-not $NoDesktopShortcut)
    $form.Controls.AddRange(@($startMenuBox, $desktopBox))

    $listenerStartupBox = [System.Windows.Forms.CheckBox]::new()
    $listenerStartupBox.Text = 'Start QuantLab2 Listener Engine at Windows sign-in (change anytime in Setup or Listeners)'
    $listenerStartupBox.AutoSize = $true; $listenerStartupBox.Location = [System.Drawing.Point]::new(24, 582)
    $listenerStartupBox.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#6ee7f9')
    $listenerStartupBox.Checked = -not $NoListenerAutostart
    $form.Controls.Add($listenerStartupBox)

    $solver = [System.Windows.Forms.CheckBox]::new()
    $solver.Text = 'Install optional Python interface dependencies'; $solver.AutoSize = $true
    $solver.Location = [System.Drawing.Point]::new(24, 610); $solver.Checked = -not $SkipSolver
    $form.Controls.Add($solver)
    $ibkr = [System.Windows.Forms.CheckBox]::new()
    $ibkr.Text = "Use IBKR: install Gateway + private Java and start with QuantLab2.`nLocal HTTPS uses a private certificate; login stays manual."
    $ibkr.Location = [System.Drawing.Point]::new(24, 638); $ibkr.Size = [System.Drawing.Size]::new(646, 42)
    $ibkr.Checked = [bool]$InstallIBKR
    $ibkrKeep = [System.Windows.Forms.CheckBox]::new()
    $ibkrKeep.Text = 'Keep existing IBKR choice'; $ibkrKeep.AutoSize = $true
    $ibkrKeep.Location = [System.Drawing.Point]::new(24, 722); $ibkrKeep.Visible = $false
    $ibkrHelp = Add-InstallerLabel "Personal read-only research/storage/display; no orders. Login/MFA stay manual.`nNo certificate-store or registry changes. Leave unchecked to keep IBKR off." 682
    $form.Controls.AddRange(@($ibkr, $ibkrKeep))
    $script:QuantLabIBKRChoiceTouched = [bool]($InstallIBKR -or $SkipIBKR)
    $script:QuantLabIBKRReadFor = $null
    function Update-InstallerIBKRChoice {
        if ($script:QuantLabIBKRChoiceTouched) { return }
        $directory = $stateField.Input.Text.Trim()
        if (-not $directory -or $directory -eq $script:QuantLabIBKRReadFor) { return }
        $script:QuantLabIBKRReadFor = $directory
        try {
            if (Test-Path -LiteralPath $directory) {
                $choice = Get-InstallerIBKRChoice (Find-InstallerPython) $helperPath ([System.IO.Path]::GetFullPath($directory))
            } else { $choice = [pscustomobject]@{ existing = $false; enabled = $false; readable = $true } }
            $ibkr.Checked = $choice.enabled
            $ibkrKeep.Visible = $choice.existing
            $ibkrKeep.Checked = $choice.existing
            $ibkr.Enabled = -not $ibkrKeep.Checked
            if ($choice.existing) { $ibkrHelp.Text = "Personal read-only research/storage/display; no orders. Login/MFA stay manual.`nNo certificate-store or registry changes. Uncheck 'Keep existing' to change IBKR." }
            else { $ibkrHelp.Text = "Personal read-only research/storage/display; no orders. Login/MFA stay manual.`nNo certificate-store or registry changes. Leave unchecked to keep IBKR off." }
            if (-not $choice.readable) { $ibkrKeep.Text = 'Keep existing IBKR choice (could not read current setting)' }
            else { $ibkrKeep.Text = 'Keep existing IBKR choice' }
        } catch {
            $ibkrKeep.Visible = $true; $ibkrKeep.Checked = $true; $ibkr.Enabled = $false
            $ibkrKeep.Text = 'Keep existing IBKR choice (could not read current setting)'
        }
    }
    $ibkr.Add_Click({ $script:QuantLabIBKRChoiceTouched = $true })
    $ibkrKeep.Add_Click({ $script:QuantLabIBKRChoiceTouched = $true; $ibkr.Enabled = -not $ibkrKeep.Checked })
    $stateField.Input.Add_Leave({ Update-InstallerIBKRChoice })
    Update-InstallerIBKRChoice
    $progressLabel = Add-InstallerLabel 'Ready to install. Provider setup opens on first launch.' 754
    $progressBar = [System.Windows.Forms.ProgressBar]::new()
    $progressBar.Location = [System.Drawing.Point]::new(24, 776); $progressBar.Size = [System.Drawing.Size]::new(650, 6); $progressBar.Style = 'Continuous'
    $log = [System.Windows.Forms.TextBox]::new()
    $log.Location = [System.Drawing.Point]::new(24, 792); $log.Size = [System.Drawing.Size]::new(650, 128)
    $log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
    $log.Font = [System.Drawing.Font]::new('Consolas', 9); $log.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#0b0f1c'); $log.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#cbd5e1')
    $install = [System.Windows.Forms.Button]::new()
    $install.Text = 'Install'; $install.Location = [System.Drawing.Point]::new(562, 934); $install.Size = [System.Drawing.Size]::new(112, 34)
    $install.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#38bdf8'); $install.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#090d16')
    $install.FlatStyle = 'Flat'; $install.FlatAppearance.BorderSize = 0; $install.UseVisualStyleBackColor = $false
    $close = [System.Windows.Forms.Button]::new()
    $close.Text = 'Cancel'; $close.Location = [System.Drawing.Point]::new(440, 934); $close.Size = [System.Drawing.Size]::new(112, 34)
    $form.Controls.AddRange(@($progressBar, $log, $install, $close)); $form.AcceptButton = $install; $form.CancelButton = $close
    $script:QuantLabInstallBusy = $false; $script:QuantLabInstallExitCode = 0
    $close.Add_Click({ if (-not $script:QuantLabInstallBusy) { $form.Close() } })
    $form.Add_FormClosing({ param($sender, $eventArgs) if ($script:QuantLabInstallBusy) { $eventArgs.Cancel = $true } })
    $install.Add_Click({
        if ($script:QuantLabInstallBusy) { return }
        try {
            if (-not $locationField.Input.Text.Trim() -or -not $stateField.Input.Text.Trim()) { throw 'Choose an install folder and a user data folder.' }
            $script:QuantLabInstallBusy = $true
            foreach ($control in @($locationField.Input, $locationField.Browse, $stateField.Input, $stateField.Browse, $configField.Input, $configField.Browse, $numThreads, $numMem, $cmbGpu, $cythonBox, $startMenuBox, $desktopBox, $listenerStartupBox, $solver, $ibkr, $ibkrKeep, $install, $close)) { $control.Enabled = $false }
            $progressBar.Style = 'Marquee'; $progressBar.MarqueeAnimationSpeed = 25; $progressLabel.Text = 'Checking Python...'; $log.Clear()
            [System.Windows.Forms.Application]::DoEvents()
            $pythonPath = Find-InstallerPython
            $progressLabel.Text = 'Installing QuantLab2 Desktop...'
            $selectedIBKRMode = if ($ibkrKeep.Checked) { 'keep' } elseif ($ibkr.Checked) { 'install' } else { 'disabled' }
            $selectedListenerStartup = if ($listenerStartupBox.Checked) { 'enable' } else { 'disable' }
            $selGpuIdx = -1; $selGpuMode = 'auto'; $selGpuName = 'Auto'
            if ($cmbGpu.SelectedIndex -eq ($cmbGpu.Items.Count - 1)) { $selGpuMode = 'cpu_only'; $selGpuName = 'CPU Only' }
            elseif ($cmbGpu.SelectedIndex -gt 0) { $selGpuMode = 'gpu'; $selGpuIdx = $cmbGpu.SelectedIndex - 1; $selGpuName = $detectedGpus[$selGpuIdx] }
            $run = Invoke-InstallerHelper $pythonPath $helperPath $releaseArchive ([System.IO.Path]::GetFullPath($locationField.Input.Text.Trim())) ([System.IO.Path]::GetFullPath($stateField.Input.Text.Trim())) $configField.Input.Text.Trim() $solver.Checked { param($line) $log.AppendText($line + [Environment]::NewLine) } $true -IBKRMode $selectedIBKRMode -Threads ([int]$numThreads.Value) -MemoryMB ([int]$numMem.Value) -SelectedGpuMode $selGpuMode -SelectedGpuDevice $selGpuIdx -SelectedGpuName $selGpuName -WithCython $cythonBox.Checked -AddStartMenu $startMenuBox.Checked -AddDesktopShortcut $desktopBox.Checked -ListenerStartupMode $selectedListenerStartup
            $result = Get-InstallerResult $run
            $progressLabel.Text = 'Installed. QuantLab2 Desktop is ready.'
            $log.AppendText('Installed: ' + $result.installed_dir + [Environment]::NewLine)
            $log.AppendText('User data: ' + $result.state_directory + [Environment]::NewLine)
            $close.Text = 'Close'; $script:QuantLabInstallExitCode = 0
        } catch {
            $script:QuantLabInstallExitCode = 1; $progressLabel.Text = 'Setup needs attention.'
            $log.AppendText($_.Exception.Message + [Environment]::NewLine)
            foreach ($control in @($locationField.Input, $locationField.Browse, $stateField.Input, $stateField.Browse, $configField.Input, $configField.Browse, $numThreads, $numMem, $cmbGpu, $cythonBox, $startMenuBox, $desktopBox, $listenerStartupBox, $solver, $ibkrKeep, $install)) { $control.Enabled = $true }
            $ibkr.Enabled = -not $ibkrKeep.Checked
        } finally {
            $script:QuantLabInstallBusy = $false; $close.Enabled = $true; $progressBar.Style = 'Continuous'; $progressBar.Value = 0
        }
    })
    [void]$form.ShowDialog()
    $form.Dispose()
    exit $script:QuantLabInstallExitCode
} catch {
    $message = 'QuantLab2 setup: ' + $_.Exception.Message
    [Console]::Error.WriteLine($message)
    if ($Quiet) {
        [Console]::Out.WriteLine((@{ ok = $false; error = $message } | ConvertTo-Json -Compress))
    } else {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show($message, 'QuantLab2 Setup', 'OK', 'Error')
    }
    exit 1
}
