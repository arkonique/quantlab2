"""Hash-verified application runtime snapshots for exact retained-image replay."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import types

from .store import canonical, digest

FILES = ("Dockerfile", "requirements.direct", "requirements-linux-amd64.lock", "image.json", "sql_runner.py")
SCHEMA = "quantlab2.research-runtime-archive.v1"


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _identity(receipt):
    recipe = receipt.get("recipe")
    if (not _hash(receipt.get("runtime_sha256")) or not isinstance(receipt.get("image_id"), str)
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", receipt["image_id"]) or not isinstance(recipe, dict)
            or set(recipe) != {"files", "sha256"} or not isinstance(recipe["files"], dict)
            or set(recipe["files"]) != set(FILES) or any(not _hash(value) for value in recipe["files"].values())
            or digest(recipe["files"]) != recipe.get("sha256")):
        raise RuntimeError("Retained research runtime identity is invalid")
    return {"runtime_sha256": receipt["runtime_sha256"], "recipe": recipe, "image_id": receipt["image_id"]}


def _plain(path, *, directory=False):
    stat = path.stat(follow_symlinks=False)
    if path.is_symlink() or getattr(stat, "st_file_attributes", 0) & 0x400 or (not directory and stat.st_nlink != 1):
        raise RuntimeError("Research runtime archive must not contain links or reparse points")
    if directory and not path.is_dir() or not directory and not path.is_file():
        raise RuntimeError("Research runtime archive has an invalid file type")


def _root(store, *, create=False):
    current = store.home
    for name in ("research-runtime", "archives"):
        current = current / name
        if create:
            current.mkdir(exist_ok=True)
        _plain(current, directory=True)
    return current


def _verify(path, identity):
    _plain(path, directory=True)
    _plain(path / "recipe", directory=True)
    _plain(path / "research-runtime", directory=True)
    expected = {"research_runtime.py": identity["runtime_sha256"], **{"recipe/" + name: value for name, value in identity["recipe"]["files"].items()}}
    for name, checksum in expected.items():
        target = path / name
        _plain(target)
        if target.stat().st_size > 2 * 1024 * 1024 or hashlib.sha256(target.read_bytes()).hexdigest() != checksum:
            raise RuntimeError("Research runtime archive source integrity failure")
    for name in ("archive.json", "research-runtime/image-receipt.json"):
        _plain(path / name)
        if (path / name).stat().st_size > 256 * 1024:
            raise RuntimeError("Research runtime archive metadata exceeds its bound")
    manifest = json.loads((path / "archive.json").read_bytes())
    if (manifest.get("schema") != SCHEMA or manifest.get("identity") != identity
            or digest({key: value for key, value in manifest.items() if key != "receipt_hash"}) != manifest.get("receipt_hash")):
        raise RuntimeError("Research runtime archive metadata integrity failure")
    build = json.loads((path / "research-runtime/image-receipt.json").read_bytes())
    if (digest(build) != manifest.get("build_receipt_hash") or build.get("schema") != "quantlab2.research-image-build.v1"
            or build.get("recipe") != identity["recipe"] or build.get("image_id") != identity["image_id"]):
        raise RuntimeError("Research runtime archive build identity failure")
    return manifest


def capture(store, receipt):
    """Capture only the installed application code/recipe actually used by a run."""
    from . import research_runtime
    identity = _identity(receipt)
    code = Path(research_runtime.__file__).read_bytes()
    if hashlib.sha256(code).hexdigest() != identity["runtime_sha256"] or research_runtime._recipe() != identity["recipe"]:
        raise RuntimeError("Only the exact installed application runtime can create a replay archive")
    build_path = store.home / "research-runtime" / "image-receipt.json"
    _plain(build_path)
    if build_path.stat().st_size > 256 * 1024:
        raise RuntimeError("Research runtime build receipt exceeds its bound")
    build = json.loads(build_path.read_bytes())
    if build.get("schema") != "quantlab2.research-image-build.v1" or build.get("recipe") != identity["recipe"] or build.get("image_id") != identity["image_id"]:
        raise RuntimeError("Research runtime build receipt does not match the saved run")
    root = _root(store, create=True)
    destination = root / digest(identity)
    if destination.exists():
        return _verify(destination, identity)
    temporary = Path(tempfile.mkdtemp(prefix=".archive-", dir=root))
    try:
        (temporary / "recipe").mkdir()
        (temporary / "research-runtime").mkdir()
        (temporary / "research_runtime.py").write_bytes(code)
        for name in FILES:
            (temporary / "recipe" / name).write_bytes((research_runtime.RECIPE / name).read_bytes())
        (temporary / "research-runtime/image-receipt.json").write_bytes(canonical(build))
        manifest = {"schema": SCHEMA, "identity": identity, "build_receipt_hash": digest(build)}
        manifest["receipt_hash"] = digest(manifest)
        (temporary / "archive.json").write_bytes(canonical(manifest))
        _verify(temporary, identity)
        try:
            temporary.rename(destination)
        except FileExistsError:
            _verify(destination, identity)
        return _verify(destination, identity)
    finally:
        # Only the locally generated temporary child can be removed.
        if temporary.exists() and temporary.resolve().is_relative_to(root.resolve()):
            _plain(temporary, directory=True)
            shutil.rmtree(temporary)


def instance(store, receipt):
    """Load a verified application module instance; no imported globals change."""
    identity = _identity(receipt)
    try:
        path = _root(store) / digest(identity)
        _verify(path, identity)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError) as error:
        raise RuntimeError("The exact retained research runtime archive is unavailable or invalid; restore its original application evidence") from error
    module = types.ModuleType("quantlab._retained_runtime_" + digest(identity))
    module.__file__ = str(path / "research_runtime.py")
    module.__package__ = "quantlab"
    code = (path / "research_runtime.py").read_bytes()
    if hashlib.sha256(code).hexdigest() != identity["runtime_sha256"]:
        raise RuntimeError("Retained research runtime changed during verification")
    exec(compile(code, module.__file__, "exec"), module.__dict__)
    module.RECIPE = path / "recipe"
    # Original run_script verifies this fixed receipt and its exact image ID/label.
    return module, path
