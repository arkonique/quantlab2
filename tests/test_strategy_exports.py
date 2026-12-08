"""Declarative exports: native parity, provenance, and GET-only boundaries."""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quantlab import native
from quantlab.service import Service
from quantlab.store import canonical, digest
from quantlab.strategy_exports import capabilities, export_strategy


SECRET="SYNTHETIC-STRATEGY-EXPORT-PRIVATE-DO-NOT-EMBED"
SPEC={"schema":"quantlab2.sma.v1","fast":1,"slow":2,"commission_bps":20,
      "slippage_bps":10,"initial_cash":100,"periods_per_year":252,"confidence":.95}
PRICES=[100,110,120,130,140,100,90,110,120]


def artifact(target="ibkr",spec=None):
    return export_strategy(None,{"target":target,"spec":SPEC if spec is None else spec})


def load_script(result):
    scope={"__name__":"exported_signal_test"}
    exec(compile(result["content"],result["filename"],"exec"),scope)
    return scope


class StrategySpecTests(unittest.TestCase):
    def test_checked_in_example_artifact_bytes_match_their_manifests(self):
        folder=Path(__file__).resolve().parents[1]/"examples/exports"
        for item in json.loads((folder/"export-manifests.json").read_text(encoding="utf-8")):
            self.assertEqual(hashlib.sha256((folder/item["filename"]).read_bytes()).hexdigest(),
                             item["manifest"]["content_sha256"])

    def test_capability_matrix_and_all_artifacts_are_hashed_and_explicit_about_scope(self):
        matrix=capabilities()
        self.assertEqual(matrix["supported_methods"],["backtest"])
        self.assertFalse(matrix["live_orders"])
        self.assertEqual({target["id"] for target in matrix["targets"]},{"tradingview","ibkr","questrade"})
        for target in ("tradingview","ibkr","questrade"):
            result=artifact(target)
            self.assertEqual(result["manifest"]["content_sha256"],hashlib.sha256(result["content"].encode()).hexdigest())
            unsigned={key:value for key,value in result["manifest"].items() if key!="manifest_sha256"}
            self.assertEqual(result["manifest"]["manifest_sha256"],digest(unsigned))
            self.assertEqual(result["manifest_json"].encode("utf-8"),canonical(result["manifest"]))
            self.assertEqual(json.loads(result["manifest_json"]),result["manifest"])
            default_float=artifact(target,{"schema":"quantlab2.sma.v1"})
            self.assertIn('"commission_bps":1.0',default_float["manifest_json"])
            self.assertEqual(default_float["manifest_json"].encode(),canonical(default_float["manifest"]))
            self.assertTrue(result["metadata"]["supported"])
            self.assertFalse(result["metadata"]["live_orders"])
            self.assertFalse(result["metadata"]["credentials_embedded"])
            self.assertTrue(result["metadata"]["limitations"])
            self.assertNotIn(str(Path.cwd()),result["content"])
        self.assertIn("Canadian",json.dumps(artifact("ibkr")["metadata"]))
        self.assertIn("retail",json.dumps(artifact("questrade")["metadata"]))
        self.assertIn("not been compiled",json.dumps(artifact("tradingview")["metadata"]))

    def test_strict_schema_rejects_hypothesis_text_unknown_fields_and_code_injection(self):
        for target in (None,True,"python","../escape",SECRET):
            with self.assertRaises(ValueError):export_strategy(None,{"target":target,"spec":SPEC})
        for changed in ({"schema":"arbitrary"},{"rule":SECRET},{"symbol":"A\nprint('injected')"},
                        {"symbol":"https://private.invalid/"},{"fast":True},{"slow":2.0},
                        {"fast":2},{"slow":100001},{"commission_bps":-1},{"slippage_bps":float("nan")},
                        {"commission_bps":9000,"slippage_bps":1000},{"initial_cash":0},
                        {"periods_per_year":0},{"confidence":1},{"confidence":False},{"initial_cash":10**1000}):
            with self.subTest(changed=str(changed)[:120]),self.assertRaises(ValueError) as caught:
                artifact(spec=SPEC|changed)
            self.assertNotIn(SECRET,str(caught.exception))
        for body in ({"target":"ibkr","spec":SPEC,"receipt_id":"id"},{"target":"ibkr"},
                     {"target":"ibkr","spec":SPEC,"api_key":SECRET},{"target":"ibkr","hypothesis":SECRET}):
            with self.assertRaises(ValueError):export_strategy(None,body)

    def test_defaults_match_native_rule_and_safe_symbol_is_a_literal_only(self):
        result=artifact(spec={"schema":"quantlab2.sma.v1","symbol":"TSX:RY"})
        scope=load_script(result)
        self.assertEqual((scope["SPEC"]["fast"],scope["SPEC"]["slow"]),(5,20))
        self.assertEqual((scope["SPEC"]["commission_bps"],scope["SPEC"]["slippage_bps"]),(1,1))
        self.assertEqual(scope["SPEC"]["symbol"],"TSX:RY")

    def test_standalone_evaluator_validation_and_future_prefix_causality(self):
        scope=load_script(artifact())
        evaluate=scope["evaluate"]
        for bad in ([1,2], [1,True,3], [1,0,3], [1,float("inf"),3], [1,10**1000,3], "1,2,3"):
            with self.assertRaises(ValueError):evaluate(bad)
        initial=evaluate(PRICES)
        changed=evaluate(PRICES[:-2]+[1,10000])
        self.assertEqual(initial["positions"][:-2],changed["positions"][:-2])
        self.assertEqual(initial["equity_curve"][:-2],changed["equity_curve"][:-2])
        self.assertEqual(initial["trades"][0]["signal_index"],1)
        self.assertEqual(initial["trades"][0]["index"],2)
        self.assertEqual(initial["equity_curve"][:2],[100,100])

    def test_csv_completed_close_cutoff_and_timestamp_order_are_explicit(self):
        scope=load_script(artifact())
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/"bars.csv"
            path.write_text("event_time,close\n2020-01-01T00:00:00Z,100\n2020-01-02T00:00:00Z,110\n2020-01-03T00:00:00Z,120\n")
            rows=scope["read_csv"](path)
            self.assertEqual(scope["closed_prices"](rows,"2020-01-02T00:00:00Z"),[100,110])
            with self.assertRaises(ValueError):scope["closed_prices"](list(reversed(rows)))
            with self.assertRaises(ValueError):scope["closed_prices"]([rows[0],rows[0]])
            with self.assertRaises(ValueError):scope["instant"]("2020-01-01")
            with self.assertRaises(ValueError):scope["closed_prices"]([{"event_time":"2999-01-01T00:00:00Z","close":100}])
            path.write_text("event_time,close,token\n2020-01-01T00:00:00Z,100,"+SECRET)
            with self.assertRaises(ValueError):scope["read_csv"](path)

    def test_standalone_fresh_process_selftest_and_csv_modes_need_no_platform_or_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            csv=root/"bars.csv"
            csv.write_text("event_time,close\n"+"\n".join(f"2020-01-{i+1:02}T00:00:00Z,{price}" for i,price in enumerate(PRICES)))
            for target in ("ibkr","questrade"):
                result=artifact(target);path=root/result["filename"];path.write_text(result["content"],encoding="utf-8")
                for options in (("--self-test",),("--csv",str(csv))):
                    child=subprocess.run([sys.executable,"-I",str(path),*options],cwd=root,capture_output=True,text=True,timeout=20)
                    self.assertEqual(child.returncode,0,child.stderr)
                    output=json.loads(child.stdout)
                    self.assertFalse(output["live_orders"])
                    if options[0]=="--self-test":self.assertEqual(output["network_requests"],0)
                    else:self.assertEqual(output["positions"],load_script(result)["evaluate"](PRICES)["positions"])
                child=subprocess.run([sys.executable,"-I",str(path),"--unknown",SECRET],cwd=root,capture_output=True,text=True,timeout=20)
                self.assertNotEqual(child.returncode,0)
                self.assertNotIn(SECRET,child.stdout+child.stderr)

    def test_script_error_path_never_echoes_broker_body_token_or_filename(self):
        scope=load_script(artifact("questrade"));out=io.StringIO()
        with patch.dict(scope["os"].environ,{"QUESTRADE_ACCESS_TOKEN":SECRET,"QUESTRADE_API_SERVER":"https://evil.invalid/"}),redirect_stdout(out):
            code=scope["main"](["--questrade","--symbol-id","123"])
        self.assertEqual(code,1)
        self.assertNotIn(SECRET,out.getvalue())
        self.assertIn("failed",json.loads(out.getvalue())["error"])

    def test_questrade_transport_allows_only_official_https_get_and_drops_unfinished_bars(self):
        scope=load_script(artifact("questrade"))
        args=SimpleNamespace(symbol_id=123,start="2020-01-01T00:00:00Z",end="2020-01-05T00:00:00Z",
                             completed_through="2020-01-03T00:00:00Z",interval="OneDay")
        class Response:
            status=200
            def read(self,limit):return json.dumps({"candles":[{"end":f"2020-01-0{i}T00:00:00Z","close":100+i} for i in (2,3,4)]}).encode()
        with patch.dict(scope["os"].environ,{"QUESTRADE_ACCESS_TOKEN":SECRET,"QUESTRADE_API_SERVER":"https://api01.iq.questrade.com/"}), \
             patch.object(scope["http"].client,"HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value=Response()
            rows=scope["broker_rows"](args)
            self.assertEqual(len(rows),2)
            command=connection.return_value.request.call_args
            self.assertEqual(command.args[0],"GET")
            self.assertTrue(command.args[1].startswith("/v1/markets/candles/123?"))
            self.assertEqual(command.kwargs["headers"]["Authorization"],"Bearer "+SECRET)
            self.assertNotIn("orders",command.args[1])
        for server in ("http://api01.iq.questrade.com","https://api01.iq.questrade.com.evil.invalid",
                       "https://api01.iq.questrade.com/private","https://user:pass@api01.iq.questrade.com",
                       "https://127.0.0.1", "https://api01.iq.questrade.com/?token="+SECRET):
            with patch.dict(scope["os"].environ,{"QUESTRADE_ACCESS_TOKEN":SECRET,"QUESTRADE_API_SERVER":server}), \
                 patch.object(scope["http"].client,"HTTPSConnection") as connection,self.assertRaises(ValueError):
                scope["broker_rows"](args)
            connection.assert_not_called()

    def test_ibkr_pin_mismatch_sends_no_http_and_success_uses_numeric_loopback_get(self):
        scope=load_script(artifact("ibkr"));certificate=b"synthetic gateway certificate";fingerprint=hashlib.sha256(certificate).hexdigest()
        args=SimpleNamespace(port=5000,conid=123,period="1m",bar="1d",completed_through="2020-01-03T00:00:00Z")
        with patch.dict(scope["os"].environ,{"IBKR_TLS_SHA256":"0"*64}), \
             patch("socket.create_connection") as socket,patch.object(scope["ssl"],"SSLContext") as context, \
             patch.object(scope["http"].client.HTTPSConnection,"request") as request:
            context.return_value.wrap_socket.return_value.getpeercert.return_value=certificate
            with self.assertRaisesRegex(ValueError,"pin changed"):scope["broker_rows"](args)
            request.assert_not_called()
            self.assertEqual(socket.call_args.args[0],("127.0.0.1",5000))
        class Response:
            status=200
            def read(self,limit):return b'{"data":[{"t":1577836800000,"c":100}]}'
        with patch.dict(scope["os"].environ,{"IBKR_TLS_SHA256":fingerprint}),patch("socket.create_connection"), \
             patch.object(scope["ssl"],"SSLContext") as context, \
             patch.object(scope["http"].client.HTTPSConnection,"request") as request, \
             patch.object(scope["http"].client.HTTPSConnection,"getresponse",return_value=Response()):
            context.return_value.wrap_socket.return_value.getpeercert.return_value=certificate
            self.assertEqual(scope["broker_rows"](args)[0]["close"],100)
            self.assertEqual(request.call_args.args[0],"GET")
            self.assertTrue(request.call_args.args[1].startswith("/v1/api/iserver/marketdata/history?"))
            self.assertNotIn("orders",request.call_args.args[1])

    def test_pine_source_expresses_prior_close_execution_and_auditable_reference_costs(self):
        source=artifact("tradingview")["content"]
        self.assertTrue(source.startswith("//@version=6\n"))
        self.assertIn("process_orders_on_close=true",source)
        self.assertIn("calc_on_every_tick=false",source)
        self.assertIn("array.get(window, (count - QL_FAST) % QL_SLOW)",source)
        self.assertLess(source.index("heldWeight := pendingWeight"),source.index("pendingWeight := count"))
        self.assertIn("referenceEquity -= referenceEquity * QL_COST * turnover",source)
        self.assertIn("slippage=0",source)
        self.assertIn("not",source)
        self.assertNotIn("request.security",source)


@unittest.skipUnless(native.available(),"Build the C++ engine")
class StrategyNativeParityTests(unittest.TestCase):
    def test_generated_python_matches_native_positions_equity_turnover_costs_and_trades(self):
        rng=random.Random(8675309)
        fixtures=[([100]*12,1,2,0,0),([100,110,120,130,260,130,140],1,2,10,5),
                  ([9,8,7,6,5,4,3,2],2,5,20,10),([1,2,1,2,1,2,1,2,1],1,2,9000,0)]
        for _ in range(18):
            prices=[100.]
            for _ in range(45):prices.append(prices[-1]*math.exp(rng.uniform(-.12,.12)))
            fast=rng.randint(1,5);slow=rng.randint(fast+1,10)
            fixtures.append((prices,fast,slow,rng.randrange(0,40),rng.randrange(0,30)))
        for prices,fast,slow,commission,slippage in fixtures:
            spec=SPEC|{"fast":fast,"slow":slow,"commission_bps":commission,"slippage_bps":slippage}
            expected=native.run("backtest",{"prices":prices,**{k:v for k,v in spec.items() if k!="schema"}})
            for target in ("ibkr","questrade"):
                with self.subTest(target=target,fast=fast,slow=slow,first=prices[0]):
                    result=load_script(artifact(target,spec))["evaluate"](prices)
                    self.assertEqual(result["positions"],expected["positions"])
                    for key in ("equity_curve","returns"):
                        for left,right in zip(result[key],expected[key]):self.assertAlmostEqual(left,right,places=11)
                    self.assertEqual(len(result["trades"]),len(expected["trades"]))
                    for left,right in zip(result["trades"],expected["trades"]):
                        for key in left:self.assertAlmostEqual(left[key],right[key],places=11)
                    self.assertAlmostEqual(result["total_cost"],expected["total_cost"],places=11)
                    self.assertAlmostEqual(result["final_equity"],expected["final_equity"],places=11)


@unittest.skipUnless(native.available(),"Build the C++ engine")
class StrategyReceiptTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix="quantlab-export-test-");self.addCleanup(temporary.cleanup)
        self.service=Service(temporary.name)
        self.receipt=self.service.run({"method":"backtest","params":{"prices":PRICES,**{k:v for k,v in SPEC.items() if k!="schema"}},
                                       "hypothesis":SECRET+" https://private.invalid/?token="+SECRET})

    def test_saved_receipt_exports_are_replayed_and_keep_only_hashes_of_private_notes(self):
        for target in ("tradingview","ibkr","questrade"):
            result=export_strategy(self.service.store,{"target":target,"receipt_id":self.receipt["id"]})
            self.assertEqual(result["manifest"]["origin"]["receipt_hash"],self.receipt["receipt_hash"])
            self.assertTrue(result["manifest"]["origin"]["native_receipt_verified"])
            self.assertNotIn(SECRET,json.dumps(result))
            self.assertNotIn("private.invalid",json.dumps(result))
            self.assertEqual(result["manifest"]["origin"]["prices_sha256"],digest(PRICES))

    def test_unsupported_method_is_refused_with_specific_capability_reason(self):
        receipt=self.service.run({"method":"pricing","params":{"spot":100,"strike":100,"rate":.03,"volatility":.2,"maturity":1}})
        with self.assertRaisesRegex(ValueError,"Only the implemented single-series"):
            export_strategy(self.service.store,{"target":"ibkr","receipt_id":receipt["id"]})

    def test_receipt_hash_input_contract_and_native_result_tampering_are_rejected(self):
        for changed in ({"input_hash":"0"*64},{"model_contract_hash":"0"*64},
                        {"result":{**self.receipt["result"],"final_equity":123456}}):
            forged=self.service.store.save_experiment({**self.receipt,**changed,"id":"modified_"+next(iter(changed))})
            with self.assertRaises(RuntimeError):export_strategy(self.service.store,{"target":"ibkr","receipt_id":forged["id"]})
        with self.service.store.connect() as db:
            altered={**self.receipt,"hypothesis":"changed without receipt seal"}
            db.execute("UPDATE experiments SET receipt=? WHERE id=?",(json.dumps(altered),self.receipt["id"]))
        with self.assertRaisesRegex(RuntimeError,"receipt integrity"):
            export_strategy(self.service.store,{"target":"ibkr","receipt_id":self.receipt["id"]})

    def test_bound_source_identity_is_retained_without_provider_request_or_url(self):
        rows=[{"symbol":"SYNTH","event_time":f"2020-01-{i+1:02}T00:00:00Z","close":price} for i,price in enumerate(PRICES)]
        dataset=self.service.import_records(rows,"Explicit synthetic export bars")
        receipt=self.service.run({"method":"backtest","dataset_id":dataset["id"],"params":{k:v for k,v in SPEC.items() if k!="schema"}})
        result=export_strategy(self.service.store,{"target":"questrade","receipt_id":receipt["id"]})
        self.assertEqual(result["manifest"]["origin"]["dataset_id"],dataset["id"])
        self.assertEqual(result["manifest"]["origin"]["dataset_records_sha256"],receipt["dataset_hash"])


if __name__=="__main__":unittest.main()
