"""Observed-expiry approval is separate from unseen-expiry validation."""
import tempfile
import math
import unittest

from quantlab import native
from quantlab.service import Service
from quantlab.solvers import dependency_info
from tests.test_vol_surface_data import snapshot_fixture


def atomic_snapshot():
    """Independent atomic payoff fixture, not a smooth-model approximation."""
    data=snapshot_fixture()
    for row in data["records"]:
        day=float(row["instrument_name"].split("-")[1])
        t=(day*86400+23)/(365*86400)
        a=.2*math.sqrt(t);x=row["strike"]/row["forward"]
        c=(1-a)*max(1-x,0)+a*sum(p*max(atom-x,0) for atom,p in
                                      ((0.,.1),(.5,.2),(1.,.4),(1.5,.2),(2.,.1)))
        value=100*(c if row["option"]=="call" else c-1+x)
        row.update(bid_coin=(value-.02)/100,ask_coin=(value+.02)/100)
    data["raw"]={"synthetic":"independent atomic payoff fixture"}
    return data


@unittest.skipUnless(native.available() and dependency_info()["available"], "Build engine and install pinned HiGHS runtime")
class ConvexSurfaceServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = Service(self.temp.name)

    def fit(self):
        dataset = self.service.store.save_dataset(atomic_snapshot())
        receipt = self.service.run({"method": "convex_calibrate", "dataset_id": dataset["id"],
                    "surface_selection": {"mode": "observed_expiries", "max_quotes": 96}})
        self.assertIs(receipt["result"]["accepted"], True, str(receipt["result"]["fit"]))
        return dataset, receipt

    @staticmethod
    def query(maturity):
        return {"queries": [{"maturity": maturity, "forward": 110, "discount_factor": 100/110,
                              "strike": 100, "option": "call"}]}

    def test_market_bound_fit_archive_scope_and_cpp_pricing_replay(self):
        dataset, receipt = self.fit()
        self.assertEqual(receipt["dataset_hash"], dataset["records_hash"])
        self.assertEqual(receipt["engine"]["runtime_kind"], "scipy-highs")
        self.assertEqual(receipt["data_binding"]["selection"]["mode"], "observed_expiries")
        self.assertEqual(receipt["params"]["holdout_expiries"], [])
        self.assertEqual(receipt["surface_approval"]["pricing_scope"], "calibrated_expiries")
        self.assertEqual(receipt["surface_approval"]["tested_whole_expiry_maturities"], [])
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        maturity = receipt["result"]["surface"]["maturities"][1]
        priced = self.service.run({"method": "convex_surface", "surface_fit_id": receipt["id"],
                                   "params": self.query(maturity)})
        self.assertEqual(priced["data_binding"]["fit_receipt_hash"], receipt["receipt_hash"])
        self.assertIsNone(priced["result"]["evaluations"][0]["terminal_density"])
        self.assertTrue(self.service.reproduce(priced["id"])["matches"])

    def test_unvalidated_interpolation_cannot_inherit_accepted_expiry_scope(self):
        _, receipt = self.fit()
        with self.assertRaisesRegex(ValueError, "calibrated expiries only"):
            self.service.run({"method": "convex_surface", "surface_fit_id": receipt["id"], "params": self.query(.2)})
        scenario = self.service.run({"method": "convex_surface", "params": {
                         "surface": receipt["result"]["surface"], **self.query(.2)},
                         "hypothesis": "Explicit interpolation scenario, no market approval inherited"})
        self.assertIsNone(scenario["data_binding"])
        self.assertTrue(self.service.reproduce(scenario["id"])["matches"])

    def test_family_and_asof_mismatches_are_blocked(self):
        _, receipt = self.fit()
        for extra in ({"method": "ssvi_surface"}, {"as_of": "2020-01-01T00:00:00Z"}):
            with self.assertRaises(ValueError):
                self.service.run({"method": "convex_surface", "surface_fit_id": receipt["id"],
                                  "params": self.query(receipt["result"]["surface"]["maturities"][0]), **extra})

    def test_pipeline_prices_only_resolved_calibrated_maturity(self):
        dataset = self.service.store.save_dataset(atomic_snapshot())
        query = self.query({"$ref": "fit.result.surface.maturities.1"})
        flow = self.service.pipeline({"steps": [
            {"id": "fit", "method": "convex_calibrate", "dataset_id": dataset["id"],
             "surface_selection": {"mode": "observed_expiries", "max_quotes": 96}},
            {"id": "price", "method": "convex_surface", "surface_fit_id": {"$ref": "fit.id"}, "params": query}]})
        self.assertEqual(flow["status"], "completed", flow)
        self.assertEqual(len(flow["steps"]), 2)


if __name__ == "__main__":
    unittest.main()
