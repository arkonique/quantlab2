#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$Quiet,
    [switch]$NoLaunch,
    [switch]$NoShortcuts,
    [switch]$SkipSolver,
    [switch]$InstallIBKR,
    [switch]$SkipIBKR,
    [string]$InstallRoot,
    [string]$StateDirectory,
    [string]$ApiConfig,
    [string]$Archive,
    [string]$Python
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
    [ValidateSet('install','disabled','keep')][string]$IBKRMode = 'keep') {
    $arguments = @($Helper, '--archive', $ReleaseArchive, '--install-root', $Destination, '--state-directory', $DataDirectory)
    if ($ConfigFile) { $arguments += @('--api-config', [System.IO.Path]::GetFullPath($ConfigFile)) }
    if (-not $InstallSolver) { $arguments += '--skip-solver' }
    if ($NoLaunch) { $arguments += '--no-launch' }
    if ($NoShortcuts) { $arguments += '--no-shortcuts' }
    $arguments += @('--ibkr', $IBKRMode)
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

try {
    if ($InstallIBKR -and $SkipIBKR) { throw 'Choose either -InstallIBKR or -SkipIBKR, not both.' }
    $ibkrMode = if ($InstallIBKR) { 'install' } elseif ($SkipIBKR) { 'disabled' } else { 'keep' }
    if (-not $env:LOCALAPPDATA -and (-not $InstallRoot -or -not $StateDirectory)) { throw 'The current Windows user has no local application-data directory.' }
    if (-not $InstallRoot) { $InstallRoot = Join-Path $env:LOCALAPPDATA 'QuantLab2' }
    if (-not $StateDirectory) { $StateDirectory = Join-Path $env:LOCALAPPDATA 'QuantLab2\state' }
    if (-not $Quiet -and -not $ApiConfig -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'QuantLab2.api-config.json') -PathType Leaf)) {
        $ApiConfig = Join-Path $PSScriptRoot 'QuantLab2.api-config.json'
    }
    $releaseArchive = Find-InstallerArchive
    $helperPath = Find-InstallerHelper
    if ($Quiet) {
        $pythonPath = Find-InstallerPython
        $run = Invoke-InstallerHelper $pythonPath $helperPath $releaseArchive ([System.IO.Path]::GetFullPath($InstallRoot)) ([System.IO.Path]::GetFullPath($StateDirectory)) $ApiConfig (-not $SkipSolver) { param($line) [Console]::Error.WriteLine($line) } -IBKRMode $ibkrMode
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
    $form.Text = 'QuantLab2 Setup'
    $form.ClientSize = [System.Drawing.Size]::new(660, 680)
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#faf8f3')
    $form.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#201c17')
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
    $title.ForeColor = [System.Drawing.ColorTranslator]::FromHtml('#a53c00')
    [void](Add-InstallerLabel ([System.IO.Path]::GetFileName($releaseArchive)) 63)
    $locationField = Add-InstallerPath 'Install location' 91 $InstallRoot
    $stateField = Add-InstallerPath 'Local data and encrypted keys' 158 $StateDirectory
    $configField = Add-InstallerPath 'API config JSON (optional; its .env is read beside the config)' 225 $ApiConfig
    $locationField.Browse.Add_Click({ Select-InstallerFolder $locationField.Input })
    $stateField.Browse.Add_Click({ Select-InstallerFolder $stateField.Input })
    $configField.Browse.Add_Click({
        $picker = [System.Windows.Forms.OpenFileDialog]::new()
        try {
            $picker.Title = 'Import API config'; $picker.Filter = 'QuantLab2 API config (*.json)|*.json'; $picker.CheckFileExists = $true
            if ($picker.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) { $configField.Input.Text = $picker.FileName }
        } finally { $picker.Dispose() }
    })
    $solver = [System.Windows.Forms.CheckBox]::new()
    $solver.Text = 'Install numerical solver dependencies'; $solver.AutoSize = $true
    $solver.Location = [System.Drawing.Point]::new(24, 293); $solver.Checked = -not $SkipSolver
    $form.Controls.Add($solver)
    $ibkr = [System.Windows.Forms.CheckBox]::new()
    $ibkr.Text = "Use IBKR: install Gateway + private Java and start with QuantLab2.`nLocal HTTPS uses a private certificate; browser verification stays manual."
    $ibkr.Location = [System.Drawing.Point]::new(24, 324); $ibkr.Size = [System.Drawing.Size]::new(612, 42)
    $ibkr.Checked = [bool]$InstallIBKR
    $ibkrKeep = [System.Windows.Forms.CheckBox]::new()
    $ibkrKeep.Text = 'Keep existing IBKR choice'; $ibkrKeep.AutoSize = $true
    $ibkrKeep.Location = [System.Drawing.Point]::new(24, 416); $ibkrKeep.Visible = $false
    $ibkrHelp = Add-InstallerLabel "Personal read-only research/storage/display; no orders. Login/MFA stay manual.`nNo certificate-store or registry changes. Leave unchecked to keep IBKR off." 372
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
    $progressLabel = Add-InstallerLabel 'Ready to install. Provider setup opens on first launch.' 455
    $progressBar = [System.Windows.Forms.ProgressBar]::new()
    $progressBar.Location = [System.Drawing.Point]::new(24, 479); $progressBar.Size = [System.Drawing.Size]::new(612, 5); $progressBar.Style = 'Continuous'
    $log = [System.Windows.Forms.TextBox]::new()
    $log.Location = [System.Drawing.Point]::new(24, 498); $log.Size = [System.Drawing.Size]::new(612, 112)
    $log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
    $log.Font = [System.Drawing.Font]::new('Consolas', 9); $log.BackColor = $form.BackColor
    $install = [System.Windows.Forms.Button]::new()
    $install.Text = 'Install'; $install.Location = [System.Drawing.Point]::new(524, 630); $install.Size = [System.Drawing.Size]::new(112, 31)
    $install.BackColor = [System.Drawing.ColorTranslator]::FromHtml('#ee702a'); $install.ForeColor = [System.Drawing.Color]::Black
    $install.FlatStyle = 'Flat'; $install.FlatAppearance.BorderSize = 0; $install.UseVisualStyleBackColor = $false
    $close = [System.Windows.Forms.Button]::new()
    $close.Text = 'Cancel'; $close.Location = [System.Drawing.Point]::new(404, 630); $close.Size = [System.Drawing.Size]::new(112, 31)
    $form.Controls.AddRange(@($progressBar, $log, $install, $close)); $form.AcceptButton = $install; $form.CancelButton = $close
    $script:QuantLabInstallBusy = $false; $script:QuantLabInstallExitCode = 0
    $close.Add_Click({ if (-not $script:QuantLabInstallBusy) { $form.Close() } })
    $form.Add_FormClosing({ param($sender, $eventArgs) if ($script:QuantLabInstallBusy) { $eventArgs.Cancel = $true } })
    $install.Add_Click({
        if ($script:QuantLabInstallBusy) { return }
        try {
            if (-not $locationField.Input.Text.Trim() -or -not $stateField.Input.Text.Trim()) { throw 'Choose an install folder and a local data folder.' }
            $script:QuantLabInstallBusy = $true
            foreach ($control in @($locationField.Input, $locationField.Browse, $stateField.Input, $stateField.Browse, $configField.Input, $configField.Browse, $solver, $ibkr, $ibkrKeep, $install, $close)) { $control.Enabled = $false }
            $progressBar.Style = 'Marquee'; $progressBar.MarqueeAnimationSpeed = 25; $progressLabel.Text = 'Checking Python...'; $log.Clear()
            [System.Windows.Forms.Application]::DoEvents()
            $pythonPath = Find-InstallerPython
            $progressLabel.Text = 'Installing QuantLab2...'
            $selectedIBKRMode = if ($ibkrKeep.Checked) { 'keep' } elseif ($ibkr.Checked) { 'install' } else { 'disabled' }
            $run = Invoke-InstallerHelper $pythonPath $helperPath $releaseArchive ([System.IO.Path]::GetFullPath($locationField.Input.Text.Trim())) ([System.IO.Path]::GetFullPath($stateField.Input.Text.Trim())) $configField.Input.Text.Trim() $solver.Checked { param($line) $log.AppendText($line + [Environment]::NewLine) } $true -IBKRMode $selectedIBKRMode
            $result = Get-InstallerResult $run
            $progressLabel.Text = 'Installed. QuantLab2 is ready.'
            $log.AppendText('Installed: ' + $result.installed_dir + [Environment]::NewLine)
            $close.Text = 'Close'; $script:QuantLabInstallExitCode = 0
        } catch {
            $script:QuantLabInstallExitCode = 1; $progressLabel.Text = 'Setup needs attention.'
            $log.AppendText($_.Exception.Message + [Environment]::NewLine)
            foreach ($control in @($locationField.Input, $locationField.Browse, $stateField.Input, $stateField.Browse, $configField.Input, $configField.Browse, $solver, $ibkrKeep, $install)) { $control.Enabled = $true }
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
