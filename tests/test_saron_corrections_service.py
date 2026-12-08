"""Source-bound historical SARON repair; PDF bytes here are synthetic fixtures."""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import tempfile
import unittest
from unittest.mock import patch

from quantlab import native, saron_corrections as corrections, international_rates_data, rate_instruments
from quantlab.service import Service
from tests.test_saron_corrections import SYNTHETIC_PDF, EXPECTED


@contextmanager
def synthetic_document():
    manifest=deepcopy(corrections._MANIFEST)
    manifest["document_sha256"]=hashlib.sha256(SYNTHETIC_PDF).hexdigest()
    manifest["document_bytes"]=len(SYNTHETIC_PDF)
    with ExitStack() as stack:
        for name,value in (("DOCUMENT_SHA256",manifest["document_sha256"]),
                ("DOCUMENT_BYTES",len(SYNTHETIC_PDF)),("_MANIFEST",manifest)):
            stack.enter_context(patch.object(corrections,name,value))
        stack.enter_context(patch.object(corrections,"_download_document",return_value=SYNTHETIC_PDF))
        yield


def historical_trade(valuation):
    return {"currency":"CHF","valuation_time":valuation,"notional":1000000,"legs":[{
        "kind":"overnight","direction":"receive","index":"CHF-SARON",
        "start":"2012-10-31","end":"2012-11-01","frequency_months":1,
        "calendar":{"name":"Explicit historical test calendar","start":"2012-01-01","end":"2027-12-31","holidays":[]},
        "observation_calendar":{"name":"Explicit historical test calendar","start":"2012-01-01","end":"2027-12-31","holidays":[]},
        "include_paid":True,"business_day":"unadjusted","payment_lag":0}]}


@unittest.skipUnless(native.available(),"Build the native core")
class SaronCorrectionServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=Service(self.tmp.name)
        self.s.save_connection({"source_id":corrections.SOURCE_ID,"credentials":{},
            "entitlement":{"personal_use":True,"storage":True,"display":True}})

    def fetched(self):
        with synthetic_document():
            return self.s.fetch({"source_id":corrections.SOURCE_ID,"params":{},"name":"Synthetic document fixture"})

    def test_catalog_and_normal_ingestion_retain_distinct_source_and_receipt(self):
        source=self.s.source(corrections.SOURCE_ID)
        self.assertTrue(source["free_tier"]);self.assertFalse(source["key_required"])
        self.assertIn(corrections.SOURCE_ID,international_rates_data.FIXING_SOURCE_IDS)
        saved=self.fetched();snapshot=self.s.store.dataset(saved["id"])
        self.assertEqual(saved["count"],14)
        self.assertEqual(set(r["fixing_date"] for r in snapshot["records"]),set(EXPECTED))
        self.assertTrue(all(r["source_id"]==corrections.SOURCE_ID for r in snapshot["records"]))
        self.assertIn("saron_corrections.py",saved["provenance"]["module_hashes"])
        self.assertIn("saron_corrections.json",saved["provenance"]["module_hashes"])
        self.assertEqual(self.s.store.read_blob(saved["raw_hash"])["document_format"],"application/pdf")

    def test_historical_source_bound_coupon_and_archived_replay(self):
        saved=self.fetched()
        valuation=(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat()
        trade=historical_trade(valuation)
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):
            self.s.run({"method":"overnight_coupon","dated_trade":trade})
        run=self.s.run({"method":"overnight_coupon","dated_trade":trade,"fixing_dataset_ids":[saved["id"]]})
        manifest=run["data_binding"]["fixing_manifest"]
        self.assertEqual(len(manifest),1)
        self.assertEqual(manifest[0]["source_id"],corrections.SOURCE_ID)
        self.assertAlmostEqual(manifest[0]["value"],-0.00027541)
        self.assertTrue(self.s.reproduce(run["id"])["matches"])
        earlier=deepcopy(trade);earlier["valuation_time"]="2026-01-01T12:00:00Z"
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):
            self.s.run({"method":"overnight_coupon","dated_trade":earlier,"fixing_dataset_ids":[saved["id"]]})

    def test_same_time_conflict_is_not_overwritten(self):
        saved=self.fetched();records=self.s.store.dataset(saved["id"])["records"]
        changed=deepcopy(records[-1]);changed["value"]+=.001
        lookup=rate_instruments._fixing_index([records[-1],changed])
        from datetime import date
        with self.assertRaisesRegex(ValueError,"Ambiguous fixing revisions"):
            rate_instruments._fixing(lookup,"CHF-SARON","ON",date(2012,10,31),
                datetime.now(timezone.utc)+timedelta(seconds=1),date.today())


if __name__=="__main__":unittest.main()
