"""Regression checks over the shipped real observations and frozen study plan."""
from copy import deepcopy
from datetime import date, timedelta
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location("shipping_study", Path(__file__).resolve().parents[1] / "shipping_study.py")
STUDY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STUDY)


class ShippingStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = STUDY.build_study()

    def test_fixed_real_sources_and_unknown_clocks_survive_weekly_transformation(self):
        study = self.study
        self.assertEqual([source["source_id"] for source in study["sources"]], ["imf_portwatch", "open_meteo", "fred"])
        for source in study["sources"]:
            self.assertFalse(source["snapshot"]["simulated"])
            self.assertEqual(len(source["snapshot"]["records"]), len(study["records"]))
            self.assertIn("original_response", source["snapshot"]["raw"])
            for original, combined in zip(source["snapshot"]["records"], study["records"]):
                self.assertEqual(original["event_time"], combined["event_time"])
                self.assertIsNone(original["available_at"])
                self.assertGreater(original["known_from"][:10], combined["label_end"][:10])
                for field in source["fields"]:
                    self.assertEqual(original[field], combined[field])

    def test_weekly_targets_are_forward_and_frozen_train_labels_do_not_overlap_holdout(self):
        rows, split = self.study["records"], self.study["split"]
        train = [row for row in rows if row["event_time"] <= split["train_end"]]
        holdout = [row for row in rows if row["event_time"] >= split["holdout_start"]]
        self.assertEqual((len(train), len(holdout)), (51, 52))
        self.assertEqual(len(train) + len(holdout), len(rows))
        self.assertLessEqual(max(row["label_end"] for row in train), min(row["event_time"] for row in holdout))
        for row, following in zip(rows, rows[1:]):
            self.assertAlmostEqual(row["next_brent_return"], following["brent_return"], places=15)
            self.assertEqual(row["label_end"], following["event_time"])
            self.assertEqual(date.fromisoformat(row["event_time"][:10]) - date.fromisoformat(row["feature_week_start"]), timedelta(days=7))

    def test_provider_value_mismatch_rejects_before_research(self):
        sources = [STUDY._load(item[2], STUDY.DIRECTORY) for item in STUDY.SOURCES]
        changed = deepcopy(sources)
        changed[0]["records"][0]["n_total"] += 1
        with self.assertRaisesRegex(ValueError, "PortWatch observations differ"):
            STUDY._validate_raw(*changed)

    def test_missing_daily_shipping_does_not_silently_fill_or_drop_a_week(self):
        sources = [STUDY._load(item[2], STUDY.DIRECTORY) for item in STUDY.SOURCES]
        sources[0]["records"] = sources[0]["records"][1:]
        with self.assertRaisesRegex(ValueError, "Incomplete daily shipping/weather week"):
            STUDY._weekly(*sources)

    def test_changed_input_bytes_fail_the_frozen_manifest(self):
        with tempfile.TemporaryDirectory(prefix="quantlab-shipping-input-check-") as temporary:
            directory = Path(temporary)
            for filename in STUDY.INPUT_HASHES:
                shutil.copyfile(STUDY.DIRECTORY / filename, directory / filename)
            changed = directory / "gatun-weather.json"
            changed.write_bytes(changed.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Retained study input has changed"):
                STUDY.build_study(directory)

    def test_hypothesis_and_no_tuning_controls_match_the_frozen_plan(self):
        plan = json.loads((STUDY.DIRECTORY / "plan.json").read_text())
        self.assertTrue(plan["written_before_model_execution"])
        self.assertFalse(plan["model_results_inspected_before_plan"])
        self.assertEqual(self.study["features"], ["brent_return", "shipping_shock", "rainfall_100mm"])
        self.assertEqual(self.study["baseline_features"], ["brent_return"])
        self.assertEqual(self.study["model_params"], {"method": "factor_model", "intercept": True, "hac_lags": 4, "small_sample": True})


if __name__ == "__main__":
    unittest.main()
