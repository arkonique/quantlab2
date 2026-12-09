param([switch]$DebugBuild, [switch]$Offline, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$buildDirectory = Join-Path $projectRoot 'build'
$outputRoot = if ($OutputDirectory) { [System.IO.Path]::GetFullPath($OutputDirectory) } else { $buildDirectory }
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
$pin = Get-Content -LiteralPath (Join-Path $projectRoot 'desktop\webview2-sdk.json') -Raw | ConvertFrom-Json
$sdkCache = Join-Path $buildDirectory 'desktop-sdk'
New-Item -ItemType Directory -Path $sdkCache -Force | Out-Null
$archive = Join-Path $sdkCache ("Microsoft.Web.WebView2.{0}.nupkg" -f $pin.version)
if (-not (Test-Path -LiteralPath $archive)) {
    if ($Offline) { throw 'The pinned WebView2 SDK is not cached. Run once online or place the exact pinned NuGet package in build/desktop-sdk.' }
    Invoke-WebRequest -Uri $pin.url -OutFile $archive
}
$actualHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $pin.sha256) { throw 'The WebView2 SDK archive does not match the pinned SHA-256; no build was performed.' }
$sdkRoot = Join-Path $sdkCache $pin.version
Add-Type -AssemblyName System.IO.Compression.FileSystem
# The archive is verified before extraction; ZipFile rejects entries escaping the target directory.
if (-not (Test-Path -LiteralPath $sdkRoot)) { New-Item -ItemType Directory -Path $sdkRoot | Out-Null }
$package = [System.IO.Compression.ZipFile]::OpenRead($archive)
try {
    foreach ($entry in $package.Entries) {
        if ($entry.FullName -notmatch '^(build/native/include/[^/]+|build/native/x64/WebView2LoaderStatic\.lib|LICENSE\.txt|NOTICE\.txt)$') { continue }
        $destination = Join-Path $sdkRoot $entry.FullName
        New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $destination, $true)
    }
} finally { $package.Dispose() }
$vsWhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vsWhere)) { throw 'Install Visual C++ Build Tools with Desktop development with C++.' }
$installation = & $vsWhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Visual C++ x64 Build Tools are not installed.' }
$devCmd = Join-Path $installation 'Common7\Tools\VsDevCmd.bat'
$sourceFile = Join-Path $projectRoot 'desktop\main.cpp'
$binaryFile = Join-Path $outputRoot 'QuantLab2.exe'
$objectFile = Join-Path $outputRoot 'desktop.obj'
$resourceSource = Join-Path $projectRoot 'desktop\app.rc'
$resourceFile = Join-Path $outputRoot 'desktop.res'
$resourceDirectory = Join-Path $projectRoot 'desktop'
$manifestFile = Join-Path $projectRoot 'desktop\app.manifest'
$includeDirectory = Join-Path $sdkRoot 'build\native\include'
$loaderLibrary = Join-Path $sdkRoot 'build\native\x64\WebView2LoaderStatic.lib'
$optimization = if ($DebugBuild) { '/Od /Zi' } else { '/O2 /DNDEBUG' }
$buildCommand = 'call "{0}" -no_logo -arch=x64 && rc.exe /nologo /I"{8}" /fo"{9}" "{10}" && cl.exe /nologo /std:c++20 /EHsc /W4 /permissive- /utf-8 /MT /DUNICODE /D_UNICODE {1} /I"{2}" "{3}" /Fo"{4}" /Fe"{5}" /link /SUBSYSTEM:WINDOWS /MANIFEST:EMBED /MANIFESTINPUT:"{6}" "{7}" "{9}" user32.lib gdi32.lib shell32.lib ole32.lib oleaut32.lib shlwapi.lib version.lib winhttp.lib bcrypt.lib dwmapi.lib advapi32.lib' -f $devCmd,$optimization,$includeDirectory,$sourceFile,$objectFile,$binaryFile,$manifestFile,$loaderLibrary,$resourceDirectory,$resourceFile,$resourceSource
& $env:ComSpec /d /s /c $buildCommand
if ($LASTEXITCODE -ne 0) { throw 'Native Windows desktop build failed.' }
Copy-Item -LiteralPath (Join-Path $sdkRoot 'LICENSE.txt') -Destination (Join-Path $projectRoot 'desktop\WEBVIEW2-LICENSE.txt') -Force
Copy-Item -LiteralPath (Join-Path $sdkRoot 'NOTICE.txt') -Destination (Join-Path $projectRoot 'desktop\WEBVIEW2-NOTICE.txt') -Force
[ordered]@{ sdk=$pin.package; version=$pin.version; sdk_sha256=$actualHash; source=$pin.url; executable_sha256=(Get-FileHash -LiteralPath $binaryFile -Algorithm SHA256).Hash.ToLowerInvariant(); built_at=[DateTime]::UtcNow.ToString('o'); architecture='x64'; subsystem='Windows'; runtime='WebView2 Evergreen'; loader='static' } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $outputRoot 'desktop-build.json') -Encoding utf8
Write-Output 'QuantLab2 native Windows desktop built successfully.'
