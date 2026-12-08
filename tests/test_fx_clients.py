"""Source-bound currency workflows through trusted SDK, authenticated API and CLI.

All data is an explicitly synthetic BoC-shaped fixture in isolated local stores.
These tests exercise actual native valuation and archive replay, without network.
"""
from contextlib import redirect_stdout,redirect_stderr
from datetime import datetime,timedelta,timezone
import io,json,tempfile,threading,unittest,urllib.request,urllib.error,zipfile
from pathlib import Path
from quantlab import cli,native
from quantlab.sdk import LocalClient,APIClient
from quantlab.server import make_server,api_token
from quantlab.service import Service
from quantlab.jobs import Jobs


@unittest.skipUnless(native.available(),"Build the native core")
class FxClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name);self.client=LocalClient(self.home);self.s=self.client.service
        self.time=datetime.now(timezone.utc)-timedelta(days=1)
        self.accounts=[]
        for currency,cash in (("CAD",1000),("USD",100)):
            receipt=self.client.paper("create",request_id="OPEN_"+currency,name="Synthetic FX client "+currency,
                base_currency=currency,initial_cash=cash,as_of=self.time.isoformat())
            self.accounts.append(receipt["account_id"])
        series="FXUSDCAD";day=self.time.date().isoformat();rate=1.4
        raw={"terms":{"url":"https://www.bankofcanada.ca/terms/"},"seriesDetail":{series:{"label":"USD/CAD",
            "description":"Daily average exchange rate of the US dollar in Canadian dollars.","dimension":{"key":"d","name":"Date"},
            "dateFormat":"daily","metadata":{"unit":"Canadian dollars per US dollar","frequency":"Business daily"}}},
            "observations":[{"d":day,series:{"v":str(rate)}}]}
        row={"event_time":day,"available_at":None,"series":series,"value":rate}
        data=self.s.store.save_dataset({"source_id":"bank_of_canada","raw":raw,"records":[row],
            "fetched_at":(self.time+timedelta(minutes=1)).isoformat(),"request":{"url":"https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json","params":{"recent":1},"method":"GET","body":None},
            "provenance":{"explicit_synthetic_test_fixture":True}},"Synthetic client FX fixture")
        self.selection={"account_ids":self.accounts,"dataset_ids":[data["id"]],"reporting_currency":"CAD",
            "as_of":datetime.now(timezone.utc).isoformat(),"scenarios":[{"id":"USD_down_10pct_hypothetical","shocks":{"USD":-.1}}]}

    def command(self,*args):
        stdout,stderr=io.StringIO(),io.StringIO()
        with redirect_stdout(stdout),redirect_stderr(stderr):code=cli.main(["--home",str(self.home),*args])
        self.assertEqual(code,0,stderr.getvalue());return json.loads(stdout.getvalue())

    def test_sdk_consolidation_stress_and_restart_preserve_paper_books(self):
        before=[self.client.paper_account(i)["state"] for i in self.accounts]
        run=self.client.fx("run",method="currency_consolidation",**self.selection)
        self.assertAlmostEqual(run["result"]["equity"],1140)
        self.assertAlmostEqual(run["result"]["scenarios"][0]["pnl"],-14)
        self.assertTrue(LocalClient(self.home).fx("replay",id=run["id"])["matches"])
        self.assertEqual([self.client.paper_account(i)["state"] for i in self.accounts],before)
        copied=json.loads(json.dumps(run));copied["data_binding"]["method"]="fx_attribution"
        for key in ("id","created_at","receipt_hash"):copied.pop(key,None)
        mismatched=self.s.store.save_experiment(copied)
        with self.assertRaisesRegex(RuntimeError,"source binding"):self.client.fx("replay",id=mismatched["id"])

    def test_authenticated_http_and_generic_bound_model_api(self):
        server,url=make_server(0,self.home);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(thread.join,3);self.addCleanup(server.shutdown)
        base="http://127.0.0.1:"+str(server.server_port);client=APIClient(base,api_token(self.s.store))
        self.assertIn("currencies",client.fx())
        run=client.run("currency_consolidation",fx_selection=self.selection)
        self.assertAlmostEqual(run["result"]["equity"],1140)
        self.assertTrue(client.fx("replay",id=run["id"])["matches"])
        with self.assertRaises(urllib.error.HTTPError) as unauthorized:urllib.request.urlopen(base+"/api/fx")
        self.assertEqual(unauthorized.exception.code,401);unauthorized.exception.close()
        bad=urllib.request.Request(base+"/api/fx",data=b'{"action":"run"}',headers={"Origin":"https://foreign.example","Content-Type":"application/json"})
        with self.assertRaises(urllib.error.HTTPError) as origin:urllib.request.urlopen(bad)
        self.assertEqual(origin.exception.code,403);origin.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as invalid:client.run("currency_consolidation",params={"fx_rates":{"CAD":1,"USD":99}},fx_selection=self.selection)
        invalid.exception.close()

    def test_terminal_and_durable_fx_job_replay(self):
        body={"action":"run","method":"currency_consolidation",**self.selection}
        path=self.home/"synthetic-currency-request.json";path.write_text(json.dumps(body),encoding="utf-8")
        run=self.command("fx","--file",str(path));self.assertAlmostEqual(run["result"]["equity"],1140)
        self.assertTrue(self.command("fx-replay",run["id"])["matches"])
        queue=Jobs(self.s.store);job=queue.enqueue({"action":"fx","payload":body})
        worked=queue.run_next(self.s);self.assertEqual(worked["id"],job["id"]);self.assertEqual(worked["state"],"succeeded")
        self.assertAlmostEqual(worked["result"]["result"]["equity"],1140)
        self.assertTrue(self.command("fx-replay",worked["result"]["id"])["matches"])

    def test_backup_restore_retains_fx_inputs_and_paper_receipts(self):
        run=self.client.fx("run",method="currency_consolidation",**self.selection)
        target=self.home/"private-backup.zip";self.command("backup",str(target))
        restored=self.home/"restored";restored.mkdir()
        with zipfile.ZipFile(target) as archive:archive.extractall(restored)
        client=LocalClient(restored)
        self.assertTrue(client.fx("replay",id=run["id"])["matches"])
        self.assertTrue(all(client.paper_replay(account_id=i)["matches"] for i in self.accounts))


if __name__=="__main__":unittest.main()
