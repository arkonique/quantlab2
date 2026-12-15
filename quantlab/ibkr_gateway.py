"""Optional per-user Client Portal Gateway runtime; authentication stays in IBKR."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import socket
import ssl
import stat
import subprocess
import threading
import time
from urllib.parse import urlsplit
import urllib.request
import uuid
import zipfile

from .resources import bundle_root
ROOT = bundle_root()
SOURCE_ID = "ibkr_gateway"
MANIFEST_NAME = "managed.json"
_REPARSE = 0x400
_MAX_FILES = 5000
_MAX_EXPANDED = 512 * 1024 * 1024
_READY_SECONDS = 8.0
_locks_guard = threading.Lock()
_locks = {}


class GatewayError(RuntimeError):
    """An installation problem whose message is safe for setup UI."""


class _Busy(GatewayError):
    pass


def _spec():
    return json.loads((ROOT / "data" / "ibkr_runtime.json").read_text(encoding="utf-8"))


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe(path):
    path = Path(os.path.abspath(path))
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE:
            raise GatewayError("Managed IBKR paths cannot contain links or reparse points.")
    return path


def _base(state_home):
    return _safe(Path(state_home) / "ibkr-gateway")


def _atomic_json(path, value):
    temporary = _safe(path.with_name(".tmp-" + uuid.uuid4().hex))
    with temporary.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"), allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    _safe(path)
    os.replace(temporary, path)


@contextmanager
def _locked(base):
    with _locks_guard:
        local = _locks.setdefault(str(base).casefold(), threading.Lock())
    if not local.acquire(blocking=False):
        raise _Busy("IBKR Gateway setup or startup is already in progress.")
    stream = None
    acquired = False
    try:
        stream = _safe(base / "runtime.lock").open("a+b")
        stream.seek(0, os.SEEK_END)
        if not stream.tell():
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError:
            raise _Busy("IBKR Gateway setup or startup is already in progress.") from None
        yield
    finally:
        if stream is not None:
            if acquired:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_UN)
            stream.close()
        local.release()


def _system_directory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_unicode_buffer(32768)
    if not kernel.GetSystemDirectoryW(buffer, len(buffer)):
        raise GatewayError("Windows system utilities are unavailable.")
    return Path(buffer.value)


def _private_directory(base):
    """Use an exact protected user/SYSTEM DACL, including existing children."""
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    advapi.SetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    advapi.SetNamedSecurityInfoW.restype = wintypes.DWORD
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise GatewayError("Cannot protect the private IBKR runtime directory.")
    sid_text = wintypes.LPWSTR()
    descriptor = ctypes.c_void_p()
    try:
        length = wintypes.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(length))
        buffer = ctypes.create_string_buffer(length.value)
        if not advapi.GetTokenInformation(token, 1, buffer, length, ctypes.byref(length)):
            raise GatewayError("Cannot protect the private IBKR runtime directory.")
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(sid_text)):
            raise GatewayError("Cannot protect the private IBKR runtime directory.")
        sddl = "D:P(A;OICI;FA;;;" + sid_text.value + ")(A;OICI;FA;;;SY)"
        if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
            raise GatewayError("Cannot protect the private IBKR runtime directory.")
        present, defaulted, dacl = wintypes.BOOL(), wintypes.BOOL(), ctypes.c_void_p()
        if not advapi.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)) or not present.value or not dacl:
            raise GatewayError("Cannot protect the private IBKR runtime directory.")
        paths = [_safe(base)]
        for item in base.rglob("*"):
            paths.append(_safe(item))
        for item in paths:
            # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION.
            if advapi.SetNamedSecurityInfoW(str(item), 1, 0x80000004, None, None, dacl, None):
                raise GatewayError("Cannot protect the private IBKR runtime directory.")
    finally:
        if descriptor:
            kernel.LocalFree(descriptor)
        if sid_text:
            kernel.LocalFree(ctypes.cast(sid_text, ctypes.c_void_p))
        kernel.CloseHandle(token)


class _DownloadRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        parsed = urlsplit(newurl)
        if parsed.scheme != "https" or parsed.hostname not in {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            "download2.interactivebrokers.com",
        } or parsed.username or parsed.password:
            raise GatewayError("The official runtime download redirected to an unsupported location.")
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _archive(base, artifact, cache):
    if cache is not None:
        path = _safe(Path(cache) / artifact["filename"])
        if not path.is_file() or path.stat().st_size > artifact["max_download_bytes"] or _hash(path) != artifact["sha256"]:
            raise GatewayError("A cached official IBKR runtime archive failed its pinned SHA256 check.")
        return path
    downloads = _safe(base / "downloads")
    downloads.mkdir(exist_ok=True)
    target = _safe(downloads / artifact["filename"])
    if target.exists():
        if target.is_file() and target.stat().st_size <= artifact["max_download_bytes"] and _hash(target) == artifact["sha256"]:
            return target
        raise GatewayError("An existing IBKR runtime download failed its pinned SHA256 check.")
    temporary = downloads / (".download-" + uuid.uuid4().hex)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _DownloadRedirect())
    try:
        request = urllib.request.Request(artifact["url"], headers={"User-Agent": "QuantLab2-runtime-setup"})
        with opener.open(request, timeout=30) as response, temporary.open("xb") as output:
            size = 0
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > artifact["max_download_bytes"]:
                    raise GatewayError("The official runtime download exceeds its size limit.")
                output.write(block)
        if _hash(temporary) != artifact["sha256"]:
            raise GatewayError("The official runtime download changed; its pinned SHA256 check failed.")
        os.replace(temporary, target)
        return target
    finally:
        if temporary.exists():
            temporary.unlink()


def _zip_members(archive):
    infos = archive.infolist()
    if not infos or len(infos) > _MAX_FILES:
        raise GatewayError("The runtime archive has an invalid number of entries.")
    total = 0
    seen = set()
    for info in infos:
        name = info.orig_filename
        path = PurePosixPath(name)
        parts = name.rstrip("/").split("/")
        mode = info.external_attr >> 16
        if (not name or "\\" in name or "\0" in name or path.is_absolute() or any(part in {"", ".", ".."} for part in parts)
                or any(":" in part or part.endswith((".", " ")) or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part) for part in parts)
                or stat.S_ISLNK(mode) or stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR}
                or info.flag_bits & 1):
            raise GatewayError("The runtime archive contains an unsafe path or file type.")
        identity = str(path).casefold().rstrip("/")
        if identity in seen:
            raise GatewayError("The runtime archive contains duplicate paths.")
        seen.add(identity)
        total += info.file_size
        if (info.file_size > 128 * 1024 * 1024 or total > _MAX_EXPANDED
                or info.file_size > max(info.compress_size, 1) * 300):
            raise GatewayError("The runtime archive exceeds its extraction limits.")
    return infos


def _extract(archive_path, destination, *, gateway=False):
    with zipfile.ZipFile(archive_path) as archive:
        infos = _zip_members(archive)
        destination.mkdir()
        for info in infos:
            # Never install the vendor's shared private key or alternate configs.
            if gateway and (info.filename == "root/vertx.jks" or (info.filename.startswith("root/conf") and info.filename.endswith(".yaml"))):
                continue
            target = _safe(destination.joinpath(*PurePosixPath(info.filename).parts))
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("xb") as output:
                size = 0
                while block := source.read(1024 * 1024):
                    size += len(block)
                    if size > info.file_size:
                        raise GatewayError("The runtime archive contains an invalid file size.")
                    output.write(block)
                if size != info.file_size:
                    raise GatewayError("The runtime archive contains a truncated file.")


def _java_environment(base):
    system = _system_directory()
    temporary = _safe(base / "tmp")
    temporary.mkdir(exist_ok=True)
    return {"SystemRoot": str(system.parent), "WINDIR": str(system.parent),
            "PATH": str(system), "TEMP": str(temporary), "TMP": str(temporary)}


def _keypair(stage, java_root):
    keytool = _safe(stage / "runtime" / java_root / "bin" / "keytool.exe")
    if not keytool.is_file():
        raise GatewayError("The verified Java runtime is missing its certificate tool.")
    password = secrets.token_urlsafe(36)
    env = _java_environment(stage)
    env["QUANTLAB_LOCAL_KEYSTORE_PASSWORD"] = password
    keystore = stage / "gateway" / "root" / "quantlab-local.jks"
    certificate = stage / "certificate.der"
    common = ["-keystore", str(keystore), "-storetype", "JKS", "-storepass:env", "QUANTLAB_LOCAL_KEYSTORE_PASSWORD"]
    commands = [
        ["-genkeypair", "-alias", "quantlab-local", "-keyalg", "RSA", "-keysize", "3072", "-sigalg", "SHA256withRSA", "-validity", "825",
         "-dname", "CN=localhost,OU=QuantLab2 Local Gateway", "-ext", "SAN=dns:localhost,ip:127.0.0.1",
         "-ext", "BC:critical=ca:false", "-ext", "EKU=serverAuth", "-ext", "KU:critical=digitalSignature,keyEncipherment",
         "-keypass:env", "QUANTLAB_LOCAL_KEYSTORE_PASSWORD", *common],
        ["-exportcert", "-alias", "quantlab-local", "-file", str(certificate), *common],
    ]
    for arguments in commands:
        result = subprocess.run([str(keytool), *arguments], env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=90)
        if result.returncode:
            raise GatewayError("The private local HTTPS certificate could not be created.")
    return password, certificate.read_bytes()


def _der_items(data):
    """Read one bounded DER level; indefinite and noncanonical lengths are refused."""
    items = []
    offset = 0
    while offset < len(data):
        if len(items) > 100 or offset + 2 > len(data):
            raise ValueError("Invalid certificate encoding")
        tag, length = data[offset:offset + 2]
        offset += 2
        if tag & 31 == 31:
            raise ValueError("Unsupported certificate encoding")
        if length & 128:
            count = length & 127
            if not 1 <= count <= 4 or offset + count > len(data) or data[offset] == 0:
                raise ValueError("Invalid certificate length")
            length = int.from_bytes(data[offset:offset + count], "big")
            offset += count
            if length < 128:
                raise ValueError("Noncanonical certificate length")
        if offset + length > len(data):
            raise ValueError("Invalid certificate length")
        items.append((tag, data[offset:offset + length]))
        offset += length
    return items


def _certificate_constraints(certificate):
    if not isinstance(certificate, bytes) or not 1 <= len(certificate) <= 65536:
        raise ValueError("Invalid local certificate")
    outer = _der_items(certificate)
    if len(outer) != 1 or outer[0][0] != 0x30:
        raise ValueError("Invalid local certificate")
    signed = _der_items(outer[0][1])
    if [item[0] for item in signed] != [0x30, 0x30, 3]:
        raise ValueError("Invalid signed certificate")
    fields = _der_items(signed[0][1])
    offset = 1 if fields and fields[0][0] == 0xA0 else 0
    if len(fields) < offset + 7 or fields[offset + 2][0] != 0x30 or fields[offset + 4] != fields[offset + 2]:
        raise ValueError("The local certificate must be self-issued")
    if fields[offset + 1] != signed[1]:
        raise ValueError("Certificate signature algorithms differ")
    validity = _der_items(fields[offset + 3][1])
    if len(validity) != 2:
        raise ValueError("Invalid certificate validity")
    dates = []
    for tag, encoded in validity:
        text = encoded.decode("ascii")
        if tag == 0x17 and re.fullmatch(r"[0-9]{12}Z", text):
            text = ("20" if int(text[:2]) < 50 else "19") + text
        elif tag != 0x18 or not re.fullmatch(r"[0-9]{14}Z", text):
            raise ValueError("Invalid certificate time")
        dates.append(datetime.strptime(text, "%Y%m%d%H%M%SZ").replace(tzinfo=timezone.utc))
    if not dates[0] <= datetime.now(timezone.utc) <= dates[1] or dates[1] - dates[0] > timedelta(days=826):
        raise ValueError("The local certificate is expired, not yet valid, or has excessive validity")
    wrappers = [item for item in fields[offset + 6:] if item[0] == 0xA3]
    if len(wrappers) != 1:
        raise ValueError("Certificate extensions are required")
    wrapper = _der_items(wrappers[0][1])
    if len(wrapper) != 1 or wrapper[0][0] != 0x30:
        raise ValueError("Invalid certificate extensions")
    extensions = {}
    for tag, encoded in _der_items(wrapper[0][1]):
        fields = _der_items(encoded)
        if tag != 0x30 or len(fields) not in (2, 3) or fields[0][0] != 6 or fields[-1][0] != 4:
            raise ValueError("Invalid certificate extension")
        oid = fields[0][1]
        if oid in extensions or len(fields) == 3 and fields[1] != (1, b"\xff"):
            raise ValueError("Duplicate or invalid certificate extension")
        extensions[oid] = (len(fields) == 3, fields[-1][1])
    basic, san, usage, eku = (bytes.fromhex(value) for value in ("551d13", "551d11", "551d0f", "551d25"))
    if not {basic, san, usage, eku} <= extensions.keys():
        raise ValueError("Constrained local server extensions are required")
    critical, encoded = extensions[basic]
    constraints = _der_items(encoded)
    if not critical or len(constraints) != 1 or constraints[0][0] != 0x30 or _der_items(constraints[0][1]) not in ([], [(1, b"\0")]):
        raise ValueError("The local certificate must be a critical CA:false leaf")
    names = _der_items(extensions[san][1])
    if len(names) != 1 or names[0][0] != 0x30 or sorted(_der_items(names[0][1])) != [(0x82, b"localhost"), (0x87, b"\x7f\0\0\1")]:
        raise ValueError("Only localhost and 127.0.0.1 certificate identities are allowed")
    purposes = _der_items(extensions[eku][1])
    if len(purposes) != 1 or purposes[0][0] != 0x30 or _der_items(purposes[0][1]) != [(6, bytes.fromhex("2b06010505070301"))]:
        raise ValueError("Only serverAuth certificate usage is allowed")
    if extensions[usage] != (True, b"\x03\x02\x05\xa0"):
        raise ValueError("Only TLS digital-signature and key-encipherment usages are allowed")
    for oid, (critical, _) in extensions.items():
        if critical and oid not in {basic, san, usage, eku}:
            raise ValueError("Unexpected critical certificate extension")


def _validate_certificate(certificate):
    try:
        _certificate_constraints(certificate)
        crypt = ctypes.WinDLL("crypt32", use_last_error=True)
        crypt.CertCreateCertificateContext.argtypes = [wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        crypt.CertCreateCertificateContext.restype = ctypes.c_void_p
        crypt.CryptVerifyCertificateSignatureEx.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        crypt.CertFreeCertificateContext.argtypes = [ctypes.c_void_p]
        buffer = ctypes.create_string_buffer(certificate)
        context = crypt.CertCreateCertificateContext(1, buffer, len(certificate))
        if not context:
            raise ValueError("Invalid certificate")
        try:
            if not crypt.CryptVerifyCertificateSignatureEx(None, 1, 2, context, 2, context, 0, None):
                raise ValueError("The local certificate self-signature is invalid")
        finally:
            crypt.CertFreeCertificateContext(context)
    except Exception:
        raise GatewayError("The local HTTPS certificate must be a valid, self-signed CA:false server leaf for localhost and 127.0.0.1 only.") from None


def _choose_port():
    for candidate in (5000, 0):
        if candidate:
            try:
                with socket.create_connection(("127.0.0.1", candidate), timeout=0.5):
                    continue
            except OSError:
                pass
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            try:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                listener.bind(("127.0.0.1", candidate))
                listener.listen(1)
                return listener.getsockname()[1]
            except OSError:
                if candidate == 0:
                    raise GatewayError("No local port is available for the IBKR Gateway.") from None


def _config(port, password):
    return ("ip2loc: US\nproxyRemoteSsl: true\nproxyRemoteHost: https://api.ibkr.com\n"
            f"listenPort: {port}\nlistenSsl: true\nccp: false\nsvcEnvironment: v1\n"
            f"sslCert: quantlab-local.jks\nsslPwd: {json.dumps(password)}\n"
            "authDelay: 3000\nportalBaseURL: ''\n"
            "serverOptions:\n  blockedThreadCheckInterval: 1000000\n  eventLoopPoolSize: 20\n  workerPoolSize: 20\n"
            f"cors:\n  origin.allowed: https://localhost:{port}\n  allowCredentials: false\n"
            "webApps:\n  - name: demo\n    index: index.html\n"
            "ips:\n  allow:\n    - 127.0.0.1\n  deny: []\n")


def _installation(base, *, verify=True):
    path = _safe(base / MANIFEST_NAME)
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise GatewayError("The managed IBKR runtime is not installed or its manifest is invalid.")
    metadata = json.loads(path.read_text(encoding="utf-8"))
    spec = _spec()
    if (metadata.get("schema") != "quantlab2.ibkr-managed.v1"
            or metadata.get("artifacts") != {key: spec[key]["sha256"] for key in ("gateway", "java")}
            or type(metadata.get("port")) is not int or not 1 <= metadata["port"] <= 65535
            or not re.fullmatch(r"[0-9a-f]{64}", str(metadata.get("tls_certificate_sha256", "")))):
        raise GatewayError("The managed IBKR runtime manifest failed validation.")
    files = metadata.get("files")
    java = "runtime/" + spec["java"]["root"] + "/bin/java.exe"
    required = {java, "gateway/root/conf.yaml", "gateway/root/quantlab-local.jks", "gateway/root/logback.xml",
                "certificate.der", "gateway/dist/ibgroup.web.core.iblink.router.clientportal.gw.jar"}
    if not isinstance(files, dict) or not required <= set(files) or not len(files) <= _MAX_FILES:
        raise GatewayError("The managed IBKR runtime file inventory is invalid.")
    for name, expected in files.items():
        parts = PurePosixPath(name).parts
        if (not parts or parts[0] not in {"runtime", "gateway", "certificate.der"} or ".." in parts
                or ":" in name or "\\" in name or PurePosixPath(name).is_absolute()
                or not re.fullmatch(r"[0-9a-f]{64}", str(expected))):
            raise GatewayError("The managed IBKR runtime file inventory contains an unsafe entry.")
        target = _safe(base.joinpath(*parts))
        if verify and (not target.is_file() or _hash(target) != expected):
            raise GatewayError("A managed IBKR runtime file changed; repair it through setup before starting.")
    if verify:
        present = {path.relative_to(base).as_posix() for folder in (base / "runtime", base / "gateway")
                   for path in folder.rglob("*") if path.is_file()}
        if present != set(files) - {"certificate.der"}:
            raise GatewayError("The managed IBKR runtime contains unexpected files; review setup before starting.")
    if verify and not hmac.compare_digest(_hash(base / "certificate.der"), metadata["tls_certificate_sha256"]):
        raise GatewayError("The managed IBKR local HTTPS certificate changed.")
    if verify:
        _validate_certificate((base / "certificate.der").read_bytes())
    return metadata


def _install_report(metadata, *, reused):
    return {"installed": True, "managed": True, "reused": reused,
            "credentials": {"port": str(metadata["port"]), "tls_certificate_sha256": metadata["tls_certificate_sha256"]},
            "java_version": _spec()["java"]["version"], "trust_scope": "SHA256 pin only; Windows/browser trust is unchanged",
            "message": "IBKR Gateway is installed. Enable it, then complete IBKR sign-in and MFA locally. Your browser may require manual review of its unique local certificate."}


def install(state_home, archive_cache=None, *, progress=None):
    """Install a private pinned runtime without changing OS/browser trust or registry."""
    if os.name != "nt":
        raise GatewayError("Managed IBKR installation requires 64-bit Windows.")
    notify = progress if callable(progress) else lambda message: None
    try:
        base = _base(state_home)
        base.mkdir(parents=True, exist_ok=True)
        _private_directory(base)
        with _locked(base):
            if (base / MANIFEST_NAME).exists():
                metadata = _installation(base)
                notify("Verified the existing private IBKR runtime.")
                return _install_report(metadata, reused=True)
            if (base / "runtime").exists() or (base / "gateway").exists():
                raise GatewayError("An incomplete managed IBKR runtime needs repair; existing files were retained.")
            spec = _spec()
            notify("Downloading and verifying the official IBKR Gateway and private Java runtime.")
            archives = {key: _archive(base, spec[key], archive_cache) for key in ("gateway", "java")}
            stage = _safe(base / (".install-" + uuid.uuid4().hex))
            stage.mkdir()
            notify("Extracting the verified private runtime.")
            _extract(archives["java"], stage / "runtime")
            _extract(archives["gateway"], stage / "gateway", gateway=True)
            notify("Creating a unique local HTTPS certificate.")
            password, certificate = _keypair(stage, spec["java"]["root"])
            port = _choose_port()
            (stage / "gateway" / "root" / "conf.yaml").write_text(_config(port, password), encoding="utf-8", newline="\n")
            # Vendor message logging can contain cookies; managed mode discards it.
            (stage / "gateway" / "root" / "logback.xml").write_text('<configuration><root level="OFF"/></configuration>\n', encoding="utf-8")
            files = {path.relative_to(stage).as_posix(): _hash(_safe(path))
                     for folder in (stage / "runtime", stage / "gateway") for path in folder.rglob("*") if path.is_file()}
            files["certificate.der"] = hashlib.sha256(certificate).hexdigest()
            metadata = {"schema": "quantlab2.ibkr-managed.v1", "artifacts": {key: spec[key]["sha256"] for key in ("gateway", "java")},
                        "port": port, "tls_certificate_sha256": files["certificate.der"], "files": files,
                        "certificate_authority": False, "trust_scope": "certificate_sha256_pin", "local_access_allowlist": ["127.0.0.1"]}
            _atomic_json(stage / MANIFEST_NAME, metadata)
            _installation(stage)
            for name in ("runtime", "gateway", "certificate.der"):
                os.rename(stage / name, base / name)
            os.rename(stage / MANIFEST_NAME, base / MANIFEST_NAME)
            notify("IBKR Gateway installation is complete. Sign-in and MFA remain manual.")
            return _install_report(metadata, reused=False)
    except GatewayError:
        raise
    except Exception:
        raise GatewayError("Managed IBKR installation did not finish; existing state was retained. Retry setup.") from None


def _listener(port, pin):
    """Inspect numeric loopback TLS only; never send an HTTP request."""
    try:
        plain = socket.create_connection(("127.0.0.1", port), timeout=0.5)
    except ConnectionRefusedError:
        return "absent"
    except OSError:
        # A closed Windows loopback port can time out before returning refusal.
        # Prove availability with an exclusive listener before allowing a launch.
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                listener.bind(("127.0.0.1", port))
                listener.listen(1)
            return "absent"
        except OSError:
            return "occupied"
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        with context.wrap_socket(plain, server_hostname="localhost") as connection:
            fingerprint = hashlib.sha256(connection.getpeercert(binary_form=True)).hexdigest()
            return "matching" if hmac.compare_digest(fingerprint, pin) else "occupied"
    except (OSError, ssl.SSLError):
        return "occupied"
    finally:
        plain.close()


def _process_identity(pid):
    if type(pid) is not int or pid <= 0:
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        exit_code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value != 259:
            return None
        times = [wintypes.FILETIME() for _ in range(4)]
        path = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(path))
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(item) for item in times)) or not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)):
            return None
        created = str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
        return {"created": created, "image": os.path.normcase(str(Path(path.value).resolve()))}
    finally:
        kernel.CloseHandle(handle)


def _running(base, java):
    record = _safe(base / "process.json")
    if not record.is_file() or record.stat().st_size > 2048:
        return False
    try:
        saved = json.loads(record.read_text(encoding="utf-8"))
        current = _process_identity(saved.get("pid"))
        return bool(current and saved.get("created") == current["created"] and current["image"] == os.path.normcase(str(java.resolve())))
    except (OSError, ValueError, TypeError):
        return False


def _selected(store):
    return any(item.get("source_id") == SOURCE_ID for item in store.connections())


def _enabled(store):
    configured = store.setting("ibkr_enabled", None)
    return _selected(store) if configured is None else configured is not False


def _report(enabled, managed, state, message, port=None):
    result = {"enabled": enabled, "managed": managed, "status": state, "message": message}
    if port is not None:
        result["port"] = port
    return result


def status(store):
    """Read setup state without decrypting credentials, launching or probing."""
    enabled = False
    try:
        enabled = _enabled(store)
        base = _base(store.home)
        managed = (base / MANIFEST_NAME).is_file()
        if not enabled:
            return _report(False, managed, "disabled", "IBKR is disabled; no startup or connection checks are performed.")
        if not _selected(store):
            return _report(True, managed, "not_selected", "Choose IBKR in setup to use its connection.")
        if not managed:
            return _report(True, False, "manual", "No managed IBKR runtime is installed. Configure your own Client Portal Gateway or run optional setup.")
        metadata = _installation(base, verify=False)
        cached = store.setting("ibkr_gateway_startup", {})
        if (isinstance(cached, dict) and cached.get("managed") is True and cached.get("port") == metadata["port"]
                and cached.get("status") in {"ready", "starting", "warning", "busy", "manual"}):
            messages = {
                "ready": "The managed IBKR Gateway was reachable at the last startup check. Sign-in and MFA are handled by IBKR.",
                "starting": "The managed IBKR Gateway is starting. Check the connection again shortly.",
                "warning": "The managed IBKR Gateway could not start safely. Review its connection or repair setup.",
                "busy": "IBKR Gateway setup or startup is already in progress.",
                "manual": "The saved connection differs from the managed runtime; automatic startup is skipped.",
            }
            return _report(True, True, cached["status"], messages[cached["status"]], metadata["port"])
        return _report(True, True, "installed", "The private IBKR runtime is installed; it starts when IBKR is enabled.", metadata["port"])
    except Exception:
        return _report(enabled, False, "warning", "Managed IBKR setup needs review; the application can continue without it.")


def start(store):
    """Best-effort startup, with no downloads, authentication, orders or process kills."""
    enabled = False
    port = None
    managed = False
    try:
        enabled = _enabled(store)
        if not enabled:
            return _report(False, False, "disabled", "IBKR is disabled; no startup or connection checks are performed.")
        if not _selected(store):
            return _report(True, False, "not_selected", "IBKR is not selected; no Gateway was started.")
        if os.name != "nt":
            return _report(True, False, "manual", "Managed IBKR startup is available on Windows; use a manually configured Gateway here.")
        base = _base(store.home)
        if not (base / MANIFEST_NAME).is_file():
            return _report(True, False, "manual", "No managed IBKR runtime is installed; start your configured Client Portal Gateway yourself.")
        managed = True
        with _locked(base):
            metadata = _installation(base)
            port = metadata["port"]
            configured = store.credentials(SOURCE_ID)
            if (str(configured.get("port", 5000)) != str(port)
                    or not hmac.compare_digest(str(configured.get("tls_certificate_sha256", "")).lower(), metadata["tls_certificate_sha256"])):
                result = _report(True, True, "manual", "The saved port or TLS pin differs from the managed runtime; automatic startup is skipped.", port)
            else:
                observed = _listener(port, metadata["tls_certificate_sha256"])
                if observed == "matching":
                    result = _report(True, True, "ready", "The managed IBKR Gateway is reachable. Complete sign-in and MFA in IBKR.", port)
                elif observed != "absent":
                    result = _report(True, True, "warning", "The configured local port is occupied by another TLS identity; no process was started or replaced.", port)
                else:
                    java = _safe(base / "runtime" / _spec()["java"]["root"] / "bin" / "java.exe")
                    if _running(base, java):
                        result = _report(True, True, "starting", "The managed IBKR Gateway is already starting; no second process was created.", port)
                    else:
                        gateway = _safe(base / "gateway")
                        cache = _safe(base / "cache")
                        cache.mkdir(exist_ok=True)
                        classpath = os.pathsep.join([str(gateway / "root"), str(gateway / "dist" / "ibgroup.web.core.iblink.router.clientportal.gw.jar"), str(gateway / "build" / "lib" / "runtime" / "*")])
                        arguments = [str(java), "-server", "-Dvertx.disableDnsResolver=true", "-Djava.net.preferIPv4Stack=true",
                                     "-Dvertx.cacheDirBase=" + str(cache),
                                     "-Dvertx.logger-delegate-factory-class-name=io.vertx.core.logging.SLF4JLogDelegateFactory",
                                     "-classpath", classpath, "ibgroup.web.core.clientportal.gw.GatewayStart"]
                        process = subprocess.Popen(arguments, cwd=gateway, env=_java_environment(base), stdin=subprocess.DEVNULL,
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                                                   creationflags=subprocess.CREATE_NO_WINDOW)
                        identity = _process_identity(process.pid)
                        if identity:
                            _atomic_json(base / "process.json", {"pid": process.pid, "created": identity["created"]})
                        deadline = time.monotonic() + _READY_SECONDS
                        ready = False
                        while time.monotonic() < deadline and process.poll() is None:
                            if _listener(port, metadata["tls_certificate_sha256"]) == "matching":
                                ready = True
                                break
                            time.sleep(0.25)
                        if ready:
                            result = _report(True, True, "ready", "The managed IBKR Gateway is running. Complete IBKR sign-in and MFA locally.", port)
                        elif process.poll() is None:
                            result = _report(True, True, "starting", "The managed IBKR Gateway is still starting. Check the connection shortly.", port)
                        else:
                            result = _report(True, True, "warning", "The managed IBKR Gateway exited during startup; the application can continue without it.", port)
        store.set_setting("ibkr_gateway_startup", result)
        return result
    except _Busy:
        result = _report(True, managed, "busy", "IBKR Gateway setup or startup is already in progress.", port)
    except Exception:
        result = _report(True, managed, "warning", "The managed IBKR Gateway could not start safely; review or repair setup. The application can continue.", port)
    try:
        store.set_setting("ibkr_gateway_startup", result)
    except Exception:
        pass
    return result
