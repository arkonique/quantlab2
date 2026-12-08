"""BYO fixing assertions retain provenance without claiming vendor approval.

All rates and provider identities below are explicit synthetic test assertions.
No provider is contacted and no paid-data entitlement is implied.
"""
from copy import deepcopy
from datetime import date
import math
from pathlib import Path
import tempfile
import unittest

from quantlab import native
from quantlab.service import Service
from quantlab.store import digest


VALUATION="2026-12-06T18:00:00Z"
DECLARED_INDEX="DECLARED-USD-TERM3M"


def fixing_record(**changes):
    return {"record_type":"fixing","index":DECLARED_INDEX,"tenor":"3M",
            "fixing_date":"2026-12-04","event_time":"2026-12-04",
            "value":.05,"available_at":"2026-12-04T16:00:00Z",
            "source_id":"synthetic-declared-paid-provider",
            "source_reference":"https://example.test/declared-term-fixings/2026-12-04",
            "source_verified":True,**changes}


def trade():
    terms={"start":"2026-12-08","end":"2027-03-08","frequency_months":3,
           "payment_lag":2,"day_count":"ACT/360","stub":"none"}
    return {"valuation_time":VALUATION,"valuation_date":"2026-12-06","notional":1000000,
            "legs":[{"kind":"fixed","direction":"pay","rate":.04,**terms},
                    {"kind":"term","direction":"receive","index":DECLARED_INDEX,
                     "tenor_months":3,"fixing_lag":2,**terms}]}


def params():
    return {"discount_curve":{"times":[.1,.5,1.],"discount_factors":[math.exp(-.04*t) for t in (.1,.5,1.)]},
            "projection_curves":{}}


@unittest.skipUnless(native.available(),"Build the C++ rates engine")
class DeclaredRateFixingTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="quantlab-declared-fixing-test-")
        self.addCleanup(self.temporary.cleanup)
        self.service=Service(self.temporary.name)

    def imported(self,records=None):
        return self.service.import_records(records if records is not None else [fixing_record()],
                                           "Synthetic declared term-fixing assertions")

    def value(self,source_ids,**changes):
        body={"method":"multicurve_swap","dated_trade":trade(),
              "fixing_dataset_ids":source_ids,"params":params()}
        body.update(changes)
        return self.service.run(body)

    def test_known_past_term_fixing_prices_without_projection_and_replays(self):
        record=fixing_record();source=self.imported([record]);receipt=self.value([source["id"]])
        start,end,payment=date(2026,12,8),date(2027,3,8),date(2027,3,10)
        actual_accrual=(end-start).days/360
        payment_time=(payment-date(2026,12,6)).days/365
        expected=1000000*(.05-.04)*actual_accrual*math.exp(-.04*payment_time)
        self.assertAlmostEqual(receipt["result"]["pv"],expected,places=7)
        self.assertEqual(receipt["params"]["projection_curves"],{})
        coupon=receipt["params"]["legs"][1]["coupons"][0]
        self.assertTrue(coupon["fixing_required"])
        self.assertEqual(coupon["fixing"],.05)
        self.assertLess(coupon["fixing_available_time"],0)
        self.assertEqual(receipt["result"]["legs"][1]["coupons"][0]["fixing_state"],"known_fixing")

        binding=receipt["data_binding"]
        observed=binding["fixing_manifest"]
        self.assertEqual(len(observed),1)
        self.assertEqual(observed[0]["fixing_date"],"2026-12-04")
        self.assertEqual(observed[0]["tenor"],"3M")
        self.assertEqual(observed[0]["source_id"],record["source_id"])
        self.assertEqual(observed[0]["source_reference"],record["source_reference"])
        self.assertEqual(binding["datasets"][0]["id"],source["id"])
        self.assertEqual(binding["datasets"][0]["raw_hash"],source["raw_hash"])
        self.assertEqual(binding["datasets"][0]["records_hash"],source["records_hash"])
        self.assertEqual(digest([record]),source["raw_hash"])
        self.assertEqual(self.service.store.read_blob(source["raw_hash"]),[record])
        self.assertEqual(digest(self.service.store.dataset(source["id"])["records"]),source["records_hash"])

        replay=self.service.reproduce(receipt["id"])
        self.assertTrue(replay["matches"])
        self.assertTrue(replay["data_matches"])
        self.assertEqual(replay["replay_engine"],"archived")

    def test_imported_provenance_remains_declared_not_independently_certified(self):
        source=self.imported();receipt=self.value([source["id"]])
        declared=receipt["data_binding"]["declared_fixing_sources"]
        self.assertEqual(len(declared),1)
        self.assertEqual(declared[0]["dataset_id"],source["id"])
        self.assertEqual(declared[0]["source_id"],"user_records")
        basis=declared[0]["basis"].lower()
        self.assertIn("declared",basis)
        self.assertIn("not independently certified",basis)
        self.assertTrue(any("declared" in warning.lower() and "not independently certified" in warning.lower()
                            for warning in receipt["warnings"]))
        # source_verified is the importer's assertion, not an upgrade of the
        # immutable user_records dataset to official NYFed/provider approval.
        self.assertEqual(source["source_id"],"user_records")
        self.assertTrue(any("assertions" in warning for warning in source["warnings"]))

    def test_typed_custom_provider_dataset_uses_same_declared_boundary(self):
        record=fixing_record(source_id="custom_rest")
        source=self.service.store.save_dataset({"source_id":"custom_rest","fetched_at":VALUATION,
            "records":[record],"raw":{"synthetic_custom_rest_response":[record]},
            "warnings":["Synthetic typed custom-provider fixture; no network or vendor certification."]})
        receipt=self.value([source["id"]])
        declared=receipt["data_binding"]["declared_fixing_sources"][0]
        self.assertEqual(declared["source_id"],"custom_rest")
        self.assertEqual(declared["dataset_id"],source["id"])
        self.assertIn("not independently certified",declared["basis"])
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])

    def test_untyped_price_import_cannot_be_bound_as_a_fixing(self):
        source=self.imported([{"event_time":"2026-12-04","available_at":"2026-12-04T16:00:00Z","close":100}])
        with self.assertRaisesRegex(ValueError,"typed fixing records"):
            self.value([source["id"]])

    def test_wrong_tenor_missing_late_or_unverified_fixings_fail_closed(self):
        variants={"wrong_tenor":fixing_record(tenor="6M"),
                  "wrong_index":fixing_record(index="DIFFERENT-INDEX"),
                  "late":fixing_record(available_at="2026-12-06T18:00:01Z"),
                  "unverified_assertion":fixing_record(source_verified=False),
                  "before_fixing_date":fixing_record(available_at="2026-12-03T16:00:00Z")}
        for label,record in variants.items():
            source=self.imported([record])
            with self.subTest(label=label),self.assertRaisesRegex(ValueError,"Missing verified fixing"):
                self.value([source["id"]])
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):
            self.value([])

    def test_required_typed_source_fields_and_import_timestamp_schema(self):
        for key in ("record_type","tenor","fixing_date","value","source_id","source_reference","source_verified"):
            record=fixing_record();record.pop(key)
            source=self.imported([record])
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,"typed fixing records"):
                self.value([source["id"]])
        for change in ({"event_time":"not-a-date"},{"available_at":"2026-12-04T16:00:00"},
                       {"available_at":"bad timestamp"},{"retrieved_at":"2026-12-04T16:00:00"}):
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,"Invalid observation timestamps"):
                self.imported([fixing_record(**change)])
        record=fixing_record(fixing_date="2026-99-04")
        source=self.imported([record])
        with self.assertRaises(ValueError):
            self.value([source["id"]])

    def test_tied_conflicting_declared_revisions_are_not_arbitrarily_selected(self):
        source=self.imported([fixing_record(),fixing_record(value=.051)])
        with self.assertRaisesRegex(ValueError,"Ambiguous fixing revisions"):
            self.value([source["id"]])

    def test_raw_artifact_tampering_blocks_archived_replay(self):
        source=self.imported();receipt=self.value([source["id"]])
        artifact=Path(self.temporary.name)/"blobs"/(source["raw_hash"]+".json")
        artifact.write_text('{"tampered":true}',encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"integrity"):
            self.service.reproduce(receipt["id"])

    def test_dated_coupon_conflicts_are_rejected_before_native_execution(self):
        dated={"valuation_time":VALUATION,"legs":[{"kind":"overnight","start":"2026-12-08","end":"2026-12-09"}]}
        for explicit in ({"spread":.01},{"notional":2000000},{"gearing":2},{"coupon":{}}):
            with self.subTest(explicit=explicit),self.assertRaisesRegex(ValueError,"would conflict"):
                self.service.run({"method":"overnight_coupon","dated_trade":dated,"params":explicit})

    def test_bound_quote_risk_cannot_backdate_same_day_source_knowledge(self):
        # Deliberately minimal simulated receipt: the availability preflight
        # must reject before any market schedule or curve can be constructed.
        source=self.service.store.save_dataset({"source_id":"eris_sofr","fetched_at":VALUATION,
            "records":[{"event_time":"2026-12-04","available_at":VALUATION,"record_type":"synthetic_preflight_only"}],
            "raw":{"synthetic_preflight_only":True},"provenance":{"evaluation_date":"2026-12-04"},"simulated":True})
        earlier=trade();earlier["valuation_time"]="2026-12-06T17:59:59Z"
        with self.assertRaisesRegex(ValueError,"received after"):
            self.service.run({"method":"multicurve_quote_risk","dataset_id":source["id"],"dated_trade":earlier,"params":{}})


if __name__=="__main__":unittest.main()
