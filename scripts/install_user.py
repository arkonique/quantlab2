"""Install a verified portable release without changing the global Python.

The selected ZIP's manifest checks integrity, not publisher authenticity. The
release/SFX distributor must separately verify its published archive checksum.
Optional solver and IBKR Gateway/runtime installation use the network. JSON results
are written to stdout; progress and fixed, credential-free errors use stderr.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import venv
import zipfile


PREFIX = "QuantLab2/"
MANIFEST = "MANIFEST.sha256.json"
SETTINGS = "quantlab-installed.json"
USER_PATHS = "quantlab-user-paths.json"
USER_FOLDERS = ("saves", "cache", "workflows", "custom_nodes", "listeners", "config", "exports", "blobs", "engines")
RUNTIME = "quantlab-installed.py"
MAX_FILES = 20000
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
REQUIRED = {"quantlab/__init__.py", "quantlab/__main__.py", "quantlab/cli.py",
            "quantlab/server.py", "requirements-solver.txt", "build/quantlab-core.exe"}
VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){2}(?:[-+][A-Za-z0-9][A-Za-z0-9.-]*)?\Z")
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}


class InstallerError(RuntimeError):
    """A fixed message safe to show without child-process or credential output."""


class IBKRSetupError(InstallerError):
    def __init__(self, choice):
        message = ("IBKR setup did not finish. QuantLab2 files and keys were retained; "
                   "rerun setup with IBKR selected. Check the network and state-folder "
                   "write permissions. Browser certificate verification and IBKR login stay manual." if choice == "install" else
                   "The IBKR choice could not be saved. QuantLab2 files and keys were retained; "
                   "check the state folder's write permissions and rerun setup.")
        super().__init__(message)
        self.ibkr = {"choice": choice, "status": "failed"}
        if choice == "install":
            self.ibkr["installed"] = False


@dataclass
class Release:
    version: str
    files: dict[str, zipfile.ZipInfo]
    hashes: dict[str, str]
    manifest_hash: str


def _progress(message):
    print(message, file=sys.stderr, flush=True)


def _digest_file(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _absolute(path):
    # Do not resolve first: that would hide an existing junction or symlink.
    return Path(os.path.abspath(os.path.expanduser(os.fspath(path))))


def _safe_existing_path(path):
    for item in reversed((path, *path.parents)):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise InstallerError("Installation paths cannot contain symlinks or reparse points.")
        if item != path and not stat.S_ISDIR(info.st_mode):
            raise InstallerError("An installation path has a file in place of a directory.")


def _saved_state(path, schema):
    _safe_existing_path(path)
    try:
        if not path.is_file() or path.stat().st_size > 16384:
            raise ValueError
        document = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object)
        value = document["state_directory"]
        if (set(document) != {"schema", "state_directory"} or document.get("schema") != schema or not isinstance(value, str) or not value
                or any(ord(c) < 32 for c in value) or not Path(value).is_absolute()):
            raise ValueError
        return _absolute(value)
    except (OSError, ValueError, KeyError, TypeError):
        raise InstallerError("Saved user-folder settings are invalid; restore those settings or choose another install folder.") from None


def default_state_directory(install_root):
    root = _absolute(install_root)
    preference = root / USER_PATHS
    if preference.exists():
        return _saved_state(preference, "quantlab2.user-paths.v1")
    apps = root / "app"
    if apps.is_dir():
        versions = [item for item in apps.iterdir() if item.is_dir() and VERSION.fullmatch(item.name)]
        versions.sort(key=lambda item: tuple(int(n) for n in item.name.split("-")[0].split("+")[0].split(".")), reverse=True)
        for version in versions:
            settings = version / SETTINGS
            if settings.exists():
                return _saved_state(settings, "quantlab2.installed.v1")
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    return _absolute(local / "QuantLab2/state")


def _remember_state(install_root, state):
    """Update only the installer's small preference, never an existing user home."""
    target = install_root / USER_PATHS
    _safe_existing_path(target)
    data = (json.dumps({"schema": "quantlab2.user-paths.v1", "state_directory": str(state)}, indent=2) + "\n").encode()
    if target.exists():
        _saved_state(target, "quantlab2.user-paths.v1")
        if target.read_bytes() == data:
            return
    with tempfile.NamedTemporaryFile(dir=install_root, prefix=".user-paths-", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _relative_name(name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name:
        raise InstallerError("The archive contains an unsafe path.")
    parts = name.split("/")
    if any(not p or p in {".", ".."} or p.endswith((".", " ")) or
           any(ord(c) < 32 for c in p) or p.split(".")[0].upper() in RESERVED
           for p in parts):
        raise InstallerError("The archive contains an unsafe path.")
    return name


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InstallerError("The archive manifest contains duplicate entries.")
        result[key] = value
    return result


def inspect_archive(archive):
    """Validate every name, manifest entry and byte before filesystem writes."""
    infos = archive.infolist()
    if len(infos) > MAX_FILES:
        raise InstallerError("The archive exceeds the installer file limit.")
    files, aliases, total = {}, set(), 0
    for info in infos:
        mode = info.external_attr >> 16
        kind = stat.S_IFMT(mode)
        if (kind not in {0, stat.S_IFREG, stat.S_IFDIR} or
                info.external_attr & 0x400 or info.flag_bits & 1):
            raise InstallerError("The archive contains an unsupported link or encrypted entry.")
        name = info.filename
        if not name.startswith(PREFIX):
            raise InstallerError("The archive must contain one QuantLab2 directory.")
        if name == PREFIX and info.is_dir():
            continue
        relative = _relative_name(name[len(PREFIX):].removesuffix("/") if info.is_dir()
                                  else name[len(PREFIX):])
        alias = relative.casefold()
        if alias in aliases:
            raise InstallerError("The archive contains duplicate or conflicting paths.")
        aliases.add(alias)
        if info.is_dir():
            continue
        if info.file_size > MAX_FILE_BYTES:
            raise InstallerError("The archive exceeds the installer file-size limit.")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise InstallerError("The archive exceeds the installer size limit.")
        files[relative] = info
    if MANIFEST not in files or files[MANIFEST].file_size > 4 * 1024 * 1024:
        raise InstallerError("The archive is missing a valid release manifest.")
    try:
        raw_manifest = archive.read(files[MANIFEST])
        manifest = json.loads(raw_manifest, object_pairs_hook=_unique_object)
    except (UnicodeError, json.JSONDecodeError):
        raise InstallerError("The archive manifest is not valid JSON.") from None
    if not isinstance(manifest, dict) or not REQUIRED.issubset(manifest):
        raise InstallerError("The archive is missing required application files.")
    if set(files) != set(manifest) | {MANIFEST}:
        raise InstallerError("The archive and manifest file inventories differ.")
    lowered = {name.casefold() for name in files}
    for name, digest in manifest.items():
        _relative_name(name)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise InstallerError("The archive manifest contains an invalid checksum.")
        if any(parent.as_posix().casefold() in lowered for parent in Path(name).parents
               if parent.as_posix() != "."):
            raise InstallerError("The archive contains conflicting file and directory paths.")
        with archive.open(files[name]) as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != digest:
            raise InstallerError("An archive file failed its release checksum.")
    init = archive.read(files["quantlab/__init__.py"]).decode("utf-8")
    match = re.search(r'^__version__\s*=\s*[\"\']([^\"\']+)[\"\']\s*$', init, re.MULTILINE)
    if not match or not VERSION.fullmatch(match[1]):
        raise InstallerError("The release has no supported version identifier.")
    hashes = dict(manifest, **{MANIFEST: hashlib.sha256(raw_manifest).hexdigest()})
    return Release(match[1], files, hashes, hashes[MANIFEST])


def _check_file(path, digest):
    _safe_existing_path(path)
    if path.exists() and (not path.is_file() or _digest_file(path) != digest):
        raise InstallerError("An existing installation file differs; choose another install root.")


def _new_file(path, source):
    """Atomically publish a complete new file, never replace a different file."""
    _safe_existing_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".quantlab-install-", dir=path.parent,
                                         delete=False) as stream:
            temporary = Path(stream.name)
            if isinstance(source, bytes):
                stream.write(source)
            else:
                while chunk := source.read(1024 * 1024):
                    stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            # Windows rename fails if the target exists. POSIX link provides
            # the same no-clobber guarantee, unlike POSIX rename.
            if os.name == "nt":
                os.rename(temporary, path)
            else:
                os.link(temporary, path)
        except FileExistsError:
            _check_file(path, _digest_file(temporary))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _environment():
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PYTHON", "PIP_"))}
    # pip honors this even with --isolated; it suppresses all configuration
    # files, including global extra indexes and trusted-host overrides.
    env["PIP_CONFIG_FILE"] = os.devnull
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _run(command, cwd, message, timeout=900, *, input_data=None):
    stream = {"stdin": subprocess.DEVNULL} if input_data is None else {"input": input_data}
    result = subprocess.run(command, cwd=cwd, env=_environment(), **stream,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise InstallerError(message)
    return result


def ibkr_choice(state_home):
    """Read installer preferences without creating state or opening the vault."""
    home = _absolute(state_home)
    managed = (home / "ibkr-gateway/managed.json").is_file()
    database = home / "registry.sqlite3"
    enabled, connection = None, False
    if database.is_file():
        try:
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                row = db.execute("SELECT value FROM settings WHERE key='ibkr_enabled'").fetchone()
                enabled = json.loads(row[0]) if row else None
                if enabled is not None and type(enabled) is not bool:
                    raise ValueError("Invalid IBKR preference")
                connection = db.execute("SELECT 1 FROM connections WHERE source_id='ibkr_gateway'").fetchone() is not None
        except (sqlite3.Error, ValueError, OSError):
            return {"existing": True, "enabled": False, "managed": managed, "readable": False,
                    "preference_set": True, "connection": False}
    existing = enabled is not None or managed or connection
    return {"existing": existing, "enabled": enabled is True or enabled is not False and (managed or connection),
            "managed": managed, "readable": True, "preference_set": enabled is not None,
            "connection": connection}


IBKR_SETUP_CODE = '''import json,re,sys
from quantlab.store import Store
payload=json.load(sys.stdin)
home=payload['state_home']
try:
    if payload['choice']=='disabled':
        Store(home).set_setting('ibkr_enabled',False)
        result={'choice':'disabled','status':'disabled','enabled':False}
    else:
        from quantlab import ibkr_gateway
        from quantlab.service import Service
        report=ibkr_gateway.install(home,progress=lambda message:print(message,file=sys.stderr,flush=True))
        if not isinstance(report,dict) or report.get('installed') is not True:raise RuntimeError('Incomplete Gateway install')
        credentials=report.get('credentials',{})
        if not isinstance(credentials,dict) or set(credentials)!={'port','tls_certificate_sha256'}:raise ValueError('Invalid Gateway credentials')
        port,pin=credentials['port'],credentials['tls_certificate_sha256']
        if not isinstance(port,str) or not re.fullmatch(r'[0-9]{1,5}',port) or not 1<=int(port)<=65535:raise ValueError('Invalid Gateway port')
        if not isinstance(pin,str) or not re.fullmatch(r'[0-9a-fA-F]{64}',pin):raise ValueError('Invalid Gateway certificate pin')
        credentials={'port':str(int(port)),'tls_certificate_sha256':pin.lower()}
        service=Service(home)
        service.save_connection({'source_id':'ibkr_gateway','credentials':credentials,'preserve_credentials':False,
            'session_auth':{'auth_kind':'browser_session','session_login_url':'https://localhost:'+str(credentials['port']),
                            'manual_instructions':'Verify the local Gateway certificate in your browser, sign in and complete MFA.'},
            'entitlement':{'personal_use':True,'storage':True,'display':True,'redistribution':False}})
        service.store.set_setting('ibkr_enabled',True)
        result={'choice':'install','status':'installed','installed':True,'enabled':True,'managed':True}
    print(json.dumps(result),flush=True)
except Exception:
    print(json.dumps({'status':'failed'}),flush=True)
    raise SystemExit(1)
'''


def configure_ibkr(installed, python, state_home, choice):
    original_choice = choice
    if choice == "keep":
        previous = ibkr_choice(state_home)
        if previous["preference_set"] or previous["connection"]:
            return {"choice": "keep", "status": "unchanged", **previous}
        choice = "disabled"
    _progress("Installing the optional IBKR Gateway and private Java runtime." if choice == "install"
              else "Disabling IBKR; saved connection fields and Gateway files are retained.")
    payload = json.dumps({"state_home": str(state_home), "choice": choice}).encode()
    try:
        completed = _run([str(python), "-E", "-s", "-X", "utf8", "-c", IBKR_SETUP_CODE], installed,
                         "IBKR setup did not finish.", input_data=payload)
        result = json.loads(completed.stdout)
        expected = "installed" if choice == "install" else "disabled"
        if (not isinstance(result, dict) or result.get("choice") != choice or result.get("status") != expected
                or result.get("enabled") is not (choice == "install")
                or choice == "install" and result.get("installed") is not True):
            raise ValueError("Incomplete IBKR setup report")
    except (InstallerError, OSError, ValueError, subprocess.SubprocessError):
        raise IBKRSetupError(original_choice) from None
    safe = {key: result[key] for key in ("choice", "status", "enabled", "installed", "managed") if key in result}
    if original_choice == "keep":
        safe.update(choice="keep", defaulted=True)
    return safe


def _venv_python(folder):
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_environment(installed):
    folder = installed / ".venv"
    python = _venv_python(folder)
    _safe_existing_path(folder)
    _safe_existing_path(python)
    if not python.is_file():
        _progress("Creating the application Python environment (offline).")
        venv.EnvBuilder(with_pip=True, symlinks=False, clear=False,
                        system_site_packages=False).create(folder)
    if python.is_file():
        config = folder / "pyvenv.cfg"
        _safe_existing_path(config)
        if (not config.is_file() or not re.search(
                r"^include-system-site-packages\s*=\s*false\s*$",
                config.read_text(encoding="utf-8"), re.IGNORECASE | re.MULTILINE)):
            raise InstallerError("The application environment must exclude global site packages.")
    check = ("import json,sys;print(json.dumps({'version':list(sys.version_info[:2]),"
             "'prefix':sys.prefix,'base_prefix':sys.base_prefix}))")
    result = _run([str(python), "-I", "-c", check], installed,
                  "The application Python environment could not be verified.", timeout=60)
    try:
        data = json.loads(result.stdout)
        valid = (data["version"] >= [3, 12] and
                 _absolute(data["prefix"]) == folder and
                 _absolute(data["base_prefix"]) != folder)
    except (ValueError, TypeError, KeyError):
        valid = False
    if not valid:
        raise InstallerError("The application requires its own Python 3.12 or newer environment.")
    return python


def solver_requirements(installed):
    requirements = {}
    for line in (installed / "requirements-solver.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"(numpy|scipy)==([0-9]+(?:\.[0-9]+)+(?:[A-Za-z0-9.+-]*))", line)
        if not match or match[1] in requirements:
            raise InstallerError("Solver requirements must contain only reviewed numpy/scipy version pins.")
        requirements[match[1]] = match[2]
    if set(requirements) != {"numpy", "scipy"}:
        raise InstallerError("The release does not pin both solver dependencies.")
    return requirements


def install_solver(installed, python, skip):
    pins = solver_requirements(installed)
    if not skip:
        _progress("Installing pinned solver wheels from PyPI into the application environment.")
        _run([str(python), "-I", "-m", "pip", "--isolated", "--require-virtualenv",
              "--disable-pip-version-check", "--no-input", "install", "--no-cache-dir",
              "--no-deps", "--only-binary=:all:", "--index-url", "https://pypi.org/simple",
              "--requirement", str(installed / "requirements-solver.txt")], installed,
             "Solver wheel installation failed; the installation is retained for retry.")
    check = ("from importlib.metadata import version;from scipy.optimize import linprog;"
             f"assert all(version(k)==v for k,v in {pins!r}.items());"
             "assert linprog([-1.],bounds=[(0.,1.)],method='highs').success")
    try:
        _run([str(python), "-I", "-c", check], installed,
             "The installed solver failed its local verification.", timeout=60)
        return True
    except InstallerError:
        if not skip:
            raise
        return False


LAUNCH_CODE = '''"""Generated per-user QuantLab2 desktop/terminal launcher; no credentials are stored here."""
import json, os, pathlib, runpy, subprocess, sys
root = pathlib.Path(__file__).resolve().parent
settings = json.loads((root / "quantlab-installed.json").read_text(encoding="utf-8"))
state = settings["state_directory"]
args = sys.argv[1:]
native = root / "build" / "QuantLab2.exe"
if not args:
    if not native.is_file():
        raise SystemExit("QuantLab2 Desktop binary (build/QuantLab2.exe) is missing; rebuild or repair this installation.")
    raise SystemExit(subprocess.call([str(native), "--home", state, "--python", sys.executable,
                                     "--app-root", str(root)], cwd=root))
if args == ["--shell"]:
    args = ["shell"]
os.chdir(root)
os.environ["QUANTLAB_HOME"] = state
sys.path.insert(0, str(root))
sys.argv = ["quantlab", "--home", state, *args]
runpy.run_module("quantlab", run_name="__main__")
'''


def launcher_files(state):
    files = {SETTINGS: (json.dumps({"schema": "quantlab2.installed.v1",
                                   "state_directory": str(state)}, indent=2) + "\n").encode(),
             RUNTIME: LAUNCH_CODE.encode()}
    for name, argument in (("QuantLab2.cmd", ""), ("QuantLab2-Terminal.cmd", "--shell ")):
        files[name] = ("@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
                       '"%~dp0.venv\\Scripts\\python.exe" -I "%~dp0quantlab-installed.py" '
                       + argument + "%*\r\n").encode()
    return files


def create_shortcuts(installed, version, *, start_menu=True, desktop=True):
    if os.name != "nt" or (not start_menu and not desktop):
        return False
    links = []
    native = installed / "build/QuantLab2.exe"
    icon_loc = f"{native},0" if native.is_file() else ""
    settings = json.loads((installed / SETTINGS).read_text(encoding="utf-8"))
    native_args = subprocess.list2cmdline(["--home", settings["state_directory"],
                                           "--python", str(_venv_python(installed / ".venv")),
                                           "--app-root", str(installed)])
    if start_menu:
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise InstallerError("Windows did not provide a per-user Start Menu location.")
        folder = _absolute(appdata) / "Microsoft/Windows/Start Menu/Programs/QuantLab2"
        _safe_existing_path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        for suffix, launcher in (("", "QuantLab2.cmd"), (" Terminal", "QuantLab2-Terminal.cmd")):
            link = folder / f"QuantLab2 {version}{suffix}.lnk"
            _safe_existing_path(link)
            target, arguments = installed / launcher, ""
            if not suffix and native.is_file():
                target = native
                arguments = native_args
            links.append({"link": str(link), "target": str(target), "arguments": arguments,
                          "working": str(installed), "icon": icon_loc if not suffix else ""})
    if desktop:
        desktop_dir = Path.home() / "Desktop"
        if desktop_dir.is_dir():
            dlink = desktop_dir / "QuantLab2.lnk"
            _safe_existing_path(dlink)
            target = native if native.is_file() else (installed / "QuantLab2.cmd")
            arguments = native_args if native.is_file() else ""
            links.append({"link": str(dlink), "target": str(target), "arguments": arguments,
                          "working": str(installed), "icon": icon_loc, "overwrite": True})
    if not links:
        return False
    # Path data is stdin JSON, never interpolated into PowerShell code.
    script = ("$ErrorActionPreference='Stop';"
              "$items=ConvertFrom-Json ([Console]::In.ReadToEnd());"
              "$shell=New-Object -ComObject WScript.Shell;foreach($item in $items){"
              "$shortcut=$shell.CreateShortcut($item.link);"
              "if((-not $item.overwrite) -and (Test-Path -LiteralPath $item.link) -and "
              "($shortcut.TargetPath -ne $item.target -or $shortcut.Arguments -ne $item.arguments))"
              "{throw 'Shortcut conflict'};"
              "$shortcut.TargetPath=$item.target;$shortcut.Arguments=$item.arguments;"
              "$shortcut.WorkingDirectory=$item.working;"
              "if($item.icon){$shortcut.IconLocation=$item.icon};"
              "$shortcut.Save()}")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            input=json.dumps(links).encode(), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=_environment(), timeout=60,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise InstallerError("The per-user shortcuts could not be created; launchers remain installed.")
    return True


def install(args):
    if sys.version_info < (3, 12):
        raise InstallerError("Python 3.12 or newer is required; no global Python was changed.")
    if sys.maxsize <= 2**32:
        raise InstallerError("A 64-bit Python is required for the Windows x64 release.")
    ibkr_mode = getattr(args, "ibkr", "keep")
    if ibkr_mode not in {"install", "disabled", "keep"}:
        raise InstallerError("Choose install, disabled or keep for IBKR setup.")
    archive_path = _absolute(args.archive)
    install_root = _absolute(args.install_root)
    state = _absolute(args.state_directory) if args.state_directory else default_state_directory(install_root)
    apps = install_root / "app"
    for path in (archive_path, install_root, apps, state):
        _safe_existing_path(path)
    if any(path.exists() and not path.is_dir() for path in (install_root, apps, state)):
        raise InstallerError("The application and state locations must be directories.")
    if state.is_relative_to(apps) or install_root.is_relative_to(state):
        raise InstallerError("Application versions and persistent state must use separate directories.")
    for folder in USER_FOLDERS:
        path = state / folder
        _safe_existing_path(path)
        if path.exists() and not path.is_dir():
            raise InstallerError("A user-content folder is occupied by an existing file.")
    preference = install_root / USER_PATHS
    if preference.exists():
        _saved_state(preference, "quantlab2.user-paths.v1")
    if args.api_config:
        config = _absolute(args.api_config)
        _safe_existing_path(config)
        if not config.is_file():
            raise InstallerError("The selected API configuration file does not exist.")
    _progress("Verifying the portable release and its manifest.")
    with zipfile.ZipFile(archive_path) as archive:
        release = inspect_archive(archive)
        installed = apps / release.version
        _safe_existing_path(installed)
        generated = launcher_files(state)
        if set(generated) & set(release.files):
            raise InstallerError("The release conflicts with installer-owned launcher files.")
        # Check the whole plan first so a later mismatch never overwrites or
        # partially adds an earlier application file.
        for name, digest in release.hashes.items():
            _check_file(installed / name, digest)
        for name, data in generated.items():
            _check_file(installed / name, hashlib.sha256(data).hexdigest())
        _progress("Installing verified application files; existing identical files are retained.")
        for name, info in release.files.items():
            target = installed / name
            if not target.exists():
                with archive.open(info) as source:
                    _new_file(target, source)
            _check_file(target, release.hashes[name])
        for name, data in generated.items():
            if not (installed / name).exists():
                _new_file(installed / name, data)
    state.mkdir(parents=True, exist_ok=True)
    for folder in USER_FOLDERS:
        (state / folder).mkdir(exist_ok=True)
    compute_saved = _configure_compute(state, args)
    cpp_libs_status = {"verified": [], "downloaded": [], "all_present": True}
    try:
        from install_cpp_libs import ensure_cpp_runtime_libraries
        _progress("Verifying and installing required C++20 native libraries (OpenCV, LightGBM, ONNX Runtime)...")
        cpp_libs_status = ensure_cpp_runtime_libraries(installed / "build", progress=_progress, allow_download=not args.skip_solver)
    except Exception:
        # Try relative import if invoked as scripts.install_user
        try:
            from scripts.install_cpp_libs import ensure_cpp_runtime_libraries
            _progress("Verifying and installing required C++20 native libraries (OpenCV, LightGBM, ONNX Runtime)...")
            cpp_libs_status = ensure_cpp_runtime_libraries(installed / "build", progress=_progress, allow_download=not args.skip_solver)
        except Exception as exc:
            _progress(f"Note: C++20 runtime library auto-fetch skipped ({exc}); bundled libraries remain active.")
    python = ensure_environment(installed)
    solver = install_solver(installed, python, args.skip_solver)
    cython_installed = False
    if getattr(args, "install_cython", False):
        _progress("Installing optional Cython compiler into the private QuantLab2 environment.")
        _run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "cython"],
             installed, "Optional Cython installation did not finish; native AST-to-C++20 compiler remains active.", timeout=300)
        cython_installed = True
    imported = False
    if args.api_config:
        _progress("Importing selected API configuration into the separate state directory.")
        _run([str(python), "-E", "-s", "-m", "quantlab", "--home", str(state),
              "setup", "--config", str(config)], installed,
             "API configuration import did not finish; resume setup in the installed application.",
             timeout=120)
        imported = True
    ibkr = configure_ibkr(installed, python, state, ibkr_mode)
    want_start_menu = (not args.no_shortcuts) and (not getattr(args, "no_start_menu", False))
    want_desktop = (not args.no_shortcuts) and (not getattr(args, "no_desktop_shortcut", False))
    shortcuts = False if (not want_start_menu and not want_desktop) else create_shortcuts(installed, release.version, start_menu=want_start_menu, desktop=want_desktop)
    listener_autostart = _configure_listener_autostart(installed, python, state, getattr(args, "listener_autostart", "keep"))
    desktop = (installed / "build/QuantLab2.exe").is_file()
    _remember_state(install_root, state)
    if not args.no_launch:
        _progress("Opening QuantLab2.")
        subprocess.Popen([str(python), "-I", str(installed / RUNTIME)], cwd=installed,
                         env=_environment(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return {"ok": True, "installed_dir": str(installed), "state_directory": str(state),
            "launcher": str(installed / "QuantLab2.cmd"), "version": release.version,
            "shell_launcher": str(installed / "QuantLab2-Terminal.cmd"),
            "desktop_available": desktop, "solver_installed": solver, "cython_installed": cython_installed,
            "cpp_libraries": cpp_libs_status,
            "compute_config": compute_saved,
            "listener_autostart": listener_autostart,
            "config_imported": imported, "shortcuts_created": shortcuts, "ibkr": ibkr,
            "launched": not args.no_launch}


def _configure_listener_autostart(installed: Path, python: Path, state: Path, mode: str) -> dict:
    """Register or remove QuantLab2SignalListener under HKCU Run and register QuantLab2.Desktop AUMID."""
    if os.name != "nt":
        return {"mode": mode, "enabled": False, "supported": False}
    import winreg
    # Always ensure AppUserModelId is registered so Windows notifications show QuantLab2 (never PowerShell)
    try:
        ico = installed / "desktop" / "quantlab2.ico"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId\QuantLab2.Desktop") as aumid_key:
            winreg.SetValueEx(aumid_key, "DisplayName", 0, winreg.REG_SZ, "QuantLab2")
            winreg.SetValueEx(aumid_key, "IconBackgroundColor", 0, winreg.REG_SZ, "FF0B0F1C")
            if ico.is_file():
                winreg.SetValueEx(aumid_key, "IconUri", 0, winreg.REG_SZ, str(ico))
    except OSError:
        pass
    value_name = "QuantLab2SignalListener"
    run_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if mode in {"enable", "disable"}:
        _progress("Configuring QuantLab2 Listener Engine Windows startup preference.")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_path, 0, winreg.KEY_SET_VALUE) as key:
                if mode == "enable":
                    exe = installed / "build" / "quantlab-listener.exe"
                    if exe.is_file():
                        cmd = f'"{exe}" --home "{state}" --python "{python}" --app-root "{installed}"'
                    else:
                        pyw = python.with_name("pythonw.exe")
                        interp = pyw if pyw.is_file() else python
                        cmd = f'"{interp}" -m quantlab --home "{state}" listener-daemon'
                    winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, value_name)
                    except FileNotFoundError:
                        pass
        except OSError:
            pass
    enabled = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_path, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, value_name)
            enabled = True
    except OSError:
        enabled = False
    return {"mode": mode, "enabled": enabled, "supported": True}


def _configure_compute(state: Path, args) -> dict:
    """Persist hardware/compute limits into <UserData>/config/compute.json."""
    target = state / "config" / "compute.json"
    _safe_existing_path(target)
    existing = {}
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8-sig"))
        except Exception:
            existing = {}
    logical = max(1, os.cpu_count() or 4)
    default_threads = max(1, logical - 1) if logical > 4 else logical
    threads = args.cpu_threads if getattr(args, "cpu_threads", None) is not None else int(existing.get("cpu_threads", default_threads))
    if not 1 <= threads <= max(logical, 256):
        raise InstallerError(f"CPU threads must be between 1 and {max(logical, 256)}.")
    mem_mb = args.max_memory_mb if getattr(args, "max_memory_mb", None) is not None else int(existing.get("max_memory_mb", 8192))
    if not 256 <= mem_mb <= 1024 * 1024:
        raise InstallerError("Max memory must be at least 256 MB.")
    gpu_mode = getattr(args, "gpu_mode", None) or str(existing.get("gpu_mode", "auto"))
    if gpu_mode not in {"auto", "gpu", "cpu_only"}:
        raise InstallerError("GPU mode must be auto, gpu, or cpu_only.")
    gpu_device = args.gpu_device if getattr(args, "gpu_device", None) is not None else int(existing.get("gpu_device_index", -1))
    gpu_name = getattr(args, "gpu_name", None) or str(existing.get("gpu_device_name", "CPU Only" if gpu_mode == "cpu_only" else "Auto"))
    document = {
        "schema": "quantlab2.compute-config.v1",
        "cpu_threads": int(threads),
        "max_memory_mb": int(mem_mb),
        "gpu_enabled": gpu_mode != "cpu_only",
        "gpu_mode": gpu_mode,
        "gpu_device_index": int(gpu_device),
        "gpu_device_name": str(gpu_name)[:200],
        "compile_user_python": bool(existing.get("compile_user_python", True)),
    }
    data = (json.dumps(document, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".compute-", delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(data)
    try:
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return document


def parser():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "QuantLab2"
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--archive", required=True)
    result.add_argument("--install-root", default=str(local))
    result.add_argument("--state-directory", help="All user content; defaults to the previous installation's folder, then LocalAppData/QuantLab2/state")
    result.add_argument("--api-config")
    result.add_argument("--cpu-threads", type=int, help="Maximum CPU threads for C++20 engine OpenMP pools")
    result.add_argument("--max-memory-mb", type=int, help="Maximum memory budget in MB for native computation")
    result.add_argument("--gpu-mode", choices=("auto", "gpu", "cpu_only"), help="DirectCompute GPU acceleration mode")
    result.add_argument("--gpu-device", type=int, help="DXGI GPU adapter index (-1 for Auto)")
    result.add_argument("--gpu-name", help="Display name of selected GPU adapter")
    result.add_argument("--ibkr", choices=("install", "disabled", "keep"), default="keep",
                        help="Install managed IBKR Gateway, disable IBKR, or keep the existing choice")
    result.add_argument("--listener-autostart", choices=("enable", "disable", "keep"), default="keep",
                        help="Enable, disable, or keep QuantLab2 Listener Engine Windows startup registration")
    result.add_argument("--skip-solver", action="store_true", help="Offline QA: leave optional solver uninstalled")
    result.add_argument("--install-cython", action="store_true", help="Install optional Cython C++ accelerator in private venv")
    result.add_argument("--no-launch", action="store_true")
    result.add_argument("--no-shortcuts", action="store_true")
    result.add_argument("--no-start-menu", action="store_true", help="Do not create Start Menu shortcuts")
    result.add_argument("--no-desktop-shortcut", action="store_true", help="Do not create a Desktop shortcut")
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = install(args)
    except InstallerError as exc:
        result = {"ok": False, "error": str(exc)}
        if isinstance(exc, IBKRSetupError):
            result["ibkr"] = exc.ibkr
    except KeyboardInterrupt:
        result = {"ok": False, "error": "Installation interrupted; verified installed files are retained for retry."}
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, subprocess.SubprocessError):
        # Never echo raw command/config/provider output or untrusted ZIP names.
        result = {"ok": False, "error": "Installation failed; existing application and state files were retained."}
    print(json.dumps(result), flush=True)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
