$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$buildDirectory = Join-Path $projectRoot 'build'
New-Item -ItemType Directory -Path $buildDirectory -Force | Out-Null
$vsWhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vsWhere)) { throw 'Visual Studio Build Tools not found.' }
$installation = & $vsWhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Visual C++ x64 Build Tools are not installed.' }
$devCmd = Join-Path $installation 'Common7\Tools\VsDevCmd.bat'
$sourceFile = Join-Path $projectRoot 'desktop\listener_main.cpp'
$binaryFile = Join-Path $buildDirectory 'quantlab-listener.exe'
$objectFile = Join-Path $buildDirectory 'listener_main.obj'
$resourceSource = Join-Path $projectRoot 'desktop\app.rc'
$resourceFile = Join-Path $buildDirectory 'listener.res'
$resourceDirectory = Join-Path $projectRoot 'desktop'
$buildCommand = 'call "{0}" -no_logo -arch=x64 && rc.exe /nologo /I"{4}" /fo"{5}" "{6}" && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /DNDEBUG /MT "{1}" /Fo"{2}" /Fe"{3}" /link /SUBSYSTEM:WINDOWS "{5}" user32.lib shell32.lib shlwapi.lib advapi32.lib ole32.lib propsys.lib runtimeobject.lib' -f $devCmd,$sourceFile,$objectFile,$binaryFile,$resourceDirectory,$resourceFile,$resourceSource
& $env:ComSpec /d /s /c $buildCommand
if ($LASTEXITCODE -ne 0) { throw 'QuantLab2 listener daemon build failed.' }
Write-Output 'QuantLab2 C++20 Windows Signal Listener daemon built successfully.'
