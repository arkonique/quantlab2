"""Public-only native transport bounds and fail-closed process responses."""
import base64
import json
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quantlab import windows_http as http
from quantlab.connectors import ConnectorError

URL = "https://data.snb.ch/api/cube/zirepo/data/csv/en"


def response(raw=b'"CubeId";"zirepo"\r\n', **updates):
    body = {"status": 200, "base64": base64.b64encode(raw).decode("ascii")}
    body.update(updates)
    return SimpleNamespace(returncode=0, stdout=json.dumps(body), stderr="")


class WindowsHttpTests(unittest.TestCase):
    def request(self, result=None, *, url=URL, **kwargs):
        with patch.object(http.os, "name", "nt"), patch.object(http.shutil, "which", return_value="C:/PowerShell/pwsh.exe"), patch.object(http.subprocess, "run", return_value=result or response()) as process:
            raw = http.get_public_bytes(url, **kwargs)
        return raw, process

    def test_allowlisted_download_preserves_bytes_and_passes_url_only_as_json_stdin(self):
        expected = b'"CubeId";"zirepo"\r\n\xc3\xa9'
        raw, process = self.request(response(expected), max_bytes=1024, timeout=7)
        self.assertEqual(raw, expected)
        args = process.call_args.args[0]
        self.assertEqual(args[:4], ["C:/PowerShell/pwsh.exe", "-NoProfile", "-NonInteractive", "-Command"])
        self.assertNotIn(URL, " ".join(args))
        settings = process.call_args.kwargs
        self.assertEqual(json.loads(settings["input"]), {"url": URL, "max_bytes": 1024, "timeout": 7})
        self.assertEqual(settings["timeout"], 22)
        self.assertEqual(settings["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertIn("AllowAutoRedirect=$false", args[-1])
        for forbidden in ("SkipCertificateCheck", "ServerCertificateCustomValidationCallback", "DangerousAcceptAnyServerCertificateValidator", "ServerCertificateValidationCallback"):
            self.assertNotIn(forbidden, args[-1])

    def test_only_exact_published_snb_resources_and_bounded_selection_are_allowed(self):
        for suffix in ("data/csv/en", "data/json/en", "dimensions/en"):
            url = "https://data.snb.ch/api/cube/zirepo/" + suffix
            raw, _ = self.request(url=url+"?dimSel=D0%28H0%29&fromDate=2026-11-10&toDate=2026-11-13")
            self.assertTrue(raw)
        rejected = [
            "http://data.snb.ch/api/cube/zirepo/data/csv/en",
            "https://example.com/api/cube/zirepo/data/csv/en",
            "https://data.snb.ch.evil.example/api/cube/zirepo/data/csv/en",
            "https://127.0.0.1/api/cube/zirepo/data/csv/en",
            "https://owner:secret@data.snb.ch/api/cube/zirepo/data/csv/en",
            "https://data.snb.ch:444/api/cube/zirepo/data/csv/en",
            URL+"#fragment", URL+"/../other", URL+"?api_key=secret",
            URL+"?fromDate=2026-11-10&fromDate=2026-11-13",
            URL+"?dimSel="+"X"*101,
            "https://data.snb.ch/api/cube/zirepo/metadata/en",
        ]
        with patch.object(http.subprocess, "run") as process:
            for url in rejected:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    http.get_public_bytes(url)
            process.assert_not_called()

    def test_size_and_timeout_bounds_are_checked_before_process(self):
        with patch.object(http.subprocess, "run") as process:
            for kwargs in ({"max_bytes": 0}, {"max_bytes": True}, {"max_bytes": 1.5}, {"max_bytes": 32*1024*1024+1},
                           {"timeout": 0}, {"timeout": True}, {"timeout": 1.5}, {"timeout": 61}):
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    http.get_public_bytes(URL, **kwargs)
            process.assert_not_called()

    def test_unsupported_os_and_missing_powershell_fail_before_spawn(self):
        with patch.object(http.os, "name", "posix"), patch.object(http.subprocess, "run") as process:
            with self.assertRaises(ConnectorError):
                http.get_public_bytes(URL)
            process.assert_not_called()
        with patch.object(http.os, "name", "nt"), patch.object(http.shutil, "which", return_value=None), patch.object(http.subprocess, "run") as process:
            with self.assertRaises(ConnectorError):
                http.get_public_bytes(URL)
            process.assert_not_called()

    def test_certificate_http_redirect_and_access_errors_do_not_retry_or_fallback(self):
        for status in (0, 301, 302, 401, 403, 429, 500):
            result = response(status=status, error="Certificate validation or access failed")
            with self.subTest(status=status), patch.object(http.os, "name", "nt"), patch.object(http.shutil, "which", return_value="pwsh"), patch.object(http.subprocess, "run", return_value=result) as process:
                with self.assertRaises(ConnectorError):
                    http.get_public_bytes(URL)
                process.assert_called_once()

    def test_truncated_oversized_invalid_json_and_invalid_base64_reject(self):
        bad = [SimpleNamespace(returncode=1, stdout="{}", stderr="failure"),
            SimpleNamespace(returncode=0, stdout="not-json", stderr=""),
            SimpleNamespace(returncode=0, stdout="X"*5000, stderr=""),
            response(base64="%%%"), response(b"12345"),
            SimpleNamespace(returncode=0, stdout='{"status":200}', stderr="")]
        for result in bad:
            with self.subTest(stdout=result.stdout[:50]), self.assertRaises(ConnectorError):
                self.request(result, max_bytes=4)

    def test_process_start_and_timeout_errors_are_user_safe(self):
        for error in (OSError("cannot start"), subprocess.TimeoutExpired("pwsh", 7)):
            with self.subTest(error=type(error).__name__), patch.object(http.os, "name", "nt"), patch.object(http.shutil, "which", return_value="pwsh"), patch.object(http.subprocess, "run", side_effect=error):
                with self.assertRaises(ConnectorError):
                    http.get_public_bytes(URL, timeout=7)


if __name__ == "__main__":
    unittest.main()
