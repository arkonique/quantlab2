"""Model registry, archived replay, workflows and data-bound end-to-end contracts."""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from quantlab import native
from quantlab.service import Service
from quantlab.store import ROOT


@unittest.skipUnless(native.available(), "Build C++ engine first")
class InstitutionalPlatformTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        def cleanup():
            # Windows can briefly retain an image/AV handle after process exit.
            # Retry only the known temporary directory; never suppress failure.
            for attempt in range(10):
                try:
                    self.temporary.cleanup()
                    return
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(.05)
        self.addCleanup(cleanup)
        self.service = Service(self.temporary.name)

    def test_every_model_contract_example_runs_and_accepts_its_schema(self):
        definitions = native.definitions()
        self.assertGreaterEqual(len(definitions), 40)
        self.assertEqual(len({d["id"] for d in definitions}), len(definitions))
        for definition in definitions:
            with self.subTest(model=definition["id"]):
                self.assertLessEqual(set(definition["sample_params"]), set(definition["parameters"]))
                result = native.run(definition["id"], definition["sample_params"])
                self.assertIsInstance(result, dict)
                self.assertIsNot(result.get("converged"), False)
                with self.assertRaisesRegex(ValueError, "Unknown parameters"):
                    native.run(definition["id"], dict(definition["sample_params"], misspelled_parameter=1))

    def test_reference_pipeline_persists_resolved_inputs_and_exact_outputs(self):
        spec = json.loads((ROOT/"examples/institutional_pipeline.json").read_text())
        receipt = self.service.pipeline(spec)
        self.assertEqual(receipt["status"], "completed")
        runs = [self.service.store.experiment(step["experiment_id"]) for step in receipt["steps"]]
        self.assertEqual(runs[1]["params"]["covariance"], runs[0]["result"]["covariance"])
        self.assertEqual(runs[2]["params"]["weights"], runs[1]["result"]["weights"])
        self.assertEqual(self.service.store.workflow(receipt["id"]), receipt)
        self.assertTrue(all(self.service.reproduce(run["id"])["matches"] for run in runs))

    def test_pipeline_records_partial_failure_and_blocks_nonconverged_outputs(self):
        spec = {"steps":[{"id":"first","method":"pricing","params":{}},{"id":"bad","method":"portfolio_optimize","params":{"covariance":{"$ref":"later.result.covariance"}}}]}
        result = self.service.pipeline(spec)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(result["steps"]), 1)
        self.assertEqual(result["failure"]["step_id"], "bad")
        with patch.object(self.service, "run", return_value={"id":"fake","receipt_hash":"fake","method":"covariance_model","result":{"eigensolver_converged":False}}) as run:
            result = self.service.pipeline({"steps":[{"id":"first","method":"covariance_model","params":{}},{"id":"never","method":"pricing","params":{}}]})
        self.assertEqual(run.call_count, 1)
        self.assertEqual(result["status"], "failed")
        self.assertIn("eigensolver_converged", result["failure"]["error"])

    def test_replay_survives_current_engine_and_model_contract_changes(self):
        receipt = self.service.run({"method":"pricing","params":{}})
        changed = Path(self.temporary.name)/"different-engine.exe"
        changed.write_bytes(b"This deliberately is not an executable; replay must use the archived binary")
        with patch("quantlab.native.engine_path", return_value=changed), patch("quantlab.native.definitions", return_value=[]):
            replay = self.service.reproduce(receipt["id"])
        self.assertTrue(replay["matches"])
        self.assertFalse(replay["current_engine_matches"])
        self.assertEqual(replay["replay_engine"], "archived")
        archived = self.service.store.archived_engine(receipt["engine"]["sha256"])
        # Windows can briefly retain a just-executed image mapping. Replace the
        # test artifact with corrupt bytes instead of opening that image in place.
        corrupt = archived.with_suffix(".corrupt")
        corrupt.write_bytes(b"corrupt")
        deadline = time.monotonic() + 2
        while True:
            try:
                corrupt.replace(archived)
                break
            except OSError as exc:
                if os.name != "nt" or exc.errno not in (13, 22) or time.monotonic() >= deadline:
                    raise
                time.sleep(.02)
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.reproduce(receipt["id"])

    def panel(self, unknown=False):
        start = datetime(2024,1,1,21,tzinfo=timezone.utc)
        rows = []
        for i, values in enumerate([[100,100],[101,99],[102,98],[103,100],[104,101]]):
            for symbol,value in zip(["A","B"],values):
                rows.append({"symbol":symbol,"event_time":(start+timedelta(days=i)).isoformat(),"available_at":None if unknown else (start+timedelta(days=i,minutes=1)).isoformat(),"close":value})
        return self.service.import_records(rows)

    def test_multiasset_binding_has_stable_column_order_and_publication_delay(self):
        dataset = self.panel()
        run = self.service.run({"method":"multi_asset_backtest","dataset_id":dataset["id"],"symbols":["B","A"],"params":{"target_weights":[[.5,.5],None,None,None,None],"commission_bps":0,"slippage_bps":0}})
        self.assertEqual(run["data_binding"]["symbols"], ["B","A"])
        self.assertEqual(run["params"]["prices"][1], [99,101])
        self.assertEqual(run["params"]["availability_indices"][0], 1)
        self.assertEqual(run["result"]["equity_curve"][:3], [100000,100000,100000])
        unknown = self.panel(unknown=True)
        with self.assertRaisesRegex(ValueError, "verified publication"):
            self.service.run({"method":"multi_asset_backtest","dataset_id":unknown["id"],"params":{"target_weights":[[.5,.5],None,None,None,None]}})

    def test_covariance_binding_returns_and_macro_signed_levels(self):
        dataset = self.panel()
        covariance = self.service.run({"method":"covariance_model","dataset_id":dataset["id"],"symbols":["A","B"],"params":{"method":"oas"}})
        self.assertAlmostEqual(covariance["params"]["returns"][0][0], .01)
        self.assertAlmostEqual(covariance["params"]["returns"][0][1], -.01)
        macro = self.service.import_records([{"series":"RATE","event_time":f"2024-0{i+1}","value":v} for i,v in enumerate([-.02,0,.01,-.005,.004])])
        state = self.service.run({"method":"kalman_filter","dataset_id":macro["id"],"value_field":"value","params":{"process_variance":.00001,"observation_variance":.0001}})
        self.assertEqual(state["params"]["observations"], [-.02,0,.01,-.005,.004])
        self.assertEqual(state["data_binding"]["symbols"], ["RATE"])

    def test_historical_dataset_reads_choose_latest_visible_revision(self):
        ds = self.service.import_records([
            {"symbol":"A","event_time":"2024-01-01","available_at":"2024-01-01T21:01:00Z","close":100},
            {"symbol":"A","event_time":"2024-01-02","available_at":"2024-01-02T21:01:00Z","close":101},
            {"symbol":"A","event_time":"2024-01-02","available_at":"2024-01-05T21:01:00Z","close":150},
            {"symbol":"A","event_time":"2024-01-03","available_at":"2024-01-03T21:01:00Z","close":102},
            {"symbol":"A","event_time":"2024-01-10","available_at":"2024-01-01T21:01:00Z","close":999}])
        records = self.service.store.dataset(ds["id"], "2024-01-04T00:00:00Z")["records"]
        self.assertEqual([r["close"] for r in records], [100,101,102])
        run = self.service.run({"method":"risk","dataset_id":ds["id"],"as_of":"2024-01-04T00:00:00Z","params":{}})
        self.assertAlmostEqual(run["params"]["returns"][0], .01)

    def test_small_sample_defaults_and_tail_confidence_are_consistent(self):
        result = native.run("performance", {"returns":[-.1,-.04,.01,.03],"confidence":.625,"bootstrap_samples":0})
        self.assertEqual(result["confidence"], .625)
        self.assertAlmostEqual(result["historical_expected_shortfall"], (.1+.5*.04)/1.5)
        defaults = native.run("performance", {"returns":[-.1,-.04,.01,.03]})
        self.assertEqual(defaults["block_size"], 4)
        cv = native.run("purged_cv", {"label_end":[0,1,2]})
        self.assertEqual(cv["n_splits"], 3)


if __name__ == "__main__":
    unittest.main()
