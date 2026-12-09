param([switch]$Terminal, [string]$HomeDirectory)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath 'build\quantlab-core.exe')) {
        & "$PSScriptRoot\scripts\build-core.ps1"
    }
    if (-not $HomeDirectory) {
        $HomeDirectory = & python -c 'from quantlab.user_paths import resolve_home; print(resolve_home())'
        if ($LASTEXITCODE -ne 0 -or -not $HomeDirectory) { throw 'The user folder could not be resolved. Pass -HomeDirectory explicitly.' }
    }
    $HomeDirectory = [System.IO.Path]::GetFullPath($HomeDirectory)
    $stateArguments = @('--home', $HomeDirectory)
    if ($Terminal) {
        & python -m quantlab @stateArguments shell
    } else {
        if (-not (Test-Path -LiteralPath "$PSScriptRoot\build\QuantLab2.exe")) {
            & "$PSScriptRoot\scripts\build-desktop.ps1"
        }
        $pythonExe = (Get-Command python -CommandType Application | Select-Object -First 1).Source
        if (-not $pythonExe) { throw 'Python executable not found on PATH.' }
        $desktopArguments = @('--app-root', $PSScriptRoot, '--python', $pythonExe)
        $desktopArguments += $stateArguments
        & "$PSScriptRoot\build\QuantLab2.exe" @desktopArguments
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
