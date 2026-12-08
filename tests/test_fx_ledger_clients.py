"""Ledger FX reporting through real local clients using synthetic fixtures."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile

from quantlab import cli, native
from quantlab.jobs import Jobs
from quantlab.sdk import LocalClient, APIClient
from quantlab.server import make_server, api_token
from tests.test_fx_service import source_fixture


def ledger_fixture(service):
    """A declared synthetic book and current-vintage, three-day FX fixture."""
    first = (datetime.now(timezone.utc) - timedelta(days=3)).date()
    def at(day, minute=0):
        return first.isoformat() + "T12:00:00Z" if day == 0 and minute == 0 else (
            datetime.combine(first + timedelta(days=day), datetime.min.time(), timezone.utc)
            + timedelta(hours=12, minutes=minute)).isoformat()
    start = service.paper({"action":"create", "request_id":"OPEN", "name":"Synthetic ledger FX client",
        "base_currency":"USD", "initial_cash":1000, "as_of":at(0)})
    receipt = start
    def quote(day, minute, price):
        return [{"instrument_id":"SYNTH", "symbol":"SYNTH", "currency":"USD", "price":price,
            "event_time":at(day,minute), "available_at":at(day,minute), "manual":True,
            "price_basis":"raw", "source_reference":"Explicit synthetic FX ledger client fixture"}]
    def event(action, day, minute, **extra):
        nonlocal receipt
        receipt = service.paper({"action":action, "account_id":start["account_id"],
            "expected_revision":receipt["revision"], "request_id":f"EVENT_{day}_{minute}",
            "as_of":at(day,minute), **extra})
        return receipt
    event("trade",0,1,instrument_id="SYNTH",side="buy",quantity=10,quotes=quote(0,1,10),
        commission_bps=100,slippage_bps=100)
    event("fund",1,1,amount=100,quotes=quote(1,1,12))
    event("corporate_action",1,2,event_type="dividend",instrument_id="SYNTH",amount=5)
    event("corporate_action",1,3,event_type="fee",amount=2)
    event("corporate_action",1,4,event_type="interest",amount=3)
    event("corporate_action",1,5,event_type="split",instrument_id="SYNTH",ratio=2,quotes=quote(1,5,6))
    event("trade",2,1,instrument_id="SYNTH",side="sell",quantity=5,quotes=quote(2,1,7),commission_bps=100)
    event("fund",2,2,amount=-20)
    event("mark",2,3,quotes=quote(2,3,8))
    received = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
    data=service.store.save_dataset(source_fixture(values=[
        ((first+timedelta(days=i)).isoformat(),value) for i,value in enumerate(("1.4","1.5","1.3"))],
        fetched_at=received),"Explicit synthetic FX ledger client rates")
    selection={"start_receipt_ids":[start["id"]],"end_receipt_ids":[receipt["id"]],
        "dataset_ids":[data["id"]],"reporting_currency":"CAD","as_of":datetime.now(timezone.utc).isoformat(),
        "max_account_age_days":7,"max_age_days":7,"max_fx_lag_days":0}
    return selection, start, receipt


@unittest.skipUnless(native.available(), "Build the native core")
class FxLedgerClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name); self.client=LocalClient(self.home); self.s=self.client.service
        self.selection,self.start,self.end=ledger_fixture(self.s)
        self.body={"action":"run","method":"fx_ledger_attribution",**self.selection}

    def command(self,*args):
        out,err=io.StringIO(),io.StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            code=cli.main(["--home",str(self.home),*args])
        self.assertEqual(code,0,err.getvalue()); return json.loads(out.getvalue())

    def test_sdk_bridge_separates_flows_preserves_book_and_replays_after_later_event(self):
        before=self.client.paper_account(self.start["account_id"])
        run=self.client.fx("run",method="fx_ledger_attribution",**self.selection); result=run["result"]
        self.assertTrue(result["accepted"])
        self.assertAlmostEqual(result["net_external_flows"],124)
        self.assertAlmostEqual(result["gross_value_change"],result["total_pnl"]+124)
        self.assertAlmostEqual(result["total_pnl"],result["local_pnl"]+result["fx_pnl"]+result["interaction_pnl"])
        self.assertEqual(self.client.paper_account(self.start["account_id"]),before)
        self.client.paper("fund",account_id=self.start["account_id"],expected_revision=self.end["revision"],
            request_id="LATER",as_of=datetime.now(timezone.utc).isoformat(),amount=1)
        self.assertTrue(LocalClient(self.home).fx("replay",id=run["id"])["matches"])

    def test_authenticated_api_selection_overlay_and_legacy_fixed_holding_rejection(self):
        server,_=make_server(0,self.home); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        self.addCleanup(server.server_close); self.addCleanup(thread.join,3); self.addCleanup(server.shutdown)
        base=f"http://127.0.0.1:{server.server_port}"; client=APIClient(base,api_token(self.s.store))
        run=client.run("fx_ledger_attribution",fx_selection=self.selection)
        self.assertTrue(client.fx("replay",id=run["id"])["matches"])
        with self.assertRaises(urllib.error.HTTPError) as unauthorized:
            urllib.request.urlopen(base+"/api/fx")
        self.assertEqual(unauthorized.exception.code,401); unauthorized.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as invalid:
            client.run("fx_ledger_attribution",params={"accounts":[]},fx_selection=self.selection)
        self.assertEqual(invalid.exception.code,400); invalid.exception.close()
        legacy={k:v for k,v in self.selection.items() if k not in {"dataset_ids","max_fx_lag_days"}}
        legacy.update(start_dataset_ids=self.selection["dataset_ids"],end_dataset_ids=self.selection["dataset_ids"])
        with self.assertRaises(ValueError):self.s.fx({"method":"fx_attribution",**legacy})

    def test_cli_pipeline_durable_job_and_metadata_inventory(self):
        path=self.home/"ledger-fx.json"; path.write_text(json.dumps(self.body),encoding="utf-8")
        run=self.command("fx","--file",str(path)); self.assertTrue(run["result"]["accepted"])
        self.assertTrue(self.command("fx-replay",run["id"])["matches"])
        pipeline=self.s.pipeline({"name":"Synthetic ledger FX pipeline","steps":[
            {"id":"bridge","method":"fx_ledger_attribution","fx_selection":self.selection}]})
        self.assertEqual(pipeline["status"],"completed")
        queue=Jobs(self.s.store); queued=queue.enqueue({"action":"fx","payload":self.body})
        worked=queue.run_next(self.s); self.assertEqual(worked["id"],queued["id"])
        self.assertEqual(worked["state"],"succeeded")
        self.assertTrue(self.client.fx("replay",id=worked["result"]["id"])["matches"])
        self.assertIn(run["id"],{r["id"] for r in self.client.fx()["recent_runs"]})

    def test_backup_restore_retains_all_checkpoints_and_archive(self):
        run=self.client.fx("run",method="fx_ledger_attribution",**self.selection)
        target=self.home/"backup.zip"; self.command("backup",str(target))
        restored=self.home/"restored"; restored.mkdir()
        with zipfile.ZipFile(target) as archive:archive.extractall(restored)
        client=LocalClient(restored)
        self.assertTrue(client.fx("replay",id=run["id"])["matches"])
        self.assertTrue(client.paper_replay(receipt_id=self.end["id"])["matches"])


if __name__=="__main__":unittest.main()
