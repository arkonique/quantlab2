param(
    [Parameter(ValueFromRemainingArguments=$true)]
    [string[]]$QuantLabArguments
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & python -m quantlab @QuantLabArguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
