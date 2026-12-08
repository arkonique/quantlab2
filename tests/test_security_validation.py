"""Offline validation budgeting, recovery, pacing and complete batch receipts."""
import contextlib
import copy
import csv
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from quantlab import listings
from quantlab.store import digest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts"/"validate_security_master.py"
SPEC=importlib.util.spec_from_file_location("security_validation_script",SCRIPT)
validation=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validation)
DAY="2019-12-31"
DAY2="2022-06-08"
RECEIPT="2026-12-05T20:00:00Z"


def source_csv(state="active",symbol="AAA"):
    text=io.StringIO(newline="")
    writer=csv.writer(text)
    writer.writerow(listings.HEADERS)
    if state=="active":writer.writerow([symbol,"Example Inc","NYSE","Stock","2010-01-02","null","Active"])
    return text.getvalue()


class MemoryStore:
    def __init__(self,home=None):
        self.home=Path(home) if home else None
        self.metadata=[];self.snapshots={};self.blobs={};self.settings={};self.saved=[]

    def datasets(self):return copy.deepcopy(self.metadata)
    def setting(self,key,default=None):return copy.deepcopy(self.settings.get(key,default))
    def set_setting(self,key,value):self.settings[key]=copy.deepcopy(value)
    def blob(self,value):
        sha=digest(value);self.blobs[sha]=copy.deepcopy(value);return sha
    def read_blob(self,sha):return copy.deepcopy(self.blobs[sha])
    def dataset(self,identifier):return copy.deepcopy(self.snapshots[identifier])
    def save_dataset(self,fetched,name=None,*,allow_empty=False):
        identifier="dataset-"+str(len(self.saved))
        metadata={"id":identifier,"name":name,"source_id":"alpha_listings","fetched_at":fetched["fetched_at"],
            "raw_hash":self.blob(fetched["raw"]),"records_hash":self.blob(fetched["records"]),
            "count":len(fetched["records"]),"request":copy.deepcopy(fetched["request"]),
            "provenance":copy.deepcopy(fetched["provenance"]),
            "quarantine_count":len(fetched.get("quarantined_records",[])),
            "quarantine_hash":self.blob(fetched.get("quarantined_records",[]))}
        self.metadata.insert(0,metadata)
        self.snapshots[identifier]={"dataset":metadata,"records":copy.deepcopy(fetched["records"]),
            "quarantined_records":copy.deepcopy(fetched.get("quarantined_records",[]))}
        self.saved.append(copy.deepcopy(fetched))
        return copy.deepcopy(metadata)


class BatchValidationTests(unittest.TestCase):
    def setUp(self):
        self.store=MemoryStore()
        self.service=Mock()
        self.service.store=self.store
        self.service.fetch.side_effect=self.fetch_fixture

    def fetch_fixture(self,body):
        return self.cache(**body["params"])

    def cache(self,date=DAY,state="active",code_hash=None):
        fetched=listings.normalize_listing_csv(source_csv(state),{"date":date,"state":state},fetched_at=RECEIPT)
        fetched["provenance"].update(module_hashes={"listings.py":code_hash or listings._SOURCE_HASH},
                                      entitlement_at_ingestion={"storage":True})
        return self.store.save_dataset(fetched,allow_empty=True)

    def rejected(self,date=DAY,state="active",raw=None,omit=False):
        item={"params":{"date":date,"state":state},"fetched_at":RECEIPT,"adapter_sha256":"a"*64,
              "raw_hash":None if omit else self.store.blob(raw if raw is not None else '{"Information":"quota exhausted"}')}
        if omit:item["raw_omitted_reason"]="response_size_cap"
        self.store.settings.setdefault("listing_rejections",[]).append(item)
        return item

    def run_batch(self,dates=None,**options):
        with contextlib.redirect_stdout(io.StringIO()),patch.object(validation.time,"sleep") as sleeper:
            result=validation.validate(self.service,dates or [DAY],include_views=False,**options)
        return result,sleeper

    def test_default_is_offline_and_retains_every_missing_query_failure(self):
        report,sleeper=self.run_batch([DAY,DAY2])
        self.assertEqual(len(report["queries"]),4)
        self.assertTrue(all(item["status"]=="failed" for item in report["queries"]))
        self.assertEqual(report["network_attempts"],0)
        self.assertEqual(report["status"],"failed")
        self.service.fetch.assert_not_called();sleeper.assert_not_called()
        self.assertEqual(digest({k:v for k,v in report.items() if k!="receipt_hash"}),report["receipt_hash"])

    def test_matching_saved_pair_is_replayed_without_refetch_or_duplicate_save(self):
        self.cache();self.cache(state="delisted")
        report,sleeper=self.run_batch(fetch=True)
        self.assertEqual(report["status"],"passed")
        self.assertTrue(all(q["cached"] for q in report["queries"]))
        self.assertEqual(len(self.store.saved),2)
        self.service.fetch.assert_not_called();sleeper.assert_not_called()

    def test_old_adapter_snapshot_reparses_original_receipt_and_rights(self):
        old=self.cache(code_hash="a"*64);self.cache(state="delisted")
        report,_=self.run_batch()
        self.assertTrue(report["queries"][0]["reparsed"])
        new=self.store.saved[-1]
        self.assertEqual(new["fetched_at"],RECEIPT)
        self.assertEqual(new["provenance"]["reparsed_from_dataset"],old["id"])
        self.assertEqual(new["provenance"]["module_hashes"]["listings.py"],listings._SOURCE_HASH)
        self.assertEqual(new["provenance"]["entitlement_at_ingestion"],{"storage":True})
        self.service.fetch.assert_not_called()

    def test_recoverable_rejected_csv_replays_before_network(self):
        rejected=self.rejected(raw=source_csv());self.cache(state="delisted")
        report,sleeper=self.run_batch(fetch=True,retry_rejected=True)
        self.assertEqual(report["status"],"passed")
        self.assertTrue(report["queries"][0]["reparsed"])
        self.assertEqual(self.store.saved[-1]["provenance"]["reparsed_from_rejected_raw"],rejected["raw_hash"])
        self.assertEqual(self.store.saved[-1]["provenance"]["original_adapter_sha256"],"a"*64)
        self.service.fetch.assert_not_called();sleeper.assert_not_called()

    def test_rejected_invalid_body_is_not_refetched_without_explicit_retry(self):
        self.rejected();self.cache(state="delisted")
        report,sleeper=self.run_batch(fetch=True)
        failed=report["queries"][0]
        self.assertEqual(failed["status"],"failed")
        self.assertIn("--retry-rejected",failed["error"])
        self.assertIn("replay_error",failed)
        self.assertEqual(report["queries"][1]["status"],"passed")
        self.assertEqual(report["network_attempts"],0)
        self.service.fetch.assert_not_called();sleeper.assert_not_called()

    def test_explicit_retry_rejected_permits_one_new_request_and_paces_it(self):
        self.rejected();self.cache(state="delisted")
        report,sleeper=self.run_batch(fetch=True,retry_rejected=True)
        self.assertEqual(report["status"],"passed")
        self.assertTrue(report["queries"][0]["retry_rejected_authorized"])
        self.assertEqual(report["network_attempts"],1)
        self.service.fetch.assert_called_once()
        sleeper.assert_called_once_with(validation.REQUEST_PAUSE_SECONDS)

    def test_rejected_omitted_body_still_requires_retry_flag(self):
        self.rejected(omit=True);self.cache(state="delisted")
        report,_=self.run_batch(fetch=True)
        self.assertIn("no replayable body",report["queries"][0]["replay_error"])
        self.service.fetch.assert_not_called()
        report,_=self.run_batch(fetch=True,retry_rejected=True)
        self.assertEqual(report["status"],"passed")
        self.assertEqual(report["network_attempts"],1)

    def test_attempt_budget_is_exact_and_remaining_outcomes_are_recorded(self):
        report,sleeper=self.run_batch([DAY,DAY2],fetch=True,max_requests=3)
        self.assertEqual(report["network_attempts"],3)
        self.assertEqual(report["network_requests"],3)
        self.assertEqual(self.service.fetch.call_count,3)
        self.assertEqual(sleeper.call_count,3)
        self.assertEqual([q["status"] for q in report["queries"]],["passed"]*3+["failed"])
        self.assertIn("budget",report["queries"][-1]["error"])
        self.assertFalse(report["network_circuit_open"])

    def test_zero_budget_does_not_dispatch_network(self):
        report,sleeper=self.run_batch(fetch=True,max_requests=0)
        self.assertEqual(report["network_attempts"],0)
        self.assertTrue(all("budget" in q["error"] for q in report["queries"]))
        self.service.fetch.assert_not_called();sleeper.assert_not_called()

    def test_provider_failure_opens_circuit_but_later_cached_evidence_runs(self):
        self.cache(date=DAY2)
        self.service.fetch.side_effect=ValueError("provider quota error")
        report,sleeper=self.run_batch([DAY,DAY2],fetch=True)
        self.assertEqual(report["network_attempts"],1)
        self.assertTrue(report["network_circuit_open"])
        self.assertEqual(report["network_circuit_reason"],"provider quota error")
        self.assertEqual([q["status"] for q in report["queries"]],["failed","failed","passed","failed"])
        self.assertTrue(report["queries"][2]["cached"])
        self.assertIn("circuit",report["queries"][3]["error"])
        self.service.fetch.assert_called_once()
        sleeper.assert_called_once_with(validation.REQUEST_PAUSE_SECONDS)

    def test_success_then_error_counts_and_paces_both_attempts(self):
        first=self.cache()
        self.store.metadata=[]
        self.service.fetch.side_effect=[first,RuntimeError("auth/transport failure")]
        report,sleeper=self.run_batch([DAY,DAY2],fetch=True)
        self.assertEqual(report["network_attempts"],2)
        self.assertEqual(self.service.fetch.call_count,2)
        self.assertEqual(sleeper.call_count,2)
        self.assertEqual(len(report["queries"]),4)
        self.assertEqual(report["queries"][0]["status"],"passed")

    def test_unexpected_provider_exception_also_trips_circuit_and_keeps_evidence(self):
        self.service.fetch.side_effect=OSError("provider failed")
        report,sleeper=self.run_batch(fetch=True)
        self.assertEqual(len(report["queries"]),2)
        self.assertEqual(report["queries"][0]["error"],"provider failed")
        self.assertTrue(report["network_circuit_open"])
        sleeper.assert_called_once()

    def test_invalid_provider_receipt_trips_circuit_instead_of_spending_more_slots(self):
        self.service.fetch.side_effect=None
        self.service.fetch.return_value={}
        report,sleeper=self.run_batch(fetch=True)
        self.assertTrue(report["network_circuit_open"])
        self.assertEqual(report["network_attempts"],1)
        self.assertIn("saved-snapshot receipt",report["queries"][0]["error"])
        self.service.fetch.assert_called_once();sleeper.assert_called_once()

    def test_same_hash_but_wrong_cached_records_are_reparsed_from_raw(self):
        old=self.cache();self.cache(state="delisted")
        bad=self.store.snapshots[old["id"]]["records"]
        bad[0]["name"]="Different from retained source CSV"
        next(m for m in self.store.metadata if m["id"]==old["id"])["records_hash"]=digest(bad)
        report,_=self.run_batch()
        self.assertTrue(report["queries"][0]["reparsed"])
        self.assertEqual(self.store.saved[-1]["records"][0]["name"],"Example Inc")
        self.service.fetch.assert_not_called()

    def test_loaded_module_hash_is_used_instead_of_on_disk_hash(self):
        self.cache();self.cache(state="delisted")
        with patch.object(listings,"_SOURCE_HASH","c"*64):
            report,_=self.run_batch()
        self.assertEqual(report["adapter_sha256"],"c"*64)
        self.assertTrue(all(q["reparsed"] for q in report["queries"]))
        self.assertEqual(self.store.saved[-1]["provenance"]["module_hashes"]["listings.py"],"c"*64)

    def test_view_failures_do_not_abort_later_queries_or_report(self):
        with patch("quantlab.security_master.build_view",side_effect=RuntimeError("bad saved view")) as build, \
             contextlib.redirect_stdout(io.StringIO()):
            report=validation.validate(self.service,[DAY,DAY2])
        self.assertEqual(len(report["queries"]),4)
        self.assertEqual(len(report["views"]),2)
        self.assertTrue(all(v["status"]=="failed" for v in report["views"]))
        self.assertEqual(build.call_count,2)
        self.service.fetch.assert_not_called()

    def test_cli_offline_persists_complete_failure_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            self.store.home=Path(directory)
            with patch.object(validation,"Service",return_value=self.service),contextlib.redirect_stdout(io.StringIO()):
                code=validation.main(["--home",directory,"--dates",DAY+","+DAY2,"--no-views"])
            self.assertEqual(code,1)
            saved=self.store.settings["latest_security_master_validation"]
            report=json.loads(Path(saved["path"]).read_text())
            self.assertEqual(len(report["queries"]),4)
            self.assertEqual(report["network_attempts"],0)
            self.assertEqual(report["status"],"failed")
            self.assertEqual(digest({k:v for k,v in report.items() if k!="receipt_hash"}),report["receipt_hash"])
            self.service.fetch.assert_not_called()

    def test_invalid_cli_controls_are_rejected_before_service_creation(self):
        for args in (["--retry-rejected"],["--max-requests","21"],["--dates","2010-01-01"],
                     ["--dates","not-a-date"],["--dates",""]):
            with self.subTest(args=args),patch.object(validation,"Service") as service, \
                 contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                validation.main(args)
            service.assert_not_called()


if __name__=="__main__":unittest.main()
