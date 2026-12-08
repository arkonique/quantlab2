param([int]$Port = 8765, [switch]$Terminal, [switch]$Web, [string]$HomeDirectory)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath 'build\quantlab-core.exe')) {
        & "$PSScriptRoot\scripts\build-core.ps1"
    }
    $stateArguments = @()
    if ($HomeDirectory) { $stateArguments = @('--home', $HomeDirectory) }
    if ($Terminal) {
        & python -m quantlab @stateArguments shell
    } elseif (-not $Web -and (Test-Path -LiteralPath "$PSScriptRoot\build\QuantLab2.exe")) {
        $desktopArguments = @('--app-root', $PSScriptRoot, '--python', (Get-Command python -CommandType Application).Source)
        if ($HomeDirectory) { $desktopArguments += @('--home', $HomeDirectory) }
        else { $desktopArguments += @('--home', (Join-Path $PSScriptRoot '.quantlab')) }
        & "$PSScriptRoot\build\QuantLab2.exe" @desktopArguments
    } else {
        & python -m quantlab @stateArguments serve --port $Port --open
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
