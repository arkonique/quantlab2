"""Synthetic published-source contracts, currency/clock controls and lineage."""
from copy import deepcopy
import json
import tempfile
import unittest

from quantlab import curve_market_data, native, rates_workflow
from quantlab.service import Service
from tests.test_curve_market_data import eurex_fixture, boe_fixture, RECEIVED, REQUEST


def normalized(identifier="EUR.ESTR.1D", **kwargs):
    return curve_market_data.normalize_eurex(eurex_fixture(identifier, offsets=(3,30,365,730)),
        currency=identifier[:3],curve_id=identifier,fetched_at=RECEIVED,request=REQUEST,**kwargs)


@unittest.skipUnless(native.available(),"Build the C++ engine")
class PublishedServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=Service(self.tmp.name)
        self.discount=self.s.store.save_dataset(normalized(),"Synthetic EUR discount source")

    def load(self,selection=None,**changes):
        return self.s.run({"method":"published_rates_curve","dataset_id":self.discount["id"],
            "rate_selection":selection or {"currency":"EUR"},"params":{"query_times":[0,.1]},**changes})

    def test_projection_pairing_keeps_distinct_benchmark_and_exact_parent_replay(self):
        projection=self.s.store.save_dataset(normalized("EUR.EURIBOR.3M"),"Synthetic term pseudo-discounts")
        parent=self.load({"currency":"EUR","projection_dataset_ids":[projection["id"]]})
        self.assertEqual(set(parent["result"]["projection_curves"]),{"EUR-ESTR","EUR-EURIBOR-3M"})
        self.assertEqual(len(parent["data_binding"]["datasets"]),2)
        self.assertEqual(parent["data_binding"]["projection_sources"][0]["index"],"EUR-EURIBOR-3M")
        self.assertTrue(self.s.reproduce(parent["id"])["matches"])

    def test_source_currency_role_and_availability_reject(self):
        for selection in ({"currency":"CAD"},{"currency":"EUR","valuation_time":"2026-12-06T22:00:00Z"},
                          {"currency":"EUR","valuation_date":"2026-12-12"},{"currency":"EUR","max_age_days":True}):
            with self.subTest(selection=selection),self.assertRaises(ValueError):self.load(selection)
        projection=self.s.store.save_dataset(normalized("EUR.EURIBOR.3M"),"Synthetic projection")
        with self.assertRaises(ValueError):self.load(dataset_id=projection["id"])
        foreign=self.s.store.save_dataset(normalized("CHF.SARON.1D"),"Synthetic foreign discount")
        for ids in ([foreign["id"]],[projection["id"],projection["id"]],[self.discount["id"]]):
            with self.subTest(ids=ids),self.assertRaises(ValueError):self.load({"currency":"EUR","projection_dataset_ids":ids})

    def test_source_nodes_are_frozen_and_explicit_old_curve_roll_requires_override(self):
        with self.assertRaisesRegex(ValueError,"frozen"):
            self.load(params={"curve":{"times":[1],"discount_factors":[1]}})
        old=self.load({"currency":"EUR","valuation_time":"2026-12-14T23:10:00Z","max_age_days":10})
        self.assertEqual(old["data_binding"]["source_age_days"],10)
        self.assertAlmostEqual(old["params"]["roll_time"],10/365)

    def test_boe_uses_original_continuous_zeros_and_never_a_gilt_series(self):
        data=curve_market_data.normalize_boe(boe_fixture(),fetched_at=RECEIVED,request=REQUEST)
        saved=self.s.store.save_dataset(data,"Synthetic BoE OIS")
        result=self.load({"currency":"GBP"},dataset_id=saved["id"])
        self.assertIn("zero_rates",result["params"]["curve"])
        self.assertNotIn("discount_factors",result["params"]["curve"])
        self.assertEqual(result["data_binding"]["source_quality_scope"],"official_fitted_ois_curve")
        self.assertTrue(self.s.reproduce(result["id"])["matches"])

    def test_conflicting_declared_dates_quality_and_future_node_reject(self):
        data=normalized()
        for key,value in (("curve_date","2026-12-03"),("quality_scope","government_bond_curve"),
                          ("node_date","2027-01-01"),("available_at","2026-12-07T00:00:00Z")):
            bad=deepcopy(data);bad["records"][0][key]=value
            saved=self.s.store.save_dataset(bad,"Synthetic invalid assertion")
            with self.subTest(key=key),self.assertRaises(ValueError):self.load(dataset_id=saved["id"])

    def test_request_identity_tamper_is_detected(self):
        parent=self.load();metadata=deepcopy(self.discount)
        metadata["request"]["url"]="https://example.invalid/changed"
        with self.s.store.connect() as db:
            db.execute("UPDATE datasets SET metadata=? WHERE id=?",(json.dumps(metadata),metadata["id"]))
        with self.assertRaisesRegex(RuntimeError,"metadata identity"):
            self.s.reproduce(parent["id"])

    def test_source_identity_and_receipt_clock_tamper_are_detected(self):
        parent=self.load()
        for key,value in (("source_id","boe_ois_curve"),("fetched_at","2026-12-01T00:00:00Z")):
            metadata=deepcopy(self.discount);metadata[key]=value
            with self.s.store.connect() as db:
                db.execute("UPDATE datasets SET metadata=? WHERE id=?",(json.dumps(metadata),metadata["id"]))
            with self.subTest(key=key),self.assertRaisesRegex(RuntimeError,"source identity"):
                self.s.reproduce(parent["id"])


if __name__=="__main__":unittest.main()
