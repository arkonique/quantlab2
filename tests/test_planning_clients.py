"""Actual native planning through SDK, authenticated HTTP, jobs and recovery.

Books, quotes and forecasts are explicitly hypothetical isolated test fixtures.
No provider request or brokerage action is part of these tests.
"""
from contextlib import redirect_stdout,redirect_stderr
from datetime import datetime,timedelta,timezone
from pathlib import Path
import io,json,tempfile,threading,unittest,urllib.request,urllib.error,zipfile
from quantlab import cli,native
from quantlab.sdk import LocalClient,APIClient
from quantlab.server import make_server,api_token
from quantlab.jobs import Jobs


@unittest.skipUnless(native.available(),"Build the native engine")
class PlanningClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name);self.client=LocalClient(self.home);self.s=self.client.service
        self.start=datetime.now(timezone.utc)-timedelta(hours=1)
        opened=self.client.paper("create",name="Explicit synthetic planner client",base_currency="CAD",
            initial_cash=10000,as_of=self.start.isoformat(),request_id="OPEN")
        self.account=opened["account_id"];now=datetime.now(timezone.utc)
        periods=[]
        for i in range(2):
            periods.append({"date":(now.date()+timedelta(days=7*i)).isoformat(),"expected_returns":[.03],
                "covariance":[[.04]],"cash_return":0,"cash_flow":0 if i==0 else 1000,"cash_floor":100,
                "lower_bounds":[0],"upper_bounds":[.75],"turnover_limit":1.5})
        self.selection={"account_id":self.account,"expected_revision":0,"as_of":now.isoformat(),
            "forecast_as_of":now.isoformat(),"asset_ids":["SYNTH"],"periods":periods,
            "terminal_date":(now.date()+timedelta(days=14)).isoformat(),"risk_aversion":5,
            "commission_bps":1,"slippage_bps":2,"quotes":[{"instrument_id":"SYNTH","symbol":"SYNTH",
                "currency":"CAD","price":100,"event_time":self.start.isoformat(),"available_at":self.start.isoformat(),
                "manual":True,"price_basis":"raw","source_reference":"Explicit synthetic planning client quote"}]}

    def mutation(self,action,**controls):
        return {"action":action,"account_id":self.account,"expected_revision":0,"request_id":action.upper(),
            "as_of":datetime.now(timezone.utc).isoformat(),**controls}

    def command(self,*args):
        out,err=io.StringIO(),io.StringIO()
        with redirect_stdout(out),redirect_stderr(err):code=cli.main(["--home",str(self.home),*args])
        self.assertEqual(code,0,err.getvalue());return json.loads(out.getvalue())

    def test_sdk_only_frozen_first_step_executes_and_retries_are_idempotent(self):
        plan=self.client.planning("run",**self.selection)
        self.assertTrue(plan["result"]["accepted"])
        self.assertEqual(self.client.paper_account(self.account)["revision"],0)
        preview_body=self.mutation("preview",plan_id=plan["id"])
        preview=self.s.planning(preview_body)
        self.assertEqual(self.s.planning(preview_body)["id"],preview["id"])
        commit_body=self.mutation("commit",preview_id=preview["id"])
        committed=self.s.planning(commit_body)
        self.assertEqual(self.s.planning(commit_body)["id"],committed["id"])
        self.assertEqual(self.s.planning(preview_body)["id"],preview["id"])
        detail=self.client.paper_account(self.account)
        self.assertEqual(detail["revision"],1);self.assertEqual(detail["state"]["external_flows"],0)
        self.assertLessEqual(detail["state"]["equity"],10000)
        self.assertGreaterEqual(detail["state"]["cash"],0)
        self.assertTrue(self.client.planning("replay",id=plan["id"])["matches"])
        self.assertTrue(self.client.paper_replay(account_id=self.account)["matches"])
        self.assertFalse(Jobs(self.s.store).list())

    def test_http_auth_source_bound_run_and_invalid_parameter_overlay(self):
        server,url=make_server(0,self.home);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(thread.join,3);self.addCleanup(server.shutdown)
        base="http://127.0.0.1:"+str(server.server_port);client=APIClient(base,api_token(self.s.store))
        self.assertIsInstance(client.planning(),dict)
        plan=client.run("multi_period_portfolio",planning_selection=self.selection)
        self.assertTrue(plan["result"]["accepted"])
        self.assertTrue(client.planning("replay",id=plan["id"])["matches"])
        with self.assertRaises(urllib.error.HTTPError) as unauth:urllib.request.urlopen(base+"/api/planning")
        self.assertEqual(unauth.exception.code,401);unauth.exception.close()
        request=urllib.request.Request(base+"/api/planning",data=b'{"action":"run"}',headers={"Origin":"https://foreign.example","Content-Type":"application/json"})
        with self.assertRaises(urllib.error.HTTPError) as origin:urllib.request.urlopen(request)
        self.assertEqual(origin.exception.code,403);origin.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as override:client.run("multi_period_portfolio",params={"cash":1e9},planning_selection=self.selection)
        override.exception.close()

    def test_terminal_durable_plan_and_first_step_review(self):
        spec={"action":"run",**self.selection};path=self.home/"hypothetical-plan.json";path.write_text(json.dumps(spec),encoding="utf-8")
        plan=self.command("planning","--file",str(path));self.assertTrue(plan["result"]["accepted"])
        self.assertTrue(self.command("planning-replay",plan["id"])["matches"])
        queue=Jobs(self.s.store);queued=queue.enqueue({"action":"planning","payload":spec});worked=queue.run_next(self.s)
        self.assertEqual(worked["id"],queued["id"]);self.assertEqual(worked["state"],"succeeded")
        self.assertTrue(worked["result"]["result"]["accepted"])
        self.assertEqual(self.client.paper_account(self.account)["revision"],0)
        preview=self.mutation("preview",plan_id=worked["result"]["id"]);path.write_text(json.dumps(preview),encoding="utf-8")
        saved=self.command("planning","--file",str(path));self.assertEqual(saved["kind"],"rebalance_preview")

    def test_backup_restores_plan_preview_commit_and_historical_replay(self):
        plan=self.client.planning("run",**self.selection)
        preview=self.s.planning(self.mutation("preview",plan_id=plan["id"]))
        committed=self.s.planning(self.mutation("commit",preview_id=preview["id"]))
        archive=self.home/"private-planning-backup.zip";self.command("backup",str(archive))
        restored=self.home/"restored";restored.mkdir()
        with zipfile.ZipFile(archive) as z:z.extractall(restored)
        client=LocalClient(restored)
        self.assertTrue(client.planning("replay",id=plan["id"])["matches"])
        self.assertTrue(client.paper_replay(receipt_id=preview["id"])["matches"])
        self.assertTrue(client.paper_replay(receipt_id=committed["id"])["matches"])


if __name__=="__main__":unittest.main()
