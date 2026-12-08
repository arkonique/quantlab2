"""Saved surface lineage, immutable inputs, terminal/SDK and HTTP integration."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
from unittest.mock import patch

from quantlab import native
from quantlab.service import Service
from quantlab.store import ROOT, digest
from tests.test_vol_surface_data import snapshot_fixture


def planted_snapshot():
    """Independent Black prices on a globally admissible planted SSVI surface."""
    data = snapshot_fixture()
    normal = lambda x: .5 * math.erfc(-x / math.sqrt(2))
    for row in data["records"]:
        # Fixture maturities include an extra 23 seconds; never use stale maturity.
        day = float(row["instrument_name"].split("-")[1])
        t = (day * 86400 + 23) / (365 * 86400)
        theta = .25 * t
        phi = .5 / (theta ** .3 * (1 + theta) ** .7)
        k = math.log(row["strike"] / row["forward"])
        w = theta / 2 * (1 - .3 * phi * k + math.sqrt((phi * k - .3) ** 2 + 1 - .3 ** 2))
        d1 = -k / math.sqrt(w) + math.sqrt(w) / 2
        d2 = d1 - math.sqrt(w)
        call = 100 * (normal(d1) - math.exp(k) * normal(d2))
        price = call if row["option"] == "call" else call - 100 * (1 - math.exp(k))
        spread = max(.01, price * .03)
        row.update(bid_coin=max(price - spread, price / 2) / 100,
                   ask_coin=(price + spread) / 100)
    data["raw"] = {"synthetic": "planted SSVI, independent Black formula"}
    return data


@unittest.skipUnless(native.available(), "Build C++ engine")
class SurfaceServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = Service(self.temp.name)

    def fit(self):
        snapshot = self.service.store.save_dataset(planted_snapshot())
        receipt = self.service.run({"method": "ssvi_calibrate", "dataset_id": snapshot["id"],
                                    "surface_selection": {"max_quotes": 64}, "params": {}})
        self.assertIs(receipt["result"]["accepted"], True, str(receipt["result"]))
        return snapshot, receipt

    @staticmethod
    def query():
        return {"queries": [{"maturity": .2, "forward": 110, "discount_factor": 100/110,
                             "strike": 100, "option": "call"}]}

    def test_full_selection_fit_evaluation_and_archived_replays(self):
        dataset, receipt = self.fit()
        binding = receipt["data_binding"]
        self.assertEqual(receipt["dataset_hash"], dataset["records_hash"])
        self.assertEqual(binding["source_raw_hash"], dataset["raw_hash"])
        self.assertGreater(binding["quality"]["role_counts"]["whole_expiry_holdout"], 0)
        self.assertEqual(binding["selection"]["max_quotes"], 64)
        self.assertEqual(binding["selection"]["min_days"], 7)
        expected = hashlib.sha256((ROOT / "quantlab/vol_surface.py").read_bytes()).hexdigest()
        self.assertEqual(binding["selection_sha256"], expected)
        self.assertTrue((self.service.store.home / "engines" / (expected + ".py")).is_file())
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        priced = self.service.run({"method": "ssvi_surface", "surface_fit_id": receipt["id"],
                                   "params": self.query()})
        self.assertEqual(priced["data_binding"]["fit_receipt_hash"], receipt["receipt_hash"])
        self.assertEqual(priced["params"]["surface"], receipt["result"]["surface"])
        self.assertTrue(self.service.reproduce(priced["id"])["matches"])

    def test_binding_rejects_ambiguous_inputs_wrong_sources_and_unknown_selection(self):
        data = self.service.store.save_dataset(planted_snapshot())
        base = {"method": "ssvi_calibrate", "dataset_id": data["id"]}
        for extra in ({"as_of": "2025-01-01T00:00:00Z"}, {"calibration_expiry": "x"},
                      {"params": {"quotes": []}}, {"params": {"holdout_expiries": []}},
                      {"surface_selection": {"unknown": 1}}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.service.run({**base, **extra})
        wrong = planted_snapshot(); wrong["source_id"] = "user_records"
        saved = self.service.store.save_dataset(wrong)
        with self.assertRaisesRegex(ValueError, "Deribit"):
            self.service.run({**base, "dataset_id": saved["id"]})

    def test_rejected_fit_cannot_be_bound_and_pipeline_stops(self):
        definition = next(item for item in native.definitions() if item["id"] == "ssvi_calibrate")
        params = deepcopy(definition["sample_params"])
        params["max_evaluations"] = 50
        failed = self.service.run({"method": "ssvi_calibrate", "params": params})
        self.assertIs(failed["result"]["accepted"], False)
        with self.assertRaisesRegex(ValueError, "accepted"):
            self.service.run({"method": "ssvi_surface", "surface_fit_id": failed["id"], "params": self.query()})
        flow = self.service.pipeline({"steps": [
            {"id": "fit", "method": "ssvi_calibrate", "params": params},
            {"id": "price", "method": "ssvi_surface", "surface_fit_id": {"$ref": "fit.id"}, "params": self.query()}]})
        self.assertEqual(flow["status"], "failed")
        self.assertEqual(len(flow["steps"]), 1)

    def test_raw_and_selector_corruption_prevent_replay_and_bound_evaluation(self):
        data, receipt = self.fit()
        selector = self.service.store.home / "engines" / (receipt["data_binding"]["selection_sha256"] + ".py")
        original = selector.read_bytes()
        selector.write_bytes(b"tampered selector")
        with self.assertRaisesRegex(RuntimeError, "selector integrity"):
            self.service.reproduce(receipt["id"])
        selector.write_bytes(original)
        (self.service.store.home / "blobs" / (data["raw_hash"] + ".json")).write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.reproduce(receipt["id"])
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.run({"method": "ssvi_surface", "surface_fit_id": receipt["id"], "params": self.query()})

    def test_successful_pipeline_keeps_parent_receipt(self):
        data = self.service.store.save_dataset(planted_snapshot())
        flow = self.service.pipeline({"steps": [
            {"id": "fit", "method": "ssvi_calibrate", "dataset_id": data["id"],
             "surface_selection": {"max_quotes": 48}},
            {"id": "price", "method": "ssvi_surface", "surface_fit_id": {"$ref": "fit.id"}, "params": self.query()}]})
        self.assertEqual(flow["status"], "completed", flow)
        priced = self.service.store.experiment(flow["steps"][1]["experiment_id"])
        self.assertEqual(priced["data_binding"]["fit_id"], flow["steps"][0]["experiment_id"])

    def test_cli_and_sdk_pass_selection_and_parent_ids(self):
        from quantlab.cli import execute, parser
        from quantlab.sdk import LocalClient
        expected = {"method": "ssvi_surface", "params": self.query(), "surface_fit_id": "fit123"}
        client = LocalClient(self.temp.name)
        with patch.object(client.service, "run", return_value={}) as run:
            client.run(expected["method"], expected["params"], surface_fit_id="fit123", surface_selection={"max_quotes": 24})
            self.assertEqual(run.call_args.args[0]["surface_fit_id"], "fit123")
        args = parser().parse_args(["run", "ssvi_surface", "--surface-fit", "fit123",
                                    "--surface-selection", '{"max_quotes":24}'])
        with patch("quantlab.cli.Service", return_value=self.service), patch.object(self.service, "run", return_value={}) as run, patch("quantlab.cli.output"):
            execute(args)
        self.assertEqual(run.call_args.args[0]["surface_selection"], {"max_quotes": 24})
        self.assertEqual(run.call_args.args[0]["surface_fit_id"], "fit123")

    def test_authenticated_http_evaluates_accepted_surface(self):
        from quantlab.server import make_server
        _, fitted = self.fit()
        from quantlab.server import api_token
        server, _ = make_server(0, self.temp.name)
        token = api_token(self.service.store)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            body = json.dumps({"method": "ssvi_surface", "surface_fit_id": fitted["id"], "params": self.query()}).encode()
            request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/api/research/run", body,
                      {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=15) as response:
                receipt = json.load(response)
            self.assertEqual(receipt["method"], "ssvi_surface")
            self.assertEqual(receipt["data_binding"]["fit_id"], fitted["id"])
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
