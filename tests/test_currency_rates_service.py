"""Currency/epoch/source bindings through real native and public client paths.

All quote and rate values in this file are hypothetical fixtures.
"""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import unittest

from quantlab import cli,native,rate_conventions
from quantlab.sdk import APIClient,LocalClient
from quantlab.server import api_token,make_server
from quantlab.service import Service

INSTANT="2026-12-06T18:00:00Z"


def calibration(currency):
    index=rate_conventions.rate_profile(currency)["index"]
    return {"discount_quotes":[{"kind":"zero","id":"SYNTHETIC-"+str(t),"pillar_time":t,"end_time":t,"quote":.03,"available_time":0} for t in (.01,.25,1,2)],
            "discount_projection_indices":[index],"projection_groups":[]}


def trade(currency):
    terms={"start":"2026-12-08","end":"2027-12-08"}
    return {"currency":currency,"valuation_time":INSTANT,"notional":1000000,
            "legs":[{"kind":"fixed","rate":.03,**terms},{"kind":"overnight",**terms}]}


@unittest.skipUnless(native.available(),"Build the C++ engine")
class CurrencyRateServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.service=Service(self.tmp.name)

    def fit(self,currency="CAD",**changes):
        body={"method":"multicurve_bootstrap","params":calibration(currency),
              "rate_selection":{"currency":currency,"valuation_time":INSTANT},**changes}
        return self.service.run(body)

    def test_all_eight_currency_calibration_valuation_parent_risk_and_replay(self):
        for currency in rate_conventions.SUPPORTED_CURRENCIES:
            with self.subTest(currency=currency):
                parent=self.fit(currency)
                self.assertTrue(parent["result"]["accepted"])
                self.assertEqual(parent["data_binding"]["currency"],currency)
                self.assertIn("declared assertions",parent["data_binding"]["calibration_basis"])
                request={"method":"multicurve_swap","dated_trade":trade(currency),"rate_curve_fit_id":parent["id"]}
                valued=self.service.run(request)
                self.assertEqual(valued["data_binding"]["currency"],currency)
                self.assertEqual(valued["data_binding"]["parent_curve_currency"],currency)
                risk=self.service.run({**request,"method":"multicurve_quote_risk","params":{"bump":.0001}})
                self.assertTrue(risk["result"]["accepted"])
                self.assertEqual(len(risk["result"]["buckets"]),4)
                self.assertEqual(risk["data_binding"]["curve_fit"]["id"],parent["id"])
                for receipt in (parent,valued,risk):self.assertTrue(self.service.reproduce(receipt["id"])["matches"])

    def test_wrong_currency_indices_in_quotes_trade_and_projection_curves_reject(self):
        bad=calibration("USD")
        with self.assertRaisesRegex(ValueError,"currency"):
            self.fit("CAD",params=bad)
        parent=self.fit()
        with self.assertRaisesRegex(ValueError,"currencies differ"):
            self.service.run({"method":"multicurve_swap","dated_trade":trade("EUR"),"rate_curve_fit_id":parent["id"]})
        wrong=trade("CAD");wrong["legs"][1]["index"]="USD-SOFR"
        with self.assertRaisesRegex(ValueError,"currency"):
            self.service.run({"method":"multicurve_swap","dated_trade":wrong,"rate_curve_fit_id":parent["id"]})
        wrong=trade("CAD");wrong["legs"][1]["currency"]="USD"
        with self.assertRaisesRegex(ValueError,"trade level"):
            self.service.run({"method":"multicurve_swap","dated_trade":wrong,"rate_curve_fit_id":parent["id"]})
        curve={"times":[1,2],"discount_factors":[.97,.94]}
        with self.assertRaisesRegex(ValueError,"currency"):
            self.service.run({"method":"multicurve_swap","dated_trade":trade("CAD"),"params":{"discount_curve":curve,"projection_curves":{"USD-SOFR":"discount"}}})

    def test_explicit_quote_anchor_is_required_and_not_accepted_for_other_controls(self):
        for selection in ({"currency":"CAD"},{"valuation_time":INSTANT},{"currency":"XYZ","valuation_time":INSTANT},
                          {"currency":"CAD","valuation_time":INSTANT,"unknown":1}):
            with self.subTest(selection=selection),self.assertRaises(ValueError):self.fit(rate_selection=selection)
        with self.assertRaisesRegex(ValueError,"rate_selection"):
            self.service.run({"method":"multicurve_swap","dated_trade":trade("CAD"),"rate_selection":{"currency":"CAD"}})
        parent=self.fit()
        with self.assertRaisesRegex(ValueError,"rate_selection"):
            self.service.run({"method":"multicurve_quote_risk","dated_trade":trade("CAD"),"rate_curve_fit_id":parent["id"],"rate_selection":{"currency":"USD"}})
        with self.assertRaisesRegex(ValueError,"USD|currenc"):
            self.service.run({"method":"multicurve_quote_risk","dated_trade":trade("EUR"),"dataset_id":self._usd_bundle()})

    def _usd_bundle(self):
        from tests.test_rates_service import market_fixture
        return self.service.store.save_dataset(market_fixture(),"Synthetic USD fixture")["id"]

    def test_known_cad_corra_uses365_and_production_official_binding(self):
        currency="CAD";instant="2026-06-22T18:00:00Z"
        records=[{"record_type":"fixing","index":"CAD-CORRA","currency":"CAD","tenor":"ON","fixing_date":"2026-06-"+str(day),
                  "event_time":"2026-06-"+str(day),"value":.0275,"available_at":instant,"source_verified":True,
                  "source_id":"boc_corra","source_reference":"https://www.bankofcanada.ca/explicit-synthetic-test-fixture"} for day in (15,16,17,18)]
        saved=self.service.store.save_dataset({"source_id":"boc_corra","records":records,"raw":records,"fetched_at":instant,"simulated":True},"Synthetic CORRA fixture")
        dated={"currency":currency,"valuation_time":instant,"notional":1000,"legs":[{"kind":"overnight","start":"2026-06-15","end":"2026-06-19"}]}
        body={"method":"overnight_coupon","dated_trade":dated,"fixing_dataset_ids":[saved["id"]]}
        receipt=self.service.run(body)
        self.assertAlmostEqual(receipt["result"]["compound_factor"],math.prod(1+.0275/365 for _ in range(4)),places=14)
        self.assertEqual(receipt["result"]["known_fixing_count"],4)
        self.assertEqual(receipt["result"]["projected_observation_count"],0)
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        earlier=deepcopy(body);earlier["dated_trade"]["valuation_time"]="2026-06-22T17:00:00Z"
        with self.assertRaisesRegex(ValueError,"Missing verified fixing"):self.service.run(earlier)

    def test_unbound_quote_risk_retains_separate_declared_calibration_cutoff(self):
        selection={"currency":"CAD","valuation_time":INSTANT}
        dated=trade("CAD");dated["valuation_time"]="2026-12-06T19:00:00Z"
        receipt=self.service.run({"method":"multicurve_quote_risk","dated_trade":dated,"rate_selection":selection,"params":{"calibration":calibration("CAD")}})
        self.assertEqual(receipt["data_binding"]["supplied_calibration_anchor"]["valuation_time"],INSTANT)
        self.assertEqual(receipt["data_binding"]["valuation_time"],dated["valuation_time"])
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])

    def test_currency_profiles_are_instrument_cli_and_sdk_operations(self):
        result=self.service.instrument({"operation":"rate_profiles"})
        self.assertEqual({p["currency"] for p in result["result"]},set(rate_conventions.SUPPORTED_CURRENCIES))
        self.assertEqual(result["currency_profiles_sha256"],rate_conventions._SOURCE_HASH)
        profile=LocalClient(home=self.tmp.name).instrument("rate_profile",currency="CAD")
        self.assertEqual(profile["result"]["index"],"CAD-CORRA")
        out=io.StringIO()
        with redirect_stdout(out):cli.main(["--home",self.tmp.name,"instrument","rate_profile","--params",'{"currency":"EUR"}'])
        self.assertEqual(json.loads(out.getvalue())["result"]["currency"],"EUR")

    def test_currency_profile_artifact_is_required_for_replay(self):
        receipt=self.fit()
        dep=next(x for x in receipt["data_binding"]["dependencies"] if x["module"]=="rate_conventions.py")
        archived=self.service.store.home/"engines"/(dep["sha256"]+".py")
        archived.write_text("# synthetic corrupted archived currency profile\n",encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError,"dependency integrity"):self.service.reproduce(receipt["id"])

    @unittest.skipUnless(os.name=="nt","HTTP credential vault uses Windows DPAPI")
    def test_authenticated_http_supports_cad_quotes_valuation_and_parent_refits(self):
        server,_=make_server(port=0,home=self.tmp.name)
        worker=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True);worker.start()
        def cleanup():server.shutdown();server.server_close();worker.join(2)
        self.addCleanup(cleanup)
        client=APIClient(f"http://127.0.0.1:{server.server_port}",api_token(self.service.store))
        profiles=client.request("/api/instruments",{"operation":"rate_profiles"})
        self.assertEqual(len(profiles["result"]),8)
        parent=client.run("multicurve_bootstrap",params=calibration("CAD"),rate_selection={"currency":"CAD","valuation_time":INSTANT})
        price=client.run("multicurve_swap",dated_trade=trade("CAD"),rate_curve_fit_id=parent["id"])
        risk=client.run("multicurve_quote_risk",dated_trade=trade("CAD"),rate_curve_fit_id=parent["id"],params={"bump":.0001})
        self.assertEqual(price["data_binding"]["currency"],"CAD")
        self.assertTrue(risk["result"]["accepted"])
        self.assertTrue(client.request("/api/research/reproduce",{"id":risk["id"]})["matches"])

    def test_pipeline_keeps_currency_anchor_parent_and_risk_lineage(self):
        workflow=self.service.pipeline({"name":"Hypothetical CAD pipeline","steps":[
            {"id":"curve","method":"multicurve_bootstrap","params":calibration("CAD"),"rate_selection":{"currency":"CAD","valuation_time":INSTANT}},
            {"id":"price","method":"multicurve_swap","dated_trade":trade("CAD"),"rate_curve_fit_id":{"$ref":"curve.id"}},
            {"id":"quote_risk","method":"multicurve_quote_risk","dated_trade":trade("CAD"),"rate_curve_fit_id":{"$ref":"curve.id"},"params":{"bump":.0001}}
        ]})
        self.assertEqual(workflow["status"],"completed")
        self.assertEqual(len(workflow["steps"]),3)
        for step in workflow["steps"]:self.assertTrue(self.service.reproduce(step["experiment_id"])["matches"])


if __name__=="__main__":unittest.main()
