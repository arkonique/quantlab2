"""Create and byte-verify a portable source+Windows-engine bundle.

Run from the project root: python scripts/package_release.py
No books, credentials, local datasets, test state, or user registry are included.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab import __version__


def main():
    files = []
    for folder in ("quantlab", "core", "desktop", "scripts", "web", "ios", "data", "docs", "tests", "examples"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and not any(part in {"__pycache__", ".build"} or part.endswith(".xcodeproj") for part in path.parts) and path.suffix not in {".pyc", ".zip"}:
                files.append(path)
    for filename in ("README.md", "CMakeLists.txt", "quantlab.ps1", "Start-QuantLab2.ps1", "Install-QuantLab2.ps1", "requirements-solver.txt", ".env.example", "quant_research_platform_plan_with_data_sources.md", "build/quantlab-core.exe", "build/QuantLab2.exe"):
        path = ROOT / filename
        if not path.is_file():
            raise RuntimeError("Required release file missing: " + filename)
        files.append(path)
    manifest = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(files)}
    releases = ROOT / "releases"
    releases.mkdir(exist_ok=True)
    target = releases / ("QuantLab2-" + __version__ + "-windows-x64.zip")
    if target.exists():
        raise RuntimeError("Release already exists; retain it or choose a new version")
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in manifest:
            archive.write(ROOT / name, "QuantLab2/" + name)
        archive.writestr("QuantLab2/MANIFEST.sha256.json", json.dumps(manifest, indent=2))
    with zipfile.ZipFile(target) as archive:
        if archive.testzip():
            raise RuntimeError("ZIP CRC validation failed")
        for name, expected in manifest.items():
            if hashlib.sha256(archive.read("QuantLab2/" + name)).hexdigest() != expected:
                raise RuntimeError("ZIP byte verification failed: " + name)
        if len(archive.namelist()) != len(manifest) + 1:
            raise RuntimeError("Unexpected release files")
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(sha + "  " + target.name + "\n", encoding="ascii")
    print(json.dumps({"release": str(target), "files": len(manifest), "byte_verified": True, "sha256": sha}, indent=2))


if __name__ == "__main__":
    main()
