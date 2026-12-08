$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    & python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'QuantLab2 tests failed.' }
    foreach ($script in @('app', 'theme', 'tour', 'exports')) {
        & node --check "web/$script.js"
        if ($LASTEXITCODE -ne 0) { throw "JavaScript check failed: $script.js" }
    }
    & python -m quantlab doctor
    if ($LASTEXITCODE -ne 0) { throw 'Platform doctor failed.' }
} finally {
    Pop-Location
}
