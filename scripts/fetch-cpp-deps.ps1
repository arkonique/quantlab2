#requires -Version 5.1
<#
.SYNOPSIS
    Fetches and prepares official C++20 numerical, ML, vision, statistics, and
    technical-analysis libraries for QuantLab2 on Windows x64 MSVC.
#>
param(
    [string]$DepsDir,
    [switch]$RuntimeOnly,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $DepsDir) {
    $DepsDir = Join-Path $projectRoot 'build\cpp-deps'
}
New-Item -ItemType Directory -Path $DepsDir -Force | Out-Null

function Get-FileWithRetry([string]$Url, [string]$OutFile, [string]$Label) {
    if ((Test-Path -LiteralPath $OutFile) -and -not $Force) {
        $len = (Get-Item -LiteralPath $OutFile).Length
        if ($len -gt 1024) {
            Write-Output "[cached] $Label ($OutFile)"
            return
        }
    }
    Write-Output "[download] $Label <- $Url"
    $tmp = "$OutFile.part"
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            $wc = New-Object System.Net.WebClient
            $wc.Headers.Add('User-Agent', 'QuantLab2-Setup/2.0')
            $wc.DownloadFile($Url, $tmp)
            Move-Item -LiteralPath $tmp -Destination $OutFile -Force
            return
        } catch {
            if ($attempt -eq 3) { throw "Failed to download $Label from ${Url}: $($_.Exception.Message)" }
            Start-Sleep -Seconds (2 * $attempt)
        }
    }
}

function Expand-ZipClean([string]$ZipPath, [string]$DestDir) {
    if (Test-Path -LiteralPath $DestDir) {
        Remove-Item -LiteralPath $DestDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($ZipPath, $DestDir)
}

$cacheDir = Join-Path $DepsDir '_archives'
New-Item -ItemType Directory -Path $cacheDir -Force | Out-Null

# 1. LightGBM 4.7.0 (Windows x64 native C++ DLL + c_api.h)
$lgbmDir = Join-Path $DepsDir 'lightgbm'
$lgbmDll = Join-Path $lgbmDir 'lib_lightgbm.dll'
$lgbmHeader = Join-Path $lgbmDir 'include\LightGBM\c_api.h'
if ($Force -or -not (Test-Path -LiteralPath $lgbmDll) -or (-not $RuntimeOnly -and -not (Test-Path -LiteralPath $lgbmHeader))) {
    New-Item -ItemType Directory -Path (Join-Path $lgbmDir 'include\LightGBM') -Force | Out-Null
    Get-FileWithRetry 'https://github.com/lightgbm-org/LightGBM/releases/download/v4.7.0/lib_lightgbm.dll' $lgbmDll 'LightGBM 4.7.0 x64 DLL'
    if (-not $RuntimeOnly) {
        Get-FileWithRetry 'https://raw.githubusercontent.com/microsoft/LightGBM/v4.7.0/include/LightGBM/c_api.h' $lgbmHeader 'LightGBM 4.7.0 c_api.h'
        Get-FileWithRetry 'https://raw.githubusercontent.com/microsoft/LightGBM/v4.7.0/include/LightGBM/export.h' (Join-Path $lgbmDir 'include\LightGBM\export.h') 'LightGBM 4.7.0 export.h'
        Get-FileWithRetry 'https://raw.githubusercontent.com/microsoft/LightGBM/v4.7.0/include/LightGBM/arrow.h' (Join-Path $lgbmDir 'include\LightGBM\arrow.h') 'LightGBM 4.7.0 arrow.h'
    }
}

# 2. ONNX Runtime 1.32.0 (Windows x64 native C++ DLL + headers)
$ortDir = Join-Path $DepsDir 'onnxruntime'
$ortDll = Join-Path $ortDir 'onnxruntime-win-x64-1.32.0\lib\onnxruntime.dll'
if ($Force -or -not (Test-Path -LiteralPath $ortDll)) {
    $ortZip = Join-Path $cacheDir 'onnxruntime-win-x64-1.32.0.zip'
    Get-FileWithRetry 'https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-win-x64-1.32.0.zip' $ortZip 'ONNX Runtime 1.32.0 Windows x64'
    Expand-ZipClean $ortZip $ortDir
}

# 3. OpenCV 4.12.0 (Windows x64 C++ SDK: opencv_world4120.dll + lib + headers)
$cvDir = Join-Path $DepsDir 'opencv'
$cvDll = Join-Path $cvDir 'opencv\build\x64\vc16\bin\opencv_world4120.dll'
if ($Force -or -not (Test-Path -LiteralPath $cvDll)) {
    $cvExe = Join-Path $cacheDir 'opencv-4.12.0-windows.exe'
    Get-FileWithRetry 'https://github.com/opencv/opencv/releases/download/4.12.0/opencv-4.12.0-windows.exe' $cvExe 'OpenCV 4.12.0 Windows x64 C++ SDK'
    New-Item -ItemType Directory -Path $cvDir -Force | Out-Null
    Write-Output "[extract] OpenCV 4.12.0 -> $cvDir"
    $proc = Start-Process -FilePath $cvExe -ArgumentList @("-y", "-o$cvDir") -Wait -PassThru -NoNewWindow
    if ($proc.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $cvDll)) {
        throw "OpenCV 4.12.0 extraction failed (exit $($proc.ExitCode))."
    }
}

if (-not $RuntimeOnly) {
    # 4. Eigen 3.4.0 (Header-only C++ Linear Algebra)
    $eigenDir = Join-Path $DepsDir 'eigen'
    $eigenMarker = Join-Path $eigenDir 'eigen-3.4.0\Eigen\Dense'
    if ($Force -or -not (Test-Path -LiteralPath $eigenMarker)) {
        $eigenZip = Join-Path $cacheDir 'eigen-3.4.0.zip'
        Get-FileWithRetry 'https://gitlab.com/libeigen/eigen/-/archive/3.4.0/eigen-3.4.0.zip' $eigenZip 'Eigen 3.4.0 C++'
        Expand-ZipClean $eigenZip $eigenDir
    }

    # 5. Boost.Math 1.87.0 (Standalone header-only C++ Statistical Distributions)
    $boostDir = Join-Path $DepsDir 'boost_math'
    $boostMarker = Join-Path $boostDir 'math-boost-1.87.0\include\boost\math\distributions\students_t.hpp'
    if ($Force -or -not (Test-Path -LiteralPath $boostMarker)) {
        $boostZip = Join-Path $cacheDir 'boost-math-1.87.0.zip'
        Get-FileWithRetry 'https://github.com/boostorg/math/archive/refs/tags/boost-1.87.0.zip' $boostZip 'Boost.Math 1.87.0 Standalone C++'
        Expand-ZipClean $boostZip $boostDir
    }

    # 6. TA-Lib 0.6.4 (Official C/C++ Technical Analysis Library)
    $talibDir = Join-Path $DepsDir 'ta-lib'
    $talibMarker = Join-Path $talibDir 'ta-lib-0.6.4\include\ta_libc.h'
    if ($Force -or -not (Test-Path -LiteralPath $talibMarker)) {
        $talibZip = Join-Path $cacheDir 'ta-lib-0.6.4.zip'
        Get-FileWithRetry 'https://github.com/TA-Lib/ta-lib/archive/refs/tags/v0.6.4.zip' $talibZip 'TA-Lib 0.6.4 C/C++'
        Expand-ZipClean $talibZip $talibDir
    }
}

$manifest = [ordered]@{
    schema = 'quantlab2.cpp-deps.v1'
    deps_dir = $DepsDir
    eigen_include = (Join-Path $DepsDir 'eigen\eigen-3.4.0')
    boost_math_include = (Join-Path $DepsDir 'boost_math\math-boost-1.87.0\include')
    talib_root = (Join-Path $DepsDir 'ta-lib\ta-lib-0.6.4')
    opencv_include = (Join-Path $DepsDir 'opencv\opencv\build\include')
    opencv_lib = (Join-Path $DepsDir 'opencv\opencv\build\x64\vc16\lib\opencv_world4120.lib')
    opencv_dll = $cvDll
    lightgbm_include = (Join-Path $DepsDir 'lightgbm\include')
    lightgbm_dll = $lgbmDll
    onnxruntime_include = (Join-Path $DepsDir 'onnxruntime\onnxruntime-win-x64-1.32.0\include')
    onnxruntime_lib = (Join-Path $DepsDir 'onnxruntime\onnxruntime-win-x64-1.32.0\lib\onnxruntime.lib')
    onnxruntime_dll = $ortDll
}
$manifestPath = Join-Path $DepsDir 'deps-manifest.json'
$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $manifestPath -Encoding UTF8
Write-Output "C++20 library dependencies ready: $manifestPath"
