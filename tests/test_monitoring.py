"""Persistent local monitor evaluation, alerts, source binding and replay."""
from datetime import datetime,timedelta,timezone
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

from quantlab import native
from quantlab.monitoring import Monitoring
from quantlab.service import Service


@unittest.skipUnless(native.available(),"Build the C++ engine")
class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=Service(self.tmp.name);self.m=Monitoring(self.s)
        self.start=datetime.now(timezone.utc)-timedelta(days=2)
        self.created=self.s.paper({"action":"create","name":"Explicit synthetic monitor fixture","base_currency":"CAD","initial_cash":1000,"as_of":self.start.isoformat(),"request_id":"create"})
        self.id=self.created["account_id"];self.rev=0

    def action(self,action,**kwargs):
        time=self.start+timedelta(hours=self.rev+1)
        result=self.s.paper({"action":action,"account_id":self.id,"expected_revision":self.rev,"request_id":action+str(self.rev),"as_of":time.isoformat(),**kwargs})
        self.rev=result["revision"];return result

    def quote(self,price):
        return {"SYNTH":{"symbol":"SYNTH","price":price,"currency":"CAD","event_time":self.start.isoformat(),"available_at":self.start.isoformat(),"source_reference":"Explicit synthetic test price","price_basis":"raw","manual":True}}

    def test_account_defaults_persist_and_monitor_does_not_place_orders(self):
        self.assertEqual(len(self.m.rules()),1)
        self.assertEqual(self.m.rules()[0]["account_id"],self.id)
        self.assertEqual(self.m.rules()[0]["max_quote_age_seconds"],7*86400)
        before=self.s.paper_account(self.id)
        result=self.m.dispatch({"action":"evaluate","account_id":self.id})
        self.assertEqual(len(result["evaluations"]),1)
        after=self.s.paper_account(self.id)
        self.assertEqual(before["revision"],after["revision"])
        self.assertEqual(before["state"],after["state"])

    def test_alerts_acknowledge_resolve_and_recur_without_losing_history(self):
        self.action("trade",instrument_id="SYNTH",side="buy",quantity=5,quotes=self.quote(100))
        self.action("mark",quotes=self.quote(50))
        rule=self.m.save_account({"account_id":self.id,"auto_mark":False,"max_quote_age_seconds":1})
        check=self.m.evaluate(rule)
        codes={a["code"] for a in check["alerts"]}
        self.assertTrue({"drawdown","stale_quote","manual_price"}<=codes)
        alert=next(a for a in self.m.summary()["alerts"] if a["code"]=="drawdown")
        self.m.dispatch({"action":"acknowledge","alert_id":alert["id"]})
        self.assertTrue(next(a for a in self.m.summary()["alerts"] if a["id"]==alert["id"])["acknowledged"])
        self.action("mark",quotes=self.quote(100));self.m.evaluate(rule)
        self.assertIsNotNone(next(a for a in self.m.summary()["alerts"] if a["id"]==alert["id"])["resolved_at"])
        self.action("mark",quotes=self.quote(50));self.m.evaluate(rule)
        recurrent=next(a for a in self.m.summary()["alerts"] if a["id"]==alert["id"])
        self.assertIsNone(recurrent["resolved_at"]);self.assertFalse(recurrent["acknowledged"])
        self.assertTrue(self.m.replay(check["id"])["matches"])

    def dataset(self,start,count,shift=0):
        rows=[]
        for i in range(count):
            instant=(start+timedelta(hours=i)).isoformat()
            rows.append({"event_time":instant,"available_at":instant,"close":i%10+shift})
        return self.s.store.save_dataset({"source_id":"synthetic_features","records":rows,"raw":{"explicit_synthetic":True,"count":count},"request":{},"fetched_at":(start+timedelta(hours=count)).isoformat()},"Synthetic drift fixture")

    def test_model_drift_uses_post_baseline_values_and_replays(self):
        start=datetime.now(timezone.utc)-timedelta(days=10)
        reference=self.dataset(start,30)
        current=self.dataset(start+timedelta(days=3),30,100)
        self.s.run({"method":"pricing","params":{}})
        rule=self.m.save_model({"name":"Synthetic input monitor","method":"pricing","reference_dataset_id":reference["id"],"current_source_id":"synthetic_features","max_data_age_seconds":20*86400})
        evaluated=self.m.evaluate(rule)
        self.assertIn("distribution_drift",{a["code"] for a in evaluated["alerts"]})
        self.assertTrue(self.m.replay(evaluated["id"])["matches"])
        with self.s.store.connect() as db:
            changed=dict(current);changed["fetched_at"]=datetime.now(timezone.utc).isoformat()
            db.execute("UPDATE datasets SET metadata=? WHERE id=?",(json.dumps(changed),current["id"]))
        with self.assertRaisesRegex(RuntimeError,"source identity"):self.m.replay(evaluated["id"])

    def test_daily_saved_price_retains_date_and_receipt_time_for_monitoring(self):
        day=self.start.date().isoformat();receipt=self.start.isoformat()
        row={"event_time":day,"available_at":None,"close":100}
        dataset=self.s.store.save_dataset({"source_id":"alpha_vantage","records":[row],
            "raw":{"explicit_synthetic_fixture":True,"rows":[row]},"fetched_at":receipt,
            "request":{"params":{"symbol":"DAILY_FIXTURE"}},"simulated":True},"Synthetic daily-bar fixture")
        binding={"instrument_id":"DAILY_FIXTURE","symbol":"DAILY_FIXTURE","currency":"CAD",
            "source_id":"alpha_vantage","source_symbol":"DAILY_FIXTURE","price_basis":"raw"}
        bought=self.action("trade",instrument_id="DAILY_FIXTURE",side="buy",quantity=1,
            dataset_ids=[dataset["id"]],instruments=[binding])
        self.assertEqual(bought["quotes"]["DAILY_FIXTURE"]["event_time"],day)
        result=self.m.evaluate(self.m.rules()[0]);codes={a["code"] for a in result["alerts"]}
        self.assertNotIn("evaluation_unavailable",codes);self.assertNotIn("stale_quote",codes)
        self.assertTrue({"simulated_price","currency_assertion"}<=codes)
        self.assertTrue(self.m.replay(result["id"])["matches"])

    def test_no_new_data_is_insufficient_and_not_reported_as_no_drift(self):
        reference=self.dataset(datetime.now(timezone.utc)-timedelta(days=3),30)
        rule=self.m.save_model({"name":"Sparse input monitor","method":"pricing","reference_dataset_id":reference["id"],"current_source_id":"synthetic_features"})
        result=self.m.evaluate(rule)
        self.assertIn("drift_insufficient_samples",{a["code"] for a in result["alerts"]})
        self.assertEqual(result["status"],"alerting")

    def test_another_symbol_on_the_same_provider_is_not_input_drift(self):
        start=datetime.now(timezone.utc)-timedelta(days=4)
        reference=self.dataset(start,30)
        current=self.dataset(start+timedelta(days=2),30,100)
        with self.s.store.connect() as db:
            for metadata,symbol in ((reference,"SYNTH_A"),(current,"SYNTH_B")):
                metadata={**metadata,"request":{"params":{"symbol":symbol}}}
                db.execute("UPDATE datasets SET metadata=? WHERE id=?",(json.dumps(metadata),metadata["id"]))
        rule=self.m.save_model({"name":"Population identity","method":"pricing","reference_dataset_id":reference["id"],"current_source_id":"synthetic_features"})
        result=self.m.evaluate(rule)
        codes={a["code"] for a in result["alerts"]}
        self.assertIn("drift_insufficient_samples",codes)
        self.assertNotIn("distribution_drift",codes)

    def test_older_evaluation_cannot_clear_a_newer_alert(self):
        rule=self.m.rules()[0];entered=threading.Event();release=threading.Event();old=[]
        def inputs(*args):
            if threading.current_thread().name=="old-monitor":
                entered.set();release.wait(5);nav=[1,1]
            else:nav=[1,.5]
            return {"unit_nav_history":nav}, {}, []
        with patch.object(self.m,"_account_inputs",side_effect=inputs):
            thread=threading.Thread(target=lambda:old.append(self.m.evaluate(rule)),name="old-monitor")
            thread.start();self.assertTrue(entered.wait(5))
            try:new=self.m.evaluate(rule)
            finally:release.set();thread.join(5)
        self.assertEqual(new["status"],"alerting")
        self.assertEqual(old[0]["status"],"superseded")
        active=[a for a in self.m.summary()["alerts"] if not a["resolved_at"]]
        self.assertEqual([a["code"] for a in active],["drawdown"])

    def test_rule_change_during_evaluation_prevents_old_threshold_publication(self):
        rule=self.m.rules()[0]
        def inputs(*args):
            self.m.save_account({"account_id":self.id,"drawdown_limit":.9})
            return {"unit_nav_history":[1,.5]}, {}, []
        with patch.object(self.m,"_account_inputs",side_effect=inputs):result=self.m.evaluate(rule)
        self.assertEqual(result["status"],"superseded")
        self.assertFalse(self.m.summary()["alerts"])

    def test_disabled_rules_do_not_starve_enabled_work_and_are_not_claimed_twice(self):
        rule=self.m.rules()[0]
        self.m.dispatch({"action":"disable_rule","rule_id":rule["id"]})
        reference=self.dataset(datetime.now(timezone.utc)-timedelta(days=3),30)
        self.m.save_model({"name":"Due monitor","method":"pricing","reference_dataset_id":reference["id"],"current_source_id":"synthetic_features"})
        with patch.object(self.m,"evaluate",return_value={"status":"healthy"}) as evaluate:
            self.assertEqual(len(self.m.tick()["evaluations"]),1)
            self.assertEqual(len(self.m.tick()["evaluations"]),0)
            self.assertEqual(evaluate.call_count,1)

    def test_config_validation_and_rule_tamper_reject(self):
        for values in ({"drawdown_limit":False},{"concentration_limit":2},{"interval_seconds":.5},{"auto_mark":"yes"}):
            with self.subTest(values=values),self.assertRaises(ValueError):self.m.save_account({"account_id":self.id,**values})
        with self.s.store.connect() as db:db.execute("UPDATE monitor_rules SET body='{}'")
        with self.assertRaisesRegex(RuntimeError,"rule integrity"):self.m.summary()


if __name__=="__main__":unittest.main()
