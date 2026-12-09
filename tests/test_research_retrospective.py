"""Information-time guards and frozen-score arithmetic, independent of study outcomes."""
import copy
import tempfile
import unittest

from quantlab import native, research_data
from quantlab.store import Store


class RetrospectiveTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(self.directory.name)
        self.rows = [{"event_time": f"2024-01-{i+1:02d}T00:00:00Z", "available_at": None,
                      "known_from": "2026-01-01T00:00:00Z", "retrieved_at": "2026-01-01T00:00:00Z",
                      "label_end": f"2024-01-{i+2:02d}T00:00:00Z", "x": i, "target": 2*i+1} for i in range(8)]
        self.source = self.save(self.rows)

    def save(self, rows):
        return self.store.save_dataset({"source_id": "test_fixture", "simulated": True, "records": rows, "raw": rows})

    def selection(self):
        return {"dataset_id": self.source["id"], "feature_fields": [["x"]], "target_field": ["target"], "label_end_field": ["label_end"]}

    def test_retrospective_opt_in_cannot_make_the_same_data_historically_eligible(self):
        original = copy.deepcopy(self.rows)
        selection = self.selection()
        with self.assertRaisesRegex(ValueError, "decision-available"):
            research_data.bind(self.store, "factor_model", {}, {**selection, "as_of": "2026-02-01T00:00:00Z"})
        params, binding = research_data.bind(self.store, "factor_model", {}, {**selection, "analysis_mode": "retrospective"})
        self.assertFalse(binding["historically_tradable"])
        self.assertEqual(binding["analysis_mode"], "retrospective")
        self.assertEqual(params["y"], [r["target"] for r in original])
        self.assertEqual(self.store.dataset(self.source["id"])["records"], original)
        self.assertTrue(research_data.verify_binding(self.store, binding, params))
        with self.assertRaisesRegex(ValueError, "as_of"):
            research_data.bind(self.store, "factor_model", {}, {**selection, "analysis_mode": "retrospective", "as_of": "2026-01-01T00:00:00Z"})
        with self.assertRaisesRegex(ValueError, "limited"):
            research_data.bind(self.store, "execution_backtest", {}, {**selection, "analysis_mode": "retrospective"})

    def test_observation_join_preserves_unknown_and_nested_clocks_and_replays(self):
        right = self.save([{**row, "available_at": "2024-01-01T00:00:00Z", "observation": 10+i} for i,row in enumerate(self.rows)])
        result = research_data.prepare(self.store, {"dataset_id": self.source["id"], "operations": [
            {"op": "observation_join", "dataset_id": right["id"], "keys": ["event_time"], "prefix": "weather", "how": "inner"}]})
        self.assertTrue(all(row["available_at"] is None for row in result["records"]))
        self.assertEqual(result["records"][0]["weather"]["observation"], 10)
        self.assertEqual(result["records"][0]["weather"]["available_at"], "2024-01-01T00:00:00Z")
        self.assertTrue(research_data.reproduce(self.store, result["dataset"]["id"])["matches"])
        self.assertEqual(len(result["preparation"]["parent_datasets"]), 2)

    def test_observation_join_rejects_ambiguous_or_missing_keys_and_never_zero_fills(self):
        for rows in ([self.rows[0], self.rows[0]], [{"x": 2}]):
            right = self.save(rows)
            with self.assertRaises(ValueError):
                research_data.prepare(self.store, {"dataset_id": self.source["id"], "operations": [
                    {"op": "observation_join", "dataset_id": right["id"], "keys": ["event_time"], "prefix": "right"}]})
        right = self.save(self.rows[:1])
        result = research_data.prepare(self.store, {"dataset_id": self.source["id"], "operations": [
            {"op": "observation_join", "dataset_id": right["id"], "keys": ["event_time"], "prefix": "right", "how": "left"}]})
        self.assertIsNone(result["records"][1]["right"])

    def test_irregular_calendar_sessions_cannot_claim_positive_calendar_hac_lags(self):
        rows = self.rows[:3] + [{**r, "event_time": r["event_time"].replace("01-04", "01-05")} for r in self.rows[3:4]]
        self.source = self.save(rows)
        selection = {**self.selection(), "analysis_mode": "retrospective"}
        with self.assertRaisesRegex(ValueError, "equally spaced"):
            research_data.bind(self.store, "factor_model", {"hac_lags": 1}, selection)
        research_data.bind(self.store, "factor_model", {"hac_lags": 0}, selection)

    def test_malformed_modes_and_hac_controls_fail_as_validation_errors(self):
        for mode in ([], {}, None, 0):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                research_data.bind(self.store, "factor_model", {}, {**self.selection(), "analysis_mode": mode})
        for lags in (None, "1", [], True, -1, 10000):
            with self.subTest(lags=lags), self.assertRaises(ValueError):
                research_data.bind(self.store, "factor_model", {"hac_lags": lags}, {**self.selection(), "analysis_mode": "retrospective"})

    @unittest.skipUnless(native.available(), "Build C++ engine")
    def test_native_frozen_prediction_never_refits_and_contributions_reconcile(self):
        params = {"factors": [[1,2], [2,-1], [-1,3]], "y": [5,4,-2], "coefficients": [1,2,-.5], "baseline_value": 0}
        result = native.run("linear_prediction", params)
        expected = [2,5.5,-2.5]
        self.assertEqual(result["predictions"], expected)
        self.assertAlmostEqual(result["mse"], (9+2.25+.25)/3)
        self.assertFalse(result["fitted_on_evaluation_rows"])
        self.assertEqual([sum(row) for row in result["contributions"]], expected)
        changed = native.run("linear_prediction", {**params, "y": [1000,-1000,0]})
        self.assertEqual(changed["predictions"], expected)
        self.assertEqual(changed["coefficients"], params["coefficients"])
        with self.assertRaises(ValueError):
            native.run("linear_prediction", {**params, "coefficients": [1,2]})


if __name__ == "__main__":
    unittest.main()
