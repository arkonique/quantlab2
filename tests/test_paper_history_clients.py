"""Frozen paper-history pages through local SDK, authenticated HTTP and CLI.

The small cash ledger uses real native accounting, isolated temporary state and
loopback HTTP. It does not duplicate the backend's retained-history stress book.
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
import urllib.error
import urllib.parse
import urllib.request

from quantlab import cli, native
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service


@unittest.skipUnless(native.available(), "Build the C++ engine")
class PaperHistoryClientTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.home=Path(self.temporary.name);self.local=LocalClient(self.home)
        self.start=datetime.now(timezone.utc)-timedelta(days=1)
        created=self.local.paper("create",name="Synthetic history-client cash ledger",base_currency="CAD",
            initial_cash=1000,as_of=self.at(0),request_id="OPEN")
        self.account=created["account_id"]
        for revision in range(4):self.fund(revision)
        self.http=None

    def at(self,minute):return (self.start+timedelta(minutes=minute)).isoformat()

    def fund(self,revision):
        return self.local.paper("fund",account_id=self.account,expected_revision=revision,
            as_of=self.at(revision+1),request_id="FLOW_"+str(revision),amount=10)

    def api(self):
        if self.http is None:
            server,_=make_server(port=0,home=self.home)
            thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.01},daemon=True);thread.start()
            def cleanup():server.shutdown();server.server_close();thread.join(3)
            self.addCleanup(cleanup)
            self.base=f"http://127.0.0.1:{server.server_port}"
            self.token=api_token(self.local.service.store)
            self.http=APIClient(self.base,self.token)
        return self.http

    def command(self,*arguments):
        stdout,stderr=io.StringIO(),io.StringIO()
        with redirect_stdout(stdout),redirect_stderr(stderr):code=cli.main(["--home",str(self.home),*arguments])
        self.assertEqual(code,0,stderr.getvalue());return json.loads(stdout.getvalue())

    def reject(self,path,status=400,*,auth=True,headers=None):
        self.api()
        request=urllib.request.Request(self.base+path,headers={**({"Authorization":"Bearer "+self.token} if auth else {}),**(headers or {})})
        with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request,timeout=5)
        self.assertEqual(error.exception.code,status);error.exception.close()

    def test_local_sdk_pages_match_existing_account_history_and_replay_receipts(self):
        detail=self.local.paper_account(self.account)
        expected={"valuations":list(reversed(detail["history"])),"events":list(reversed(detail["events"])),"receipts":detail["receipts"]}
        for section,original in expected.items():
            with self.subTest(section=section):
                result=[];cursor=None
                while True:
                    page=self.local.paper_history(self.account,section,2,cursor)
                    self.assertEqual(page["offset"],len(result));self.assertEqual(page["total"],len(original))
                    self.assertEqual(page["snapshot_revision"],4);self.assertEqual(page["snapshot_receipt_id"],detail["latest_receipt_id"])
                    self.assertEqual(page,self.local.paper_history(self.account,section,2,page["cursor"]))
                    result.extend(page["items"])
                    if page["next_cursor"] is None:break
                    cursor=page["next_cursor"]
                self.assertEqual(result,original)
                if section=="receipts":
                    for receipt in result:self.assertTrue(self.local.paper_replay(receipt_id=receipt["id"])["matches"])
        self.assertEqual(self.local.paper_account(self.account),detail)

    def test_local_sdk_rejects_invalid_controls_and_cursor_rebinding(self):
        for limit in (True,False,0,101,-1,1.5,"2",None):
            with self.subTest(limit=limit),self.assertRaises(ValueError):self.local.paper_history(self.account,limit=limit)
        first=self.local.paper_history(self.account,limit=2)
        for changes in ({"section":"unknown"},{"section":"events","cursor":first["cursor"]},
                        {"limit":3,"cursor":first["cursor"]},{"cursor":""},{"cursor":"!"+first["cursor"]}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                self.local.paper_history(self.account,**{"limit":2,**changes})

    @unittest.skipUnless(os.name=="nt","HTTP authentication uses Windows DPAPI")
    def test_http_history_requires_authentication_and_preserves_account_route(self):
        client=self.api();path="/api/paper/accounts/"+self.account+"/history"
        self.reject(path,401,auth=False)
        self.reject(path,401,headers={"Authorization":"Bearer WRONG"})
        self.reject(path,403,headers={"Host":"untrusted.example"})
        self.reject(path+"?unknown=1",401,auth=False)
        self.assertEqual(client.paper_account(self.account),self.local.paper_account(self.account))
        self.assertEqual(client.paper_history(self.account),self.local.paper_history(self.account))
        self.reject("/api/paper/accounts/MISSING/history",404)

    @unittest.skipUnless(os.name=="nt","HTTP authentication uses Windows DPAPI")
    def test_http_rejects_duplicate_unknown_blank_and_noninteger_history_controls(self):
        path="/api/paper/accounts/"+self.account+"/history?"
        queries=("offset=0","unexpected=1","limit=2&limit=3","limit=2&limit=","section=events&section=events",
                 "cursor=x&cursor=y","limit=","limit","section=","section=positions","cursor=", "limit=0","limit=101",
                 "limit=-1","limit=1.5","limit=true","limit=nan","limit=%2B2","limit=%202","limit=%D9%A2",
                 "limit="+"9"*500,"section=events&limit=2&cursor=x&unknown=1")
        for query in queries:
            with self.subTest(query=query):self.reject(path+query)

    @unittest.skipUnless(os.name=="nt","HTTP authentication uses Windows DPAPI")
    def test_local_http_and_cli_cursors_remain_frozen_after_another_commit(self):
        client=self.api();frozen={}
        for section in ("valuations","events","receipts"):
            first=self.local.paper_history(self.account,section,2)
            older=client.paper_history(self.account,section,2,first["next_cursor"])
            self.assertEqual(first,self.command("paper-history",self.account,"--section",section,"--limit","2"))
            self.assertEqual(older,self.command("paper-history",self.account,"--section",section,"--limit","2","--cursor",older["cursor"]))
            frozen[section]=(first,older)
        self.fund(4)
        self.assertEqual(client.paper_account(self.account)["revision"],5)
        committed=client.paper_account(self.account)
        totals={"valuations":len(committed["history"]),"events":committed["event_count"],"receipts":len(committed["receipts"])}
        for section,(first,older) in frozen.items():
            for previous in (first,older):
                with self.subTest(section=section,offset=previous["offset"]):
                    self.assertEqual(previous,client.paper_history(self.account,section,2,previous["cursor"]))
                    self.assertEqual(previous,LocalClient(self.home).paper_history(self.account,section,2,previous["cursor"]))
                    self.assertEqual(previous,self.command("paper-history",self.account,"--section",section,"--limit","2","--cursor",previous["cursor"]))
            fresh=client.paper_history(self.account,section,2)
            self.assertEqual(fresh["snapshot_revision"],5);self.assertEqual(fresh["total"],totals[section])
            self.assertGreater(fresh["total"],first["total"])
        self.assertTrue(client.paper_replay(account_id=self.account)["matches"])

    @unittest.skipUnless(os.name=="nt","HTTP authentication uses Windows DPAPI")
    def test_api_client_encodes_cursor_and_server_rejects_rebinding(self):
        client=self.api();first=client.paper_history(self.account,limit=2)
        for controls in ({"section":"events","limit":2,"cursor":first["cursor"]},
                         {"limit":3,"cursor":first["cursor"]},{"limit":2,"cursor":"!"+first["cursor"]},
                         {"cursor":"x&limit=1"}):
            with self.subTest(controls=controls),self.assertRaises(urllib.error.HTTPError) as error:
                client.paper_history(self.account,**controls)
            self.assertEqual(error.exception.code,400);error.exception.close()
        for limit in (True,False,0,101,-1,2.5,"2",None):
            with self.subTest(limit=limit),self.assertRaises(ValueError):client.paper_history(self.account,limit=limit)
        self.assertEqual(client.paper_history(self.account,limit=2,cursor=first["next_cursor"])["offset"],2)

    def test_terminal_defaults_and_invalid_arguments(self):
        page=self.command("paper-history",self.account)
        self.assertEqual(page["section"],"valuations");self.assertEqual(page["limit"],25);self.assertEqual(page["total"],5)
        for limit in ("0","101"):
            stdout,stderr=io.StringIO(),io.StringIO()
            with redirect_stdout(stdout),redirect_stderr(stderr):code=cli.main(["--home",str(self.home),"paper-history",self.account,"--limit",limit])
            self.assertEqual(code,1);self.assertEqual(stdout.getvalue(),"")
        for arguments in (("--section","positions"),("--limit","2.5")):
            with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as error:
                cli.main(["--home",str(self.home),"paper-history",self.account,*arguments])
            self.assertEqual(error.exception.code,2)


if __name__=="__main__":unittest.main()
