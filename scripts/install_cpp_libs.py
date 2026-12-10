"""Verify and automatically provision native C++20 runtime libraries during installation.

Ensures OpenCV 4.12 (opencv_world4120.dll), Microsoft LightGBM 4.7 (lib_lightgbm.dll),
and Microsoft ONNX Runtime 1.32 (onnxruntime.dll) are installed alongside
quantlab-core.exe, downloading official Windows x64 packages automatically if missing.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile


REQUIRED_CPP_DLLS = (
    "opencv_world4120.dll",
    "lib_lightgbm.dll",
    "onnxruntime.dll",
)

OFFICIAL_SOURCES = {
    "lib_lightgbm.dll": "https://github.com/lightgbm-org/LightGBM/releases/download/v4.7.0/lib_lightgbm.dll",
    "onnxruntime_zip": "https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-win-x64-1.32.0.zip",
    "opencv_exe": "https://github.com/opencv/opencv/releases/download/4.12.0/opencv-4.12.0-windows.exe",
    "vc_redist": "https://aka.ms/vs/17/release/vc_redist.x64.exe",
}


def _download(url: str, target: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "QuantLab2-Installer/2.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(target, "wb") as out:
        shutil.copyfileobj(resp, out)


def check_vc_runtime_present() -> bool:
    sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    return (sys32 / "vcruntime140.dll").is_file() and (sys32 / "msvcp140.dll").is_file()


def ensure_cpp_runtime_libraries(build_dir: Path, progress=print, *, allow_download: bool = True) -> dict:
    """Ensure all required C++20 DLLs exist in build_dir; download any missing ones when allowed."""
    build_dir.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    downloaded: list[str] = []

    for dll in REQUIRED_CPP_DLLS:
        if (build_dir / dll).is_file():
            installed.append(dll)

    missing = [d for d in REQUIRED_CPP_DLLS if d not in installed]
    if missing and allow_download:
        with tempfile.TemporaryDirectory(prefix="ql2-cpp-libs-") as tmp_str:
            tmp = Path(tmp_str)
            if "lib_lightgbm.dll" in missing:
                progress("Installing missing C++ library: Microsoft LightGBM 4.7 (lib_lightgbm.dll)...")
                dest = build_dir / "lib_lightgbm.dll"
                _download(OFFICIAL_SOURCES["lib_lightgbm.dll"], dest)
                downloaded.append("lib_lightgbm.dll")

            if "onnxruntime.dll" in missing:
                progress("Installing missing C++ library: Microsoft ONNX Runtime 1.32 (onnxruntime.dll)...")
                zpath = tmp / "onnxruntime.zip"
                _download(OFFICIAL_SOURCES["onnxruntime_zip"], zpath)
                with zipfile.ZipFile(zpath) as zf:
                    for member in zf.namelist():
                        if member.endswith("/lib/onnxruntime.dll"):
                            with zf.open(member) as src, open(build_dir / "onnxruntime.dll", "wb") as dst:
                                shutil.copyfileobj(src, dst)
                            downloaded.append("onnxruntime.dll")
                            break

            if "opencv_world4120.dll" in missing:
                progress("Installing missing C++ library: OpenCV 4.12 C++ (opencv_world4120.dll)...")
                cv_exe = tmp / "opencv-4.12.0-windows.exe"
                cv_out = tmp / "opencv"
                cv_out.mkdir()
                _download(OFFICIAL_SOURCES["opencv_exe"], cv_exe)
                subprocess.run([str(cv_exe), "-y", f"-o{cv_out}"], check=True, timeout=300,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                src_dll = cv_out / "opencv" / "build" / "x64" / "vc16" / "bin" / "opencv_world4120.dll"
                if not src_dll.is_file():
                    raise RuntimeError("OpenCV 4.12 extraction did not produce opencv_world4120.dll")
                shutil.copy2(src_dll, build_dir / "opencv_world4120.dll")
                downloaded.append("opencv_world4120.dll")

    vc_ok = check_vc_runtime_present()
    if not vc_ok and allow_download:
        progress("Installing missing Microsoft Visual C++ x64 Redistributable...")
        with tempfile.TemporaryDirectory(prefix="ql2-vcredist-") as tmp_str:
            vc_exe = Path(tmp_str) / "vc_redist.x64.exe"
            _download(OFFICIAL_SOURCES["vc_redist"], vc_exe)
            subprocess.run([str(vc_exe), "/install", "/quiet", "/norestart"], check=False, timeout=180,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        vc_ok = check_vc_runtime_present()

    return {
        "verified": installed,
        "downloaded": downloaded,
        "vc_runtime_ready": vc_ok,
        "all_present": all((build_dir / d).is_file() for d in REQUIRED_CPP_DLLS),
    }
