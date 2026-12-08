import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import error, request

from quantlab import plots
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import digest


class SavedPlotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = Service(self.home)
        self.dataset = self.service.store.save_dataset({"source_id": "synthetic",
            "raw": {"features": [{"latitude": 43.6, "longitude": -79.4}]},
            "records": [{"event_time": "2026-01-01T00:00:00Z", "available_at": None, "close": 10}]})
        self.spec = {"schema": "quantlab2.plot.v1", "dataset_id": self.dataset["id"],
            "records_hash": self.dataset["records_hash"], "collection": "records", "collection_path": [],
            "type": "line", "mappings": {"x": ["event_time"], "y": ["close"]},
            "options": {"title": "Synthetic price", "limit": 100, "sort_x": True}}

    def test_saved_chart_reopens_with_exact_data_and_each_edit_is_immutable(self):
        first = self.service.plots({"spec": self.spec})
        changed = copy.deepcopy(self.spec)
        changed["type"] = "scatter"
        second = self.service.plots({"spec": changed, "name": "Second view"})
        reopened = LocalClient(self.home).plot(first["id"])
        self.assertEqual(reopened, first)
        self.assertEqual(reopened["raw_hash"], self.dataset["raw_hash"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual([row["id"] for row in self.service.plots()], [second["id"], first["id"]])
        self.assertTrue(all("spec" not in row for row in self.service.plots()))

    def test_raw_nested_map_spec_can_reopen_without_losing_its_parent_hash(self):
        self.spec.update(type="globe", collection="raw", collection_path=["features"], raw_hash=self.dataset["raw_hash"],
                         mappings={"lat": ["latitude"], "lon": ["longitude"]})
        saved = LocalClient(self.home).save_plot(self.spec)
        self.assertEqual(self.service.plot(saved["id"])["spec"], self.spec)

    def test_stale_hashes_and_embedded_executable_or_unbounded_specs_are_rejected(self):
        variants = []
        stale = copy.deepcopy(self.spec)
        stale["records_hash"] = "0" * 64
        variants.append(stale)
        for changes in ({"data": [1]}, {"options": {"url": "https://example.com"}},
                        {"mappings": {"x": ["__proto__"]}}, {"options": {"limit": 20001}},
                        {"options": {"raster_min": float("nan")}}, {"options": {"sort_x": 1}}):
            modified = copy.deepcopy(self.spec)
            modified.update(changes)
            variants.append(modified)
        for spec in variants:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                self.service.plots({"spec": spec})
        self.assertEqual(self.service.plots(), [])

    def test_corrupt_saved_receipt_and_corrupt_parent_blob_are_detected(self):
        saved = self.service.plots({"spec": self.spec})
        with self.service.store.connect() as db:
            corrupted = dict(saved, name="Unexpected edit")
            db.execute("UPDATE plot_specs SET receipt=? WHERE id=?", (json.dumps(corrupted), saved["id"]))
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.plots()
        with self.service.store.connect() as db:
            db.execute("UPDATE plot_specs SET receipt=? WHERE id=?", (json.dumps(saved), saved["id"]))
        (self.home / "blobs" / (self.dataset["raw_hash"] + ".json")).write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.plot(saved["id"])

    def test_authenticated_api_and_sdk_round_trip_and_reject_unauthorized_access(self):
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        base = "http://127.0.0.1:" + str(server.server_port)
        client = APIClient(base, api_token(self.service.store))
        with request.urlopen(base + "/") as response:
            policy = response.headers["Content-Security-Policy"]
        self.assertIn("worker-src 'self'", policy)
        self.assertIn("'wasm-unsafe-eval'", policy)
        self.assertNotIn("'unsafe-eval'", policy)
        self.assertNotIn("https:", policy)
        saved = client.save_plot(self.spec, "API view")
        self.assertEqual(client.plot(saved["id"]), saved)
        self.assertEqual(client.plots()[0]["id"], saved["id"])
        with self.assertRaises(error.HTTPError) as rejected:
            request.urlopen(base + "/api/plots/" + saved["id"])
        self.assertEqual(rejected.exception.code, 401)
        rejected.exception.close()
        with self.assertRaises(error.HTTPError) as rejected:
            client.request("/api/plots/" + saved["id"] + "/extra")
        self.assertEqual(rejected.exception.code, 400)
        rejected.exception.close()

    def test_resealed_mismatched_references_and_copied_receipts_are_rejected(self):
        saved = self.service.plots({"spec": self.spec})
        modified = copy.deepcopy(saved)
        modified["spec"]["dataset_id"] = "0" * 32
        modified["spec_hash"] = digest(modified["spec"])
        modified["receipt_hash"] = digest({key: value for key, value in modified.items() if key != "receipt_hash"})
        with self.service.store.connect() as db:
            db.execute("UPDATE plot_specs SET receipt=? WHERE id=?", (json.dumps(modified), saved["id"]))
        with self.assertRaisesRegex(RuntimeError, "reference integrity"):
            self.service.plot(saved["id"])
        with self.service.store.connect() as db:
            db.execute("UPDATE plot_specs SET id=?,receipt=? WHERE id=?", ("1" * 32, json.dumps(saved), saved["id"]))
        with self.assertRaisesRegex(RuntimeError, "reference integrity"):
            self.service.plot("1" * 32)
        with self.assertRaisesRegex(RuntimeError, "reference integrity"):
            self.service.plots()

    def test_parent_registry_hash_must_match_the_metadata_and_blob(self):
        saved = self.service.plots({"spec": self.spec})
        other_hash = self.service.store.blob([{"close": 999}])
        with self.service.store.connect() as db:
            db.execute("UPDATE datasets SET records_hash=? WHERE id=?", (other_hash, self.dataset["id"]))
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.plot(saved["id"])
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.plots({"spec": self.spec})


if __name__ == "__main__":
    unittest.main()
