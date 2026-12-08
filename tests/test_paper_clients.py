"""Paper/monitor client boundaries and durable recovery using synthetic inputs.

All HTTP traffic is loopback. No brokerage credentials, subscriptions, provider
requests or real orders are used. Native accounting is exercised through the
public SDK, HTTP, terminal and leased job paths rather than mocked results.
"""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

from quantlab import cli, native
from quantlab.jobs import Jobs
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service


@unittest.skipUnless(native.available(), "Build the C++ core")
class PaperClientTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.client = LocalClient(self.home)
        self.service = self.client.service
        self.start = datetime.now(timezone.utc)-timedelta(days=1)

    def at(self, minutes=0):
        return (self.start+timedelta(minutes=minutes)).isoformat()

    def create(self, client=None, cash=10000):
        return (client or self.client).paper("create", name="Explicit synthetic client fixture",
            base_currency="CAD", initial_cash=cash, as_of=self.at(), request_id="OPEN")

    def quote(self, price=100, minutes=1, instrument="SYNTH_A"):
        return {"instrument_id":instrument,"symbol":instrument,"currency":"CAD","price":price,
            "event_time":self.at(minutes),"available_at":self.at(minutes),"price_basis":"raw",
            "source_reference":"Explicit synthetic client test price","manual":True}

    def buy(self, account, client=None, quantity=20, **costs):
        return (client or self.client).paper("trade", account_id=account, expected_revision=0,
            request_id="BUY", as_of=self.at(1), instrument_id="SYNTH_A", side="buy",
            quantity=quantity, quotes=[self.quote()], **costs)

    def command(self, *arguments):
        stdout,stderr = io.StringIO(),io.StringIO()
        with redirect_stdout(stdout),redirect_stderr(stderr):
            code = cli.main(["--home",str(self.home),*arguments])
        self.assertEqual(code,0,stderr.getvalue())
        return json.loads(stdout.getvalue())

    def test_local_sdk_post_cost_rebalance_flow_neutral_returns_and_replay(self):
        opened=self.create();account=opened["account_id"]
        bought=self.buy(account,commission_bps=10)
        self.assertAlmostEqual(bought["state"]["cash"],7998.)
        self.assertAlmostEqual(bought["state"]["equity"],9998.)
        preview=self.client.paper("rebalance_preview", account_id=account, expected_revision=1,
            request_id="PREVIEW", as_of=self.at(2), target_weights={"SYNTH_A":.3,"SYNTH_B":.4},
            quotes=[self.quote(110,2),self.quote(50,2,"SYNTH_B")],
            commission_bps=5,slippage_bps=10,fixed_fee=1)
        self.assertEqual(self.client.paper_account(account)["revision"],1)
        self.assertGreater(preview["proposal"]["total_cost"],0)
        committed=self.client.paper("rebalance_commit", account_id=account, expected_revision=1,
            request_id="COMMIT", as_of=self.at(3), preview_id=preview["id"])
        self.assertEqual(committed["revision"],2)
        self.assertGreaterEqual(committed["state"]["cash"],0)
        self.assertEqual({p["instrument_id"] for p in self.client.paper_account(account)["positions"]},
                         {"SYNTH_A","SYNTH_B"})
        funded=self.client.paper("fund", account_id=account, expected_revision=2,
            request_id="FUND", as_of=self.at(4),amount=1000)
        self.assertAlmostEqual(funded["state"]["unit_nav"],committed["state"]["unit_nav"])
        for receipt in (opened,bought,preview,committed,funded):
            self.assertTrue(self.client.paper_replay(receipt_id=receipt["id"])["matches"])
        self.assertTrue(self.client.paper_replay(account_id=account)["matches"])
        self.assertEqual(self.client.paper_accounts()[0]["id"],account)
        self.assertEqual(self.client.monitoring()["rules"][0]["account_id"],account)

    @unittest.skipUnless(os.name=="nt","HTTP authentication uses Windows DPAPI")
    def test_authenticated_http_sdk_and_rejected_unauthorized_order_routes(self):
        server,_=make_server(port=0,home=self.home)
        thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True)
        thread.start()
        def cleanup():
            server.shutdown();server.server_close();thread.join(3)
        self.addCleanup(cleanup)
        base=f"http://127.0.0.1:{server.server_port}"
        token=api_token(self.service.store)
        client=APIClient(base,token)
        def rejected(path,body=None,*,auth=True,extra=None,code):
            headers={"Content-Type":"application/json",**({"Authorization":"Bearer "+token} if auth else {}),**(extra or {})}
            request=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request,timeout=5)
            self.assertEqual(error.exception.code,code);error.exception.close()
        rejected("/api/paper/accounts",auth=False,code=401)
        rejected("/api/paper",{"action":"create"},extra={"Origin":"https://untrusted.example"},code=403)
        rejected("/api/paper/accounts",extra={"Host":"untrusted.example"},code=403)
        self.assertEqual(client.paper_accounts(),[])
        opened=self.create(client,cash=1000);account=opened["account_id"]
        self.buy(account,client,quantity=5)
        before=client.paper_account(account)
        rejected("/api/orders",{"side":"buy","symbol":"SYNTH_A"},code=404)
        rejected("/api/paper",{"action":"live_order","account_id":account},code=400)
        after=client.paper_account(account)
        self.assertEqual(after["revision"],before["revision"])
        self.assertEqual(after["state"],before["state"])
        self.assertTrue(client.paper_replay(account_id=account)["matches"])
        result=client.monitoring("evaluate",account_id=account)
        self.assertEqual(len(result["evaluations"]),1)
        self.assertTrue(client.monitoring("replay",evaluation_id=result["evaluations"][0]["id"])["matches"])

    def test_terminal_queued_paper_retry_is_idempotent_across_worker_attempts(self):
        create_file=self.home/"synthetic-paper-create.json"
        create_file.write_text(json.dumps({"action":"create","name":"Synthetic terminal account",
            "initial_cash":1000,"base_currency":"CAD","as_of":self.at(),"request_id":"CLI_OPEN"}),encoding="utf-8")
        opened=self.command("paper","--file",str(create_file));account=opened["account_id"]
        payload={"action":"fund","account_id":account,"expected_revision":0,"request_id":"ONE_LOGICAL_FLOW",
                 "as_of":self.at(1),"amount":100}
        queue_file=self.home/"synthetic-paper-job.json"
        queue_file.write_text(json.dumps({"action":"paper","payload":payload}),encoding="utf-8")
        queued=[self.command("queue","--file",str(queue_file)) for _ in range(2)]
        worked=[self.command("worker","--once") for _ in range(2)]
        self.assertEqual({job["id"] for job in worked},{job["id"] for job in queued})
        self.assertTrue(all(job["state"]=="succeeded" for job in worked))
        self.assertEqual(worked[0]["result"]["id"],worked[1]["result"]["id"])
        detail=self.command("paper-account",account)
        self.assertEqual(detail["revision"],1)
        self.assertAlmostEqual(detail["state"]["cash"],1100)
        self.assertEqual(self.command("paper-accounts")[0]["id"],account)
        self.assertTrue(self.command("paper-replay",account)["matches"])
        self.assertEqual(self.command("monitoring")["rules"][0]["account_id"],account)

    def test_due_monitor_jobs_share_the_persisted_schedule_without_trades(self):
        account=self.create(cash=1000)["account_id"]
        self.buy(account,quantity=5)
        before=self.client.paper_account(account)
        jobs=Jobs(self.service.store)
        queued=[jobs.enqueue({"action":"monitor_tick","payload":{}}) for _ in range(2)]
        with patch.object(Service,"fetch",side_effect=AssertionError("Monitoring cannot fetch providers")):
            worked=[jobs.run_next(self.service) for _ in range(2)]
        self.assertEqual({job["id"] for job in worked},{job["id"] for job in queued})
        self.assertTrue(all(job["state"]=="succeeded" for job in worked))
        self.assertEqual(sum(len(job["result"]["evaluations"]) for job in worked),1)
        status=self.client.monitoring()
        self.assertTrue(status["worker"]["last_tick"])
        self.assertTrue(status["worker"]["local_only"])
        self.assertEqual(len(status["evaluations"]),1)
        after=self.client.paper_account(account)
        self.assertEqual(after["revision"],before["revision"])
        self.assertEqual(after["state"],before["state"])
        # A later due cycle is persisted, not a second worker replaying the
        # preceding tick; both workers contend for that same rule lease.
        with self.service.store.connect() as db:db.execute("UPDATE monitor_rules SET next_due=0")
        gate=threading.Barrier(2);results=[];failures=[]
        def tick():
            try:
                gate.wait();results.append(Service(self.home).monitor_tick({}))
            except Exception as exc:failures.append(exc)
        threads=[threading.Thread(target=tick) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(10)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertFalse(failures)
        self.assertEqual(sum(len(result["evaluations"]) for result in results),1)
        self.assertEqual(len(self.client.monitoring()["evaluations"]),2)

    def test_backup_restore_retains_paper_sources_alerts_and_archived_engines(self):
        account=self.create(cash=1000)["account_id"]
        instant=self.at(1)
        row={"symbol":"SYNTH_A","currency":"CAD","price_basis":"raw","close":100,
             "event_time":instant,"available_at":instant}
        dataset=self.service.store.save_dataset({"source_id":"synthetic_paper_prices","records":[row],
            "raw":{"explicitly_synthetic":True,"rows":[row]},"fetched_at":instant,"request":{}},"Synthetic recovery fixture")
        binding={"instrument_id":"SYNTH_A","symbol":"SYNTH_A","currency":"CAD",
                 "source_id":"synthetic_paper_prices","source_symbol":"SYNTH_A","price_basis":"raw"}
        bought=self.client.paper("trade",account_id=account,expected_revision=0,request_id="RECOVERY_BUY",
            as_of=instant,instrument_id="SYNTH_A",side="buy",quantity=5,dataset_ids=[dataset["id"]],instruments=[binding])
        self.client.monitoring("save_account_rule",account_id=account,auto_mark=False,
            max_quote_age_seconds=1,concentration_limit=.1)
        check=self.client.monitoring("evaluate",account_id=account)["evaluations"][0]
        alert=self.client.monitoring()["alerts"][0]
        self.client.monitoring("acknowledge",alert_id=alert["id"])
        archive_path=self.home/"synthetic-recovery.zip"
        self.assertTrue(self.command("backup",str(archive_path))["verified"])
        restored_path=self.home/"restored"
        with zipfile.ZipFile(archive_path) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn("engines/"+bought["engine"]["sha256"]+native.engine_path().suffix,archive.namelist())
            archive.extractall(restored_path)
        restored=LocalClient(restored_path)
        self.assertEqual(restored.paper_account(account)["state"],self.client.paper_account(account)["state"])
        self.assertEqual(restored.paper_account(account)["revision"],1)
        self.assertTrue(restored.paper_replay(receipt_id=bought["id"])["matches"])
        self.assertTrue(restored.monitoring("replay",evaluation_id=check["id"])["matches"])
        saved_alert=next(a for a in restored.monitoring()["alerts"] if a["id"]==alert["id"])
        self.assertTrue(saved_alert["acknowledged"])
        self.assertEqual(restored.service.store.dataset(dataset["id"])["dataset"]["raw_hash"],dataset["raw_hash"])


if __name__=="__main__":unittest.main()
