"""Dated rate source binding, immutable lineage and public client workflows.

The market bundle below is a small explicitly synthetic four-CSV Eris-shaped
fixture. It traverses the real provider normalizer, date/source adapter, native
bootstrap, registry and archived replay; no production market data are fetched.
"""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
from datetime import date, timedelta
import io
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from quantlab import cli, native, rate_instruments, rates_data, rates_workflow
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import digest


RECEIPT="2026-12-06T18:00:00Z"
EVALUATION=date(2026,12,4)


def _csv(header,rows):
    out=io.StringIO(newline="");writer=csv.writer(out,lineterminator="\n");writer.writerow(header);writer.writerows(rows)
    return out.getvalue()


def market_fixture(curvature=0.):
    start=date(2026,12,8)
    def df(day):
        t=(day-EVALUATION).days/365
        return math.exp(-.04*t-curvature*t*t)
    us=lambda day:day.strftime("%m/%d/%Y")
    par=[];cash=[]
    for symbol,end,pay in (("SOFR1M",date(2027,1,8),date(2027,1,12)),("SOFR3M",date(2027,3,8),date(2027,3,10)),("SOFR6M",date(2027,6,8),date(2027,6,10))):
        accrual=(end-start).days/360;rate=(df(start)/df(end)-1)/accrual;amount=100*rate*accrual
        par.append([symbol,us(EVALUATION),us(start),us(end),us(pay),repr(rate*100),repr(rate*100),100,"SOFRON Actual/360"])
        for kind,sign in (("FIXED",1),("OVERNIGHT",-1)):
            cash.append([symbol,kind,us(pay),repr(amount),100,us(start),us(end),"Actual/360",repr(accrual),repr(rate),repr(df(pay)),repr(sign*amount*df(pay)),"SOFRON Actual/360" if kind=="OVERNIGHT" else "",0 if kind=="OVERNIGHT" else "",0 if kind=="OVERNIGHT" else ""])
    daily=[];cursor=EVALUATION
    while cursor<=date(2027,6,10):
        daily.append([us(cursor),repr(df(cursor))]);cursor+=timedelta(days=1)
    raw={
        "ParCouponCurve_SOFR":_csv(["Symbol","EvaluationDate","EffectiveDate","CashFlowAlignmentDate","MaturityDate","FairCoupon (%)","Coupon (%)","Nominal","Index"],par),
        "CurveSwapLegAnalysis_SOFR":_csv(["Symbol","Fixed/Floating/Overnight","PaymentDate","Amount","Nominal","AccrualStartDate","AccrualEndDate","DayCounter","AccrualPeriod (Years)","Coupon (Decimal)","DiscountFactor","PVCF","Index","FixingDays","Spread (Bps)"],cash),
        "DiscountFactors_SOFR":_csv(["Date","DiscountFactor"],daily),
        "Holidays":_csv(["Calendar","Date"],[["ERIS","12/25/2026"],["SIFMA","12/25/2026"]]),
    }
    normalized=rates_data.normalize_eris(raw,EVALUATION.isoformat(),fetched_at=RECEIPT)
    normalized["simulated"]=True
    normalized["warnings"].append("Explicit synthetic test fixture, not observed market data.")
    return normalized


def dated_trade(instant=RECEIPT):
    terms={"start":"2026-12-08","end":"2027-01-08","frequency_months":12,"payment_lag":2,"day_count":"ACT/360"}
    return {"valuation_time":instant,"valuation_date":"2026-12-06","notional":1000,
            "legs":[{"kind":"fixed","direction":"pay","rate":.04,**terms},
                    {"kind":"overnight","direction":"receive","index":"USD-SOFR",**terms}]}


@unittest.skipUnless(native.available(),"Build the C++ rates engine")
class RatesServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.service=Service(self.tmp.name)
        self.market=self.service.store.save_dataset(market_fixture(),"Synthetic Eris-shaped curve fixture")
        self.curve=None

    def fit(self,params=None):
        self.curve=self.service.run({"method":"multicurve_bootstrap","dataset_id":self.market["id"],"params":params or {}})
        return self.curve

    def value(self,parent=None,trade=None):
        return self.service.run({"method":"multicurve_swap","rate_curve_fit_id":(parent or self.curve or self.fit())["id"],
                                 "dated_trade":trade or dated_trade(),"params":{"risk_bump":.0001}})

    def test_complete_csv_to_dated_native_bootstrap_rolls_explicitly_and_replays(self):
        receipt=self.fit();result=receipt["result"];binding=receipt["data_binding"]
        self.assertTrue(result["accepted"])
        self.assertEqual(binding["source_evaluation_date"],"2026-12-04")
        self.assertEqual(binding["valuation_date"],"2026-12-06")
        self.assertEqual(binding["valuation_time"],RECEIPT)
        self.assertEqual(binding["curve_epoch_policy"],"frozen_vendor_curve_rolled_to_valuation_date")
        self.assertEqual(receipt["params"]["discount_quotes"][0]["kind"],"zero")
        self.assertEqual(receipt["params"]["discount_quotes"][0]["id"],"ERIS_DF_IMPLIED_SHORT_ANCHOR")
        self.assertEqual(len(result["quote_repricing"]),4)
        for time,df in zip(result["discount_curve"]["times"],result["discount_curve"]["discount_factors"]):
            self.assertAlmostEqual(df,math.exp(-.04*time),places=9)
        self.assertLessEqual(result["max_quote_residual"],1e-9)
        self.assertEqual(binding["datasets"][0]["raw_hash"],self.market["raw_hash"])
        self.assertEqual({d["module"] for d in binding["dependencies"]},{"rate_instruments.py","rate_conventions.py","instruments.py","rates_data.py","international_rates_data.py","curve_market_data.py","saron_data.py","saron_corrections.py","atlantis_curve_data.py","windows_http.py","rates_workflow.py"})
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])

    def test_curve_source_and_parent_trade_availability_do_not_backdate(self):
        for selection in ({"valuation_time":"2026-12-06T17:59:59Z"},{"valuation_time":"2026-12-09T18:00:00Z"},{"max_years":0}):
            with self.subTest(selection=selection),self.assertRaises(ValueError):
                self.service.run({"method":"multicurve_bootstrap","dataset_id":self.market["id"],"rate_selection":selection})
        parent=self.fit()
        for change in ({"valuation_time":"2026-12-06T17:59:59Z"},{"valuation_date":"2026-12-07"}):
            with self.subTest(change=change),self.assertRaises(ValueError):self.value(parent,{**dated_trade(),**change})
        with self.assertRaisesRegex(ValueError,"no explicit curves"):
            self.service.run({"method":"multicurve_swap","rate_curve_fit_id":parent["id"],"dated_trade":dated_trade(),"params":{"discount_curve":parent["result"]["discount_curve"]}})
        with self.assertRaisesRegex(ValueError,"generic as_of"):
            self.service.run({"method":"multicurve_bootstrap","dataset_id":self.market["id"],"as_of":RECEIPT})

    def test_accepted_bound_swap_matches_independent_flat_curve_pv_and_replays(self):
        child=self.value();binding=child["data_binding"]
        expected=1000*math.exp(-.04*37/365)*(math.expm1(.04*31/365)-.04*31/360)
        self.assertAlmostEqual(child["result"]["pv"],expected,places=6)
        self.assertEqual(binding["curve_fit"]["id"],self.curve["id"])
        self.assertEqual(binding["parent_curve_valuation_date"],"2026-12-06")
        self.assertIn("zero_curve_risk",child["result"])
        self.assertTrue(self.service.reproduce(child["id"])["matches"])

    def test_typed_partial_realized_fixing_dataset_and_future_projection_are_distinct(self):
        raw=json.dumps({"refRates":[{"type":"SOFR","effectiveDate":"2026-07-02","percentRate":5.}]})
        normalized=rates_data.normalize_nyfed(raw,"nyfed_sofr_fixings",fetched_at="2026-07-06T13:00:00Z",request={"url":"https://markets.newyorkfed.org/explicit-test-fixture"})
        source=self.service.store.save_dataset(normalized,"Synthetic normalized SOFR fixture")
        curve={"times":[.1,1],"discount_factors":[math.exp(-.04*.1),math.exp(-.04)]}
        terms={"start":"2026-07-02","end":"2026-07-08","frequency_months":12,"payment_lag":2}
        trade={"valuation_time":"2026-07-06T14:00:00Z","valuation_date":"2026-07-06","notional":1000,
               "legs":[{"kind":"fixed","direction":"pay","rate":.04,**terms},{"kind":"overnight","direction":"receive","index":"USD-SOFR",**terms}]}
        body={"method":"multicurve_swap","dated_trade":trade,"fixing_dataset_ids":[source["id"]],"params":{"discount_curve":curve,"projection_curves":{"USD-SOFR":curve},"include_observations":True}}
        receipt=self.service.run(body)
        observed=[r for r in receipt["data_binding"]["fixing_manifest"] if r["status"]=="observed"]
        self.assertEqual(len(observed),1)
        self.assertEqual(observed[0]["value"],.05)
        self.assertEqual(observed[0]["available_at"],"2026-07-06T13:00:00Z")
        expected=1000*math.exp(-.04*4/365)*((1+.05*4/360)*math.exp(.04*2/365)-1-.04*6/360)
        self.assertAlmostEqual(receipt["result"]["pv"],expected,places=7)
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        early=deepcopy(body);early["dated_trade"]["valuation_time"]="2026-07-06T12:00:00Z"
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):self.service.run(early)
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):self.service.run({**body,"fixing_dataset_ids":[]})
        wrong=self.service.store.save_dataset({**normalized,"source_id":"nyfed_sofr_index"},"Wrong typed source fixture")
        with self.assertRaisesRegex(ValueError,"Bound fixings require"):self.service.run({**body,"fixing_dataset_ids":[wrong["id"]]})

    def test_bound_quote_risk_cannot_backdate_source_knowledge_same_date(self):
        trade=dated_trade("2026-12-06T09:00:00Z")
        with self.assertRaisesRegex(ValueError,"received after"):
            self.service.run({"method":"multicurve_quote_risk","dataset_id":self.market["id"],"dated_trade":trade})
        with self.assertRaisesRegex(ValueError,"clocks conflict"):
            self.service.run({"method":"multicurve_quote_risk","dataset_id":self.market["id"],"dated_trade":dated_trade(),
                              "rate_selection":{"valuation_time":"2026-12-06T19:00:00Z"}})
        for selection in (False,[],0):
            with self.subTest(selection=selection),self.assertRaises(ValueError):
                self.service.run({"method":"multicurve_bootstrap","dataset_id":self.market["id"],"rate_selection":selection})

    def test_raw_and_dependency_tamper_fail_replay_without_recomputing(self):
        receipt=self.fit()
        raw=self.service.store.home/"blobs"/(self.market["raw_hash"]+".json")
        original=raw.read_bytes();raw.write_text('{"tampered":true}',encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"integrity"):self.service.reproduce(receipt["id"])
        raw.write_bytes(original)
        dependency=receipt["data_binding"]["dependencies"][0]
        archived=self.service.store.home/"engines"/(dependency["sha256"]+".py")
        archived.write_text("# tampered archived date dependency\n",encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"dependency integrity"):self.service.reproduce(receipt["id"])

    def test_child_detects_self_consistently_rehashed_parent_change(self):
        child=self.value();parent=self.service.store.experiment(self.curve["id"])
        parent["result"]["discount_curve"]["discount_factors"][0]*=.99
        parent["receipt_hash"]=digest({k:v for k,v in parent.items() if k!="receipt_hash"})
        with self.service.store.connect() as db:db.execute("UPDATE experiments SET receipt=? WHERE id=?",(json.dumps(parent),parent["id"]))
        with self.assertRaisesRegex(RuntimeError,"Parent curve receipt identity"):self.service.reproduce(child["id"])

    def test_changed_loaded_convention_identity_blocks_new_dated_runs(self):
        with patch.object(rate_instruments,"_SOURCE_HASH","0"*64):
            with self.assertRaisesRegex(RuntimeError,"changed after startup"):self.fit()

    def test_failed_bootstrap_is_retained_blocks_binding_and_stops_pipeline(self):
        nonflat=self.service.store.save_dataset(market_fixture(curvature=.01),"Synthetic nonflat limited-iteration fixture")
        report=self.service.pipeline({"name":"Rates rejection must stop downstream","steps":[
            {"id":"curve","method":"multicurve_bootstrap","dataset_id":nonflat["id"],"params":{"max_iterations":20,"repricing_tolerance":1e-12}},
            {"id":"must_not_run","method":"pricing","params":{"spot":100,"strike":100,"rate":.04,"volatility":.2,"maturity":1}}]})
        self.assertEqual(report["status"],"failed")
        self.assertEqual(len(report["steps"]),1)
        failed=self.service.store.experiment(report["steps"][0]["experiment_id"])
        self.assertFalse(failed["result"]["accepted"])
        with self.assertRaisesRegex(ValueError,"accepted curve calibration"):self.value(failed)

    def test_local_sdk_and_cli_retain_dated_source_parent_and_fixing_kwargs(self):
        client=LocalClient(self.tmp.name)
        parent=client.run("multicurve_bootstrap",dataset_id=self.market["id"],rate_selection={"max_years":1})
        child=client.run("multicurve_swap",dated_trade=dated_trade(),rate_curve_fit_id=parent["id"],fixing_dataset_ids=[],params={"risk_bump":.0001})
        self.assertEqual(child["data_binding"]["curve_fit"]["id"],parent["id"])
        trade_file=Path(self.tmp.name)/"dated-trade.json";trade_file.write_text(json.dumps(dated_trade()),encoding="utf-8")
        out=io.StringIO()
        with redirect_stdout(out):
            status=cli.main(["--home",self.tmp.name,"run","multicurve_swap","--dated-trade",str(trade_file),"--rate-curve-fit",parent["id"],"--fixing-datasets","","--rate-selection","{}"])
        self.assertEqual(status,0)
        cli_receipt=json.loads(out.getvalue())
        self.assertEqual(cli_receipt["data_binding"]["curve_fit"]["id"],parent["id"])
        self.assertTrue(client.reproduce(cli_receipt["id"])["matches"])

    @unittest.skipUnless(os.name=="nt","HTTP authentication vault uses Windows DPAPI")
    def test_authenticated_http_sdk_runs_actual_bound_curve_and_dated_trade(self):
        server,_=make_server(port=0,home=self.tmp.name)
        thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True);thread.start()
        def cleanup():server.shutdown();server.server_close();thread.join(2)
        self.addCleanup(cleanup)
        client=APIClient(f"http://127.0.0.1:{server.server_port}",api_token(self.service.store))
        parent=client.run("multicurve_bootstrap",dataset_id=self.market["id"],rate_selection={"max_years":1})
        self.assertTrue(parent["result"]["accepted"])
        child=client.run("multicurve_swap",dated_trade=dated_trade(),rate_curve_fit_id=parent["id"],fixing_dataset_ids=[])
        self.assertEqual(child["data_binding"]["curve_fit"]["id"],parent["id"])
        self.assertTrue(client.request("/api/research/reproduce",{"id":child["id"]})["matches"])


if __name__=="__main__":unittest.main()
