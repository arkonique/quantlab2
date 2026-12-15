param([string]$OutputDirectory, [string]$InstallPrefix)
$ErrorActionPreference = 'Stop'
$projectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$buildRoot = if ($OutputDirectory) { [System.IO.Path]::GetFullPath($OutputDirectory) } else { Join-Path $projectRoot 'build/sdk-cpp' }
$installRoot = if ($InstallPrefix) { [System.IO.Path]::GetFullPath($InstallPrefix) } else { Join-Path $buildRoot 'install' }
$vsWhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
$installation = & $vsWhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Install Visual C++ x64 Build Tools.' }
$devCmd = Join-Path $installation 'Common7/Tools/VsDevCmd.bat'
$cmake = Join-Path $installation 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe'
$ninja = Join-Path $installation 'Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja/ninja.exe'
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null
$configure = 'call "{0}" -no_logo -arch=x64 && "{1}" -G Ninja -DCMAKE_MAKE_PROGRAM="{2}" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="{3}" -S "{4}" -B "{5}"' -f $devCmd,$cmake,$ninja,$installRoot,$PSScriptRoot,$buildRoot
& $env:ComSpec /d /s /c $configure
if ($LASTEXITCODE -ne 0) { throw 'SDK CMake configuration failed.' }
$compile = 'call "{0}" -no_logo -arch=x64 && "{1}" --build "{2}" --config Release && "{1}" --install "{2}" --config Release' -f $devCmd,$cmake,$buildRoot
& $env:ComSpec /d /s /c $compile
if ($LASTEXITCODE -ne 0) { throw 'SDK build/install failed.' }
Write-Output "QuantLab2 C/C++ SDK installed to $installRoot"
