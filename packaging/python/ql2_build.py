"""Build the Windows wheel from explicit public sources and prepared binaries."""
from __future__ import annotations

import ast
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TAG = "py3-none-win_amd64"
RESOURCE_FOLDERS = ("data", "core", "runtime", "examples", "docs", "web", "desktop", "scripts")
BINARIES = ("quantlab-core.exe", "QuantLab2.exe", "quantlab-listener.exe",
            "opencv_world4120.dll", "lib_lightgbm.dll", "onnxruntime.dll")
PRIVATE_PARTS = {".git", ".quantlab", ".venv", "venv", "node_modules", "__pycache__", "books", "build", "dist",
                 ".validation-deps", ".pytest_cache", ".mypy_cache"}
PRIVATE_SUFFIXES = {".pyc", ".pyo", ".sqlite", ".sqlite3", ".db", ".obj", ".pdb", ".ilk", ".zip", ".nupkg"}


def version(root=ROOT):
    tree = ast.parse((root / "quantlab/__init__.py").read_text(encoding="utf-8"))
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(isinstance(x, ast.Name) and x.id == "__version__" for x in statement.targets):
            result = ast.literal_eval(statement.value)
            if isinstance(result, str) and len(result.split(".")) == 3 and all(x.isdigit() for x in result.split(".")):
                return result
    raise ValueError("A numeric QuantLab2 version is required")


def public_file(path):
    parts = [part.casefold() for part in path.parts]
    name = parts[-1]
    return not (any(part in PRIVATE_PARTS or part.endswith(".xcodeproj") for part in parts[:-1])
                or path.suffix.casefold() in PRIVATE_SUFFIXES
                or name.startswith(".env") and name != ".env.example"
                or name.endswith(".api-config.json") or name == "quantlab2.keys.md"
                or any(marker in name for marker in (".sqlite-", ".sqlite3-", ".db-")))


def _files(folder):
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if not public_file(relative):
            continue
        if path.is_symlink():
            raise ValueError("Package inputs must not be links: " + str(path))
        if path.is_file():
            yield path, relative


def licenses(root):
    deps = root / "build/cpp-deps"
    selected = [
        (deps / "boost_math/math-boost-1.87.0/LICENSE", "Boost-Math/LICENSE"),
        (deps / "ta-lib/ta-lib-0.6.4/LICENSE", "TA-Lib/LICENSE"),
        (deps / "opencv/opencv/LICENSE.txt", "OpenCV/LICENSE.txt"),
        (deps / "opencv/opencv/LICENSE_FFMPEG.txt", "OpenCV/LICENSE_FFMPEG.txt"),
        (deps / "onnxruntime/onnxruntime-win-x64-1.32.0/LICENSE", "ONNX-Runtime/LICENSE"),
        (deps / "onnxruntime/onnxruntime-win-x64-1.32.0/ThirdPartyNotices.txt", "ONNX-Runtime/ThirdPartyNotices.txt"),
        (root / "packaging/licenses/LightGBM-LICENSE.txt", "LightGBM/LICENSE.txt"),
    ]
    selected += [(path, "Eigen/" + path.name) for path in sorted((deps / "eigen/eigen-3.4.0").glob("COPYING.*"))]
    selected += [(path, "OpenCV/components/" + relative.as_posix())
                 for path, relative in _files(deps / "opencv/opencv/build/etc/licenses")]
    for path, target in selected:
        if not path.is_file():
            raise RuntimeError("Required dependency notice is missing: " + str(path))
        yield target, path.read_bytes()


def payload(root=ROOT):
    result = {}
    for path, relative in _files(root / "quantlab"):
        if relative.parts[0] == "_bundle":
            continue
        result["quantlab/" + relative.as_posix()] = path.read_bytes()
        result["quantlab/_bundle/quantlab/" + relative.as_posix()] = path.read_bytes()
    for name in RESOURCE_FOLDERS:
        for path, relative in _files(root / name):
            result["quantlab/_bundle/" + name + "/" + relative.as_posix()] = path.read_bytes()
    for name in ("README.md", "CMakeLists.txt", "requirements-solver.txt", ".env.example", "Start-QuantLab2.ps1",
                 "Install-QuantLab2.ps1", "quantlab.ps1", "quant_research_platform_plan_with_data_sources.md"):
        result["quantlab/_bundle/" + name] = (root / name).read_bytes()
    for name in BINARIES:
        path = root / "build" / name
        if not path.is_file():
            raise RuntimeError("Build the native and desktop executables before packaging: " + name)
        result["quantlab/_bundle/build/" + name] = path.read_bytes()
    for name, content in licenses(root):
        result["quantlab/_bundle/licenses/" + name] = content
    manifest = {name.removeprefix("quantlab/_bundle/"): hashlib.sha256(data).hexdigest()
                for name, data in sorted(result.items()) if name.startswith("quantlab/_bundle/")}
    marker = {"schema": "quantlab2.python-bundle.v1", "version": version(root), "platform": "win_amd64",
              "python": ">=3.12", "files": manifest,
              "requirements": {"cpu": "x86-64 with AVX2", "os": "Windows", "solver_extra": ["numpy==2.5.4", "scipy==1.18.1"],
                               "custom_node_compilation": "MSVC C++20 Build Tools", "isolated_research": "Docker Linux containers"}}
    result["quantlab/_bundle/python-bundle.json"] = (json.dumps(marker, indent=2) + "\n").encode()
    return result


def metadata(root=ROOT):
    return ("Metadata-Version: 2.3\nName: quantlab2\nVersion: " + version(root)
            + "\nSummary: QuantLab2 full research platform with a native C++20 engine\n"
            "Requires-Python: >=3.12\nClassifier: Operating System :: Microsoft :: Windows\n"
            "Classifier: Programming Language :: Python :: 3\nClassifier: Programming Language :: C++\n"
            "Project-URL: Repository, https://github.com/arkonique/quantlab2\n"
            "Project-URL: Documentation, https://github.com/arkonique/quantlab2/blob/main/docs/SDK_PACKAGES.md\n"
            "Provides-Extra: solver\nProvides-Extra: full\n"
            "Requires-Dist: numpy==2.5.4; extra == 'solver' or extra == 'full'\n"
            "Requires-Dist: scipy==1.18.1; extra == 'solver' or extra == 'full'\n"
            "Description-Content-Type: text/markdown\n\n" + (root / "docs/SDK_PACKAGES.md").read_text(encoding="utf-8"))


def metadata_files(root=ROOT):
    return {"METADATA": metadata(root).encode(),
            "WHEEL": ("Wheel-Version: 1.0\nGenerator: QuantLab2\nRoot-Is-Purelib: false\nTag: " + TAG + "\n").encode(),
            "entry_points.txt": b"[console_scripts]\nquantlab2 = quantlab.cli:main\n"}


def _write_archive(target, contents):
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(contents.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    root = ROOT
    output = Path(wheel_directory).resolve()
    output.mkdir(parents=True, exist_ok=True)
    name = "quantlab2-" + version(root) + "-" + TAG + ".whl"
    contents = payload(root)
    dist = "quantlab2-" + version(root) + ".dist-info/"
    contents.update({dist + key: data for key, data in metadata_files(root).items()})
    records = io.StringIO(newline="")
    writer = csv.writer(records, lineterminator="\n")
    for path, data in sorted(contents.items()):
        encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
        writer.writerow((path, "sha256=" + encoded, str(len(data))))
    writer.writerow((dist + "RECORD", "", ""))
    contents[dist + "RECORD"] = records.getvalue().encode()
    _write_archive(output / name, contents)
    verify_wheel(output / name)
    return name


def verify_wheel(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or archive.testzip() is not None:
            raise ValueError("Wheel contains duplicate or damaged entries")
        record = next(name for name in names if name.endswith(".dist-info/RECORD"))
        rows = list(csv.reader(io.StringIO(archive.read(record).decode())))
        if {row[0] for row in rows} != set(names):
            raise ValueError("Wheel RECORD does not cover the exact archive")
        for name, expected, size in rows:
            if name == record:
                continue
            data = archive.read(name)
            actual = "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            if expected != actual or size != str(len(data)):
                raise ValueError("Wheel byte verification failed: " + name)
        return {"entries": len(names), "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()}


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    name = "quantlab2-" + version() + ".dist-info"
    folder = Path(metadata_directory) / name
    folder.mkdir(parents=True, exist_ok=True)
    for relative, content in metadata_files().items():
        (folder / relative).write_bytes(content)
    return name


def get_requires_for_build_wheel(config_settings=None):
    return []


def build_sdist(sdist_directory, config_settings=None):
    """Source builds require the same prepared native dependencies as a checkout."""
    name = "quantlab2-" + version()
    target = Path(sdist_directory) / (name + ".tar.gz")
    target.parent.mkdir(parents=True, exist_ok=True)
    files = {}
    for folder in ("quantlab", *RESOURCE_FOLDERS, "sdk", "packaging", "tests"):
        for path, relative in _files(ROOT / folder):
            if "_bundle" not in relative.parts:
                files[folder + "/" + relative.as_posix()] = path
    for relative in ("pyproject.toml", "README.md", "CMakeLists.txt", "requirements-solver.txt", ".env.example",
                     "Start-QuantLab2.ps1", "Install-QuantLab2.ps1", "quantlab.ps1", "quant_research_platform_plan_with_data_sources.md"):
        files[relative] = ROOT / relative
    with target.open("xb") as stream, tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for relative, path in sorted(files.items()):
            archive.add(path, arcname=name + "/" + relative, recursive=False)
        content = metadata().encode()
        info = tarfile.TarInfo(name + "/PKG-INFO")
        info.size = len(content)
        info.mtime = 0
        archive.addfile(info, io.BytesIO(content))
    return target.name
