"""Data integrity, credential isolation and authenticated end-to-end operations."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from quantlab.service import Service
from quantlab.store import Store
from quantlab import native


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)

    def save(self):
        return self.store.save_dataset({"source_id": "test", "raw": "raw response", "records": [
            {"event_time": "2024-01-01", "available_at": None, "close": 100},
            {"event_time": "2024-01-02", "available_at": "2024-01-03T00:00:00Z", "close": 101},
            {"event_time": "2024-01-02", "available_at": "2024-01-05T00:00:00Z", "close": 102}]})

    def test_asof_excludes_unknown_and_future_revision(self):
        dataset = self.save()
        selected = self.store.dataset(dataset["id"], "2024-01-04T00:00:00Z")
        self.assertEqual([r["close"] for r in selected["records"]], [101])
        self.assertTrue(dataset["warnings"])
        with self.assertRaises(ValueError):
            self.store.dataset(dataset["id"], "2024-01-04")

    def test_snapshot_tampering_is_detected(self):
        dataset = self.save()
        path = Path(self.temp.name) / "blobs" / (dataset["records_hash"] + ".json")
        path.write_text("[]")
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.store.dataset(dataset["id"])

    def test_concurrent_identical_snapshots_publish_atomically(self):
        from concurrent.futures import ThreadPoolExecutor
        payload = [{"value": i} for i in range(10000)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            hashes = list(pool.map(lambda _: self.store.blob(payload), range(24)))
        self.assertEqual(len(set(hashes)), 1)
        self.assertEqual(self.store.read_blob(hashes[0]), payload)

    def test_receipt_tampering_is_detected(self):
        receipt = self.store.save_experiment({"method": "pricing", "result": {"price": 1}})
        self.assertEqual(self.store.experiment(receipt["id"]), receipt)
        with self.store.connect() as db:
            modified = dict(receipt, result={"price": 999})
            db.execute("UPDATE experiments SET receipt=? WHERE id=?", (json.dumps(modified), receipt["id"]))
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.store.experiment(receipt["id"])

    @unittest.skipUnless(os.name == "nt", "DPAPI is a Windows backend")
    def test_credentials_protected_and_metadata_has_no_secret(self):
        self.store.save_connection("test", {"api_key": "TEST-PRIVATE-KEY"}, {"personal_use": True})
        self.assertEqual(self.store.credentials("test")["api_key"], "TEST-PRIVATE-KEY")
        self.assertNotIn("TEST-PRIVATE-KEY", json.dumps(self.store.connections()))
        with self.store.connect() as db:
            sealed = db.execute("SELECT sealed FROM connections").fetchone()[0]
        self.assertNotIn("TEST-PRIVATE-KEY", sealed)


@unittest.skipUnless(native.available(), "Build C++ core first")
class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = Service(self.temp.name)

    def test_dataset_backtest_and_receipt_reproduction(self):
        demo = self.service.demo()
        receipt = self.service.run({"method": "backtest", "dataset_id": demo["dataset"]["id"], "params": {"fast": 5, "slow": 20}, "hypothesis": "Synthetic integration test"})
        self.assertEqual(receipt["dataset_hash"], demo["dataset"]["records_hash"])
        self.assertEqual(len(receipt["engine"]["sha256"]), 64)
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        self.assertEqual(self.service.store.experiment(receipt["id"]), receipt)

    def test_csv_import_and_duplicate_revision_block(self):
        ds = self.service.import_csv("event_time,available_at,close\n2024-01-01,,100\n2024-01-02,,101\n2024-01-02,,102\n")
        with self.assertRaisesRegex(ValueError, "unique event_time"):
            self.service.run({"method": "risk", "dataset_id": ds["id"]})
        with self.assertRaises(ValueError):
            self.service.import_csv("event_time,close\n2024-01-01,NaN\n")

    def test_dataset_params_cannot_misattribute_supplied_arrays(self):
        ds = self.service.demo()["dataset"]
        with self.assertRaisesRegex(ValueError, "not both"):
            self.service.run({"method": "risk", "dataset_id": ds["id"], "params": {"returns": [0, 0]}})

    def test_offset_duplicates_are_detected_as_same_instant(self):
        ds = self.service.import_csv("event_time,close\n2024-01-01T12:00:00Z,100\n2024-01-01T07:00:00-05:00,101\n2024-01-02T12:00:00Z,102\n")
        with self.assertRaisesRegex(ValueError, "unique event_time"):
            self.service.run({"method": "risk", "dataset_id": ds["id"]})

    def test_walk_forward_dataset_binding_and_event_study(self):
        ds = self.service.demo()["dataset"]
        receipt = self.service.run({"method": "walk_forward", "dataset_id": ds["id"], "params": {"train_size": 120, "test_size": 60}})
        self.assertTrue(receipt["result"]["folds"])
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        event = self.service.run({"method": "event_study", "params": {"abnormal_returns": [[.01,.02,.01],[0,-.01,.03],[-.01,.01,.02]], "event_offset": 1}})
        self.assertEqual(event["result"]["event_count"], 3)

    @unittest.skipUnless(os.name == "nt", "DPAPI is a Windows backend")
    def test_free_source_setup_and_entitlement_persist_in_snapshot(self):
        from unittest.mock import patch
        with self.assertRaisesRegex(ValueError, "setup first"):
            self.service.fetch({"source_id": "bank_of_canada"})
        with self.assertRaises(ValueError):
            self.service.save_connection({"source_id": "bank_of_canada", "credentials": {}, "entitlement": {"personal_use": "false"}})
        self.service.save_connection({"source_id": "bank_of_canada", "credentials": {}, "entitlement": {"personal_use": True, "storage": True, "display": True}})
        fake = {"source_id": "bank_of_canada", "records": [{"event_time": "2024-01-01", "value": 1.3}], "raw": "exact response"}
        with patch("quantlab.connectors.fetch", return_value=fake):
            metadata = self.service.fetch({"source_id": "bank_of_canada", "params": {}})
        stored = self.service.store.dataset(metadata["id"])["dataset"]
        self.assertEqual(stored["provenance"]["entitlement_at_ingestion"]["storage"], True)
        self.assertEqual(len(stored["provenance"]["normalizer_sha256"]), 64)

    def test_backup_restore_preserves_registry_and_blobs(self):
        import subprocess
        import sys
        import zipfile
        from quantlab.store import ROOT
        ds = self.service.demo()["dataset"]
        receipt = self.service.run({"method": "risk", "dataset_id": ds["id"], "params": {}})
        archive_path = Path(self.temp.name) / "backup.zip"
        proc = subprocess.run([sys.executable, "-m", "quantlab", "--home", self.temp.name, "backup", str(archive_path)], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        restored_path = Path(self.temp.name) / "restored"
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(restored_path)
        restored = Service(restored_path)
        self.assertEqual(restored.store.dataset(ds["id"])["dataset"]["records_hash"], ds["records_hash"])
        self.assertTrue(restored.reproduce(receipt["id"])["matches"])


@unittest.skipUnless(os.name == "nt" and native.available(), "Windows DPAPI and compiled core required")
class HttpTests(unittest.TestCase):
    def setUp(self):
        from quantlab.server import make_server, api_token
        self.temp = tempfile.TemporaryDirectory()
        self.server, self.launch_url = make_server(0, self.temp.name)
        self.base = "http://127.0.0.1:" + str(self.server.server_port)
        self.token = api_token(Store(self.temp.name))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None, auth=True, headers=None):
        supplied = {"Authorization": "Bearer " + self.token} if auth else {}
        if body is not None:
            supplied["Content-Type"] = "application/json"
        supplied.update(headers or {})
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, headers=supplied)
        return urllib.request.urlopen(request)

    def test_authentication_csrf_host_and_full_research_roundtrip(self):
        with self.assertRaises(urllib.error.HTTPError) as unauth:
            self.request("/api/health", auth=False)
        self.assertEqual(unauth.exception.code, 401)
        unauth.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as cross:
            self.request("/api/research/run", {"method": "pricing"}, headers={"Origin": "https://untrusted.example"})
        self.assertEqual(cross.exception.code, 403)
        cross.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as host:
            self.request("/api/health", headers={"Host": "untrusted.example"})
        self.assertEqual(host.exception.code, 403)
        host.exception.close()
        with self.request("/api/research/run", {"method": "pricing", "params": {}}) as response:
            receipt = json.load(response)
        self.assertAlmostEqual(receipt["result"]["price"], 10.450583572185565)
        with self.request("/api/experiments/" + receipt["id"]) as response:
            self.assertEqual(json.load(response)["receipt_hash"], receipt["receipt_hash"])

    def test_one_use_bootstrap_sets_httponly_session(self):
        import http.cookiejar
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        with opener.open(self.launch_url) as response:
            self.assertEqual(response.status, 200)
        with opener.open(self.base + "/api/health") as response:
            self.assertTrue(json.load(response)["native_available"])
        with self.assertRaises(urllib.error.HTTPError) as repeat:
            opener.open(self.launch_url)
        self.assertEqual(repeat.exception.code, 401)
        repeat.exception.close()
        cookie = list(jar)[0]
        self.assertTrue(cookie.has_nonstandard_attr("HttpOnly"))


if __name__ == "__main__":
    unittest.main()
