param([string]$PackageRoot, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../..'))
$package = if ($PackageRoot) { [System.IO.Path]::GetFullPath($PackageRoot) } else { Join-Path $projectRoot 'build/sdk-cpp/install' }
$consumerBuild = if ($OutputDirectory) { [System.IO.Path]::GetFullPath($OutputDirectory) } else { Join-Path $projectRoot 'build/sdk-cpp-consumer' }
$vsWhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
$installation = & $vsWhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Install Visual C++ x64 Build Tools.' }
$devCmd = Join-Path $installation 'Common7/Tools/VsDevCmd.bat'
$cmake = Join-Path $installation 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe'
$ninja = Join-Path $installation 'Common7/IDE/CommonExtensions/Microsoft/CMake/Ninja/ninja.exe'
$exampleSource = Join-Path $package 'examples'
$configure = 'call "{0}" -no_logo -arch=x64 && "{1}" -G Ninja -DCMAKE_MAKE_PROGRAM="{2}" -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="{3}" -S "{4}" -B "{5}" && "{1}" --build "{5}"' -f $devCmd,$cmake,$ninja,$package,$exampleSource,$consumerBuild
& $env:ComSpec /d /s /c $configure
if ($LASTEXITCODE -ne 0) { throw 'External C/C++ consumer build failed.' }
Get-ChildItem -LiteralPath (Join-Path $package 'bin') -Filter '*.dll' | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $consumerBuild -Force
}
& (Join-Path $consumerBuild 'numerical-c.exe')
if ($LASTEXITCODE -ne 0) { throw 'External C consumer failed.' }
& (Join-Path $consumerBuild 'numerical.exe')
if ($LASTEXITCODE -ne 0) { throw 'External C++ consumer failed.' }
