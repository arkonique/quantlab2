"""Create verified Python and C++ downloads without replacing older artifacts."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ql2_build", ROOT / "packaging/python/ql2_build.py")
wheel_builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wheel_builder)


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sidecar(path):
    text = checksum(path) + "  " + path.name + "\n"
    with Path(str(path) + ".sha256").open("x", encoding="ascii") as stream:
        stream.write(text)


def cpp_contents(prefix, wheel):
    required = ("bin/quantlab2.dll", "bin/opencv_world4120.dll", "bin/lib_lightgbm.dll", "bin/onnxruntime.dll",
                "lib/quantlab2.lib", "include/quantlab2/quantlab2.h", "include/quantlab2/quantlab2.hpp",
                "lib/cmake/QuantLab2/QuantLab2Config.cmake", "lib/cmake/QuantLab2/QuantLab2Targets.cmake")
    for relative in required:
        if not (prefix / relative).is_file():
            raise RuntimeError("Build/install the C++ SDK first; missing " + relative)
    files = {relative.as_posix(): path.read_bytes() for path, relative in wheel_builder._files(prefix)}
    files["python/" + wheel.name] = wheel.read_bytes()
    files["python/" + wheel.name + ".sha256"] = (checksum(wheel) + "  " + wheel.name + "\n").encode()
    files["docs/SDK_PACKAGES.md"] = (ROOT / "docs/SDK_PACKAGES.md").read_bytes()
    files["docs/sdk-operations.json"] = (ROOT / "docs/api/sdk-operations.json").read_bytes()
    for name, content in wheel_builder.licenses(ROOT):
        files["licenses/" + name] = content
    for folder in ("core", "sdk/cpp"):
        for path, relative in wheel_builder._files(ROOT / folder):
            files["source/" + folder + "/" + relative.as_posix()] = path.read_bytes()
    for relative in ("CMakeLists.txt", "scripts/build-core.ps1", "scripts/fetch-cpp-deps.ps1"):
        files["source/" + relative] = (ROOT / relative).read_bytes()
    files["INSTALL_PYTHON.md"] = ("# Full-platform Python dependency\n\n"
        "The native Engine library needs no Python. For PlatformClient, install Python 3.12+ and run:\n\n"
        "```powershell\npython -m venv .venv\n.\\.venv\\Scripts\\python.exe -m pip install \".\\python\\"
        + wheel.name + "[full]\"\n```\n\n"
        "Pass the absolute .venv/Scripts/python.exe path and a private home to PlatformClient.\n"
        "See docs/SDK_PACKAGES.md for the same prerequisites and provider setup as the desktop app.\n").encode()
    manifest = {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())}
    files["MANIFEST.sha256.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    return files


def build_cpp(prefix, wheel, output):
    name = "QuantLab2-" + wheel_builder.version() + "-cpp-windows-x64.zip"
    path = output / name
    contents = cpp_contents(prefix, wheel)
    wheel_builder._write_archive(path, contents)
    with zipfile.ZipFile(path) as archive:
        expected = json.loads(archive.read("MANIFEST.sha256.json"))
        if archive.testzip() is not None or set(archive.namelist()) != set(expected) | {"MANIFEST.sha256.json"}:
            raise RuntimeError("C++ package archive verification failed")
        for relative, value in expected.items():
            if hashlib.sha256(archive.read(relative)).hexdigest() != value:
                raise RuntimeError("C++ package byte mismatch: " + relative)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "releases")
    parser.add_argument("--cpp-prefix", type=Path, default=ROOT / "build/sdk-cpp/install")
    parser.add_argument("--wheel-only", action="store_true")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    current = wheel_builder.version()
    candidates = [output / ("quantlab2-" + current + "-" + wheel_builder.TAG + ".whl")]
    if not args.wheel_only:
        candidates.append(output / ("QuantLab2-" + current + "-cpp-windows-x64.zip"))
    report_path = output / ("QuantLab2-" + current + "-modules.manifest.json")
    if any(path.exists() or Path(str(path) + ".sha256").exists() for path in [*candidates, report_path]):
        raise RuntimeError("Existing package artifacts are preserved; choose an empty output directory or a new version")
    wheel = output / wheel_builder.build_wheel(output)
    paths = [wheel]
    if not args.wheel_only:
        paths.append(build_cpp(args.cpp_prefix.resolve(), wheel, output))
    artifacts = []
    for path in paths:
        sidecar(path)
        artifacts.append({"name": path.name, "bytes": path.stat().st_size, "sha256": checksum(path)})
    report = {"schema": "quantlab2.module-packages.v1", "version": current, "platform": "win_amd64",
              "artifacts": artifacts, "wheel": wheel_builder.verify_wheel(wheel),
              "cpp_includes_full_platform_wheel": not args.wheel_only,
              "api_manifest_sha256": checksum(ROOT / "docs/api/sdk-operations.json"),
              "native_engine_sha256": checksum(ROOT / "build/quantlab-core.exe")}
    with report_path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    sidecar(report_path)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
