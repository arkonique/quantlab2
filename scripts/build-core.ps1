param([switch]$DebugBuild, [switch]$SkipFetch, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$buildDirectory = Join-Path $projectRoot 'build'
$outputRoot = if ($OutputDirectory) { [System.IO.Path]::GetFullPath($OutputDirectory) } else { $buildDirectory }
$depsDir = Join-Path $buildDirectory 'cpp-deps'
New-Item -ItemType Directory -Path $buildDirectory -Force | Out-Null
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null

$manifestPath = Join-Path $depsDir 'deps-manifest.json'
if (-not $SkipFetch -and -not (Test-Path -LiteralPath $manifestPath)) {
    & (Join-Path $PSScriptRoot 'fetch-cpp-deps.ps1') -DepsDir $depsDir
    if (-not (Test-Path -LiteralPath $manifestPath)) { throw 'C++20 dependency fetch did not produce its manifest.' }
}
$deps = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json

$vsWhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vsWhere)) {
    throw 'Install Visual C++ Build Tools (Desktop development with C++).'
}
$installation = & $vsWhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Visual C++ x64 Build Tools are not installed.' }
$devCmd = Join-Path $installation 'Common7\Tools\VsDevCmd.bat'
$cmakeExe = Join-Path $installation 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
$ninjaExe = Join-Path $installation 'Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe'

# Step 1: Build static TA-Lib C library once and cache in build/cpp-deps/ta-lib-build
$talibBuildDir = Join-Path $depsDir 'ta-lib-build'
$talibLib = Get-ChildItem -Path $talibBuildDir -Filter '*ta*lib*.lib' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $talibLib) {
    Write-Output '[build] Compiling TA-Lib 0.6.4 static C library...'
    New-Item -ItemType Directory -Path $talibBuildDir -Force | Out-Null
    $taCmd = 'set "Platform=x64" && call "{0}" -no_logo -arch=x64 && "{1}" -G Ninja -DCMAKE_MAKE_PROGRAM="{2}" -DCMAKE_BUILD_TYPE=Release -DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreadedDLL -DBUILD_SHARED_LIBS=OFF -DBUILD_DEV_TOOLS=OFF -S "{3}" -B "{4}" && "{1}" --build "{4}" --target ta-lib-static' -f $devCmd,$cmakeExe,$ninjaExe,$deps.talib_root,$talibBuildDir
    & $env:ComSpec /d /s /c $taCmd
    if ($LASTEXITCODE -ne 0) {
        # Fallback if target name differs in TA-Lib CMakeLists
        $taCmd2 = 'call "{0}" -no_logo -arch=x64 && "{1}" --build "{2}"' -f $devCmd,$cmakeExe,$talibBuildDir
        & $env:ComSpec /d /s /c $taCmd2
        if ($LASTEXITCODE -ne 0) { throw 'TA-Lib static build failed.' }
    }
    $talibLib = Get-ChildItem -Path $talibBuildDir -Filter '*ta*lib*.lib' -Recurse -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch 'implib|dll' } | Select-Object -First 1
    if (-not $talibLib) {
        $talibLib = Get-ChildItem -Path $talibBuildDir -Filter '*.lib' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    }
    if (-not $talibLib) { throw 'TA-Lib .lib artifact was not produced.' }
}
Write-Output "[link] TA-Lib: $($talibLib.FullName)"

# Step 2: Compile quantlab-core.exe with Eigen, Boost.Math, TA-Lib, OpenCV 4.12, LightGBM, ONNX Runtime
$sourceFile = Join-Path $projectRoot 'core\main.cpp'
$binaryFile = Join-Path $outputRoot 'quantlab-core.exe'
$objectFile = Join-Path $outputRoot 'main.obj'
$optimization = if ($DebugBuild) { '/Od /Zi /MDd' } else { '/O2 /DNDEBUG /MD /openmp /arch:AVX2' }
$includes = @(
    $deps.eigen_include,
    $deps.boost_math_include,
    (Join-Path $deps.talib_root 'include'),
    $deps.opencv_include,
    $deps.lightgbm_include,
    $deps.onnxruntime_include
) | ForEach-Object { '/I"{0}"' -f $_ }
$incFlags = $includes -join ' '

$buildCommand = 'call "{0}" -no_logo -arch=x64 && cl.exe /nologo /std:c++20 /EHsc /W3 /permissive- /bigobj /utf-8 /DBOOST_MATH_STANDALONE {1} {2} "{3}" /Fo"{4}" /Fe"{5}" /link "{6}" "{7}" d3d11.lib dxgi.lib d3dcompiler.lib' -f $devCmd,$optimization,$incFlags,$sourceFile,$objectFile,$binaryFile,$talibLib.FullName,$deps.opencv_lib
& $env:ComSpec /d /s /c $buildCommand
if ($LASTEXITCODE -ne 0) { throw 'C++20 core build failed.' }

# Step 3: Place native C++ runtime DLLs alongside quantlab-core.exe
foreach ($dll in @($deps.opencv_dll, $deps.lightgbm_dll, $deps.onnxruntime_dll)) {
    if (Test-Path -LiteralPath $dll) {
        $dest = Join-Path $outputRoot (Split-Path -Leaf $dll)
        Copy-Item -LiteralPath $dll -Destination $dest -Force
        Write-Output "[runtime] Copied $(Split-Path -Leaf $dll) -> $dest"
    }
}
Write-Output 'QuantLab2 C++20 core built successfully with Eigen, Boost.Math, TA-Lib, OpenCV, LightGBM, and ONNX Runtime.'
