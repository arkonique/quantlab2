import json
import tempfile
import unittest
from unittest.mock import patch

from quantlab import native
from quantlab.jobs import Jobs
from quantlab.reference_data import fetch_reference
from quantlab.service import Service
from quantlab.live_validation import validate_sources


class LiveBindingTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.service=Service(self.temporary.name)

    def test_nyfed_rate_is_scaled_and_effective_date_is_not_publication(self):
        with patch("quantlab.reference_data._request",return_value=json.dumps({"refRates":[{"effectiveDate":"2026-12-04","percentRate":3.65}]})):
            snapshot=fetch_reference("nyfed_rates")
        self.assertAlmostEqual(snapshot["records"][0]["value"],.0365)
        self.assertIsNone(snapshot["records"][0]["available_at"])
        self.assertEqual(snapshot["records"][0]["known_from"],snapshot["fetched_at"])

    def test_listing_directory_is_current_alias_not_historical_identity(self):
        with patch("quantlab.reference_data._request",side_effect=["Symbol|Security Name\nTEST|Example\nFile Creation Time: 12052026\n","ACT Symbol|Security Name|Exchange\nOTHER|Example Two|N\n"]):
            snapshot=fetch_reference("nasdaq_symbols")
        self.assertEqual([r["listing_alias"] for r in snapshot["records"]],["NASDAQ:TEST","N:OTHER"])
        self.assertEqual(snapshot["records"][0]["available_at_basis"],"snapshot_first_observed")

    def test_job_polling_never_loads_full_result_histories(self):
        queue=Jobs(self.service.store)
        job=queue.enqueue({"action":"run","payload":{"method":"pricing"}})
        with patch.object(queue,"get",side_effect=AssertionError("polling decoded a complete result")):
            rows=queue.list()
        self.assertEqual(rows[0]["id"],job["id"])
        self.assertNotIn("payload",rows[0])
        self.assertNotIn("attempt_history",rows[0])

    def test_no_key_provider_cannot_bypass_configured_storage_denial(self):
        self.service.save_connection({"source_id":"nyfed_rates","credentials":{},"entitlement":{"personal_use":True,"storage":False,"display":True}})
        with patch("quantlab.reference_data.fetch") as fetch:
            report=validate_sources(self.service.store.home,["nyfed_rates"])
        fetch.assert_not_called()
        self.assertEqual(report["sources"][0]["status"],"blocked_entitlement")
        self.assertFalse(report["accepted"])

    def test_live_ingestion_preserves_provider_clock_and_conversion_provenance(self):
        snapshot={"source_id":"nyfed_rates","fetched_at":"2026-12-05T20:00:00Z","raw":"original","records":[{"event_time":"2026-12-04","available_at":None,"value":.03}],"provenance":{"publication_basis":"unknown", "conversion":"percent/100"}}
        with patch("quantlab.reference_data.fetch",return_value=snapshot):
            report=validate_sources(self.service.store.home,["nyfed_rates"])
        self.assertTrue(report["accepted"])
        dataset=self.service.store.dataset(report["sources"][0]["dataset_id"])["dataset"]
        self.assertEqual(dataset["provenance"]["publication_basis"],"unknown")
        self.assertEqual(dataset["provenance"]["conversion"],"percent/100")
        self.assertIn("reference_data.py",dataset["provenance"]["module_hashes"])

    @unittest.skipUnless(native.available(),"Build C++ engine")
    def test_bound_market_fit_retains_snapshot_hash_and_replays(self):
        definition=next(d for d in native.definitions() if d["id"]=="sabr_calibrate")
        quotes=definition["sample_params"]["quotes"]
        data=self.service.store.save_dataset({"source_id":"deribit_options","records":[{"symbol":"TEST","event_time":"2026-12-05T20:00:00Z","available_at":"2026-12-05T20:00:01Z"}],"raw":{"test":"explicit fixture"}})
        candidate={"params":{"quotes":quotes},"expiries":["2027-12-05T08:00:00Z"],"quality":{"test_fixture":True}}
        with patch("quantlab.market_data.calibration_inputs",return_value=[candidate]):
            receipt=self.service.run({"method":"sabr_calibrate","dataset_id":data["id"],"params":{}})
        self.assertEqual(receipt["dataset_hash"],data["records_hash"])
        self.assertEqual(receipt["params"]["quotes"],quotes)
        self.assertEqual(receipt["data_binding"]["expiries"],candidate["expiries"])
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        for extra in ({"as_of":"2025-01-01T00:00:00Z"},{"params":{"quotes":quotes}}):
            with self.assertRaises(ValueError):
                self.service.run({"method":"sabr_calibrate","dataset_id":data["id"],**extra})


if __name__=="__main__":unittest.main()
