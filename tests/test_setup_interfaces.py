"""Authenticated setup transport, explicit browser imports and vault boundaries."""
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from quantlab.server import api_token, make_server
from quantlab.service import Service


ENTITLEMENT = {"personal_use": True, "storage": True, "display": True, "redistribution": False}
KEY = "SYNTHETIC-HTTP-SETUP-PRIVATE-KEY"
EXISTING_KEY = "SYNTHETIC-HTTP-EXISTING-KEY"
SERVER_KEY = "SYNTHETIC-SERVER-ENV-PRIVATE-KEY"
FILE_KEY = "SYNTHETIC-SERVER-FILE-PRIVATE-KEY"


def document():
    return {"schema": "quantlab2.setup.v1", "env_file": ".env",
            "sources": [{"source_id": "fred", "credentials": {"api_key": {"env": "FRED_API_KEY"}}}],
            "entitlement": dict(ENTITLEMENT)}


class SetupInterfaces(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.service = Service(self.root / "state")

    def server(self):
        server, _ = make_server(0, self.service.store.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        base = "http://127.0.0.1:" + str(server.server_port)
        token = api_token(self.service.store)

        def request(path, body=None, *, auth="bearer", client=False, origin=None, headers=None, raw=None):
            request_headers = dict(headers or {})
            if auth == "bearer":
                request_headers["Authorization"] = "Bearer " + token
            elif auth == "cookie":
                request_headers["Cookie"] = "quantlab_session=" + token
            if client:
                request_headers["X-QuantLab-Client"] = "dashboard"
            if origin:
                request_headers["Origin"] = base if origin == "same" else origin
            data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
            if data is not None:
                request_headers["Content-Type"] = "application/json"
            req = urllib.request.Request(base + path, data=data, headers=request_headers)
            with urllib.request.urlopen(req, timeout=5) as response:
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                return json.load(response)
        return request

    def reject(self, request, expected, *args, **kwargs):
        with self.assertRaises(urllib.error.HTTPError) as rejected:
            request(*args, **kwargs)
        response = rejected.exception
        try:
            self.assertEqual(response.code, expected)
            text = response.read().decode()
            for secret in (KEY, EXISTING_KEY, SERVER_KEY, FILE_KEY):
                self.assertNotIn(secret, text)
            return json.loads(text)
        finally:
            response.close()

    def assert_safe(self, value):
        text = json.dumps(value)
        for secret in (KEY, EXISTING_KEY, SERVER_KEY, FILE_KEY):
            self.assertNotIn(secret, text)

    def test_first_run_wizard_get_requires_authentication(self):
        request = self.server()
        self.reject(request, 401, "/api/setup-wizard", auth=None)
        report = request("/api/setup-wizard")
        self.assertFalse(report["setup_complete"])
        self.assertEqual(report["selected_source_ids"], [])
        fred = next(source for source in report["sources"] if source["id"] == "fred")
        self.assertEqual(fred["missing_fields"], ["api_key"])
        self.assertFalse(fred["credential_fields"][0]["saved"])
        self.assert_safe(report)

    def test_config_post_rejects_authentication_and_csrf_failures_before_saving(self):
        request = self.server()
        body = {"config": document(), "env_text": "FRED_API_KEY=" + KEY}
        cases = [
            (403, {"auth": None}),
            (401, {"auth": None, "client": True, "origin": "same"}),
            (403, {"origin": "https://untrusted.example"}),
            (403, {"headers": {"Sec-Fetch-Site": "cross-site"}}),
            (403, {"auth": "cookie", "origin": "same"}),
            (403, {"auth": "cookie", "client": True, "origin": "https://untrusted.example"}),
        ]
        for code, controls in cases:
            with self.subTest(code=code, controls=controls):
                self.reject(request, code, "/api/setup-config", body, **controls)
                self.assertEqual(self.service.connections(), [])
                self.assertFalse(self.service.store.setting("setup_complete", False))

    def test_dashboard_cookie_import_uses_explicit_env_and_returns_only_saved_field_metadata(self):
        request = self.server()
        config = document()
        config["sources"].append({"source_id": "bank_of_canada", "credentials": {}})
        with patch("quantlab.connectors._request") as network:
            result = request("/api/setup-config", {"config": config, "env_text": "FRED_API_KEY=" + KEY + "\n"},
                             auth="cookie", client=True, origin="same")
            network.assert_not_called()
        self.assertTrue(result["setup_complete"])
        self.assertEqual(result["config_import"], {"schema": "quantlab2.setup.v1", "source_count": 2,
                                                  "env_references_resolved": 1, "files_saved": True})
        self.assertEqual(self.service.store.credentials("fred")["api_key"], KEY)
        self.assertEqual({row["source_id"] for row in self.service.connections()}, {"fred", "bank_of_canada"})
        fred = next(source for source in result["sources"] if source["id"] == "fred")
        self.assertEqual(fred["saved_fields"], ["api_key"])
        self.assertTrue(fred["credential_fields"][0]["saved"])
        self.assertNotIn("credentials", fred)
        self.assert_safe((result, request("/api/setup-wizard"), request("/api/connections")))

    def test_browser_env_file_hint_does_not_read_server_files_or_process_environment(self):
        request = self.server()
        private_file = self.root / "private-server.env"
        private_file.write_text("FRED_API_KEY=" + FILE_KEY, encoding="utf-8")
        config = document()
        config["env_file"] = str(private_file)
        with patch.dict(os.environ, {"FRED_API_KEY": SERVER_KEY}):
            error = self.reject(request, 400, "/api/setup-config", {"config": config})
            self.assertIn("Missing setup environment variables", error["error"])
            self.assertEqual(self.service.connections(), [])
            result = request("/api/setup-config", {"config": config, "env_text": "FRED_API_KEY=" + KEY})
        self.assertTrue(result["setup_complete"])
        self.assertEqual(self.service.store.credentials("fred")["api_key"], KEY)
        self.assert_safe(result)

    def test_malformed_unknown_and_missing_variable_requests_do_not_partially_change_existing_keys(self):
        self.service.save_connection({"source_id": "fred", "credentials": {"api_key": EXISTING_KEY}, "entitlement": ENTITLEMENT})
        request = self.server()
        before = self.service.connections()
        invalid_field = document()
        invalid_field["sources"].append({"source_id": "alfred", "credentials": {"unknown": KEY}})
        missing_variable = document()
        missing_variable["sources"].append({"source_id": "alfred", "credentials": {"api_key": {"env": "ALFRED_API_KEY"}}})
        invalid_document = copy.deepcopy(document())
        invalid_document["unknown"] = KEY
        bodies = [
            {"config": document(), "env_text": "FRED_API_KEY=" + KEY, "unknown": KEY},
            {"config": invalid_document, "env_text": "FRED_API_KEY=" + KEY},
            {"config": invalid_field, "env_text": "FRED_API_KEY=" + KEY},
            {"config": missing_variable, "env_text": "FRED_API_KEY=" + KEY},
        ]
        for body in bodies:
            with self.subTest(shape=list(body.get("config", {}))):
                self.reject(request, 400, "/api/setup-config", body)
                self.assertEqual(self.service.connections(), before)
                self.assertEqual(self.service.store.credentials("fred")["api_key"], EXISTING_KEY)
                self.assertEqual(self.service.store.credentials("alfred"), {})
                self.assertFalse(self.service.store.setting("setup_complete", False))
                self.assertIsNone(self.service.store.setting("setup_wizard_state"))
        self.reject(request, 400, "/api/setup-config", raw=b'{"config":')
        self.assertEqual(self.service.connections(), before)

    def test_reimport_and_wizard_save_preserve_blank_saved_keys(self):
        request = self.server()
        request("/api/setup-config", {"config": document(), "env_text": "FRED_API_KEY=" + KEY})
        for credentials in ({}, {"api_key": ""}):
            config = document()
            config["sources"][0]["credentials"] = credentials
            result = request("/api/setup-config", {"config": config})
            self.assertTrue(result["setup_complete"])
            self.assertEqual(self.service.store.credentials("fred")["api_key"], KEY)
            self.assert_safe(result)
        draft = request("/api/setup-wizard", {"action": "select", "source_ids": ["fred"]})
        self.assertFalse(draft["setup_complete"])
        self.assertTrue(request("/api/setup-wizard")["in_progress"])
        result = request("/api/setup-wizard", {"action": "save", "source_ids": ["fred"],
                         "connections": [{"source_id": "fred", "credentials": {"api_key": ""}}],
                         "entitlement": ENTITLEMENT})
        self.assertTrue(result["setup_complete"])
        self.assertEqual(self.service.store.credentials("fred")["api_key"], KEY)
        self.assert_safe(result)


if __name__ == "__main__":
    unittest.main()
