import contextlib
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import stat
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from quantlab import ibkr_gateway as gateway


class FakeStore:
    def __init__(self, home, credentials=None, *, selected=True, enabled=None):
        self.home = home
        self.values = {} if enabled is None else {"ibkr_enabled": enabled}
        self.saved_credentials = credentials or {}
        self.selected = selected
        self.credential_reads = 0

    def setting(self, name, default=None):
        return self.values.get(name, default)

    def set_setting(self, name, value):
        self.values[name] = value

    def connections(self):
        return [{"source_id": "ibkr_gateway"}] if self.selected else []

    def credentials(self, source_id):
        self.credential_reads += 1
        assert source_id == "ibkr_gateway"
        return self.saved_credentials


class ManagedGatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "state"
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.spec = json.loads((gateway.ROOT / "data" / "ibkr_runtime.json").read_text())
        self.spec["java"]["root"] = "jdk-test"
        self._write_archive(self.spec["java"]["filename"], {
            "jdk-test/bin/java.exe": b"verified-private-java",
            "jdk-test/bin/keytool.exe": b"verified-private-keytool",
            "jdk-test/legal/NOTICE": b"Third-party notices retained.",
        })
        self._write_archive(self.spec["gateway"]["filename"], {
            "dist/ibgroup.web.core.iblink.router.clientportal.gw.jar": b"verified-gateway-jar",
            "build/lib/runtime/dependency.jar": b"verified-library",
            "root/vertx.jks": b"vendor-shared-private-key-must-not-install",
            "root/conf.yaml": b"vendor config must be replaced",
            "root/conf.beta.yaml": b"unused alternate vendor config",
            "root/logback.xml": b"vendor request logging must be disabled",
            "root/webapps/demo/index.html": b"local-demo",
        })
        for name in ("java", "gateway"):
            self.spec[name]["sha256"] = gateway._hash(self.cache / self.spec[name]["filename"])
        self.spec_patch = patch.object(gateway, "_spec", return_value=self.spec)
        self.spec_patch.start()
        self.addCleanup(self.spec_patch.stop)
        self.cert_patch = patch.object(gateway, "_validate_certificate")
        self.cert_patch.start()
        self.addCleanup(self.cert_patch.stop)

    def _write_archive(self, name, entries):
        with zipfile.ZipFile(self.cache / name, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, value in entries.items():
                archive.writestr(path, value)

    def _keypair(self, stage, java_root):
        self.assertEqual(java_root, "jdk-test")
        (stage / "gateway" / "root" / "quantlab-local.jks").write_bytes(b"unique-test-private-key")
        certificate = ("unique-test-certificate-" + stage.name).encode()
        (stage / "certificate.der").write_bytes(certificate)
        return "private-keystore-password-never-report", certificate

    def installed(self):
        with patch.object(gateway, "_private_directory"), patch.object(gateway, "_keypair", side_effect=self._keypair), \
                patch.object(gateway, "_choose_port", return_value=51234):
            report = gateway.install(self.home, archive_cache=self.cache)
        return report, self.home / "ibkr-gateway"

    def test_install_pins_artifacts_generates_private_config_and_reports_no_secrets(self):
        messages = []
        with patch.object(gateway, "_private_directory") as protect, patch.object(gateway, "_keypair", side_effect=self._keypair), \
                patch.object(gateway, "_choose_port", return_value=51234), \
                patch.object(gateway.urllib.request, "build_opener") as network:
            report = gateway.install(self.home, archive_cache=self.cache, progress=messages.append)
        base = self.home / "ibkr-gateway"
        protect.assert_called_once_with(base)
        network.assert_not_called()
        self.assertTrue(report["installed"])
        self.assertEqual(set(report["credentials"]), {"port", "tls_certificate_sha256"})
        self.assertEqual(report["credentials"]["port"], "51234")
        cert = (base / "certificate.der").read_bytes()
        self.assertEqual(report["credentials"]["tls_certificate_sha256"], hashlib.sha256(cert).hexdigest())
        self.assertFalse((base / "gateway" / "root" / "vertx.jks").exists())
        self.assertFalse((base / "gateway" / "root" / "conf.beta.yaml").exists())
        config = (base / "gateway" / "root" / "conf.yaml").read_text()
        self.assertIn("listenPort: 51234", config)
        self.assertIn("ips:\n  allow:\n    - 127.0.0.1\n  deny: []", config)
        self.assertNotIn("192.*", config)
        self.assertIn('level="OFF"', (base / "gateway" / "root" / "logback.xml").read_text())
        public = json.dumps([report, messages, json.loads((base / "managed.json").read_text())])
        self.assertNotIn("private-keystore-password-never-report", public)
        self.assertNotIn(str(self.home), public)
        self.assertIn("certificate_authority", public)
        gateway._installation(base)

    def test_install_reuses_verified_files_and_does_not_regenerate_certificate(self):
        first, base = self.installed()
        before = (base / "managed.json").read_bytes()
        with patch.object(gateway, "_private_directory"), patch.object(gateway, "_keypair") as generate, \
                patch.object(gateway, "_archive") as download:
            second = gateway.install(self.home)
        generate.assert_not_called()
        download.assert_not_called()
        self.assertTrue(second["reused"])
        self.assertEqual(first["credentials"], second["credentials"])
        self.assertEqual(before, (base / "managed.json").read_bytes())

    def test_changed_archive_refused_before_extraction(self):
        (self.cache / self.spec["gateway"]["filename"]).write_bytes(b"tampered")
        with patch.object(gateway, "_private_directory"), patch.object(gateway, "_extract") as extract, \
                self.assertRaisesRegex(gateway.GatewayError, "SHA256"):
            gateway.install(self.home, archive_cache=self.cache)
        extract.assert_not_called()
        self.assertFalse((self.home / "ibkr-gateway" / "managed.json").exists())

    def test_incomplete_install_preserves_existing_files(self):
        base = self.home / "ibkr-gateway"
        (base / "gateway").mkdir(parents=True)
        marker = base / "gateway" / "keep.txt"
        marker.write_text("keep")
        with patch.object(gateway, "_private_directory"), patch.object(gateway, "_archive") as archive, \
                self.assertRaisesRegex(gateway.GatewayError, "incomplete"):
            gateway.install(self.home, archive_cache=self.cache)
        archive.assert_not_called()
        self.assertEqual(marker.read_text(), "keep")

    def test_default_disabled_and_explicit_optout_never_probe_launch_or_decrypt(self):
        for store in (FakeStore(self.home, selected=False), FakeStore(self.home, enabled=False)):
            with self.subTest(selected=store.selected), patch.object(gateway, "_base") as files, \
                    patch.object(gateway, "_listener") as probe, patch.object(gateway.subprocess, "Popen") as launch:
                result = gateway.start(store)
            self.assertFalse(result["enabled"])
            files.assert_not_called()
            probe.assert_not_called()
            launch.assert_not_called()
            self.assertEqual(store.credential_reads, 0)
        self.assertFalse(gateway.status(FakeStore(self.home, selected=False))["enabled"])

    def test_enabled_but_unselected_is_noop_and_manual_connections_are_not_managed(self):
        store = FakeStore(self.home, selected=False, enabled=True)
        with patch.object(gateway, "_base") as files, patch.object(gateway.subprocess, "Popen") as launch:
            self.assertEqual(gateway.start(store)["status"], "not_selected")
        files.assert_not_called()
        launch.assert_not_called()
        store.selected = True
        self.assertEqual(gateway.start(store)["status"], "manual")
        self.assertFalse(self.home.exists())

    def test_matching_tls_listener_reused_without_process_or_http_request(self):
        report, base = self.installed()
        store = FakeStore(self.home, report["credentials"])
        with patch.object(gateway, "_listener", return_value="matching") as probe, \
                patch.object(gateway.subprocess, "Popen") as launch, patch.object(gateway.urllib.request, "build_opener") as network:
            result = gateway.start(store)
        self.assertEqual(result["status"], "ready")
        probe.assert_called_once_with(51234, report["credentials"]["tls_certificate_sha256"])
        launch.assert_not_called()
        network.assert_not_called()
        self.assertEqual(store.values["ibkr_gateway_startup"], result)
        self.assertNotIn("tls_certificate_sha256", json.dumps(result))

    def test_foreign_or_non_tls_listener_is_not_replaced(self):
        report, base = self.installed()
        with patch.object(gateway, "_listener", return_value="occupied"), patch.object(gateway.subprocess, "Popen") as launch:
            result = gateway.start(FakeStore(self.home, report["credentials"]))
        self.assertEqual(result["status"], "warning")
        self.assertIn("occupied", result["message"])
        launch.assert_not_called()

    def test_changed_saved_port_or_pin_selects_manual_mode_without_probe(self):
        report, base = self.installed()
        for change in ({"port": "5001"}, {"tls_certificate_sha256": "0" * 64}):
            credentials = {**report["credentials"], **change}
            with self.subTest(change=list(change)), patch.object(gateway, "_listener") as probe, \
                    patch.object(gateway.subprocess, "Popen") as launch:
                result = gateway.start(FakeStore(self.home, credentials))
            self.assertEqual(result["status"], "manual")
            probe.assert_not_called()
            launch.assert_not_called()

    def test_changed_executable_and_extra_classpath_jar_block_launch(self):
        report, base = self.installed()
        java = base / "runtime" / "jdk-test" / "bin" / "java.exe"
        original = java.read_bytes()
        java.write_bytes(b"unverified-executable")
        for restore in (False, True):
            if restore:
                java.write_bytes(original)
                (base / "gateway" / "build" / "lib" / "runtime" / "injected.jar").write_bytes(b"unverified-classpath")
            with self.subTest(extra_jar=restore), patch.object(gateway, "_listener") as probe, \
                    patch.object(gateway.subprocess, "Popen") as launch:
                result = gateway.start(FakeStore(self.home, report["credentials"]))
            self.assertEqual(result["status"], "warning")
            probe.assert_not_called()
            launch.assert_not_called()

    def test_hidden_launch_uses_verified_private_java_and_sanitized_environment(self):
        report, base = self.installed()
        store = FakeStore(self.home, report["credentials"])
        child = MagicMock(pid=12345)
        child.poll.return_value = None
        java = base / "runtime" / "jdk-test" / "bin" / "java.exe"
        identity = {"created": "123456", "image": os.path.normcase(str(java.resolve()))}
        with patch.object(gateway, "_listener", side_effect=["absent", "matching"]), \
                patch.object(gateway.subprocess, "Popen", return_value=child) as launch, \
                patch.object(gateway, "_process_identity", return_value=identity), \
                patch.dict(os.environ, {"JAVA_TOOL_OPTIONS": "untrusted-agent", "IBKR_PASSWORD": "must-not-forward"}):
            result = gateway.start(store)
        self.assertEqual(result["status"], "ready")
        arguments = launch.call_args.args[0]
        options = launch.call_args.kwargs
        self.assertEqual(arguments[0], str(java))
        self.assertIn("-Dvertx.cacheDirBase=" + str(base / "cache"), arguments)
        self.assertEqual(options["cwd"], base / "gateway")
        self.assertEqual(options["creationflags"], gateway.subprocess.CREATE_NO_WINDOW)
        self.assertEqual(options["stdout"], gateway.subprocess.DEVNULL)
        self.assertEqual(options["stderr"], gateway.subprocess.DEVNULL)
        self.assertNotIn("JAVA_TOOL_OPTIONS", options["env"])
        self.assertNotIn("IBKR_PASSWORD", options["env"])
        self.assertNotIn("compete", json.dumps(arguments))
        self.assertNotIn("password", json.dumps(arguments))
        # Framework resource caches are mutable data, outside executable inventory.
        (base / "cache" / "mutable-framework-cache").write_bytes(b"private runtime cache")
        with patch.object(gateway, "_listener", return_value="absent"), \
                patch.object(gateway, "_process_identity", return_value=identity), patch.object(gateway.subprocess, "Popen") as again:
            self.assertEqual(gateway.start(store)["status"], "starting")
        again.assert_not_called()

    def test_stale_or_reused_pid_does_not_count_as_managed_process(self):
        report, base = self.installed()
        java = base / "runtime" / "jdk-test" / "bin" / "java.exe"
        gateway._atomic_json(base / "process.json", {"pid": 12345, "created": "old"})
        for identity in (None, {"created": "new", "image": str(java)}, {"created": "old", "image": "other.exe"}):
            with self.subTest(identity=identity), patch.object(gateway, "_process_identity", return_value=identity):
                self.assertFalse(gateway._running(base, java))

    def test_concurrent_start_lock_returns_nonfatal_busy_without_second_launch(self):
        report, base = self.installed()
        with gateway._locked(base), patch.object(gateway.subprocess, "Popen") as launch:
            result = gateway.start(FakeStore(self.home, report["credentials"]))
        self.assertEqual(result["status"], "busy")
        launch.assert_not_called()
        with gateway._locked(base):
            pass

    def test_status_is_safe_offline_and_ignores_untrusted_cached_message(self):
        report, base = self.installed()
        store = FakeStore(self.home, report["credentials"])
        store.values["ibkr_gateway_startup"] = {"managed": True, "port": 51234, "status": "ready", "message": "secret-cookie-value"}
        with patch.object(gateway, "_listener") as probe, patch.object(gateway.subprocess, "Popen") as launch:
            result = gateway.status(store)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(store.credential_reads, 0)
        self.assertNotIn("secret-cookie", json.dumps(result))
        self.assertNotIn("tls_certificate_sha256", json.dumps(result))
        probe.assert_not_called()
        launch.assert_not_called()

    def test_malformed_manifest_and_store_failure_are_nonfatal_and_private(self):
        report, base = self.installed()
        (base / "managed.json").write_text('{"private-cookie": "must-not-report"')
        store = FakeStore(self.home, report["credentials"])
        with patch.object(gateway.subprocess, "Popen") as launch:
            result = gateway.start(store)
        self.assertEqual(result["status"], "warning")
        self.assertNotIn("must-not-report", json.dumps(result))
        self.assertEqual(gateway.status(store)["status"], "warning")
        launch.assert_not_called()
        with patch.object(store, "setting", side_effect=RuntimeError("private-exception")):
            self.assertEqual(gateway.start(store)["status"], "warning")
            self.assertEqual(gateway.status(store)["status"], "warning")

    def test_keytool_uses_environment_password_and_constrained_server_leaf(self):
        stage = self.root / "keypair"
        (stage / "runtime" / "jdk-test" / "bin").mkdir(parents=True)
        (stage / "runtime" / "jdk-test" / "bin" / "keytool.exe").write_bytes(b"test")
        (stage / "gateway" / "root").mkdir(parents=True)
        def run(arguments, **kwargs):
            if "-exportcert" in arguments:
                (stage / "certificate.der").write_bytes(b"exported-certificate")
            return MagicMock(returncode=0)
        with patch.object(gateway.subprocess, "run", side_effect=run) as calls:
            password, certificate = gateway._keypair(stage, "jdk-test")
        self.assertEqual(certificate, b"exported-certificate")
        generation = calls.call_args_list[0]
        self.assertIn("BC:critical=ca:false", generation.args[0])
        self.assertIn("EKU=serverAuth", generation.args[0])
        self.assertIn("SAN=dns:localhost,ip:127.0.0.1", generation.args[0])
        for call in calls.call_args_list:
            self.assertNotIn(password, json.dumps(call.args))
            self.assertEqual(call.kwargs["env"]["QUANTLAB_LOCAL_KEYSTORE_PASSWORD"], password)
            self.assertEqual(call.kwargs["stdout"], gateway.subprocess.DEVNULL)

    def test_runtime_has_no_registry_or_certificate_store_mutation_api(self):
        source = Path(gateway.__file__).read_text()
        for name in ("CertOpenStore", "CertAddEncodedCertificateToStore", "CertDeleteCertificateFromStore", "winreg", "RegSetValue", "_trust_certificate"):
            self.assertNotIn(name, source)
        report, base = self.installed()
        self.assertIn("Windows/browser trust is unchanged", report["trust_scope"])
        self.assertEqual(json.loads((base / "managed.json").read_text())["trust_scope"], "certificate_sha256_pin")

    def test_certificate_constraints_refuse_ca_wildcard_extra_identity_and_client_usage(self):
        def der(tag, data):
            length = len(data)
            count = (length.bit_length() + 7) // 8
            size = bytes([length]) if length < 128 else bytes([128 + count]) + length.to_bytes(count, "big")
            return bytes([tag]) + size + data
        def certificate(*, ca=False, dns=b"localhost", extra=b"", purpose=b"\x01", signing=False):
            def extension(oid, value, critical=False):
                return der(0x30, der(6, bytes.fromhex(oid)) + (der(1, b"\xff") if critical else b"") + der(4, value))
            extensions = extension("551d13", der(0x30, der(1, b"\xff") if ca else b""), True)
            extensions += extension("551d11", der(0x30, der(0x82, dns) + der(0x87, b"\x7f\0\0\1") + extra))
            extensions += extension("551d25", der(0x30, der(6, bytes.fromhex("2b060105050703") + purpose)))
            extensions += extension("551d0f", b"\x03\x02\x05" + (b"\xa4" if signing else b"\xa0"), True)
            now = datetime.now(timezone.utc)
            validity = der(0x30, der(0x18, (now - timedelta(minutes=1)).strftime("%Y%m%d%H%M%SZ").encode())
                           + der(0x18, (now + timedelta(days=30)).strftime("%Y%m%d%H%M%SZ").encode()))
            tbs = der(0xA0, der(2, b"\x02")) + der(2, b"\x01") + der(0x30, b"") + der(0x30, b"")
            tbs += validity + der(0x30, b"") + der(0x30, b"") + der(0xA3, der(0x30, extensions))
            return der(0x30, der(0x30, tbs) + der(0x30, b"") + der(3, b"\0fake-signature"))
        gateway._certificate_constraints(certificate())
        cases = ({"ca": True}, {"dns": b"*.example.com"}, {"extra": der(0x82, b"example.com")},
                 {"purpose": b"\x02"}, {"signing": True})
        for changes in cases:
            with self.subTest(change=list(changes)), self.assertRaises(ValueError):
                gateway._certificate_constraints(certificate(**changes))
        # Even otherwise constrained certificates must pass cryptographic verification.
        self.cert_patch.stop()
        crypt = MagicMock()
        crypt.CertCreateCertificateContext.return_value = 123
        crypt.CryptVerifyCertificateSignatureEx.return_value = False
        try:
            with patch.object(gateway.ctypes, "WinDLL", return_value=crypt), self.assertRaises(gateway.GatewayError):
                gateway._validate_certificate(certificate())
            crypt.CertFreeCertificateContext.assert_called_once_with(123)
        finally:
            self.cert_patch.start()

    def test_invalid_der_is_rejected_before_any_native_certificate_operation(self):
        self.cert_patch.stop()
        try:
            with patch.object(gateway.ctypes, "WinDLL") as native, self.assertRaises(gateway.GatewayError):
                gateway._validate_certificate(b"not-a-certificate")
            native.assert_not_called()
        finally:
            self.cert_patch.start()

    def test_private_dacl_removes_preexisting_explicit_everyone_access_recursively(self):
        directory = self.root / "acl"
        nested = directory / "nested"
        nested.mkdir(parents=True)
        secret = nested / "secret.txt"
        secret.write_text("private test data")
        tool = gateway._system_directory() / "icacls.exe"
        for path in (directory, nested, secret):
            result = gateway.subprocess.run([str(tool), str(path), "/grant", "*S-1-1-0:F"],
                stdout=gateway.subprocess.DEVNULL, stderr=gateway.subprocess.DEVNULL, creationflags=gateway.subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode, 0)
        gateway._private_directory(directory)
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi.GetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        advapi.GetSecurityDescriptorControl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(wintypes.DWORD)]
        advapi.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
        advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        for path in (directory, nested, secret):
            descriptor, dacl = ctypes.c_void_p(), ctypes.c_void_p()
            self.assertEqual(advapi.GetNamedSecurityInfoW(str(path), 1, 4, None, None, ctypes.byref(dacl), None, ctypes.byref(descriptor)), 0)
            try:
                control, revision = wintypes.WORD(), wintypes.DWORD()
                self.assertTrue(advapi.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)))
                self.assertTrue(control.value & 0x1000)  # SE_DACL_PROTECTED
                count = ctypes.cast(dacl.value + 4, ctypes.POINTER(wintypes.WORD))[0]
                self.assertEqual(count, 2)
                sids = []
                for index in range(count):
                    ace = ctypes.c_void_p()
                    self.assertTrue(advapi.GetAce(dacl, index, ctypes.byref(ace)))
                    sid = wintypes.LPWSTR()
                    self.assertTrue(advapi.ConvertSidToStringSidW(ace.value + 8, ctypes.byref(sid)))
                    sids.append(sid.value)
                    kernel.LocalFree(ctypes.cast(sid, ctypes.c_void_p))
                self.assertIn("S-1-5-18", sids)
                self.assertNotIn("S-1-1-0", sids)
            finally:
                kernel.LocalFree(descriptor)

    def test_zip_rejects_traversal_windows_aliases_links_duplicates_and_bombs(self):
        for name in ("../escape", "/absolute", "C:/drive", "a\\b", "a/./b", "a//b", "NUL.txt", "x:y", "trailing."):
            content = io.BytesIO()
            with zipfile.ZipFile(content, "w") as archive:
                info = zipfile.ZipInfo("placeholder")
                info.filename = name
                archive.writestr(info, b"x")
            content.seek(0)
            with self.subTest(name=name), zipfile.ZipFile(content) as archive, self.assertRaises(gateway.GatewayError):
                gateway._zip_members(archive)
        for kind in ("link", "duplicate", "bomb"):
            content = io.BytesIO()
            with zipfile.ZipFile(content, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                if kind == "link":
                    info = zipfile.ZipInfo("link")
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(info, b"elsewhere")
                elif kind == "duplicate":
                    archive.writestr("same.txt", b"one")
                    archive.writestr("SAME.txt", b"two")
                else:
                    archive.writestr("compressed", b"x" * 200000)
            content.seek(0)
            with self.subTest(kind=kind), zipfile.ZipFile(content) as archive, self.assertRaises(gateway.GatewayError):
                gateway._zip_members(archive)

    def test_reparse_paths_are_rejected_before_reading_or_execution(self):
        info = MagicMock(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        with patch.object(Path, "lstat", return_value=info), self.assertRaisesRegex(gateway.GatewayError, "reparse"):
            gateway._safe(self.home)

    def test_port_selection_avoids_an_existing_listener_without_replacing_it(self):
        available = MagicMock()
        available.__enter__.return_value = available
        available.getsockname.return_value = ("127.0.0.1", 51235)
        with patch.object(gateway.socket, "socket", return_value=available), \
                patch.object(gateway.socket, "create_connection", return_value=MagicMock()) as probe:
            self.assertEqual(gateway._choose_port(), 51235)
        probe.assert_called_once_with(("127.0.0.1", 5000), timeout=0.5)
        available.bind.assert_called_once_with(("127.0.0.1", 0))
        available.listen.assert_called_once_with(1)

    def test_port_selection_also_refuses_a_bindable_port_that_cannot_listen(self):
        sockets = [MagicMock(), MagicMock()]
        for item in sockets:
            item.__enter__.return_value = item
        sockets[0].listen.side_effect = OSError("wildcard listener already active")
        sockets[1].getsockname.return_value = ("127.0.0.1", 51235)
        with patch.object(gateway.socket, "socket", side_effect=sockets), \
                patch.object(gateway.socket, "create_connection", side_effect=ConnectionRefusedError):
            self.assertEqual(gateway._choose_port(), 51235)
        sockets[0].listen.assert_called_once_with(1)
        sockets[1].bind.assert_called_once_with(("127.0.0.1", 0))

    def test_tls_probe_uses_numeric_loopback_and_compares_certificate_without_http(self):
        certificate = b"exact-local-certificate"
        plain = MagicMock()
        tls = MagicMock()
        tls.__enter__.return_value = tls
        tls.getpeercert.return_value = certificate
        context = MagicMock()
        context.wrap_socket.return_value = tls
        with patch.object(gateway.socket, "create_connection", return_value=plain) as connect, \
                patch.object(gateway.ssl, "SSLContext", return_value=context):
            result = gateway._listener(51234, hashlib.sha256(certificate).hexdigest())
        self.assertEqual(result, "matching")
        connect.assert_called_once_with(("127.0.0.1", 51234), timeout=0.5)
        context.wrap_socket.assert_called_once_with(plain, server_hostname="localhost")
        plain.send.assert_not_called()
        plain.sendall.assert_not_called()
        tls.send.assert_not_called()
        tls.sendall.assert_not_called()

    def test_timeout_is_absent_only_if_exclusive_bind_and_listen_prove_port_free(self):
        for busy in (False, True):
            listener = MagicMock()
            listener.__enter__.return_value = listener
            if busy:
                listener.bind.side_effect = OSError("port is occupied")
            with self.subTest(busy=busy), patch.object(gateway.socket, "create_connection", side_effect=TimeoutError), \
                    patch.object(gateway.socket, "socket", return_value=listener):
                observed = gateway._listener(51234, "0" * 64)
            self.assertEqual(observed, "occupied" if busy else "absent")
            listener.bind.assert_called_once_with(("127.0.0.1", 51234))
            if not busy:
                listener.listen.assert_called_once_with(1)

    def test_download_redirects_refuse_plaintext_foreign_hosts_and_credentials(self):
        redirect = gateway._DownloadRedirect()
        for url in ("http://github.com/file", "https://example.com/file", "https://user:secret@github.com/file"):
            with self.subTest(url=url), self.assertRaises(gateway.GatewayError):
                redirect.redirect_request(None, None, 302, "", {}, url)


if __name__ == "__main__":
    unittest.main()
