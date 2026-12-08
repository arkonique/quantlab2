"""Session checklist transport and terminal behavior, with no provider requests."""
from contextlib import redirect_stdout
import io,json,tempfile,threading,unittest,urllib.request,urllib.error
from unittest.mock import patch

from quantlab import cli
from quantlab.service import Service
from quantlab.server import make_server,api_token
from quantlab.store import Store

ENTITLEMENT={"personal_use":True,"storage":True,"display":True,"redistribution":False}
AUTH={"auth_kind":"browser_session","session_login_url":"https://example.com/login","manual_instructions":"Complete provider MFA."}
SECRET="synthetic-private-key-never-print"

class SessionInterfaces(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.s=Service(self.temp.name)
        self.s.save_connection({"source_id":"custom_rest","credentials":{"api_key":SECRET},"entitlement":ENTITLEMENT,"session_auth":AUTH})

    def server(self):
        server,_=make_server(0,self.temp.name)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join()))
        base="http://127.0.0.1:"+str(server.server_port);token=api_token(self.s.store)
        def request(path,body=None,auth=True,origin=None,method=None):
            headers={"Authorization":"Bearer "+token} if auth else {}
            if body is not None:headers["Content-Type"]="application/json"
            if origin:headers["Origin"]=origin
            req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method)
            with urllib.request.urlopen(req,timeout=5) as response:return json.load(response)
        return request

    def test_checklist_requires_auth_and_same_origin_without_confirming_on_rejection(self):
        request=self.server()
        for body in (None,{"probe":True}):
            with self.assertRaises(urllib.error.HTTPError) as rejected:request('/api/session-setup',body,auth=False)
            code=rejected.exception.code;rejected.exception.close()
            self.assertEqual(code,401 if body is None else 403)
        with self.assertRaises(urllib.error.HTTPError) as rejected:request('/api/session-setup',{"confirm_source_id":"custom_rest"},origin="https://untrusted.example")
        self.assertEqual(rejected.exception.code,403);rejected.exception.close()
        report=request('/api/session-setup');self.assertEqual(report['pending_count'],1)
        self.assertEqual(report['entries'][0]['status'],'needs_signin')

    def test_public_metadata_and_manual_confirmation_never_publish_saved_secret(self):
        request=self.server();metadata=request('/api/connections')
        self.assertEqual(metadata['connections'][0]['session_auth'],AUTH)
        report=request('/api/session-setup',{"confirm_source_id":"custom_rest"})
        self.assertEqual(report['pending_count'],0);self.assertEqual(report['entries'][0]['verification'],'manual')
        self.assertEqual(report['entries'][0]['status'],'manual_confirmed')
        self.assertNotIn(SECRET,json.dumps((metadata,report)))

    def test_delete_clears_custom_feed_signin_profile(self):
        request=self.server();request('/api/connections/custom_rest',method='DELETE')
        self.assertEqual(request('/api/session-setup')['entries'],[])
        self.s.save_connection({"source_id":"custom_rest","credentials":{},"entitlement":ENTITLEMENT})
        self.assertEqual(self.s.connections()[0]['session_auth']['auth_kind'],'none')

    def test_terminal_opens_with_complete_checklist_before_research_prompt(self):
        output=io.StringIO()
        with patch('builtins.input',return_value='exit'),redirect_stdout(output):
            cli.execute(cli.parser().parse_args(['--home',self.temp.name,'shell']))
        text=output.getvalue();self.assertIn('1 pending',text);self.assertIn(AUTH['session_login_url'],text)
        self.assertLess(text.index('Session sign-ins'),text.index('research shell'))
        self.assertNotIn(SECRET,text)

    def test_terminal_metadata_edit_preserves_saved_key_and_permission(self):
        output=io.StringIO();changed=dict(AUTH,session_login_url='https://example.com/new-login')
        with patch('getpass.getpass',return_value=''),patch('builtins.input') as questions,redirect_stdout(output):
            cli.configure(self.s,'custom_rest',changed)
        questions.assert_not_called();self.assertEqual(self.s.store.credentials('custom_rest')['api_key'],SECRET)
        self.assertEqual(self.s.connections()[0]['session_auth'],changed);self.assertNotIn(SECRET,output.getvalue())

if __name__=='__main__':unittest.main()
