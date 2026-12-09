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

    def test_home_environment_precedes_adjacent_file_and_import_copies_stay_in_home(self):
        path=self.root/'config.json';path.write_text(json.dumps(document()))
        (self.root/'.env').write_text('FRED_API_KEY=adjacent-unused',encoding='utf-8')
        chosen=self.s.store.home/'.env';chosen.write_text('FRED_API_KEY='+SECRET,encoding='utf-8')
        before=chosen.read_bytes()
        result=config.import_file(self.s,path)
        self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)
        self.assertTrue(result['config_import']['files_saved'])
        copies=list((self.s.store.home/'config/imports').glob('*/QuantLab2.api-config.json'))
        self.assertEqual(len(copies),1)
        self.assertEqual(json.loads(copies[0].read_text())['env_file'],'.env')
        self.assertEqual((copies[0].parent/'.env').read_bytes(),before)
        self.assertEqual(chosen.read_bytes(),before)
        self.assertNotIn(SECRET,json.dumps(result))
        from scripts.package_release import public_source_path
        for retained in (copies[0],copies[0].parent/'.env'):
            self.assertFalse(public_source_path(Path('examples')/retained.relative_to(self.s.store.home)))

    def test_development_environment_fallback_only_when_chosen_home_file_is_absent(self):
        app=self.root/'checkout';app.mkdir()
        (app/'.env').write_text('FRED_API_KEY='+SECRET,encoding='utf-8')
        doc=document();doc.pop('env_file');path=self.root/'config.json';path.write_text(json.dumps(doc))
        with patch.object(config.user_paths,'ROOT',app):
            result=config.import_file(self.s,path,dry_run=True)
            self.assertTrue(result['valid'])
            self.assertFalse((self.s.store.home/'config/imports').exists())
            self.assertFalse((self.s.store.home/'.env').exists())
            config.import_file(self.s,path)
            self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)
            (self.s.store.home/'.env').write_text('FRED_API_KEY=chosen-home',encoding='utf-8')
            config.import_file(self.s,path)
            self.assertEqual(self.s.store.credentials('fred')['api_key'],'chosen-home')
        self.assertEqual((app/'.env').read_text(),'FRED_API_KEY='+SECRET)

    def test_private_copy_collision_is_preflighted_before_credentials_change(self):
        variables={'FRED_API_KEY':SECRET}
        plan=config._retention_plan(self.s.store.home,document(),None,variables)
        target,_=plan[0];target.parent.mkdir(parents=True);target.write_text('keep existing file',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'not replaced'):
            config.import_document(self.s,document(),environment=variables)
        self.assertEqual(self.s.connections(),[])
        self.assertEqual(target.read_text(),'keep existing file')

    def test_late_copy_io_failure_reports_saved_credentials_and_copy_warning(self):
        with patch.object(config,'_private_new_file',side_effect=OSError('do not echo '+SECRET)):
            result=config.import_document(self.s,document(),env_text='FRED_API_KEY='+SECRET)
        self.assertTrue(result['setup_complete'])
        self.assertFalse(result['config_import']['files_saved'])
        self.assertIn('Connections were saved',result['config_import']['files_warning'])
        self.assertEqual(self.s.store.credentials('fred')['api_key'],SECRET)
        self.assertNotIn(SECRET,json.dumps(result))

if __name__=='__main__':unittest.main()
