"""Persistent paper accounts: actual native arithmetic, immutable sources and CAS.

All market prices below are explicitly synthetic fixtures. No network, brokerage
session, account credentials or real orders are used.
"""
from copy import deepcopy
import json
import math
import tempfile
import threading
import unittest
from unittest.mock import patch

from quantlab import native
from quantlab.paper import Paper
from quantlab.store import Store, digest


OPEN="2026-12-06T12:00:00Z"
T1="2026-12-06T12:01:00Z"
T2="2026-12-06T12:02:00Z"
T3="2026-12-06T12:03:00Z"
T4="2026-12-06T12:04:00Z"


def quote(price=100,instant=T1,identifier="SYNTH_A",**changes):
    return {"instrument_id":identifier,"symbol":identifier,"currency":"CAD","price":price,
            "event_time":instant,"available_at":instant,"source_reference":"Explicit synthetic paper fixture",
            "price_basis":"raw","manual":True,**changes}


@unittest.skipUnless(native.available(),"Build the C++ engine")
class PaperServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(self.tmp.name);self.paper=Paper(self.store);self.counter=0
        self.created=self.paper.dispatch({"action":"create","request_id":"CREATE","name":"Synthetic CAD cash account","base_currency":"CAD","initial_cash":10000,"as_of":OPEN})
        self.identifier=self.created["account_id"]

    def action(self,action,**values):
        self.counter+=1
        return self.paper.dispatch({"action":action,"account_id":self.identifier,"expected_revision":self.paper.get(self.identifier)["revision"],
                    "request_id":"REQ_"+str(self.counter),"as_of":values.pop("as_of",T1),**values})

    def buy(self,quantity=10,**changes):
        return self.action("trade",instrument_id="SYNTH_A",side="buy",quantity=quantity,quotes=[quote()],**changes)

    def test_trade_average_cost_pnl_restart_and_exact_replay(self):
        buy=self.buy(commission_bps=10)
        self.assertAlmostEqual(buy["state"]["cash"],8999)
        sell=self.action("trade",instrument_id="SYNTH_A",side="sell",quantity=4,quotes=[quote(120,T2)],as_of=T2)
        state=sell["state"]
        self.assertAlmostEqual(state["cash"],9479)
        self.assertAlmostEqual(state["equity"],10199)
        self.assertAlmostEqual(state["realized_pnl"],80)
        self.assertAlmostEqual(state["unrealized_pnl"],120)
        self.assertAlmostEqual(state["net_pnl"],199)
        self.assertTrue(state["reconciliation"]["passed"])
        restarted=Paper(Store(self.tmp.name))
        self.assertEqual(restarted.get(self.identifier)["state"],state)
        self.assertEqual(restarted.list_accounts()[0]["id"],self.identifier)
        self.assertTrue(restarted.replay(account_id=self.identifier)["matches"])
        self.assertTrue(restarted.replay(receipt_id=buy["id"])["matches"])

    def test_cashflow_neutral_return_and_history(self):
        self.buy()
        marked=self.action("mark",quotes=[quote(110,T2)],as_of=T2)
        unit_nav=marked["state"]["unit_nav"]
        deposited=self.action("fund",amount=5000,as_of=T3)
        self.assertAlmostEqual(deposited["state"]["unit_nav"],unit_nav)
        self.assertAlmostEqual(deposited["state"]["time_weighted_return"],.01)
        withdrawn=self.action("fund",amount=-1000,as_of=T4)
        self.assertAlmostEqual(withdrawn["state"]["unit_nav"],unit_nav)
        detail=self.paper.get(self.identifier)
        self.assertEqual(len(detail["history"]),5)
        self.assertEqual(detail["history"][-1]["revision"],4)
        self.assertTrue(self.paper.replay(account_id=self.identifier)["matches"])

    def test_split_dividend_and_fee_interest_reconcile_without_fake_drawdown(self):
        self.buy()
        split=self.action("corporate_action",event_type="split",instrument_id="SYNTH_A",ratio=2,quotes=[quote(50,T2)],as_of=T2)
        self.assertEqual(split["state"]["positions"][0]["quantity"],20)
        self.assertAlmostEqual(split["state"]["positions"][0]["average_cost"],50)
        self.assertAlmostEqual(split["state"]["equity"],10000)
        self.assertAlmostEqual(split["state"]["max_drawdown"],0)
        dividend=self.action("corporate_action",event_type="dividend",instrument_id="SYNTH_A",amount=10,quotes=[quote(49.5,T3)],as_of=T3)
        self.assertAlmostEqual(dividend["state"]["equity"],10000)
        self.assertAlmostEqual(dividend["state"]["max_drawdown"],0)
        self.action("corporate_action",event_type="fee",amount=2,as_of=T4)
        interest=self.action("corporate_action",event_type="interest",amount=3,as_of=T4)
        self.assertAlmostEqual(interest["state"]["equity"],10001)
        self.assertAlmostEqual(interest["state"]["net_pnl"],1)
        self.assertTrue(self.paper.replay(account_id=self.identifier)["matches"])

    def test_atomic_overdraw_shorting_and_invalid_corporate_action_reject(self):
        self.buy();before=self.paper.get(self.identifier)
        actions=[("trade",{"instrument_id":"SYNTH_A","side":"buy","quantity":100000}),
                 ("trade",{"instrument_id":"SYNTH_A","side":"sell","quantity":11}),
                 ("fund",{"amount":-100000}),
                 ("corporate_action",{"event_type":"fee","amount":100000}),
                 ("corporate_action",{"event_type":"split","instrument_id":"SYNTH_A","ratio":2})]
        for action,params in actions:
            with self.subTest(action=action),self.assertRaises(ValueError):self.action(action,**params)
            self.assertEqual(self.paper.get(self.identifier)["state"],before["state"])
            self.assertEqual(self.paper.get(self.identifier)["revision"],before["revision"])

    def test_request_idempotency_and_revision_conflicts(self):
        body={"action":"trade","account_id":self.identifier,"expected_revision":0,"request_id":"SAME","as_of":T1,"instrument_id":"SYNTH_A","side":"buy","quantity":10,"quotes":[quote()]}
        first=self.paper.dispatch(body);second=self.paper.dispatch(deepcopy(body))
        self.assertEqual(first,second)
        self.assertEqual(self.paper.get(self.identifier)["revision"],1)
        with self.assertRaisesRegex(ValueError,"different paper request"):self.paper.dispatch({**body,"quantity":11})
        with self.assertRaisesRegex(ValueError,"revision conflict"):self.paper.dispatch({**body,"request_id":"OTHER"})

    def test_concurrent_mutation_has_one_winner_and_no_lost_update(self):
        outcomes=[];gate=threading.Barrier(2)
        def work(n):
            try:
                gate.wait()
                result=Paper(Store(self.tmp.name)).dispatch({"action":"fund","account_id":self.identifier,"expected_revision":0,"request_id":"RACE_"+str(n),"as_of":T1,"amount":100})
                outcomes.append(("ok",result["revision"]))
            except ValueError as exc:outcomes.append(("rejected",str(exc)))
        threads=[threading.Thread(target=work,args=(i,)) for i in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(10)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(sum(state=="ok" for state,_ in outcomes),1)
        self.assertEqual(sum(state=="rejected" for state,_ in outcomes),1)
        self.assertAlmostEqual(self.paper.get(self.identifier)["state"]["cash"],10100)

    def test_reader_keeps_stable_revision_when_writer_commits_between_reads(self):
        original=self.paper._events;fired=False
        def read(identifier,*,through=None):
            nonlocal fired
            if not fired:
                fired=True
                Paper(self.store).dispatch({"action":"fund","account_id":self.identifier,"expected_revision":0,"request_id":"WRITER","as_of":T1,"amount":100})
            return original(identifier,through=through)
        with patch.object(self.paper,"_events",side_effect=read):old=self.paper.get(self.identifier)
        self.assertEqual(old["revision"],0)
        self.assertEqual(old["state"]["cash"],10000)
        self.assertEqual(len(old["history"]),1)
        self.assertEqual(self.paper.get(self.identifier)["revision"],1)

    def test_trade_replay_verifies_the_archived_execution_cost_model(self):
        receipt=self.buy(commission_bps=10,slippage_bps=2)
        original=native.run
        def changed(method,*args,**kwargs):
            result=original(method,*args,**kwargs)
            if method=="paper_rebalance":result["total_cost"]+=1
            return result
        self.assertEqual(self.paper.replay(receipt_id=receipt["id"])["execution_models_verified"],1)
        with patch("quantlab.paper.native.run",side_effect=changed),self.assertRaisesRegex(RuntimeError,"fill/cost model"):
            self.paper.replay(receipt_id=receipt["id"])

    def test_manual_quote_identity_currency_adjustments_and_future_visibility(self):
        changes=[{"currency":"USD"},{"price_basis":"total_return_adjusted"},{"manual":False},
                 {"available_at":T2},{"event_time":T2},{"price":float("nan")},{"price":0}]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.action("trade",instrument_id="SYNTH_A",side="buy",quantity=1,quotes=[quote(**change)])
        self.assertEqual(self.paper.get(self.identifier)["revision"],0)
        self.buy()
        with self.assertRaisesRegex(ValueError,"identity"):
            self.action("mark",quotes=[quote(110,T2,symbol="DIFFERENT")],as_of=T2)
        with self.assertRaisesRegex(ValueError,"chronological"):
            self.action("mark",quotes=[quote(100,OPEN)],as_of=OPEN)

    def dataset(self,price=100,instant=T1,*,fetched_at=None,adjusted=False):
        row={"symbol":"SYNTH_A","currency":"CAD","price_basis":"raw","event_time":instant,"available_at":instant,"close":price}
        return self.store.save_dataset({"source_id":"user_records","records":[row],"raw":{"synthetic":True,"rows":[row]},"fetched_at":fetched_at or instant,
                    "request":{"symbol":"SYNTH_A","adjusted":adjusted},"provenance":{"synthetic":True}},"Synthetic raw paper prices")

    def test_saved_source_binding_knowledge_age_tamper_and_auto_mark(self):
        dataset=self.dataset()
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_A","price_basis":"raw"}
        buy=self.action("trade",instrument_id="SYNTH_A",side="buy",quantity=10,dataset_ids=[dataset["id"]],instruments=[binding])
        self.assertEqual(buy["quotes"]["SYNTH_A"]["source_kind"],"saved_snapshot")
        unchanged=self.action("mark",latest_saved=True,as_of=T2)
        self.assertTrue(unchanged["unchanged"])
        self.assertEqual(self.paper.get(self.identifier)["revision"],1)
        self.dataset(110,T3)
        marked=self.action("mark",latest_saved=True,as_of=T3)
        self.assertAlmostEqual(marked["state"]["equity"],10100)
        self.assertTrue(self.paper.replay(receipt_id=buy["id"])["matches"])
        self.assertTrue(self.paper.replay(receipt_id=unchanged["id"])["matches"])
        metadata=deepcopy(dataset);metadata["provenance"]["synthetic"]=False
        with self.store.connect() as db:db.execute("UPDATE datasets SET metadata=? WHERE id=?",(json.dumps(metadata),dataset["id"]))
        with self.assertRaisesRegex(RuntimeError,"source identity"):self.paper.replay(receipt_id=buy["id"])

    def test_saved_source_future_receipt_and_adjusted_prices_reject(self):
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_A","price_basis":"raw"}
        for dataset in (self.dataset(fetched_at=T2),self.dataset(adjusted=True)):
            with self.subTest(dataset=dataset["id"]),self.assertRaises(ValueError):
                self.action("trade",instrument_id="SYNTH_A",side="buy",quantity=1,dataset_ids=[dataset["id"]],instruments=[binding])
        self.assertEqual(self.paper.get(self.identifier)["revision"],0)
        self.buy()
        with self.assertRaisesRegex(ValueError,"stale"):
            self.action("mark",as_of="2026-12-06T12:01:00Z",quotes=[quote(100,"2026-11-01T12:00:00Z")])

    def test_latest_saved_matches_each_instrument_and_prefers_market_time(self):
        def saved(symbol,price,event,receipt,adjusted=False):
            row={"close":price,"event_time":event,"available_at":None}
            return self.store.save_dataset({"source_id":"alpha_vantage","records":[row],"raw":{"synthetic":True,"rows":[row]},"fetched_at":receipt,
                "request":{"url":"https://www.alphavantage.co/query","params":{"symbol":symbol,"adjusted":adjusted}},"provenance":{"synthetic_fixture":True}},"Synthetic provider fixture")
        def binding(identifier):return {"instrument_id":identifier,"symbol":identifier,"currency":"CAD","source_id":"alpha_vantage","source_symbol":identifier,"price_basis":"raw"}
        a=saved("SYNTH_A",100,T1,T1);b=saved("SYNTH_B",50,T2,T2)
        bought=self.action("trade",instrument_id="SYNTH_A",side="buy",quantity=10,dataset_ids=[a["id"]],instruments=[binding("SYNTH_A")])
        q=bought["quotes"]["SYNTH_A"]
        self.assertIn("Actual completed snapshot receipt",q["availability_basis"])
        self.assertIn("not independently encoded",q["currency_basis"])
        self.action("trade",instrument_id="SYNTH_B",side="buy",quantity=2,dataset_ids=[b["id"]],instruments=[binding("SYNTH_B")],as_of=T2)
        current_a=saved("SYNTH_A",110,T3,T3)
        saved("SYNTH_A",80,T1,T4)  # New receipt of an older historical query.
        saved("SYNTH_B",999,T4,T4,adjusted=True)  # Invalid latest feed cannot replace raw quotes.
        result=self.action("mark",latest_saved=True,as_of=T4)
        self.assertEqual(result["quotes"]["SYNTH_A"]["dataset_id"],current_a["id"])
        self.assertEqual(result["quotes"]["SYNTH_B"]["dataset_id"],b["id"])
        self.assertAlmostEqual(result["state"]["equity"],10100)
        self.assertTrue(self.paper.replay(receipt_id=result["id"])["matches"])

    def test_explicit_snapshot_revision_order_is_independent_of_input_order(self):
        def saved(price,receipt):
            row={"symbol":"SYNTH_A","currency":"CAD","price_basis":"raw","close":price,"event_time":T1,"available_at":T1}
            return self.store.save_dataset({"source_id":"user_records","records":[row],"raw":{"synthetic":True,"rows":[row]},"fetched_at":receipt,
                "request":{"symbol":"SYNTH_A"},"provenance":{}},"Synthetic revised source fixture")
        old=saved(100,T2);new=saved(110,T3)
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_A","price_basis":"raw"}
        for identifiers in ([old["id"],new["id"]],[new["id"],old["id"]]):
            quotes,_=self.paper._quotes(deepcopy(self.created["account"]),{"instruments":[binding],"dataset_ids":identifiers},{},T4,{"SYNTH_A"})
            self.assertEqual(quotes["SYNTH_A"]["price"],110)
            self.assertEqual(quotes["SYNTH_A"]["dataset_id"],new["id"])
        conflicting=saved(120,T3)
        with self.assertRaisesRegex(ValueError,"Conflicting same-time"):
            self.paper._quotes(deepcopy(self.created["account"]),{"instruments":[binding],"dataset_ids":[new["id"],conflicting["id"]]},{},T4,{"SYNTH_A"})

    def test_latest_saved_same_time_conflicts_reject_in_both_source_orders(self):
        self.dataset(100,T1,fetched_at=T2);self.dataset(101,T1,fetched_at=T2)
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_A","price_basis":"raw"}
        metadata=self.store.datasets()
        for order in (metadata,list(reversed(metadata))):
            with self.subTest(order=[row["id"] for row in order]),patch.object(self.store,"datasets",return_value=order):
                with self.assertRaisesRegex(ValueError,"Conflicting same-time"):
                    self.paper._quotes(deepcopy(self.created["account"]),{"instruments":[binding],"latest_saved":True},{},T4,{"SYNTH_A"})
        self.assertEqual(self.paper.get(self.identifier)["revision"],0)

    def test_latest_saved_equal_prices_have_stable_lineage_and_newer_quotes_resolve_old_ties(self):
        copies=[self.dataset(100,T1,fetched_at=T3) for _ in range(2)]
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_A","price_basis":"raw"}
        def selected(order):
            with patch.object(self.store,"datasets",return_value=order):
                return self.paper._quotes(deepcopy(self.created["account"]),{"instruments":[binding],"latest_saved":True},{},T4,{"SYNTH_A"})
        metadata=self.store.datasets()
        forward,forward_sources=selected(metadata);backward,backward_sources=selected(list(reversed(metadata)))
        self.assertEqual(forward,backward)
        self.assertEqual(forward_sources,backward_sources)
        self.assertIn(forward["SYNTH_A"]["dataset_id"],{row["id"] for row in copies})
        self.assertEqual(forward["SYNTH_A"]["price"],100)
        # All three older quotes have the same receipt, with a conflicting
        # price. A newer observation at that receipt resolves their ambiguity.
        self.dataset(101,T1,fetched_at=T3)
        newest=self.dataset(110,T2,fetched_at=T3)
        self.dataset(999,T2,fetched_at=T3,adjusted=True)
        self.dataset(9999,T3,fetched_at=T4,adjusted=True)
        metadata=self.store.datasets()
        for order in (metadata,list(reversed(metadata))):
            result,_=selected(order)
            self.assertEqual(result["SYNTH_A"]["price"],110)
            self.assertEqual(result["SYNTH_A"]["dataset_id"],newest["id"])

    def test_monitor_auto_mark_same_time_conflict_is_atomic_in_both_source_orders(self):
        from quantlab.service import Service
        original=self.dataset(100,T1)
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD","source_id":"user_records","source_symbol":"SYNTH_A","price_basis":"raw"}
        self.action("trade",instrument_id="SYNTH_A",side="buy",quantity=10,
                    dataset_ids=[original["id"]],instruments=[binding])
        self.dataset(110,T2,fetched_at=T3);self.dataset(120,T2,fetched_at=T3)
        service=Service(self.store.home)
        service.monitoring({"action":"save_account_rule","account_id":self.identifier,"auto_mark":True})
        before=service.paper_account(self.identifier)
        with self.store.connect() as db:
            counts_before=tuple(db.execute("SELECT (SELECT COUNT(*) FROM paper_receipts),(SELECT COUNT(*) FROM paper_valuations)").fetchone())
        metadata=service.store.datasets()
        for order in (metadata,list(reversed(metadata))):
            with self.subTest(order=[row["id"] for row in order]),patch.object(service.store,"datasets",return_value=order):
                evaluation=service.monitoring({"action":"evaluate","account_id":self.identifier})["evaluations"][0]
            failures=[alert for alert in evaluation["alerts"] if alert["code"]=="automatic_mark_unavailable"]
            self.assertEqual(len(failures),1)
            self.assertIn("Conflicting same-time",failures[0]["message"])
            after=service.paper_account(self.identifier)
            for key in ("revision","latest_receipt_id","event_count","state","history","quotes"):
                self.assertEqual(after[key],before[key])
            with self.store.connect() as db:
                counts_after=tuple(db.execute("SELECT (SELECT COUNT(*) FROM paper_receipts),(SELECT COUNT(*) FROM paper_valuations)").fetchone())
            self.assertEqual(counts_after,counts_before)

    def test_rebalance_preview_commit_costs_and_frozen_revision(self):
        preview=self.action("rebalance_preview",target_weights={"SYNTH_A":.6,"SYNTH_B":.3},quotes=[quote(),quote(50,identifier="SYNTH_B")],commission_bps=5,slippage_bps=10)
        self.assertEqual(self.paper.get(self.identifier)["revision"],0)
        self.assertTrue(self.paper.replay(receipt_id=preview["id"])["matches"])
        committed=self.action("rebalance_commit",preview_id=preview["id"],as_of=T2)
        state=committed["state"]
        self.assertGreaterEqual(state["cash"],0)
        self.assertEqual(len(state["positions"]),2)
        self.assertAlmostEqual(state["equity"],preview["proposal"]["equity_after"],places=8)
        self.assertTrue(self.paper.replay(receipt_id=committed["id"])["matches"])
        with self.assertRaisesRegex(ValueError,"preview"):
            self.action("rebalance_commit",preview_id=preview["id"],as_of=T3)

    def test_event_chain_and_archived_code_tamper_reject_replay(self):
        receipt=self.buy()
        with self.store.connect() as db:db.execute("UPDATE paper_events SET event_hash=? WHERE account_id=? AND sequence=1",("0"*64,self.identifier))
        with self.assertRaisesRegex(RuntimeError,"hash-chain"):self.paper.replay(receipt_id=receipt["id"])
        with self.assertRaisesRegex(RuntimeError,"hash-chain"):self.paper.get(self.identifier)

    def test_event_revision_column_is_bound_inside_the_hash_chain(self):
        receipt=self.buy()
        with self.store.connect() as db:db.execute("UPDATE paper_events SET revision=0 WHERE account_id=? AND sequence=1",(self.identifier,))
        with self.assertRaisesRegex(RuntimeError,"revision integrity"):self.paper.replay(receipt_id=receipt["id"])

    def test_compact_history_reads_only_latest_ledger_and_account_list_omits_vectors(self):
        self.buy()
        for instant,price in ((T2,110),(T3,105),(T4,112)):
            self.action("mark",quotes=[quote(price,instant)],as_of=instant)
        original=self.paper.receipt;reads=[]
        def counted(identifier):reads.append(identifier);return original(identifier)
        with patch.object(self.paper,"receipt",side_effect=counted):detail=self.paper.get(self.identifier)
        self.assertEqual(len(reads),1)
        self.assertEqual(len(detail["history"]),5)
        self.assertEqual(detail["history_total"],5)
        self.assertFalse(detail["history_truncated"])
        listing=self.paper.list_accounts()[0]
        self.assertEqual(listing["state"]["position_count"],1)
        self.assertNotIn("unit_nav_history",listing["state"])
        self.assertNotIn("positions",listing["state"])
        self.assertNotIn("attribution",listing["state"])
        self.assertEqual(Paper(Store(self.tmp.name)).get(self.identifier)["history"],detail["history"])

    def test_compact_history_summary_and_source_identity_tampering_reject(self):
        receipt=self.buy()
        with self.store.connect() as db:
            saved=db.execute("SELECT * FROM paper_valuations WHERE account_id=? AND revision=1",(self.identifier,)).fetchone()
            value=json.loads(saved["summary"]);value["equity"]+=1
            db.execute("UPDATE paper_valuations SET summary=?,summary_hash=? WHERE account_id=? AND revision=1",(json.dumps(value),digest(value),self.identifier))
        with self.assertRaisesRegex(RuntimeError,"history-chain"):self.paper.get(self.identifier)
        with self.assertRaisesRegex(RuntimeError,"history-chain"):self.paper.replay(receipt_id=receipt["id"])
        with self.store.connect() as db:
            db.execute("UPDATE paper_valuations SET summary=?,summary_hash=?,receipt_hash=? WHERE account_id=? AND revision=1",(saved["summary"],saved["summary_hash"],"0"*64,self.identifier))
        with self.assertRaisesRegex(RuntimeError,"history-chain"):self.paper.get(self.identifier)

    def test_history_cache_is_written_atomically_and_legacy_rebuild_is_one_time(self):
        self.buy();self.action("mark",quotes=[quote(110,T2)],as_of=T2)
        expected=self.paper.get(self.identifier)["history"]
        with self.store.connect() as db:
            rows=db.execute("SELECT * FROM paper_receipts WHERE account_id=? ORDER BY revision",(self.identifier,)).fetchall()
        # Recreate the old immutable payload shape in an isolated test store;
        # real historical payloads are never rewritten by the migration.
        for row in rows:
            value=self.store.read_blob(row["payload_hash"])
            value.pop("history_summary_hash",None);value.pop("previous_history_hash",None);value.pop("receipt_hash")
            value["receipt_hash"]=digest(value);blob=self.store.blob(value)
            with self.store.connect() as db:db.execute("UPDATE paper_receipts SET payload_hash=?,receipt_hash=? WHERE id=?",(blob,value["receipt_hash"],row["id"]))
        with self.store.connect() as db:
            db.execute("DELETE FROM paper_valuations WHERE account_id=?",(self.identifier,))
            db.execute("UPDATE paper_accounts SET history_hash='' WHERE id=?",(self.identifier,))
        restarted=Paper(Store(self.tmp.name));rebuilt=restarted.get(self.identifier)
        self.assertEqual([r["equity"] for r in rebuilt["history"]],[r["equity"] for r in expected])
        original=restarted.receipt;reads=[]
        def counted(identifier):reads.append(identifier);return original(identifier)
        with patch.object(restarted,"receipt",side_effect=counted):second=restarted.get(self.identifier)
        self.assertEqual(len(reads),1)
        self.assertEqual(second["history"],rebuilt["history"])
        next_receipt=restarted.dispatch({"action":"fund","account_id":self.identifier,"expected_revision":2,"request_id":"AFTER_MIGRATION","as_of":T3,"amount":100})
        self.assertTrue(next_receipt["previous_history_hash"])
        self.assertTrue(restarted.replay(receipt_id=next_receipt["id"])["matches"])


if __name__=="__main__":unittest.main()
