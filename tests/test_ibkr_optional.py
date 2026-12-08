"""IBKR opt-out preserves saved settings and suppresses broker startup/checks."""
import json
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from unittest.mock import Mock, patch

from quantlab import session_setup
from quantlab.server import api_token, make_server
from quantlab.service import Service


ENTITLEMENT = {"personal_use": True, "storage": True, "display": True, "redistribution": False}
CREDENTIALS = {"port": "5000", "tls_certificate_sha256": "b" * 64}
AUTH = {"auth_kind": "browser_session", "session_login_url": "https://example.com/login",
        "manual_instructions": "Complete the provider login."}


class OptionalIBKRTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.service = Service(temporary.name)
        self.runtime = types.ModuleType("quantlab.ibkr_gateway")
        self.runtime.start = Mock(return_value={"status": "started", "enabled": True})
        self.runtime.status = Mock(side_effect=lambda store: {
            "enabled": store.setting("ibkr_enabled", True) is not False, "managed": False})
        mocked_runtime = patch.dict(sys.modules, {"quantlab.ibkr_gateway": self.runtime})
        mocked_runtime.start()
        self.addCleanup(mocked_runtime.stop)
        self.save_ibkr()

    def save_ibkr(self, **changes):
        return self.service.save_connection({"source_id": "ibkr_gateway",
                                             "credentials": dict(CREDENTIALS),
                                             "entitlement": ENTITLEMENT, **changes})

    def test_disabled_corrupt_connection_is_skipped_before_vault_read_or_sso_probe(self):
        self.service.save_connection({"source_id": "custom_rest", "credentials": {},
                                      "entitlement": ENTITLEMENT, "session_auth": AUTH})
        self.service.ibkr_gateway({"enabled": False})
        read_credentials = self.service.store.credentials

        def credentials(source_id):
            if source_id == "ibkr_gateway":
                raise OSError("synthetic corrupt private vault value")
            return read_credentials(source_id)

        with patch.object(self.service.store, "credentials", side_effect=credentials), \
                patch.object(session_setup, "_ibkr_probe") as probe:
            connections = self.service.connections()
            report = self.service.session_setup({"probe": True})
            wizard = self.service.setup_wizard()
            startup = self.service.start_ibkr_gateway()
        row = next(item for item in connections if item["source_id"] == "ibkr_gateway")
        self.assertFalse(row["enabled"])
        self.assertIsNone(row["session_auth"])
        self.assertNotIn("session_auth_error", row)
        self.assertEqual([item["source_id"] for item in report["entries"]], ["custom_rest"])
        self.assertEqual(report["entries"][0]["status"], "needs_signin")
        self.assertNotIn("ibkr_gateway", wizard["selected_source_ids"])
        self.assertEqual(startup["status"], "disabled")
        probe.assert_not_called()
        self.runtime.start.assert_not_called()
        self.assertNotIn("synthetic corrupt private vault value", json.dumps((connections, report, wizard)))

    def test_disable_and_reenable_preserve_credentials_and_connection_metadata(self):
        before = self.service.store.connections()
        credentials = self.service.store.credentials("ibkr_gateway")
        self.assertFalse(self.service.ibkr_gateway({"enabled": False})["enabled"])
        self.assertEqual(self.service.store.connections(), before)
        self.assertEqual(self.service.store.credentials("ibkr_gateway"), credentials)
        self.runtime.start.assert_not_called()
        self.assertTrue(self.service.ibkr_gateway({"enabled": True})["enabled"])
        self.assertEqual(self.service.store.connections(), before)
        self.assertEqual(self.service.store.credentials("ibkr_gateway"), credentials)
        self.runtime.start.assert_called_once_with(self.service.store)

    def test_explicit_connection_save_reenables_ibkr_and_retains_masked_fields(self):
        self.service.ibkr_gateway({"enabled": False})
        self.save_ibkr(credentials={}, preserve_credentials=True)
        self.assertIs(self.service.store.setting("ibkr_enabled"), True)
        self.assertEqual(self.service.store.credentials("ibkr_gateway"), CREDENTIALS)
        self.assertTrue(self.service.connections()[0]["enabled"])
        self.assertEqual([item["source_id"] for item in self.service.session_setup()["entries"]],
                         ["ibkr_gateway"])

    def test_completing_wizard_without_ibkr_disables_but_does_not_delete_it(self):
        report = self.service.setup_wizard({
            "action": "save", "source_ids": ["bluesky"],
            "connections": [{"source_id": "bluesky", "credentials": {}}],
            "entitlement": ENTITLEMENT})
        self.assertTrue(report["setup_complete"])
        self.assertEqual(report["selected_source_ids"], ["bluesky"])
        self.assertIs(self.service.store.setting("ibkr_enabled"), False)
        self.assertEqual(self.service.store.credentials("ibkr_gateway"), CREDENTIALS)
        self.assertIn("ibkr_gateway", [item["source_id"] for item in self.service.store.connections()])
        with patch.object(session_setup, "_ibkr_probe") as probe:
            self.assertEqual(self.service.session_setup({"probe": True})["pending_count"], 0)
        probe.assert_not_called()
        self.runtime.start.assert_not_called()

    def test_disabled_fetch_cannot_read_vault_or_contact_gateway(self):
        self.service.ibkr_gateway({"enabled": False})
        with patch.object(self.service.store, "credentials") as credentials, \
                patch("quantlab.connectors.fetch") as fetch:
            with self.assertRaisesRegex(ValueError, "IBKR is disabled"):
                self.service.fetch({"source_id": "ibkr_gateway", "params": {"mode": "contracts", "symbols": ["IBM"]}})
        credentials.assert_not_called()
        fetch.assert_not_called()
        self.assertEqual(self.service.store.credentials("ibkr_gateway"), CREDENTIALS)

    def test_disabled_ibkr_is_not_contacted_by_explicit_source_validation(self):
        from quantlab.live_validation import validate_sources
        self.service.ibkr_gateway({"enabled": False})
        with patch("quantlab.live_validation.fetch") as network, patch("quantlab.reference_data.fetch") as reference:
            result = validate_sources(self.service.store.home, ["ibkr_gateway"], workers=1)
        network.assert_not_called()
        reference.assert_not_called()
        self.assertEqual(result["sources"][0]["status"], "disabled")

    def test_only_an_exact_boolean_setting_can_change_enablement(self):
        for body in ([], {}, {"enabled": 1}, {"enabled": "false"},
                     {"enabled": None}, {"enabled": False, "extra": True}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.service.ibkr_gateway(body)
            self.assertIs(self.service.store.setting("ibkr_enabled"), True)
        self.runtime.start.assert_not_called()

    def test_disabled_source_status_preserves_dated_failure_as_evidence(self):
        from quantlab.source_status import record_attempt_failure, sources
        record_attempt_failure(self.service.store, "ibkr_gateway", OSError("synthetic failure"))
        receipt = next((self.service.store.home / "evidence").glob("*/source-ingestion.json"))
        original = receipt.read_bytes()
        before, = sources(self.service.store)
        self.assertEqual(before["status"], "ingestion_attempt_failed")
        self.service.ibkr_gateway({"enabled": False})
        after, = sources(self.service.store)
        self.assertEqual(after["status"], "disabled")
        self.assertFalse(after["enabled"])
        self.assertEqual(after["basis"], "disabled_by_user")
        self.assertEqual(after["latest_ingestion"], before["latest_ingestion"])
        self.assertEqual(after["last_explicit_check"], before["last_explicit_check"])
        self.assertEqual(receipt.read_bytes(), original)

    def test_http_setting_requires_authentication_and_same_origin(self):
        server, _ = make_server(0, self.service.store.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        base = "http://127.0.0.1:" + str(server.server_port)
        token = api_token(self.service.store)

        def request(body=None, auth=True, origin=None):
            headers = {"Authorization": "Bearer " + token} if auth else {}
            if body is not None:
                headers["Content-Type"] = "application/json"
            if origin:
                headers["Origin"] = origin
            req = urllib.request.Request(base + "/api/ibkr-gateway", headers=headers,
                                         data=None if body is None else json.dumps(body).encode())
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.load(response)

        for body, auth, origin, expected in ((None, False, None, 401),
                                             ({"enabled": False}, False, None, 403),
                                             ({"enabled": False}, True, "https://untrusted.example", 403)):
            with self.subTest(body=body, auth=auth, origin=origin):
                with self.assertRaises(urllib.error.HTTPError) as rejected:
                    request(body, auth, origin)
                self.assertEqual(rejected.exception.code, expected)
                rejected.exception.close()
            self.assertIs(self.service.store.setting("ibkr_enabled"), True)
        self.runtime.start.assert_not_called()
        self.assertFalse(request({"enabled": False}, origin=base)["enabled"])
        self.assertIs(self.service.store.setting("ibkr_enabled"), False)
        self.assertFalse(request()["enabled"])
        self.assertTrue(request({"enabled": True}, origin=base)["enabled"])
        self.runtime.start.assert_called_once()
        self.assertEqual(self.service.store.credentials("ibkr_gateway"), CREDENTIALS)


if __name__ == "__main__":
    unittest.main()
