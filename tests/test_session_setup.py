"""Readiness aggregation, per-session confirmations and bounded SSO checks."""
from concurrent.futures import ThreadPoolExecutor
import json
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from quantlab import ibkr, session_setup as setup
from quantlab.service import Service

ENTITLEMENT = {"personal_use": True, "storage": True, "display": True}
BROWSER = {"auth_kind": "browser_session", "session_login_url": "https://feed.example/login",
           "manual_instructions": "Complete the provider login and MFA."}


class Response:
    def __init__(self, body=None, status=200, raw=None, length=None):
        self.status = status
        self.raw = json.dumps(body).encode() if raw is None else raw
        self.length = length
        self.read_limit = None

    def getheader(self, name):
        return self.length if name == "Content-Length" else None

    def read(self, size):
        self.read_limit = size
        return self.raw[:size]


class Connection:
    def __init__(self, response):
        self.response = response
        self.calls = []
        self.timeout = None
        self.closed = False

    def connect(self):
        pass

    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class SessionSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.s = Service(temporary.name)
        with setup._probe_lock:
            setup._probe_cache.clear()

    def connect(self, source="bluesky", credentials=None, auth=None):
        body = {"source_id": source, "credentials": credentials or {}, "entitlement": ENTITLEMENT}
        if auth is not None:
            body["session_auth"] = auth
        return self.s.save_connection(body)

    def only(self, body=None):
        result = self.s.session_setup(body)
        self.assertEqual(result["pending_count"], sum(e["needs_attention"] for e in result["entries"]))
        self.assertEqual(len(result["entries"]), 1)
        return result["entries"][0]

    def reset_probes(self):
        with setup._probe_lock:
            setup._probe_cache.clear()
        self.s.store.set_setting(setup.SSO_CACHE_SETTING, {})

    def probe(self, body=None, response=None, status=200, **options):
        self.connect("ibkr_gateway", {"port": "5000", "tls_certificate_sha256": "a"*64})
        connection = Connection(response or Response(body, status, **options))
        with patch.object(ibkr, "_LoopbackConnection", return_value=connection) as transport:
            result = self.only({"probe": True})
        return result, connection, transport

    def test_existing_keys_and_no_key_sources_do_not_prompt_or_fetch(self):
        self.connect("fred", {"api_key": "PRIVATE-KEY-EXAMPLE"})
        self.connect()
        with patch.object(ibkr, "_LoopbackConnection") as transport:
            report = self.s.session_setup()
        self.assertEqual(report["pending_count"], 0)
        self.assertTrue(all(e["status"] == "ready" and e["verification"] == "configuration" for e in report["entries"]))
        self.assertNotIn("PRIVATE-KEY-EXAMPLE", json.dumps(report))
        transport.assert_not_called()

    def test_legacy_missing_required_fields_are_batched_without_secret_values(self):
        self.s.store.save_connection("fred", {}, ENTITLEMENT)
        self.s.store.save_connection("noaa", {}, ENTITLEMENT)
        report = self.s.session_setup()
        self.assertEqual(report["pending_count"], 2)
        self.assertTrue(all(e["status"] == "missing_credentials" and e["missing_fields"] == ["api_key"] for e in report["entries"]))

    def test_user_declared_feed_session_is_manual_and_scoped_to_host(self):
        self.connect("custom_rest", auth=BROWSER)
        entry = self.only()
        self.assertEqual((entry["status"], entry["login_url"]), ("needs_signin", BROWSER["session_login_url"]))
        entry = self.only({"confirm_source_id": "custom_rest"})
        self.assertEqual((entry["status"], entry["verification"]), ("manual_confirmed", "manual"))
        self.assertFalse(entry["needs_attention"])
        with patch.object(setup, "SESSION_ID", "another-process-session"):
            self.assertEqual(self.only()["status"], "needs_signin")

    def test_connection_or_instructions_change_invalidates_manual_confirmation(self):
        self.connect("custom_rest", auth=BROWSER)
        self.only({"confirm_source_id": "custom_rest"})
        self.connect("custom_rest", {"api_key": "NEW-EXAMPLE-KEY"})
        self.assertEqual(self.only()["status"], "needs_signin")
        self.only({"confirm_source_id": "custom_rest"})
        self.connect("custom_rest", auth={**BROWSER, "manual_instructions": "Updated provider instructions"})
        self.assertEqual(self.only()["status"], "needs_signin")

    def test_removed_feed_does_not_leave_a_login_profile_or_confirmation(self):
        self.connect("custom_rest", auth=BROWSER)
        self.only({"confirm_source_id": "custom_rest"})
        self.s.remove_connection("custom_rest")
        self.assertEqual(self.s.session_setup()["entries"], [])
        self.assertNotIn("custom_rest", self.s.store.setting(setup.CONFIG_SETTING))
        self.assertNotIn("custom_rest", self.s.store.setting(setup.CONFIRM_SETTING))
        self.connect("custom_rest")
        self.assertEqual(self.only()["auth_kind"], "none")

    def test_auth_metadata_edit_can_preserve_stored_keys_without_reading_them(self):
        self.connect("fred", {"api_key": "PRIVATE-OLD-KEY"})
        saved = self.s.save_connection({"source_id": "fred", "credentials": {"api_key": ""},
            "preserve_credentials": True, "session_auth": BROWSER, "entitlement": ENTITLEMENT})
        self.assertEqual(self.s.store.credentials("fred")["api_key"], "PRIVATE-OLD-KEY")
        self.assertNotIn("PRIVATE-OLD-KEY", json.dumps(saved))
        self.assertEqual(self.s.connections()[0]["session_auth"], BROWSER)
        self.s.save_connection({"source_id": "fred", "credentials": {"api_key": "NEW-PRIVATE-KEY"},
            "preserve_credentials": True, "entitlement": ENTITLEMENT})
        self.assertEqual(self.s.store.credentials("fred")["api_key"], "NEW-PRIVATE-KEY")

    def test_invalid_auth_config_rejects_before_existing_connection_changes(self):
        self.connect("fred", {"api_key": "PRIVATE-OLD-KEY"})
        invalid = [dict(BROWSER, session_login_url=url) for url in (
            "http://feed.example/login", "javascript:alert(1)", "https://user:secret@feed.example", "https://feed.example?token=secret",
            "https://feed.example/#secret", "https://feed.example/\nlogin", "https://feed.example:99999/login")]
        invalid += [{"auth_kind": "oauth_automatic"}, {"auth_kind": []}, {"auth_kind": "none", "session_login_url": None},
                    {**BROWSER, "password": "not-allowed"},
                    {**BROWSER, "manual_instructions": "Use PRIVATE-OLD-KEY here"}]
        for auth in invalid:
            with self.subTest(auth=auth), self.assertRaises(ValueError):
                self.s.save_connection({"source_id": "fred", "credentials": {}, "preserve_credentials": True,
                    "session_auth": auth, "entitlement": ENTITLEMENT})
        self.assertEqual(self.s.store.credentials("fred")["api_key"], "PRIVATE-OLD-KEY")
        self.assertEqual(self.s.connections()[0]["session_auth"]["auth_kind"], "none")

    def test_default_save_semantics_and_flags_are_preserved(self):
        self.connect("fred", {"api_key": "PRIVATE-KEY-EXAMPLE"})
        with self.assertRaisesRegex(ValueError, "Required setup"):
            self.s.save_connection({"source_id": "fred", "credentials": {}, "entitlement": ENTITLEMENT})
        for flag in ("true", 1, None):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "preserve_credentials"):
                self.s.save_connection({"source_id": "fred", "credentials": {}, "preserve_credentials": flag, "entitlement": ENTITLEMENT})

    def test_ibkr_success_is_strict_read_only_sso_and_drops_identity_and_expiry(self):
        body = {"RESULT": True, "EXPIRES": 1, "USER_ID": "PRIVATE-USER-ID", "USER_NAME": "private-name"}
        result, connection, transport = self.probe(body)
        self.assertEqual((result["status"], result["verification_scope"]), ("session_ready", "ibkr_sso_only"))
        transport.assert_called_once_with(5000, "a"*64)
        self.assertEqual(connection.timeout, 3)
        self.assertEqual([(method, path) for method, path, _ in connection.calls], [("GET", "/v1/api/sso/validate")])
        self.assertTrue(connection.closed)
        text = json.dumps(result)
        for private in ("PRIVATE-USER-ID", "private-name", "EXPIRES", "expires"):
            self.assertNotIn(private, text)
            self.assertNotIn(private, json.dumps(self.s.store.setting(setup.SSO_CACHE_SETTING)))

    def test_false_sso_requires_login_but_access_errors_do_not_prove_logout(self):
        result, _, _ = self.probe({"RESULT": False})
        self.assertEqual(result["status"], "needs_signin")
        self.reset_probes()
        response = Response(status=403, raw=b"<html>access denied</html>")
        result, _, _ = self.probe(response=response)
        self.assertEqual(result["status"], "session_unknown")
        self.assertEqual(result["verification"], "unverified")

    def test_verified_gateway_401_requires_local_signin_without_reading_body_and_is_cached(self):
        response = Response(status=401, raw=b"")
        result, connection, transport = self.probe(response=response)
        self.assertEqual((result["status"], result["required_action"]), ("needs_signin", "signin"))
        self.assertEqual((result["verification"], result["verification_scope"], result["http_status"]),
                         ("provider", "ibkr_sso_only", 401))
        self.assertEqual(result["login_url"], "https://localhost:5000")
        self.assertIn("Client Portal Gateway is reachable", result["message"])
        self.assertIsNone(response.read_limit)
        self.assertEqual([(method, path) for method, path, _ in connection.calls], [("GET", "/v1/api/sso/validate")])
        self.assertTrue(connection.closed)
        with patch.object(ibkr, "_LoopbackConnection") as no_second_probe:
            cached = self.only({"probe": True})
        no_second_probe.assert_not_called()
        self.assertTrue(cached["cached"])
        for key in ("status", "required_action", "verification", "verification_scope", "http_status", "message"):
            self.assertEqual(cached[key], result[key])

    def test_wrapped_sso_schema_and_probe_cache_obey_one_request_per_minute(self):
        result, connection, _ = self.probe({"success": {"value": {"RESULT": True, "USER_NAME": "private-name"}}})
        with patch.object(ibkr, "_LoopbackConnection") as transport:
            reports = list(ThreadPoolExecutor(max_workers=4).map(lambda _: self.s.session_setup({"probe": True}), range(8)))
        transport.assert_not_called()
        self.assertTrue(all(r["entries"][0]["cached"] for r in reports))
        self.assertTrue(self.only()["cached"])

    def test_get_inventory_never_probes_and_expired_cache_does_not_claim_ready(self):
        self.connect("ibkr_gateway")
        with patch.object(ibkr, "_LoopbackConnection") as transport:
            self.assertEqual(self.only()["status"], "not_checked")
        transport.assert_not_called()
        setup._probe_cache[(5000, "")] = (0., {"status": "session_ready", "verification": "provider"})
        self.assertEqual(self.only()["status"], "not_checked")

    def test_another_cli_process_reuses_workspace_sso_result_without_network(self):
        self.probe({"RESULT": True, "USER_NAME": "PRIVATE-USER-NAME"})
        code = """import json,sys
from unittest.mock import patch
from quantlab.service import Service
with patch('quantlab.ibkr._LoopbackConnection',side_effect=AssertionError('A second request would violate pacing')):
 result=Service(sys.argv[1]).session_setup({'probe':True})
 entry=result['entries'][0]
 assert entry['status']=='session_ready' and entry['cached'] is True
 print(json.dumps({'status':entry['status'],'cached':entry['cached']}))
"""
        child = subprocess.run([sys.executable, "-c", code, str(self.s.store.home)], capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertEqual(json.loads(child.stdout), {"status": "session_ready", "cached": True})

    def test_atomic_workspace_lease_allows_only_one_concurrent_claim(self):
        key = (5000, "a"*64)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claimed = list(pool.map(lambda _: setup._shared_probe(self.s.store, key, claim=True), range(16)))
        self.assertEqual(sum("lease" in c for c in claimed), 1)
        cached = [c["result"] for c in claimed if "result" in c]
        self.assertEqual(len(cached), 15)
        self.assertTrue(all(c["status"] == "not_checked" and c["verification"] == "unverified" for c in cached))

    def test_crashed_lease_expires_and_stale_owner_cannot_publish_ready(self):
        key = (5000, "a"*64)
        with patch.object(setup.time, "time", return_value=1000.):
            first = setup._shared_probe(self.s.store, key, claim=True)
        with patch.object(setup.time, "time", return_value=1059.):
            pending = setup._shared_probe(self.s.store, key, claim=True)
            self.assertEqual(pending["result"]["status"], "not_checked")
        with patch.object(setup.time, "time", return_value=1061.):
            second = setup._shared_probe(self.s.store, key, claim=True)
            self.assertNotEqual(first["lease"], second["lease"])
            setup._shared_probe(self.s.store, key, lease=first["lease"], result={"status": "session_ready"})
            self.assertEqual(setup._shared_probe(self.s.store, key)["result"]["status"], "not_checked")

    def test_gateway_configuration_identity_change_does_not_reuse_another_pin(self):
        self.probe({"RESULT": True})
        self.connect("ibkr_gateway", {"port": "5000", "tls_certificate_sha256": "b"*64})
        response = Connection(Response({"RESULT": False}))
        with patch.object(ibkr, "_LoopbackConnection", return_value=response) as transport:
            result = self.only({"probe": True})
        transport.assert_called_once_with(5000, "b"*64)
        self.assertEqual(result["status"], "needs_signin")

    def test_bad_or_oversized_sso_body_is_bounded_unverified(self):
        for response in (Response(raw=b"not-json"), Response({"RESULT": "true"}),
                         Response({"RESULT": True}, length="999999"), Response(raw=b"x"*(setup.MAX_SSO_BYTES+2))):
            with self.subTest(length=response.length):
                self.reset_probes()
                result, connection, _ = self.probe(response=response)
                self.assertEqual(result["status"], "session_unknown")
                self.assertTrue(connection.closed)
                if response.read_limit is not None:self.assertEqual(response.read_limit, setup.MAX_SSO_BYTES+1)

    def test_unavailable_gateway_and_certificate_errors_need_different_actions(self):
        self.connect("ibkr_gateway")
        for error, status in ((OSError("private diagnostic"), "unavailable"),
                              (ssl.SSLCertVerificationError("private TLS detail"), "needs_setup"),
                              (ibkr.ConnectorError("private certificate detail"), "needs_setup")):
            connection = Connection(Response({"RESULT": True}))
            with self.subTest(status=status):
                self.reset_probes()
                with patch.object(ibkr, "_LoopbackConnection", return_value=connection), patch.object(connection, "connect", side_effect=error):
                    result = self.only({"probe": True})
                self.assertEqual(result["status"], status)
                self.assertEqual(result["required_action"], "setup")
                self.assertNotIn("private", json.dumps(result))
                self.assertFalse(connection.calls)

    def test_ibkr_auth_cannot_be_disabled_redirected_or_manually_asserted(self):
        self.connect("ibkr_gateway")
        for auth in ({"auth_kind": "none"}, BROWSER):
            with self.subTest(auth=auth), self.assertRaises(ValueError):
                self.connect("ibkr_gateway", auth=auth)
        with self.assertRaises(ValueError):self.s.session_setup({"confirm_source_id": "ibkr_gateway"})

    def test_unknown_sources_and_incomplete_entitlements_stay_pending(self):
        self.s.store.save_connection("removed-provider", {}, ENTITLEMENT)
        self.s.store.save_connection("bluesky", {}, {"personal_use": True})
        report = self.s.session_setup()
        self.assertEqual(report["pending_count"], 2)
        self.assertTrue(all(e["status"] == "needs_setup" for e in report["entries"]))

    def test_bad_session_actions_do_not_probe_or_confirm_other_types(self):
        self.connect()
        for body in ([], {"probe": 1}, {"unknown": True}, {"confirm_source_id": []}, {"confirm_source_id": "bluesky"}):
            with self.subTest(body=body), self.assertRaises(ValueError):self.s.session_setup(body)


if __name__ == "__main__":
    unittest.main()
