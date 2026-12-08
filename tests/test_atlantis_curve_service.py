"""Synthetic CAD source ingestion, native discount identities and archived replay."""
from copy import deepcopy
import json
import math
import tempfile
import unittest
from unittest.mock import patch

from quantlab import atlantis_curve_data as data, native
from quantlab.service import Service
from tests.test_atlantis_curve_data import fixture, RECEIVED

VALUATION = "2026-12-07T07:00:00Z"


@unittest.skipUnless(native.available(), "Build the C++ engine")
class AtlantisCurveServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Service(self.tmp.name)
        self.s.save_connection({"source_id": data.SOURCE_ID, "credentials": {},
            "entitlement": {"personal_use": True, "storage": True, "display": True}})

    def fetched(self):
        with patch.object(data, "_request", return_value=json.dumps(fixture())), \
                patch.object(data, "utcnow", side_effect=["2026-12-07T05:59:59Z", RECEIVED]):
            return self.s.fetch({"source_id": data.SOURCE_ID, "params": {"currency": "CAD"},
                "name": "Synthetic personal CAD fixture"})

    def loaded(self, saved=None, selection=None, **changes):
        saved = saved or self.fetched()
        return self.s.run({"method": "published_rates_curve", "dataset_id": saved["id"],
            "rate_selection": selection or {"currency": "CAD", "valuation_time": VALUATION},
            "params": {"query_times": [0, .25, 1, 5, 29]}, **changes})

    def test_public_catalog_ingestion_preserves_raw_grid_and_receipt_provenance(self):
        source = self.s.source(data.SOURCE_ID)
        self.assertTrue(source["free_tier"])
        self.assertFalse(source["key_required"])
        self.assertEqual(source["credential_fields"], [])
        saved = self.fetched()
        snapshot = self.s.store.dataset(saved["id"])
        self.assertEqual(saved["count"], 32)
        self.assertEqual(self.s.store.read_blob(saved["raw_hash"]), json.dumps(fixture()))
        self.assertEqual([r["node_time_years"] for r in snapshot["records"]],
            [point[1] for point in data.GRID])
        self.assertTrue(all(row["available_at"] == RECEIVED for row in snapshot["records"]))
        self.assertIn("atlantis_curve_data.py", saved["provenance"]["module_hashes"])
        self.assertIn("atlantis_source.json", saved["provenance"]["module_hashes"])
        self.assertFalse(saved["provenance"]["original_publication_vintage_verified"])
        self.assertEqual(saved["provenance"]["source_response_terms"], fixture()["terms"])

    def test_native_retains_entire_grid_rolls_and_values_source_bound_corra_swap(self):
        saved = self.fetched()
        parent = self.loaded(saved)
        result = parent["result"]
        self.assertTrue(result["accepted"])
        self.assertEqual((result["source_node_count"], result["retained_discount_nodes"]), (32, 32))
        self.assertEqual(parent["data_binding"]["source_quality_scope"], data.QUALITY_SCOPE)
        self.assertEqual(parent["data_binding"]["source_evaluation_date"], "2026-12-04")
        self.assertAlmostEqual(parent["params"]["roll_time"], 3 / 365)
        self.assertIn("CAD-CORRA", result["projection_curves"])
        for row in result["queries"]:
            self.assertAlmostEqual(row["discount_factor"], math.exp(-.03 * row["time"]), places=13)
        terms = {"start": "2026-12-08", "end": "2027-12-08", "frequency_months": 12,
            "payment_lag": 0, "day_count": "ACT/365F", "business_day": "unadjusted"}
        trade = {"currency": "CAD", "valuation_time": VALUATION, "notional": 1000000,
            "legs": [{"kind": "fixed", "direction": "pay", "rate": .03, **terms},
                {"kind": "overnight", "direction": "receive", "index": "CAD-CORRA", **terms}]}
        child = self.s.run({"method": "multicurve_swap", "dated_trade": trade,
            "rate_curve_fit_id": parent["id"]})
        expected = 1000000 * math.exp(-.03 * 366 / 365) * (math.expm1(.03) - .03)
        self.assertAlmostEqual(child["result"]["pv"], expected, places=6)
        for receipt in (parent, child):
            self.assertTrue(self.s.reproduce(receipt["id"])["matches"])
            self.assertIn("atlantis_curve_data.py",
                {dep["module"] for dep in receipt["data_binding"]["dependencies"]})
        with self.assertRaisesRegex(ValueError, "not independent market calibration quotes"):
            self.s.run({"method": "multicurve_quote_risk", "dated_trade": trade,
                "rate_curve_fit_id": parent["id"]})

    def test_currency_receipt_and_unreceived_horizon_cannot_be_overridden(self):
        saved = self.fetched()
        for selection in ({"currency": "AUD", "valuation_time": VALUATION},
                {"currency": "NZD", "valuation_time": VALUATION},
                {"currency": "CAD", "valuation_time": "2026-12-07T05:59:59Z"}):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.loaded(saved, selection)
        with self.assertRaises(ValueError):
            self.loaded(saved, params={"query_times": [31]})
        with self.assertRaisesRegex(ValueError, "frozen"):
            self.loaded(saved, params={"curve": {"times": [1], "discount_factors": [.97]}})
        snapshot = self.s.store.dataset(saved["id"])
        bad = deepcopy(snapshot["records"])
        for row in bad:
            row["curve_id"] = "OTHER.CAD.CORRA"
        invalid = self.s.store.save_dataset({"source_id": data.SOURCE_ID, "records": bad,
            "raw": "synthetic inconsistent identity", "fetched_at": RECEIVED,
            "request": {}, "provenance": saved["provenance"]})
        with self.assertRaisesRegex(ValueError, "Atlantis curve identity"):
            self.loaded(invalid)


if __name__ == "__main__":
    unittest.main()
