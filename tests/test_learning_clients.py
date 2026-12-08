"""Learning and strategy exports through service, SDK, HTTP and terminal.

The client fixture exercises real content/progress/manual implementations with
isolated bundled text. A separate test reads the actual shipping tour/manuals.
All private values are synthetic; all market-data fetching is forbidden here.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request

from quantlab import cli, learning, native
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import ROOT


SECRET="SYNTHETIC-LEARNING-CLIENT-PRIVATE-KEY"
NOTE="SYNTHETIC-UNRELATED-WORKSPACE-PRIVATE-NOTE"
SPEC={"schema":"quantlab2.sma.v1","fast":1,"slow":2,"commission_bps":2,
      "slippage_bps":1,"initial_cash":1000,"periods_per_year":252,"confidence":.95}
MANUAL="# Local fixture manual\n\nOrange — café.\n\nExplicit synthetic bundled text.\n"


class LearningClientTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="quantlab-learning-client-");self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.home=self.root/"state";self.bundle=self.root/"bundle"
        (self.bundle/"data").mkdir(parents=True);(self.bundle/"docs/manuals").mkdir(parents=True)
        self.manifest={"version":"client-fixture-v1","chapters":[{"id":"start","title":"Start","steps":[
            {"id":"welcome","title":"Welcome","body":"Read the local view. No fetch or run is implicit.","route":"overview","minutes":1},
            {"id":"review","title":"Review","body":"Inspect receipts before acting.","route":"experiments","minutes":1}]}],
            "manuals":[{"id":"user","title":"User manual","filename":"USER_MANUAL.md"}]}
        (self.bundle/"data/learning.json").write_text(json.dumps(self.manifest),encoding="utf-8")
        (self.bundle/"docs/manuals/USER_MANUAL.md").write_bytes(MANUAL.encode("utf-8"))
        self.root_patch=patch.object(learning,"ROOT",self.bundle);self.root_patch.start();self.addCleanup(self.root_patch.stop)
        self.local=LocalClient(self.home);self.service=self.local.service
        self.service.store.set_setting("unrelated_private_setting",{"api_key":SECRET,"notes":NOTE})
        if os.name=="nt":
            self.service.save_connection({"source_id":"fred","credentials":{"api_key":SECRET},
                "entitlement":{"personal_use":True,"storage":True,"display":True,"redistribution":False}})
        self.http=None

    def api(self):
        if self.http is None:
            server,_=make_server(0,self.home)
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.01},daemon=True);thread.start()
            self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join(3)))
            self.base="http://127.0.0.1:"+str(server.server_port)
            self.token=api_token(self.service.store);self.http=APIClient(self.base,self.token)
        return self.http

    def request(self,path,body=None,*,auth="bearer",client=False,origin=None,headers=None):
        self.api();extra=dict(headers or {})
        if auth=="bearer":extra["Authorization"]="Bearer "+self.token
        elif auth=="cookie":extra["Cookie"]="quantlab_session="+self.token
        if client:extra["X-QuantLab-Client"]="dashboard"
        if origin:extra["Origin"]=self.base if origin=="same" else origin
        data=None if body is None else json.dumps(body,allow_nan=False).encode()
        if data is not None:extra["Content-Type"]="application/json"
        request=urllib.request.Request(self.base+path,data=data,headers=extra)
        with urllib.request.urlopen(request,timeout=10) as response:
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            return json.load(response)

    def reject(self,status,path,body=None,**options):
        with self.assertRaises(urllib.error.HTTPError) as error:self.request(path,body,**options)
        try:
            self.assertEqual(error.exception.code,status)
            result=json.loads(error.exception.read())
            self.assert_safe(result)
            return result
        finally:error.exception.close()

    def command(self,*arguments,expected=0):
        stdout,stderr=io.StringIO(),io.StringIO()
        with redirect_stdout(stdout),redirect_stderr(stderr):code=cli.main(["--home",str(self.home),*arguments])
        self.assertEqual(code,expected,stderr.getvalue())
        self.assertNotIn(SECRET,stdout.getvalue()+stderr.getvalue())
        return json.loads(stdout.getvalue()) if stdout.getvalue() else None

    def assert_safe(self,value):
        serialized=json.dumps(value)
        for secret in (SECRET,NOTE):self.assertNotIn(secret,serialized)
        self.assertNotIn(str(self.home),serialized)

    def test_service_local_sdk_and_cli_learning_manuals_do_not_fetch_run_or_disclose_state(self):
        with patch.object(Service,"fetch",side_effect=AssertionError("Tour must never fetch")) as fetch, \
             patch.object(Service,"run",side_effect=AssertionError("Tour must never run models")) as run, \
             patch("quantlab.connectors.fetch",side_effect=AssertionError("Tour must never use provider transport")) as transport:
            manifest=self.local.learning()
            self.assertEqual(manifest,self.service.learning())
            self.assertEqual(manifest,self.command("learning"))
            self.assertEqual(manifest["manuals"],self.command("manuals"))
            manual=self.local.manual("user")
            self.assertEqual(manual,self.service.learning_manual("user"))
            self.assertEqual(manual,self.command("manual","user"))
            self.local.learning_progress("accept")
            self.local.learning_progress("visit","review")
            self.local.learning_progress("later")
            manifest=LocalClient(self.home).learning()
            self.assertEqual(manifest["progress"]["status"],"later")
            self.assertEqual(manifest["progress"]["step_id"],"review")
            self.assertEqual(manifest["progress"]["visited_step_ids"],["review"])
            fetch.assert_not_called();run.assert_not_called();transport.assert_not_called()
        self.assertEqual(manual["markdown"],MANUAL)
        self.assertGreaterEqual(manifest["estimated_minutes"]["max"],manifest["estimated_minutes"]["min"])
        self.assert_safe((manifest,manual))
        self.assertEqual(self.service.store.setting("unrelated_private_setting"),{"api_key":SECRET,"notes":NOTE})

    def test_progress_mutations_persist_decline_complete_reset_and_reject_invalid_inputs(self):
        self.assertEqual(self.local.learning()["progress"]["status"],"new")
        for action,status in (("accept","accepted"),("decline","declined"),("later","later"),("complete","complete")):
            self.assertEqual(self.local.learning_progress(action)["status"],status)
            self.assertEqual(LocalClient(self.home).learning()["progress"]["status"],status)
        visited=self.local.learning_progress("visit","welcome")
        self.assertEqual(visited["visited_step_ids"],["welcome"])
        self.assertEqual(self.local.learning_progress("visit","welcome")["visited_step_ids"],["welcome"])
        for body in ({"action":"visit"},{"action":"unknown"},{"action":True},{"action":"visit","step_id":SECRET},
                     {"action":"accept","token":SECRET}):
            before=self.service.store.setting(learning.SETTING)
            with self.assertRaises(ValueError):self.service.learning_progress(body)
            self.assertEqual(self.service.store.setting(learning.SETTING),before)
        reset=self.local.learning_progress("reset")
        self.assertEqual((reset["status"],reset["step_id"],reset["visited_step_ids"]),("new","welcome",[]))

    def test_untrusted_manual_identifiers_and_catalog_filenames_cannot_read_private_paths(self):
        private=self.bundle/"private.env";private.write_text("API_KEY="+SECRET)
        for identifier in ("../private.env",str(private),"user/../../private.env","missing",SECRET):
            with self.assertRaises(KeyError) as error:self.service.learning_manual(identifier)
            self.assertNotIn(SECRET,str(error.exception))
        altered=json.loads((self.bundle/"data/learning.json").read_text())
        altered["manuals"].append({"id":"private","title":"Untrusted catalog entry","filename":"../../private.env"})
        (self.bundle/"data/learning.json").write_text(json.dumps(altered))
        with self.assertRaisesRegex(RuntimeError,"Invalid bundled manual filename"):
            self.service.learning_manual("private")

    def test_cli_manual_output_has_exact_utf8_lf_bytes_and_never_clobbers(self):
        target=self.root/"manual café.md"
        result=self.command("manual","user","--output",str(target))
        self.assertEqual(result["manual"],"user")
        self.assertEqual(target.read_bytes(),MANUAL.encode("utf-8"))
        marker=b"retain this existing document\x00"
        target.write_bytes(marker)
        self.command("manual","user","--output",str(target),expected=1)
        self.assertEqual(target.read_bytes(),marker)

    def test_local_and_cli_all_target_exports_match_hashes_and_refuse_ambiguous_specs(self):
        spec_file=self.root/"rule.json";spec_file.write_text(json.dumps(SPEC))
        self.assertEqual(self.local.export_capabilities(),self.command("export-capabilities"))
        for target in ("tradingview","ibkr","questrade"):
            local=self.local.strategy_export(target,spec=SPEC)
            terminal=self.command("export-strategy","--target",target,"--file",str(spec_file))
            self.assertEqual(local,terminal)
            self.assertEqual(hashlib.sha256(local["content"].encode()).hexdigest(),local["manifest"]["content_sha256"])
            self.assertFalse(local["metadata"]["live_orders"])
            self.assert_safe(local)
        with self.assertRaises(ValueError):self.local.strategy_export("ibkr",receipt_id="id",spec=SPEC)
        with self.assertRaises(ValueError):self.local.strategy_export("ibkr")

    def test_cli_generated_scripts_run_in_fresh_process_and_exact_bytes_are_not_overwritten(self):
        spec_file=self.root/"rule.json";spec_file.write_text(json.dumps(SPEC))
        for target in ("ibkr","questrade","tradingview"):
            path=self.root/(target+(".pine" if target=="tradingview" else ".py"))
            result=self.command("export-strategy","--target",target,"--file",str(spec_file),"--output",str(path))
            self.assertNotIn("content",result)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),result["manifest"]["content_sha256"])
            self.assertNotIn(b"\r\n",path.read_bytes())
            if target!="tradingview":
                child=subprocess.run([sys.executable,"-I",str(path),"--self-test"],cwd=self.root,capture_output=True,text=True,timeout=15)
                self.assertEqual(child.returncode,0,child.stderr)
                output=json.loads(child.stdout)
                self.assertTrue(output["self_test"]);self.assertEqual(output["network_requests"],0);self.assertFalse(output["live_orders"])
            before=path.read_bytes()
            self.command("export-strategy","--target",target,"--file",str(spec_file),"--output",str(path),expected=1)
            self.assertEqual(path.read_bytes(),before)

    @unittest.skipUnless(os.name=="nt","HTTP token storage uses Windows DPAPI")
    def test_http_get_requires_auth_and_blocks_untrusted_manual_paths_without_leaking_state(self):
        client=self.api()
        for path in ("/api/learning","/api/manuals/user","/api/strategy-exports"):
            self.reject(401,path,auth=None)
            self.reject(401,path,auth=None,headers={"Authorization":"Bearer WRONG"})
            self.reject(403,path,headers={"Host":"untrusted.example"})
        with patch.object(Service,"fetch",side_effect=AssertionError("Learning is read only")) as fetch:
            self.assertEqual(client.learning(),self.local.learning())
            self.assertEqual(client.manual("user"),self.local.manual("user"))
            self.assertEqual(client.export_capabilities(),self.local.export_capabilities())
            fetch.assert_not_called()
        self.assert_safe((client.learning(),client.manual("user"),client.export_capabilities()))
        for identifier in ("../private.env","/private.env","user/../../private.env",SECRET):
            encoded=urllib.parse.quote(identifier,safe="").replace(".","%2E")
            self.reject(404,"/api/manuals/"+encoded)

    @unittest.skipUnless(os.name=="nt","HTTP token storage uses Windows DPAPI")
    def test_http_progress_and_export_reject_auth_csrf_and_origin_failures_before_work(self):
        self.api()
        cases=((403,{"auth":None}),(401,{"auth":None,"client":True,"origin":"same"}),
               (401,{"auth":None,"headers":{"Authorization":"Bearer WRONG"}}),
               (403,{"origin":"https://untrusted.example"}),
               (403,{"headers":{"Sec-Fetch-Site":"cross-site"}}),
               (403,{"auth":"cookie","origin":"same"}),
               (403,{"auth":"cookie","client":True,"origin":"https://untrusted.example"}))
        for path,body in (("/api/learning/progress",{"action":"visit","step_id":"welcome"}),
                          ("/api/strategy-exports",{"target":"ibkr","spec":SPEC})):
            for status,options in cases:
                with self.subTest(path=path,status=status,options=options), \
                     patch.object(Service,"learning_progress",side_effect=AssertionError("Authorization must run first")) as progress, \
                     patch.object(Service,"strategy_export",side_effect=AssertionError("Authorization must run first")) as export:
                    self.reject(status,path,body,**options)
                    progress.assert_not_called();export.assert_not_called()
        self.assertIsNone(self.service.store.setting(learning.SETTING))

    @unittest.skipUnless(os.name=="nt","HTTP token storage uses Windows DPAPI")
    def test_http_cookie_and_sdk_progress_resume_without_fetch_and_validate_controls(self):
        client=self.api()
        with patch.object(Service,"fetch",side_effect=AssertionError("Tour progress must never fetch")) as fetch, \
             patch("quantlab.connectors.fetch",side_effect=AssertionError("No provider transport")) as transport:
            accepted=self.request("/api/learning/progress",{"action":"accept"},auth="cookie",client=True,origin="same")
            self.assertEqual(accepted["status"],"accepted")
            visited=client.learning_progress("visit","review")
            self.assertEqual(visited["visited_step_ids"],["review"])
            self.assertEqual(LocalClient(self.home).learning()["progress"],visited)
            self.assertEqual(client.learning_progress("later")["status"],"later")
            self.assertEqual(client.learning()["progress"]["step_id"],"review")
            for body in ({"action":"visit"},{"action":"visit","step_id":SECRET},{"action":"bad"},{"action":"accept","secret":SECRET}):
                self.reject(400,"/api/learning/progress",body)
            self.assertEqual(client.learning_progress("reset")["visited_step_ids"],[])
            fetch.assert_not_called();transport.assert_not_called()

    @unittest.skipUnless(os.name=="nt","HTTP token storage uses Windows DPAPI")
    def test_all_http_export_targets_match_local_artifacts_and_manifest_content_hashes(self):
        client=self.api()
        for target in ("tradingview","ibkr","questrade"):
            local=self.local.strategy_export(target,spec=SPEC)
            remote=client.strategy_export(target,spec=SPEC)
            self.assertEqual(remote,local)
            self.assertEqual(hashlib.sha256(remote["content"].encode()).hexdigest(),remote["manifest"]["content_sha256"])
            self.assert_safe(remote)
        for body in ({"target":"ibkr","spec":SPEC,"token":SECRET},{"target":"unsupported","spec":SPEC},
                     {"target":"ibkr","spec":SPEC|{"hypothesis":SECRET}}):
            self.reject(400,"/api/strategy-exports",body)

    @unittest.skipUnless(native.available(),"Build the C++ engine")
    def test_non_backtest_receipt_is_refused_by_service_sdk_cli_and_http(self):
        receipt=self.local.run("pricing",{"spot":100,"strike":100,"rate":.03,"volatility":.2,"maturity":1},hypothesis=NOTE)
        with self.assertRaisesRegex(ValueError,"Only the implemented"):
            self.local.strategy_export("ibkr",receipt_id=receipt["id"])
        self.command("export-strategy","--target","ibkr","--receipt",receipt["id"],expected=1)
        if os.name=="nt":self.reject(400,"/api/strategy-exports",{"target":"ibkr","receipt_id":receipt["id"]})


class LearningShippedContentTests(unittest.TestCase):
    def test_actual_bundled_tour_manuals_and_capability_matrix_work_through_all_local_interfaces(self):
        self.assertTrue((ROOT/"data/learning.json").is_file(),"The shipping learning manifest must be included")
        with tempfile.TemporaryDirectory(prefix="quantlab-shipped-learning-") as temporary:
            local=LocalClient(temporary)
            with patch.object(Service,"fetch",side_effect=AssertionError("Reading help never downloads data")) as fetch:
                manifest=local.learning()
                self.assertEqual(manifest["coverage"]["methods"],len(native.definitions()))
                self.assertEqual(manifest["coverage"]["sources"],len(local.catalog()))
                self.assertGreater(manifest["coverage"]["steps"],manifest["coverage"]["methods"])
                self.assertGreaterEqual(len(manifest["manuals"]),4)
                for entry in manifest["manuals"]:
                    manual=local.manual(entry["id"])
                    self.assertGreater(len(manual["markdown"]),100)
                    self.assertEqual(manual["filename"],entry["filename"])
                first=manifest["chapters"][0]["steps"][0]["id"]
                self.assertEqual(local.learning_progress("visit",first)["step_id"],first)
                self.assertEqual(LocalClient(temporary).learning()["progress"]["visited_step_ids"],[first])
                self.assertEqual(local.export_capabilities()["supported_methods"],["backtest"])
                fetch.assert_not_called()


if __name__=="__main__":unittest.main()
