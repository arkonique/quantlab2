"""Offline, artifact-backed research jobs in an explicitly built Linux image.

The host accepts data, never user paths. Outputs cross the boundary as checked
tar bytes, not an archive extracted into the user's filesystem.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import uuid

RECIPE = Path(__file__).resolve().parents[1] / "runtime" / "research"
TAG = "quantlab2-research:1"
MAX_INPUT_BYTES = 512 * 1024 * 1024
MAX_ASSET_BYTES = 256 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_LOG_BYTES = 1024 * 1024
MAX_FILES = 128
POLICY = {
    "network": "none", "user": "65534:65534", "read_only_root": True,
    "input_mount": "read_only", "host_fallback": False,
    "drop_capabilities": "ALL", "no_new_privileges": True,
    "pids_limit": 128, "memory_bytes": 2 * 1024**3, "cpus": 2,
    "max_timeout_seconds": 300, "max_input_bytes": MAX_INPUT_BYTES,
    "max_asset_bytes": MAX_ASSET_BYTES, "max_output_bytes": MAX_OUTPUT_BYTES,
    "max_file_bytes": MAX_FILE_BYTES, "max_files": MAX_FILES,
    "stdout_stderr_combined_bytes": MAX_LOG_BYTES,
    "container_logging": "none", "output_collection": "paused_producer_readonly_tmpfs_volume_collector_checked_tar",
}
_EXTENSIONS = {
    ".csv": "text/csv", ".json": "application/json", ".geojson": "application/geo+json",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".tif": "image/tiff", ".tiff": "image/tiff", ".parquet": "application/vnd.apache.parquet",
}
_ASSET_TYPES = set(_EXTENSIONS.values()) | {"application/octet-stream", "text/plain", "application/pdf", "application/xml", "text/xml"}


class RuntimeUnavailable(RuntimeError):
    """The required engine or locally verified image is not ready."""


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError, OverflowError) as error:
        raise ValueError("Research data must be finite JSON") from error


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(data):
    try:
        result = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
        _canonical(result)
        return result
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ValueError("Artifact must contain finite UTF-8 JSON") from error


def _name(value):
    if not isinstance(value, str) or len(value) > 160 or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. /-]*", value):
        raise ValueError("Artifact names must be bounded relative names")
    parts = PurePosixPath(value).parts
    if not parts or len(parts) > 6 or any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in parts) or str(PurePosixPath(value)) != value:
        raise ValueError("Artifact paths must be canonical relative names")
    if any(re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part, flags=re.I) for part in parts):
        raise ValueError("Artifact names must not be reserved device names")
    return value


def _collides(name, prior_names):
    """Host staging and later downloads must agree on Windows path identity."""
    parts = name.split("/")
    for prior in prior_names:
        previous = prior.split("/")
        for current, old in zip(parts, previous):
            if current.casefold() != old.casefold():
                break
            if current != old:
                return True
        folded, old_folded = name.casefold(), prior.casefold()
        if folded == old_folded or folded.startswith(old_folded + "/") or old_folded.startswith(folded + "/"):
            return True
    return False


def _home(runtime_home):
    if runtime_home is None:
        runtime_home = os.environ.get("QUANTLAB_HOME") or Path(__file__).resolve().parents[1] / ".quantlab"
    return Path(runtime_home).resolve() / "research-runtime"


def _recipe():
    names = ("Dockerfile", "requirements.direct", "requirements-linux-amd64.lock", "image.json", "sql_runner.py")
    hashes = {}
    for name in names:
        path = RECIPE / name
        if path.is_symlink() or not path.is_file():
            raise RuntimeUnavailable("The research image recipe is missing or unsafe")
        hashes[name] = _sha(path.read_bytes())
    return {"files": hashes, "sha256": _sha(_canonical(hashes))}


def _process(command, timeout=30, limit=MAX_LOG_BYTES):
    """Bound both pipes, including binary tar output, and hide Windows helpers."""
    start = time.monotonic()
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, shell=False,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as error:
        raise RuntimeUnavailable("Docker could not be started") from error
    buffers = [bytearray(), bytearray()]
    total = [0]
    guard = threading.Lock()
    overflow = threading.Event()

    def drain(stream, index):
        try:
            while chunk := stream.read(65536):
                with guard:
                    remaining = max(0, limit - len(buffers[0]) - len(buffers[1]))
                    buffers[index].extend(chunk[:remaining])
                    total[0] += len(chunk)
                    if total[0] > limit:
                        overflow.set()
        finally:
            stream.close()

    threads = [threading.Thread(target=drain, args=(stream, index), daemon=True)
               for index, stream in enumerate((process.stdout, process.stderr))]
    for thread in threads:
        thread.start()
    timed_out = False
    while process.poll() is None:
        if overflow.is_set() or time.monotonic() - start > timeout:
            timed_out = not overflow.is_set()
            process.kill()
            break
        time.sleep(.025)
    process.wait()
    for thread in threads:
        thread.join(timeout=3)
    return {"returncode": process.returncode, "stdout": bytes(buffers[0]), "stderr": bytes(buffers[1]),
            "timeout": timed_out, "overflow": overflow.is_set(), "elapsed_seconds": round(time.monotonic() - start, 6)}


def _docker(*arguments, timeout=30, limit=MAX_LOG_BYTES):
    binary = shutil.which("docker")
    if not binary:
        raise RuntimeUnavailable("Docker is required; no host execution fallback is available")
    return _process([binary, *arguments], timeout=timeout, limit=limit)


def _control(*arguments, timeout=30):
    result = _docker(*arguments, timeout=timeout)
    if result["returncode"] or result["timeout"] or result["overflow"]:
        raise RuntimeUnavailable("The research container operation failed")
    return result["stdout"]


def _inspect(image):
    try:
        values = json.loads(_control("image", "inspect", image, timeout=15))
        item = values[0]
        if item.get("Os") != "linux" or item.get("Architecture") != "amd64" or not re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("Id", "")):
            raise ValueError()
        return item
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise RuntimeUnavailable("The research image identity could not be verified") from error


def _identity(runtime_home=None):
    recipe = _recipe()
    path = _home(runtime_home) / "image-receipt.json"
    try:
        if path.is_symlink() or path.stat().st_size > 256 * 1024:
            raise ValueError()
        receipt = _json(path.read_bytes())
        if receipt.get("schema") != "quantlab2.research-image-build.v1" or receipt.get("recipe") != recipe:
            raise ValueError()
        image = _inspect(receipt["image_id"])
        if image.get("Config", {}).get("Labels", {}).get("org.quantlab2.research.profile") != recipe["sha256"]:
            raise ValueError()
        return receipt
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RuntimeUnavailable("Build the optional research image before running scripts") from error


def status(*, runtime_home=None):
    """Readiness only: never pull, build, install or run user code."""
    try:
        receipt = _identity(runtime_home)
        return {"ready": True, "status": "ready", "image_id": receipt["image_id"], "recipe": receipt["recipe"],
                "languages": ["python", "cpp", "sql"], "packages": receipt["packages"], "policy": dict(POLICY)}
    except RuntimeUnavailable as error:
        return {"ready": False, "status": "not_ready", "message": str(error), "languages": ["python", "cpp", "sql"], "policy": dict(POLICY)}


def build_image(*, runtime_home=None, progress=None):
    """Explicit networked recipe build; user scripts are never present here."""
    recipe = _recipe()
    if progress:
        progress("Building the pinned research image with the existing Docker engine.")
    result = _docker("build", "--platform", "linux/amd64", "--pull=false", "--build-arg", "PROFILE_SHA256=" + recipe["sha256"],
                     "--tag", TAG, str(RECIPE), timeout=1800, limit=8 * 1024 * 1024)
    if result["returncode"] or result["timeout"] or result["overflow"]:
        # Build output contains only the fixed official recipe; retain bounded diagnostics for the caller.
        raise RuntimeUnavailable("Research image build failed: " + result["stderr"].decode("utf-8", "replace")[-3000:])
    image = _inspect(TAG)
    if image.get("Config", {}).get("Labels", {}).get("org.quantlab2.research.profile") != recipe["sha256"]:
        raise RuntimeUnavailable("The built image recipe label did not match")
    check = "import importlib,json,importlib.metadata as m; names=['numpy','scipy','pandas','statsmodels','sklearn','cvxpy','duckdb','matplotlib','pyarrow','PIL','cv2','rasterio','shapely','pyproj','geopandas','nltk','pypdf']; [importlib.import_module(n) for n in names]; print(json.dumps({n:m.version(n) for n in ['numpy','scipy','pandas','statsmodels','scikit-learn','cvxpy','duckdb','matplotlib','pyarrow','Pillow','opencv-python-headless','rasterio','shapely','pyproj','geopandas','nltk','pypdf']},sort_keys=True))"
    packages = _json(_control("run", "--rm", "--pull=never", "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                              "--memory", "2g", "--pids-limit", "128", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m,mode=1777", image["Id"], "python", "-I", "-B", "-c", check, timeout=120))
    receipt = {"schema": "quantlab2.research-image-build.v1", "image_id": image["Id"], "recipe": recipe,
               "packages": packages, "platform": "linux/amd64", "validation_scope": "all_17_package_imports_offline; job tests recorded separately"}
    destination = _home(runtime_home)
    destination.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise RuntimeUnavailable("Research image receipt directory must not be a link")
    temporary = destination / (".image-" + uuid.uuid4().hex + ".json")
    temporary.write_bytes(_canonical(receipt))
    os.replace(temporary, destination / "image-receipt.json")
    if progress:
        progress("The pinned image passed its offline package import checks.")
    return {"status": "ready", "ready": True, **receipt}


def _stage(path, code, language, inputs, datasets, assets):
    if not isinstance(code, str) or not code.strip() or len(code.encode("utf-8")) > 1024 * 1024 or "\x00" in code:
        raise ValueError("Script must contain 1 to 1048576 UTF-8 bytes without NUL")
    if language not in ("python", "cpp", "sql"):
        raise ValueError("Language must be python, cpp or sql")
    parameters = _canonical({} if inputs is None else inputs)
    if len(parameters) > 1024 * 1024:
        raise ValueError("Research parameters exceed 1 MiB")
    if not isinstance(datasets, (list, tuple)) or len(datasets) > 64 or not isinstance(assets, (list, tuple)) or len(assets) > 128:
        raise ValueError("Research dataset or asset count exceeds its limit")
    files = {"input.json": parameters, "script." + {"python": "py", "cpp": "cpp", "sql": "sql"}[language]: code.encode("utf-8"),
             "sql_runner.py": (RECIPE / "sql_runner.py").read_bytes()}
    manifest = {"schema": "quantlab2.research-input.v1", "parameters_path": "/data/input.json", "datasets": [], "assets": []}
    identifiers = set()
    for index, dataset in enumerate(datasets):
        if not isinstance(dataset, dict) or set(dataset) - {"id", "records_hash", "raw_hash", "records", "raw"}:
            raise ValueError("Research datasets contain unsupported fields")
        identifier = dataset.get("id")
        if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identifier) or identifier in identifiers:
            raise ValueError("Dataset IDs must be unique simple names")
        _name(identifier)
        if not isinstance(dataset.get("records"), list) or any(not isinstance(row, dict) for row in dataset["records"]):
            raise ValueError("Dataset records must be JSON objects")
        if identifier.casefold() in {value.casefold() for value in identifiers}:
            raise ValueError("Dataset IDs must not collide on a case-insensitive filesystem")
        identifiers.add(identifier)
        entry = {"id": identifier, "sql_table": "dataset_" + str(index + 1)}
        for field in ("records", "raw"):
            if field not in dataset:
                raise ValueError("Each research dataset needs both raw and normalized data")
            data = _canonical(dataset[field])
            checksum = _sha(data)
            if dataset.get(field + "_hash") != checksum:
                raise ValueError("Research dataset hash mismatch")
            relative = "datasets/" + identifier + "/" + field + ".json"
            files[relative] = data
            entry[field + "_path"] = "/data/" + relative
            entry[field + "_hash"] = checksum
        manifest["datasets"].append(entry)
    names = set()
    for asset in assets:
        if not isinstance(asset, dict) or set(asset) - {"name", "data", "media_type", "mime_type", "sha256", "dataset_id"}:
            raise ValueError("Research assets contain unsupported fields")
        name = _name(asset.get("name"))
        if _collides(name, names) or asset.get("dataset_id") not in identifiers:
            raise ValueError("Asset names must be unique and reference a selected dataset")
        names.add(name)
        data = asset.get("data")
        media = asset.get("media_type", asset.get("mime_type"))
        if not isinstance(data, bytes) or len(data) > MAX_ASSET_BYTES or media not in _ASSET_TYPES or _sha(data) != asset.get("sha256"):
            raise ValueError("Research asset bytes, type, size or hash are invalid")
        files["assets/" + name] = data
        manifest["assets"].append({"name": name, "path": "/data/assets/" + name, "media_type": media, "sha256": asset["sha256"], "dataset_id": asset["dataset_id"], "bytes": len(data)})
    files["manifest.json"] = _canonical(manifest)
    if sum(map(len, files.values())) > MAX_INPUT_BYTES:
        raise ValueError("Research input exceeds 512 MiB")
    for name, data in files.items():
        output = path / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
        output.chmod(0o644)
    for directory in sorted((p for p in path.rglob("*") if p.is_dir()), reverse=True):
        directory.chmod(0o755)
    path.chmod(0o755)
    return manifest, {name: _sha(data) for name, data in files.items()}


def _table_csv(data):
    try:
        stream = io.StringIO(data.decode("utf-8-sig"), newline="")
        reader = csv.reader(stream, strict=True)
        columns = next(reader)
        if not 1 <= len(columns) <= 1024 or len(set(columns)) != len(columns) or any(not column or len(column) > 256 or any(ord(c) < 32 for c in column) for column in columns):
            raise ValueError("CSV requires unique nonempty bounded columns")
        count = 0
        for row in reader:
            if len(row) != len(columns) or any(len(cell) > 1024 * 1024 or "\x00" in cell for cell in row):
                raise ValueError("CSV rows must match the header and cell limits")
            count += 1
            if count > 1000000:
                raise ValueError("CSV exceeds one million rows")
        return {"columns": columns, "row_count": count, "validation": "utf8_csv_structure"}
    except (UnicodeError, csv.Error, StopIteration) as error:
        raise ValueError("Artifact is not valid bounded UTF-8 CSV") from error


def _artifact(name, data, declaration):
    suffix = PurePosixPath(name).suffix.lower()
    media = _EXTENSIONS.get(suffix)
    if not media:
        raise ValueError("Output type is not an allowed inert artifact")
    schema = None
    if suffix == ".csv":
        schema = _table_csv(data)
    elif suffix in (".json", ".geojson"):
        parsed = _json(data)
        if suffix == ".geojson" and (not isinstance(parsed, dict) or parsed.get("type") not in {"FeatureCollection", "Feature", "Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon", "GeometryCollection"}):
            raise ValueError("GeoJSON requires a geometry or feature type")
        if isinstance(parsed, list) and parsed and all(isinstance(row, dict) for row in parsed):
            keys = list(parsed[0])
            if len(parsed) > 1000000 or len(keys) > 1024 or any(set(row) != set(keys) or any(isinstance(v, (dict, list)) for v in row.values()) for row in parsed):
                raise ValueError("JSON tables require consistent scalar columns")
            schema = {"columns": keys, "row_count": len(parsed), "validation": "finite_json_table"}
    elif suffix == ".png" and not (data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 33 and data[12:16] == b"IHDR"):
        raise ValueError("PNG signature is invalid")
    elif suffix in (".jpg", ".jpeg") and not (data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")):
        raise ValueError("JPEG signature is invalid")
    elif suffix in (".tif", ".tiff") and not data.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")):
        raise ValueError("TIFF signature is invalid")
    elif suffix == ".parquet" and not (len(data) >= 12 and data.startswith(b"PAR1") and data.endswith(b"PAR1")):
        raise ValueError("Parquet signature is invalid")
    kind = declaration.get("kind", "table" if schema else "image" if media.startswith("image/") else "file")
    if kind not in {"table", "feature_table", "plot", "image", "file"} or kind in {"table", "feature_table"} and schema is None:
        raise ValueError("Declared output kind must match a validated table or inert file")
    artifact = {"name": name, "media_type": media, "data": data, "sha256": _sha(data), "bytes": len(data), "kind": kind,
                "validation_scope": schema["validation"] if schema else "finite_json" if suffix in (".json", ".geojson") else "file_signature_and_hash"}
    if schema:
        artifact["schema"] = schema
    return artifact


def _artifacts(archive):
    files = {}
    seen = set()
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
            for member in source:
                name = member.name
                if name in (".", "./") and member.isdir():
                    continue
                if name.startswith("./"):
                    name = name[2:]
                if member.isdir():
                    _name(name.rstrip("/"))
                    continue
                name = _name(name)
                collision = _collides(name, seen)
                if not member.isfile() or member.issym() or member.islnk() or collision or member.size < 0 or member.size > MAX_FILE_BYTES:
                    raise ValueError("Output archive contains an unsafe entry")
                seen.add(name)
                total += member.size
                if len(seen) > MAX_FILES + 1 or total > MAX_OUTPUT_BYTES:
                    raise ValueError("Research artifacts exceed their count or byte limit")
                stream = source.extractfile(member)
                data = stream.read(member.size + 1) if stream else b""
                if len(data) != member.size:
                    raise ValueError("Output archive entry is truncated")
                files[name] = data
    except (tarfile.TarError, OSError) as error:
        raise ValueError("Research output is not a valid tar stream") from error
    declarations = {}
    metrics = {}
    if "manifest.json" in files:
        description = _json(files.pop("manifest.json"))
        if not isinstance(description, dict) or set(description) - {"artifacts", "metrics"}:
            raise ValueError("Output manifest has unsupported fields")
        entries = description.get("artifacts", [])
        metrics = description.get("metrics", {})
        if not isinstance(entries, list) or len(entries) > MAX_FILES or not isinstance(metrics, dict) or len(metrics) > 100:
            raise ValueError("Output manifest exceeds its limits")
        for key, value in metrics.items():
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", key) or type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError("Output metrics must be finite named numbers")
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) - {"name", "kind"}:
                raise ValueError("Output declaration has unsupported fields")
            name = _name(entry.get("name"))
            if name not in files or name in declarations:
                raise ValueError("Output declaration must reference one actual file")
            declarations[name] = entry
    if len(files) > MAX_FILES:
        raise ValueError("Research output contains too many files")
    return [_artifact(name, files[name], declarations.get(name, {})) for name in sorted(files)], metrics


def run_script(code, *, language="python", inputs=None, datasets=(), assets=(), timeout_seconds=30, runtime_home=None):
    """Execute explicitly selected bytes and return verified, inert artifacts."""
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= POLICY["max_timeout_seconds"]:
        raise ValueError("Research timeout must be an integer from 1 to 300 seconds")
    started = time.monotonic()
    container = "quantlab-research-" + uuid.uuid4().hex
    volume = container + "-outputs"
    collector = container + "-collector"
    receipt = {"schema": "quantlab2.research-run.v1", "language": language, "timeout_seconds": timeout_seconds,
               "policy": dict(POLICY), "status": "failed", "stdout": "", "stderr": "", "exit_code": None,
               "artifacts": [], "metrics": {}, "cleanup_complete": False}
    receipt["runtime_sha256"] = _sha(Path(__file__).read_bytes())
    artifacts = []
    created = False
    volume_created = False
    collector_created = False
    with tempfile.TemporaryDirectory(prefix="quantlab-research-") as temporary:
        path = Path(temporary) / "data"
        path.mkdir()
        manifest, hashes = _stage(path, code, language, inputs, datasets, assets)
        identity = _identity(runtime_home)
        receipt.update(image_id=identity["image_id"], recipe=identity["recipe"], input_manifest=manifest,
                       input_hashes=hashes, code_sha256=_sha(code.encode("utf-8")))
        try:
            _control("volume", "create", "--driver", "local", "--opt", "type=tmpfs", "--opt", "device=tmpfs",
                     "--opt", "o=size=134217728,mode=1777,nosuid,nodev,noexec", volume)
            volume_created = True
            _control("create", "--pull=never", "--name", container, "--network", "none", "--user", "65534:65534", "--read-only",
                     "--mount", "type=bind,source=" + str(path) + ",target=/data,readonly",
                     "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
                     "--tmpfs", "/work:rw,exec,nosuid,nodev,size=256m,mode=1777",
                     "--mount", "type=volume,source=" + volume + ",target=/outputs,volume-nocopy",
                     "--env", "QUANTLAB_OUTPUT=/outputs", "--env", "HOME=/tmp", "--env", "MPLCONFIGDIR=/tmp/matplotlib",
                     "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--pids-limit", "128",
                     "--memory", "2g", "--memory-swap", "2g", "--cpus", "2", "--ulimit", "nofile=256:256",
                     "--ipc", "none", "--log-driver", "none", "--stop-timeout", "1", "--entrypoint", "python", identity["image_id"],
                     "-I", "-B", "-c", "import time; time.sleep(420)")
            created = True
            _control("start", container)
            deadline = time.monotonic() + timeout_seconds
            logs = [bytearray(), bytearray()]
            commands = [["python", "-I", "-B", "-u", "/data/script.py"]] if language == "python" else [["python", "-I", "-B", "-u", "/data/sql_runner.py"]] if language == "sql" else [
                ["g++", "-std=c++20", "-O2", "-pthread", "-I/usr/include/eigen3", "/data/script.cpp", "-o", "/work/program"], ["/work/program"]]
            result = None
            for command in commands:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    receipt["status"] = "timeout"
                    break
                result = _docker("exec", container, *command, timeout=remaining, limit=max(0, MAX_LOG_BYTES - len(logs[0]) - len(logs[1])))
                logs[0].extend(result["stdout"])
                logs[1].extend(result["stderr"])
                receipt["exit_code"] = result["returncode"]
                if result["overflow"] or result["timeout"] or result["returncode"]:
                    receipt["status"] = "output_limit" if result["overflow"] else "timeout" if result["timeout"] else "failed"
                    break
            else:
                _control("pause", container, timeout=15)
                # Docker's archive API omits tmpfs mounts. A separate read-only
                # collector sees the same bounded volume while the producer is frozen.
                collector_created = True
                copied = _docker("run", "--pull=never", "--name", collector, "--network", "none", "--read-only", "--user", "65534:65534",
                                 "--mount", "type=volume,source=" + volume + ",target=/outputs,readonly,volume-nocopy",
                                 "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--pids-limit", "16",
                                 "--memory", "256m", "--memory-swap", "256m", "--cpus", "1", "--log-driver", "none",
                                 "--entrypoint", "python", identity["image_id"], "-I", "-B", "-c",
                                 "import sys,tarfile; t=tarfile.open(fileobj=sys.stdout.buffer,mode='w|',dereference=False); t.add('/outputs',arcname='.'); t.close()",
                                 timeout=60, limit=MAX_OUTPUT_BYTES + 2 * 1024 * 1024)
                if copied["returncode"] or copied["overflow"] or copied["timeout"]:
                    raise ValueError("Research output could not be collected within its limits")
                artifacts, metrics = _artifacts(copied["stdout"])
                receipt.update(status="succeeded", metrics=metrics)
            receipt["stdout"] = logs[0].decode("utf-8", "replace")
            receipt["stderr"] = logs[1].decode("utf-8", "replace")
        except ValueError as error:
            receipt.update(status="artifact_error", message=str(error))
            artifacts = []
        except RuntimeUnavailable as error:
            receipt.update(status="infrastructure_error", message=str(error))
            artifacts = []
        finally:
            cleanup = []
            for active, arguments in ((collector_created, ("rm", "--force", collector)),
                                      (created, ("rm", "--force", container)),
                                      (volume_created, ("volume", "rm", volume))):
                if active:
                    try:
                        removed = _docker(*arguments, timeout=20)
                        cleanup.append(removed["returncode"] == 0 and not removed["timeout"])
                    except RuntimeUnavailable:
                        cleanup.append(False)
            receipt["cleanup_complete"] = bool(cleanup) and all(cleanup)
            receipt["elapsed_seconds"] = round(time.monotonic() - started, 6)
            receipt["artifacts"] = [{key: value for key, value in artifact.items() if key != "data"} for artifact in artifacts]
            receipt["receipt_hash"] = _sha(_canonical(receipt))
    return {"receipt": receipt, "artifacts": artifacts}
