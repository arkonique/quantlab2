"""Durable history imports, bounded interfaces and frozen review-policy replay."""
from copy import deepcopy
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

from quantlab.service import Service
from quantlab.store import digest
from quantlab.listings import HEADERS,normalize_listing_csv
from tests.test_security_events import fixture,interval,review_all,SECURITY
from tests.test_coverage import fixture as master_fixture,policy,SCOPE


class HistoryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.service=Service(self.temp.name)

    def event_input(self,listing=None):
        manifest,raw=fixture([interval()])
        manifest["documents"][0].update(authority_id="sec",source_url="https://www.sec.gov/synthetic-offline-test-fixture")
        if listing:manifest["securities"][0]["source_listing_ids"][0]["listing_id"]=listing
        self.service.store.set_setting("security_event_reviews",review_all(manifest))
        return {"manifest":manifest,"artifacts":raw}

    def coverage_input(self):
        bundle=master_fixture()
        raw="Synthetic historical instrument master fixture; not market data"
        return {"scope":deepcopy(SCOPE),"bundle":bundle,"artifacts":{digest(raw):raw}}

    def pair(self):
        records=[]
        for state,symbol,end in (("active","AAA","null"),("delisted","OLD","2018-01-01")):
            raw=",".join(HEADERS)+f"\n{symbol},Synthetic issuer,NASDAQ,Stock,2012-05-18,{end},{state.title()}\n"
            fetched=normalize_listing_csv(raw,{"state":state,"date":"2019-12-31"},fetched_at="2026-12-06T12:00:00Z")
            self.service.store.save_dataset(fetched,allow_empty=True);records.extend(fetched["records"])
        return records[0]["listing_id"]

    def test_event_receipt_freezes_reviews_and_replays_exactly(self):
        receipt=self.service.reconcile_events(self.event_input())
        self.assertEqual(receipt["status"],"reconciled")
        page=self.service.reference_report(receipt["id"],"events",limit=1)
        self.assertEqual(page["total"],1)
        self.assertTrue(page["summary"]["limitations"])
        self.service.store.set_setting("security_event_reviews",{})
        self.assertTrue(self.service.reproduce_reference_report(receipt["id"])["matches"])

    def test_empty_resolution_filter_keeps_missing_symbols_and_source_limits_visible(self):
        listing=self.pair();event=self.service.reconcile_events(self.event_input(listing))
        view=self.service.universe({"effective_date":"2019-12-31"})
        receipt=self.service.resolve_history({"view_id":view["id"],"events_id":event["id"],"symbols":["MISSING"]})
        page=self.service.reference_report(receipt["id"],"rows")
        self.assertEqual(page["rows"],[])
        self.assertEqual(page["summary"]["missing_provider_symbols"],["MISSING"])
        self.assertFalse(page["summary"]["source_view"]["coverage"]["complete"])

    def test_resolved_view_preserves_provider_and_never_ticker_joins(self):
        listing=self.pair();event=self.service.reconcile_events(self.event_input(listing))
        view=self.service.universe({"effective_date":"2019-12-31"})
        receipt=self.service.resolve_history({"view_id":view["id"],"events_id":event["id"]})
        rows=self.service.reference_report(receipt["id"],"rows")["rows"]
        match=next(r for r in rows if r["provider_symbol"]=="AAA")
        self.assertEqual(match["economic_symbol"],"FB")
        self.assertEqual(match["provider_row"]["symbol"],"AAA")
        self.assertEqual(match["security_id"],SECURITY)
        self.assertEqual(next(r for r in rows if r["provider_symbol"]=="OLD")["alias_resolution"],"unresolved")
        self.assertTrue(self.service.reproduce_reference_report(receipt["id"])["matches"])

    def test_coverage_requires_independent_policy_and_original_vintages_remain_separate(self):
        body=self.coverage_input();blocked=self.service.certify_coverage(body)
        self.assertEqual(blocked["status"],"blocked")
        self.assertTrue(self.service.reference_report(blocked["id"],"blockers")["rows"])
        self.service.store.set_setting("history_verification_registry",policy(body["bundle"]))
        certified=self.service.certify_coverage(body)
        page=self.service.reference_report(certified["id"],"blockers")
        self.assertEqual(certified["status"],"certified")
        self.assertFalse(page["summary"]["global_complete"])
        self.assertFalse(page["summary"]["original_vintage_complete"])
        self.service.store.set_setting("history_verification_registry",{})
        self.assertTrue(self.service.reproduce_reference_report(certified["id"])["matches"])
        self.assertTrue(self.service.reproduce_reference_report(blocked["id"])["matches"])

    def test_raw_archive_receipt_list_and_engine_tampering_fail(self):
        body=self.event_input();receipt=self.service.reconcile_events(body)
        sha=next(iter(body["artifacts"]))
        (self.service.store.home/"blobs"/(sha+".json")).write_text('"tampered"',encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"integrity"):
            self.service.reproduce_reference_report(receipt["id"])
        saved=self.service.store.reference_report(receipt["id"])
        (self.service.store.home/"engines"/(saved["archived_engine_sha256"]+".py")).write_text("tampered",encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"corrupt"):
            self.service.reproduce_reference_report(receipt["id"])
        with self.service.store.connect() as db:
            db.execute("UPDATE reference_reports SET metadata=? WHERE id=?",(json.dumps({**receipt,"status":"certified"}),receipt["id"]))
        with self.assertRaisesRegex(RuntimeError,"integrity"):self.service.store.reference_reports()

    def test_limits_malformed_sources_and_archive_race_are_explicit(self):
        oversized="x"*(8*1024*1024)
        with self.assertRaisesRegex(ValueError,"8 MiB"):
            self.service._reference_artifacts([digest(oversized)],{digest(oversized):oversized})
        body=self.coverage_input();body["bundle"]["source"]=[]
        with self.assertRaisesRegex(ValueError,"source must"):
            self.service.certify_coverage(body)
        body=self.event_input()
        with patch.object(self.service.store,"archive_engine",return_value=(None,"f"*64)):
            with self.assertRaisesRegex(RuntimeError,"changed while"):
                self.service.reconcile_events(body)
        self.assertEqual(self.service.store.reference_reports(),[])

    def test_real_authenticated_http_import_page_replay_and_bad_input(self):
        from quantlab.server import make_server,api_token
        from quantlab.sdk import APIClient
        server,_=make_server(0,self.temp.name)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        client=APIClient(f"http://127.0.0.1:{server.server_port}",api_token(self.service.store))
        receipt=client.request("/api/security-master/events",self.event_input())
        page=client.request("/api/security-master/reports/"+receipt["id"]+"?section=aliases&limit=1")
        self.assertEqual(len(page["rows"]),1)
        self.assertTrue(client.request("/api/security-master/replay-report",{"id":receipt["id"]})["matches"])
        for controls in ({"limit":501},{"offset":-1},{"section":"inputs"}):
            with self.assertRaises(ValueError):self.service.reference_report(receipt["id"],**controls)

    def test_sharadar_rejection_preserves_redacted_provider_body(self):
        key="synthetic-key-for-private-fixture"
        self.service.save_connection({"source_id":"sharadar_tickers","credentials":{"api_key":key},"entitlement":{"personal_use":True,"storage":True,"display":True}})
        with patch("quantlab.connectors._request",return_value=json.dumps({"error":"invalid "+key})):
            with self.assertRaisesRegex(ValueError,"retained"):
                self.service.fetch({"source_id":"sharadar_tickers","params":{}})
        failure=self.service.store.setting("reference_rejections")[-1]
        self.assertNotIn(key,json.dumps(self.service.store.read_blob(failure["raw_hash"])))
        self.assertEqual(self.service.store.datasets(),[])

    def test_live_check_preserves_quarantine_only_response_without_passing_coverage(self):
        from quantlab.live_validation import validate_sources
        self.service.save_connection({"source_id":"alpha_listings","credentials":{"api_key":"synthetic_free_key_123"},"entitlement":{"personal_use":True,"storage":True,"display":True}})
        raw=",".join(HEADERS)+"\nBAD,Missing IPO,NASDAQ,Stock,null,null,Active\n"
        fetched=normalize_listing_csv(raw,{"state":"active"},fetched_at="2026-12-06T12:00:00Z")
        with patch("quantlab.reference_data.fetch",return_value=fetched):
            report=validate_sources(self.temp.name,["alpha_listings"],workers=1)
        self.assertFalse(report["accepted"])
        self.assertEqual(report["sources"][0]["status"],"quarantined_response")
        saved=self.service.store.dataset(report["sources"][0]["dataset_id"])
        self.assertEqual(len(saved["quarantined_records"]),1)

    def test_rejected_official_document_requires_explicit_retry_and_keeps_raw(self):
        from scripts import collect_official_history as collector
        spec={"authority_id":"nasdaq","url":"https://www.nasdaqtrader.com/synthetic-offline-fixture","checks":["required fact"]}
        sha=self.service.store.blob("blocked response")
        self.service.store.set_setting("official_history_documents",{"fixture":{"document_id":"fixture","authority_id":"nasdaq","source_url":spec["url"],"raw_hash":sha,"first_observed_at":"2026-12-06T12:00:00Z"}})
        with patch.object(collector,"DOCUMENTS",{"fixture":spec}),patch.object(collector,"_request",return_value="<p>required fact</p>") as fetch:
            with self.assertRaisesRegex(ValueError,"retry-rejected"):collector.collect(self.service.store,fetch=True)
            fetch.assert_not_called()
            result=collector.collect(self.service.store,fetch=True,retry_rejected=True)
            self.assertEqual(result["documents"]["fixture"]["validation"],"case_facts_validated")
            self.assertEqual(fetch.call_count,1)
        self.assertEqual(self.service.store.read_blob(sha),"blocked response")


if __name__=="__main__":unittest.main()
