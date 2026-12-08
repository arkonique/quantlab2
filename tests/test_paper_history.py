"""Frozen paper-history pages with real native accounting and sealed receipts.

All prices, cashflows and accounts are explicit synthetic local fixtures. No
network, broker, market-data key or user state is used.
"""
from copy import deepcopy
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import native
from quantlab.paper import Paper, _history_cursor, _read_history_cursor
from quantlab.service import Service
from quantlab.store import Store, canonical, digest


AS_OF="2020-01-02T12:00:00Z"


def build_history_fixture(home,revisions=510):
    """Genuine public fund actions; only immutable engine discovery is cached.

    Returns identities for independent raw-SQL/page comparisons. Every ledger
    mutation, calculation, receipt blob and hash-chain append is production code.
    All timestamps intentionally tie, so ordering cannot rely on wall clocks.
    """
    store=Store(home);paper=Paper(store);cache={};original=paper._engine
    def engine(method):
        if method not in cache:cache[method]=original(method)
        return cache[method]
    with patch.object(paper,"_engine",side_effect=engine),patch("quantlab.paper.utcnow",return_value=AS_OF):
        created=paper.dispatch({"action":"create","request_id":"CREATE_HISTORY","name":"Synthetic history fixture",
            "base_currency":"CAD","initial_cash":1000,"as_of":AS_OF})
        account_id=created["account_id"];committed=[created["id"]];latest=created
        for revision in range(1,revisions+1):
            latest=paper.dispatch({"action":"fund","account_id":account_id,"expected_revision":revision-1,
                "request_id":"FUND_HISTORY_"+str(revision),"amount":1,"as_of":AS_OF})
            committed.append(latest["id"])
        previews=[]
        for index in range(3):
            preview=paper.dispatch({"action":"rebalance_preview","account_id":account_id,"expected_revision":revisions,
                "request_id":"PREVIEW_HISTORY_"+str(index),"as_of":AS_OF,"target_weights":{"SYNTH_HISTORY":.25},
                "quotes":[{"instrument_id":"SYNTH_HISTORY","symbol":"SYNTH_HISTORY","currency":"CAD","price":100,
                    "event_time":AS_OF,"available_at":AS_OF,"source_reference":"Explicit synthetic history fixture",
                    "price_basis":"raw","manual":True}]})
            previews.append(preview["id"])
    return {"account_id":account_id,"revision":revisions,"valuation_count":revisions+1,
        "event_count":2*revisions,"receipt_count":revisions+4,"committed_ids":committed,
        "preview_ids":previews,"latest_receipt_id":latest["id"]}


def collect_pages(paper,account_id,section,limit=100,cursor=None):
    pages=[];items=[]
    while True:
        page=paper.history(account_id,section,limit,cursor)
        pages.append(page);items.extend(page["items"])
        if page["next_cursor"] is None:break
        cursor=page["next_cursor"]
    return pages,items


@unittest.skipUnless(native.available(),"Build the C++ engine")
class PaperHistoryLargeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix="quantlab-history-large-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.fixture=build_history_fixture(cls.temp.name)

    def test_all_retained_rows_are_reachable_once_with_ties_and_stable_concurrent_appends(self):
        paper=Paper(Store(self.temp.name));identifier=self.fixture["account_id"]
        starts={section:paper.history(identifier,section,100) for section in ("valuations","events","receipts")}
        # Append one preview without a revision increment, then a committed fund.
        # Existing pages must not absorb either row or shift their older offsets.
        paper.dispatch({"action":"rebalance_preview","account_id":identifier,"expected_revision":510,
            "request_id":"CONCURRENT_PREVIEW","as_of":AS_OF,"target_weights":{},"quotes":[]})
        committed=paper.dispatch({"action":"fund","account_id":identifier,"expected_revision":510,
            "request_id":"CONCURRENT_FUND","amount":2,"as_of":AS_OF})
        for section in starts:
            with self.subTest(section=section):
                start=starts[section]
                pages,items=collect_pages(paper,identifier,section,100,start["cursor"])
                self.assertEqual(pages[0],start)
                self.assertEqual(len(items),start["total"])
                self.assertEqual([page["offset"] for page in pages],list(range(0,len(items),100)))
                self.assertTrue(all(page["snapshot_revision"]==510 for page in pages))
                self.assertTrue(all(page["snapshot_receipt_id"]==self.fixture["latest_receipt_id"] for page in pages))
                key="sequence" if section=="events" else "id"
                self.assertEqual(len({item[key] for item in items}),len(items))
                if section=="valuations":
                    self.assertEqual(len(items),511)
                    self.assertEqual([item["revision"] for item in items],list(range(510,-1,-1)))
                    self.assertEqual([item["id"] for item in items],list(reversed(self.fixture["committed_ids"])))
                elif section=="events":
                    self.assertEqual(len(items),1020)
                    self.assertEqual([item["sequence"] for item in items],list(range(1020,0,-1)))
                    self.assertEqual({item["as_of"] for item in items},{AS_OF})
                else:
                    self.assertEqual(len(items),514)
                    self.assertEqual({item["created_at"] for item in items},{AS_OF})
                    self.assertEqual([item["id"] for item in items],
                        list(reversed(self.fixture["committed_ids"]+self.fixture["preview_ids"])))
                fresh=paper.history(identifier,section,100)
                self.assertEqual(fresh["snapshot_revision"],511)
                self.assertEqual(fresh["total"],start["total"]+(2 if section in {"events","receipts"} else 1))
        self.assertTrue(paper.replay(receipt_id=self.fixture["committed_ids"][3])["matches"])
        self.assertTrue(paper.replay(account_id=identifier)["matches"])
        detail=paper.get(identifier)
        self.assertEqual(detail["revision"],511)
        self.assertEqual(len(detail["history"]),500)
        self.assertTrue(detail["history_truncated"])
        self.assertEqual(len(detail["events"]),1000)
        self.assertEqual(len(detail["receipts"]),500)
        self.assertEqual(detail["latest_receipt_id"],committed["id"])


@unittest.skipUnless(native.available(),"Build the C++ engine")
class PaperHistoryIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="quantlab-history-small-")
        self.addCleanup(temp.cleanup);self.home=Path(temp.name)
        self.fixture=build_history_fixture(self.home,revisions=6)
        self.paper=Paper(Store(self.home));self.identifier=self.fixture["account_id"]

    def test_first_current_and_last_pages_and_service_contract_survive_restart(self):
        service=Service(self.home)
        first=service.paper_history(self.identifier,"valuations",3)
        self.assertIsInstance(first["cursor"],str)
        self.assertEqual(service.paper_history(self.identifier,"valuations",3,first["cursor"]),first)
        pages,items=collect_pages(Paper(Store(self.home)),self.identifier,"valuations",3,first["cursor"])
        self.assertEqual([len(page["items"]) for page in pages],[3,3,1])
        self.assertIsNone(pages[-1]["next_cursor"])
        self.assertEqual(items,list(reversed(service.paper_account(self.identifier)["history"])))

    def test_empty_event_history_has_repeatable_first_cursor(self):
        created=self.paper.dispatch({"action":"create","request_id":"EMPTY_HISTORY","name":"Empty synthetic book",
            "base_currency":"CAD","initial_cash":0,"as_of":AS_OF})
        first=self.paper.history(created["account_id"],"events",1)
        self.assertEqual((first["items"],first["total"],first["offset"],first["next_cursor"]),([],0,0,None))
        self.assertEqual(self.paper.history(created["account_id"],"events",1,first["cursor"]),first)

    def test_limits_sections_and_malformed_or_rebound_cursors_are_rejected(self):
        for limit in (True,False,0,-1,101,1.0,"25",None):
            with self.subTest(limit=limit),self.assertRaises(ValueError):self.paper.history(self.identifier,limit=limit)
        for section in (None,"",True,"unknown",[]):
            with self.subTest(section=section),self.assertRaises(ValueError):self.paper.history(self.identifier,section)
        deeply_nested=base64.urlsafe_b64encode(("["*1100+"]"*1100).encode()).decode().rstrip("=")
        for cursor in ("",True,1,[],"invalid!","e30","a"*4097,deeply_nested):
            with self.subTest(cursor=cursor),self.assertRaises(ValueError):self.paper.history(self.identifier,cursor=cursor)
        first=self.paper.history(self.identifier,"valuations",2)
        for section,limit in (("events",2),("valuations",3)):
            with self.assertRaises(ValueError):self.paper.history(self.identifier,section,limit,first["cursor"])
        other=self.paper.dispatch({"action":"create","request_id":"OTHER_HISTORY","name":"Other synthetic book",
            "base_currency":"CAD","initial_cash":1,"as_of":AS_OF})
        with self.assertRaises(ValueError):self.paper.history(other["account_id"],"valuations",2,first["cursor"])
        payload=_read_history_cursor(first["cursor"],self.identifier,"valuations",2)
        for values in ({"offset":1},{"offset":100},{"snapshot_revision":7},{"receipt_rowid_ceiling":True},
                       {"receipt_total":True},{"snapshot_receipt_hash":"wrong"},{"v":True}):
            cursor=_history_cursor({**payload,**values})
            with self.subTest(values=values),self.assertRaises((ValueError,RuntimeError)):
                self.paper.history(self.identifier,"valuations",2,cursor)

    def test_omitted_middle_valuation_tampering_cannot_be_skipped_by_older_cursor(self):
        first=self.paper.history(self.identifier,"valuations",2)
        second=self.paper.history(self.identifier,"valuations",2,first["next_cursor"])
        # Revision 5 is above the requested older page, so a direct OFFSET-only
        # implementation would miss this self-consistently rehashed cache edit.
        with self.paper.store.connect() as db:
            row=db.execute("SELECT * FROM paper_valuations WHERE account_id=? AND revision=5",(self.identifier,)).fetchone()
            summary=json.loads(row["summary"]);summary["equity"]+=100
            sha=digest(summary);head=self.paper._history_hash(summary,sha,row["receipt_hash"],row["previous_hash"])
            db.execute("UPDATE paper_valuations SET summary=?,summary_hash=?,history_hash=? WHERE account_id=? AND revision=5",
                (canonical(summary).decode(),sha,head,self.identifier))
        with self.assertRaisesRegex(RuntimeError,"history-chain"):
            self.paper.history(self.identifier,"valuations",2,second["next_cursor"])

    def test_deleted_middle_valuation_and_tampered_ledger_are_detected(self):
        page=self.paper.history(self.identifier,"valuations",2)
        with self.paper.store.connect() as db:
            db.execute("DELETE FROM paper_valuations WHERE account_id=? AND revision=4",(self.identifier,))
        with self.assertRaises(RuntimeError):self.paper.history(self.identifier,"valuations",2,page["next_cursor"])
        with self.paper.store.connect() as db:
            db.execute("UPDATE paper_events SET previous_hash='wrong' WHERE account_id=? AND sequence=1",(self.identifier,))
        with self.assertRaisesRegex(RuntimeError,"hash-chain"):
            self.paper.history(self.identifier,"events",2)

    def test_receipt_pages_verify_payloads_and_created_at_identity(self):
        first=self.paper.history(self.identifier,"receipts",2)
        second=self.paper.history(self.identifier,"receipts",2,first["next_cursor"])
        identifier=self.fixture["committed_ids"][1]
        with self.paper.store.connect() as db:
            db.execute("UPDATE paper_receipts SET created_at='changed' WHERE id=?",(identifier,))
        with self.assertRaisesRegex(RuntimeError,"immutable payload"):
            collect_pages(self.paper,self.identifier,"receipts",2,second["cursor"])

    def test_manual_receipt_metadata_without_matching_blob_is_never_returned(self):
        with self.paper.store.connect() as db:
            row=dict(db.execute("SELECT * FROM paper_receipts WHERE id=?",(self.fixture["preview_ids"][-1],)).fetchone())
            row["id"]="manually_inserted_not_a_receipt"
            db.execute("INSERT INTO paper_receipts VALUES(?,?,?,?,?,?,?,?)",tuple(row[key] for key in
                ("id","account_id","revision","kind","as_of","receipt_hash","payload_hash","created_at")))
        with self.assertRaisesRegex(RuntimeError,"identity changed"):
            self.paper.history(self.identifier,"receipts",100)

    def test_receipt_ceiling_deletion_or_hash_edit_invalidates_frozen_snapshot(self):
        first=self.paper.history(self.identifier,"events",2)
        ceiling=self.fixture["preview_ids"][-1]
        with self.paper.store.connect() as db:
            db.execute("UPDATE paper_receipts SET receipt_hash=? WHERE id=?",("0"*64,ceiling))
        with self.assertRaisesRegex(RuntimeError,"ceiling"):
            self.paper.history(self.identifier,"events",2,first["cursor"])


if __name__=="__main__":unittest.main()
