"""Config import boundaries: local references, no secret echo, safe batch saves."""
import io,json,os,tempfile,unittest
from pathlib import Path
from contextlib import redirect_stdout,redirect_stderr
from unittest.mock import patch
from quantlab.service import Service
from quantlab import setup_config as config,cli

ENT={'personal_use':True,'storage':True,'display':True,'redistribution':False}
SECRET='SYNTHETIC-CONFIG-PRIVATE-KEY'

def document():
    return {'schema':config.SCHEMA,'env_file':'.env','sources':[{'source_id':'fred','credentials':{'api_key':{'env':'FRED_API_KEY'}}},{'source_id':'bank_of_canada','credentials':{}}],'entitlement':ENT}

class SetupConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=Service(self.root/'state')

    def test_env_refs_import_all_sources_without_returning_keys(self):
        result=config.import_document(self.s,document(),env_text='FRED_API_KEY="'+SECRET+'"\n')
        self.assertTrue(result['setup_complete']);self.assertEqual(result['config_import']['source_count'],2)
        self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)
        self.assertNotIn(SECRET,json.dumps(result));self.assertEqual(len(self.s.connections()),2)

    def test_browser_path_hint_and_server_environment_are_never_read(self):
        doc=document();doc['env_file']=str(self.root/'private.env');Path(doc['env_file']).write_text('FRED_API_KEY='+SECRET)
        with patch.dict(os.environ,{'FRED_API_KEY':SECRET}),self.assertRaisesRegex(ValueError,'Missing setup environment'):
            config.import_document(self.s,doc)
        self.assertEqual(self.s.connections(),[])

    def test_local_file_resolves_environment_relative_to_its_own_directory(self):
        folder=self.root/'config folder';folder.mkdir();p=folder/'my setup.json';p.write_text(json.dumps(document()));(folder/'.env').write_text('FRED_API_KEY='+SECRET)
        result=config.import_file(self.s,p,dry_run=True)
        self.assertTrue(result['valid']);self.assertEqual(result['env_references_resolved'],1)
        self.assertEqual(self.s.connections(),[]);self.assertFalse(self.s.store.setting('setup_complete',False))
        config.import_file(self.s,p);self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)

    def test_late_invalid_source_does_not_save_earlier_valid_key(self):
        doc=document();doc['sources'].append({'source_id':'unknown_provider','credentials':{}})
        with self.assertRaises(ValueError):config.import_document(self.s,doc,env_text='FRED_API_KEY='+SECRET)
        self.assertEqual(self.s.connections(),[])

    def test_missing_env_and_invalid_json_do_not_echo_input_values(self):
        for text in ('{"schema":1,"schema":2}','{"sources":NaN}','{ "password": "'+SECRET+'"'):
            with self.assertRaises(ValueError) as caught:config.parse_document(text)
            self.assertNotIn(SECRET,str(caught.exception))
        with self.assertRaisesRegex(ValueError,'FRED_API_KEY'):config.import_document(self.s,document())

    def test_strict_schema_and_credential_types(self):
        for changed in ({'schema':'unknown'},{'sources':[]},{'unknown':SECRET},{'sources':[{'source_id':'fred','credentials':{'api_key':{'env':'BAD NAME'}}}]}):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                config.import_document(self.s,document()|changed,env_text='FRED_API_KEY='+SECRET)
        self.assertEqual(self.s.connections(),[])

    def test_env_parser_has_no_shell_or_variable_expansion(self):
        text='export FRED_API_KEY="$(never-run)${ALSO_LITERAL}"\n# comment\nOTHER=literal\n'
        parsed=config.parse_env(text);self.assertEqual(parsed['FRED_API_KEY'],'$(never-run)${ALSO_LITERAL}')
        for invalid in ('A=1\nA=2','missing equals','A="unclosed','A=one\x00two'):
            with self.assertRaises(ValueError):config.parse_env(invalid)

    def test_literal_config_and_existing_saved_keys_are_preserved(self):
        config.import_document(self.s,document(),env_text='FRED_API_KEY='+SECRET)
        doc=document();doc['sources'][0]['credentials']={}
        result=config.import_document(self.s,doc);self.assertTrue(result['setup_complete'])
        self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)

    def test_cli_dry_run_and_import_emit_no_secrets(self):
        p=self.root/'config.json';p.write_text(json.dumps(document()));(self.root/'.env').write_text('FRED_API_KEY='+SECRET)
        for dry in (True,False):
            out=io.StringIO();err=io.StringIO();args=['--home',str(self.s.store.home),'setup','--config',str(p)]+(['--dry-run'] if dry else [])
            with redirect_stdout(out),redirect_stderr(err):code=cli.main(args)
            self.assertEqual(code,0,err.getvalue());self.assertNotIn(SECRET,out.getvalue()+err.getvalue())
        self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)

    def test_local_only_is_explicit_and_does_not_remove_connections(self):
        config.import_document(self.s,document(),env_text='FRED_API_KEY='+SECRET)
        for dry in (False,True):
            with self.assertRaisesRegex(ValueError,'empty sources list'):
                config.import_document(self.s,document()|{'local_only':True},env_text='FRED_API_KEY='+SECRET,dry_run=dry)
        result=config.import_document(self.s,{'schema':config.SCHEMA,'sources':[],'local_only':True})
        self.assertTrue(result['setup_complete']);self.assertEqual(len(self.s.connections()),2)

if __name__=='__main__':unittest.main()
