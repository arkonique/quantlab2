"""Durable instrument history, archived replay, failures and bounded API pages."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab.listings import HEADERS,normalize_listing_csv
from quantlab.service import Service
from quantlab.store import digest


class SecurityServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service=Service(self.temp.name)

    def save(self,state,*,receipt="2026-12-05T12:00:00Z",name="Alpha",symbol="AAA"):
        line=f"{symbol},{name},NYSE,Stock,2010-06-01,{('null' if state=='active' else '2018-01-01')},{state.title()}\n"
        snapshot=normalize_listing_csv(",".join(HEADERS)+"\n"+line,{"state":state,"date":"2019-12-31"},fetched_at=receipt)
        return self.service.store.save_dataset(snapshot,allow_empty=True)

    def pair(self):
        return self.save("active"),self.save("delisted",symbol="OLD")

    def test_saved_view_replays_frozen_input_after_later_source_revision(self):
        self.pair()
        receipt=self.service.universe({"effective_date":"2019-12-31"})
        self.assertEqual(receipt["status"],"ready")
        page=self.service.security_view(receipt["id"])
        self.assertEqual(page["rows"][0]["name"],"Alpha")
        self.assertFalse(page["coverage"]["complete"])
        self.save("active",receipt="2026-12-06T12:00:00Z",name="Changed source name")
        later=self.service.universe({"effective_date":"2019-12-31"})
        self.assertNotEqual(receipt["view_hash"],later["view_hash"])
        self.assertTrue(self.service.reproduce_security_view(receipt["id"])["matches"])
        self.assertEqual(self.service.security_view(receipt["id"])["rows"][0]["name"],"Alpha")

    def test_missing_or_late_coverage_is_saved_as_blocked(self):
        self.pair()
        blocked=self.service.universe({"effective_date":"2019-12-31","policy":"observed","knowledge_as_of":"2019-12-31T23:59:59Z"})
        self.assertEqual(blocked["status"],"blocked")
        self.assertEqual(blocked["counts"]["universe"],0)
        self.assertFalse(blocked["coverage"]["original_point_in_time"])
        self.assertTrue(self.service.reproduce_security_view(blocked["id"])["matches"])

    def test_archived_engine_and_receipt_corruption_fail_before_replay(self):
        self.pair()
        receipt=self.service.universe({"effective_date":"2019-12-31"})
        saved=self.service.store.security_view(receipt["id"])
        path=self.service.store.home/"engines"/(saved["archived_engine_sha256"]+".py")
        path.write_bytes(b"corrupted")
        with self.assertRaisesRegex(RuntimeError,"corrupt"):
            self.service.reproduce_security_view(receipt["id"])
        with self.service.store.connect() as db:
            changed=dict(receipt,view_hash="tampered")
            db.execute("UPDATE security_views SET metadata=? WHERE id=?",(json.dumps(changed),receipt["id"]))
        with self.assertRaisesRegex(RuntimeError,"integrity"):
            self.service.security_view(receipt["id"])

    def test_listing_empty_responses_require_validation_and_explicit_opt_in(self):
        header=",".join(HEADERS)+"\n"
        valid=normalize_listing_csv(header,{"date":"2019-12-31","state":"delisted"},fetched_at="2026-12-05T12:00:00Z")
        receipt=self.service.store.save_dataset(valid,allow_empty=True)
        self.assertEqual(receipt["count"],0)
        for snapshot in ({**valid,"provenance":{}},
                         {**valid,"provenance":{**valid["provenance"],"validated_empty_response":False}},valid):
            with self.assertRaises(ValueError):
                self.service.store.save_dataset(snapshot,allow_empty=snapshot is not valid)

    def test_failed_provider_body_archives_redacted_json_without_a_dataset(self):
        key="fixture_key_12345"
        self.service.save_connection({"source_id":"alpha_listings","credentials":{"api_key":key},"entitlement":{"personal_use":True,"storage":True,"display":True}})
        escaped='{"Information":"fixture_key_1234\\u0035"}'
        with patch("quantlab.listings._request",return_value=escaped):
            with self.assertRaisesRegex(ValueError,"retained"):
                self.service.fetch({"source_id":"alpha_listings","params":{"date":"2019-12-31","state":"active"}})
        self.assertEqual(self.service.store.datasets(),[])
        failure=self.service.store.setting("listing_rejections")[-1]
        raw=self.service.store.read_blob(failure["raw_hash"])
        self.assertNotIn(key,json.dumps(json.loads(raw)))
        self.assertNotIn("apikey",json.dumps(failure["request"]))

    def test_quarantine_only_response_preserves_evidence_without_claiming_empty(self):
        body=",".join(HEADERS)+"\nBAD,Missing IPO,NYSE,Stock,null,null,Active\n"
        fetched=normalize_listing_csv(body,{"date":"2019-12-31","state":"active"},fetched_at="2026-12-05T12:00:00Z")
        self.assertFalse(fetched["provenance"]["validated_empty_response"])
        receipt=self.service.store.save_dataset(fetched,allow_empty=True)
        self.assertTrue(receipt["quarantine_only"])
        saved=self.service.store.dataset(receipt["id"])
        self.assertEqual(saved["records"],[])
        self.assertEqual(len(saved["quarantined_records"]),1)
        self.assertEqual(self.service.store.read_blob(receipt["raw_hash"]),body)

    def test_reference_availability_is_after_all_files_arrive(self):
        from quantlab.reference_data import fetch_reference
        times=["2026-12-05T12:00:00Z","2026-12-05T12:00:01Z","2026-12-05T12:00:02Z","2026-12-05T12:00:03Z"]
        texts=["Symbol|Security Name\nAAA|Alpha\nFile Creation Time: 12052026\n","ACT Symbol|Security Name|Exchange\nBBB|Beta|N\n"]
        with patch("quantlab.reference_data.utcnow",side_effect=times),patch("quantlab.reference_data._request",side_effect=texts):
            snapshot=fetch_reference("nasdaq_symbols")
        self.assertTrue(all(r["available_at"]==times[-1] and r["retrieved_at"]==times[-1] for r in snapshot["records"]))
        self.assertEqual(snapshot["records"][0]["file_generation_label"],"File Creation Time: 12052026")
        self.assertIsNone(snapshot["records"][0]["file_generation_timezone"])

    def test_authenticated_http_uses_bounded_pages_and_retained_replay(self):
        self.pair()
        from quantlab.server import make_server,api_token
        from quantlab.sdk import APIClient
        server,_=make_server(0,self.temp.name)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        client=APIClient(f"http://127.0.0.1:{server.server_port}",api_token(self.service.store))
        receipt=client.request("/api/security-master",{"effective_date":"2019-12-31"})
        page=client.request("/api/security-master/views/"+receipt["id"]+"?limit=1")
        self.assertEqual(len(page["rows"]),1)
        self.assertEqual(page["total"],1)
        self.assertTrue(client.request("/api/security-master/reproduce",{"id":receipt["id"]})["matches"])
        for kwargs in ({"limit":501},{"offset":-1},{"section":"private"}):
            with self.assertRaises(ValueError):self.service.security_view(receipt["id"],**kwargs)


if __name__=="__main__":unittest.main()
