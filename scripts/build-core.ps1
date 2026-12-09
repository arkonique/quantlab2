param([switch]$DebugBuild)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$buildDirectory = Join-Path $projectRoot 'build'
New-Item -ItemType Directory -Path $buildDirectory -Force | Out-Null
$vsWhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (Test-Path -LiteralPath $vsWhere) {
    $installation = & $vsWhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $installation) { throw 'Visual C++ x64 Build Tools are not installed.' }
    $devCmd = Join-Path $installation 'Common7\Tools\VsDevCmd.bat'
    $sourceFile = Join-Path $projectRoot 'core\main.cpp'
    $binaryFile = Join-Path $buildDirectory 'quantlab-core.exe'
    $objectFile = Join-Path $buildDirectory 'main.obj'
    $optimization = if ($DebugBuild) { '/Od /Zi' } else { '/O2 /DNDEBUG /openmp /arch:AVX2' }
    $buildCommand = 'call "{0}" -no_logo -arch=x64 && cl.exe /nologo /std:c++20 /EHsc /W4 /permissive- /MT {1} "{2}" /Fo"{3}" /Fe"{4}" /link d3d11.lib dxgi.lib d3dcompiler.lib' -f $devCmd,$optimization,$sourceFile,$objectFile,$binaryFile
    & $env:ComSpec /d /s /c $buildCommand
    if ($LASTEXITCODE -ne 0) { throw 'C++ core build failed.' }
} elseif (Get-Command cmake -ErrorAction SilentlyContinue) {
    & cmake -S $projectRoot -B $buildDirectory -DCMAKE_BUILD_TYPE=Release
    if ($LASTEXITCODE -ne 0) { throw 'CMake configure failed.' }
    & cmake --build $buildDirectory --config Release
    if ($LASTEXITCODE -ne 0) { throw 'CMake build failed.' }
} else {
    throw 'Install Visual C++ Build Tools (Desktop development with C++) or CMake with a C++20 compiler.'
}
Write-Output 'QuantLab2 C++ core built successfully.'
