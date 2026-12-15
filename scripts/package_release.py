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


SOURCE_FOLDERS = ("quantlab", "core", "desktop", "scripts", "web", "ui", "ios", "data", "docs", "tests", "examples", "runtime", "sdk", "packaging")
PRIVATE_FOLDERS = {"__pycache__", ".build", "build", "node_modules", ".git", ".venv", "venv", ".quantlab", "books",
                   ".validation-deps", ".pytest_cache", ".mypy_cache"}
PRIVATE_SUFFIXES = {".pyc", ".pyo", ".zip", ".nupkg", ".sqlite", ".sqlite3", ".db", ".obj", ".pdb", ".ilk"}
REQUIRED_FILES = ("README.md", "CMakeLists.txt", "pyproject.toml", "quantlab.ps1", "Start-QuantLab2.ps1", "Install-QuantLab2.ps1",
                  "requirements-solver.txt", ".env.example", "quant_research_platform_plan_with_data_sources.md",
                  "build/quantlab-core.exe", "build/QuantLab2.exe", "build/quantlab-listener.exe",
                  "build/opencv_world4120.dll", "build/lib_lightgbm.dll", "build/onnxruntime.dll",
                  "desktop/WEBVIEW2-LICENSE.txt", "desktop/WEBVIEW2-NOTICE.txt",
                  "web/workflow.js", "web/workflow.css", "web/workflow.js.LEGAL.txt", "web/vendor/workflow/LICENSES.txt",
                  "web/vendor/workflow/manifest.json", "web/vendor/fonts/manifest.json",
                  "web/vendor/fonts/Manrope-Variable.ttf", "web/vendor/fonts/Fraunces-Variable.ttf",
                  "web/vendor/fonts/Manrope-OFL.txt", "web/vendor/fonts/Fraunces-OFL.txt",
                  "docs/manuals/pdf/USER_MANUAL.pdf", "docs/manuals/pdf/RESEARCH_MANUAL.pdf",
                  "docs/manuals/pdf/REFERENCE_MANUAL.pdf", "docs/manuals/pdf/LIMITATIONS.pdf", "docs/manuals/pdf/TUTORIAL_WORKBOOK.pdf",
                  "docs/manuals/pdf/CASE_STUDIES.pdf", "docs/manuals/pdf/CUSTOM_NODES_GUIDE.pdf",
                  "docs/manuals/pdf/STRATEGY_TESTING_GUIDE.pdf")


def public_source_path(relative):
    """Keep private setup/state out even when it is misplaced in a source folder."""
    parts = [part.casefold() for part in relative.parts]
    name = parts[-1]
    return not (any(part in PRIVATE_FOLDERS or part.endswith(".xcodeproj") for part in parts[:-1]) or
                relative.suffix.casefold() in PRIVATE_SUFFIXES or
                name.startswith(".env") and name != ".env.example" or name.endswith(".api-config.json") or
                name == "quantlab2.keys.md" or any(marker in name for marker in (".sqlite-", ".sqlite3-", ".db-")))


def release_files(root=ROOT):
    files = []
    for folder in SOURCE_FOLDERS:
        for path in (root / folder).rglob("*"):
            if path.is_file() and not path.is_symlink() and public_source_path(path.relative_to(root)):
                files.append(path)
    for filename in REQUIRED_FILES:
        path = root / filename
        if not path.is_file() or path.is_symlink():
            raise RuntimeError("Required release file missing: " + filename)
        files.append(path)
    return sorted(set(files))


def main():
    files = release_files()
    manifest = {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in files}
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
