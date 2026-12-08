import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error, request

from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import canonical, digest


class ResearchExportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = Service(self.home)
        self.code = "# Étude\r\nprint('CAD')\r\n"
        self.params = {"threshold": 2, "label": "synthetic example"}
        self.dataset = self.service.store.save_dataset({"source_id":"test","simulated":True,
            "raw":{"source":"frozen"},"records":[{"value":1,"available_at":None}]},"Input")
        self.draft = self.service.save_research_script({"code":self.code,"inputs":self.params,"dataset_ids":[self.dataset['id']]})

    def test_export_preserves_exact_source_and_frozen_inputs_without_running_or_reading_credentials(self):
        with (patch('quantlab.research_runtime.run_script', side_effect=AssertionError('No execution')),
              patch.object(self.service.store,'credentials',side_effect=AssertionError('No provider secret read'))):
            exported = self.service.export_research_script(self.draft['id'])
            again = LocalClient(self.home).export_research_script(self.draft['id'])
        self.assertEqual(exported,again)
        self.assertEqual(exported['content'].encode('utf-8'),self.code.encode('utf-8'))
        self.assertEqual(exported['sha256'],hashlib.sha256(self.code.encode('utf-8')).hexdigest())
        manifest = exported['manifest']
        self.assertEqual(manifest['inputs'],self.params)
        self.assertEqual(manifest['datasets'][0]['records_hash'],self.dataset['records_hash'])
        self.assertEqual(manifest['script_receipt_hash'],self.draft['receipt_hash'])
        self.assertEqual(manifest['manifest_sha256'],digest({k:v for k,v in manifest.items() if k!='manifest_sha256'}))
        self.assertEqual(exported['manifest_json'].encode('utf-8'),canonical(manifest))
        self.assertNotIn('data_base64',exported['manifest_json'])
        self.assertEqual(len(self.service.store.datasets()),1)

    def test_all_three_languages_have_portable_filenames(self):
        for language, extension in [('python','py'),('cpp','cpp'),('sql','sql')]:
            saved = self.service.save_research_script({'language':language,'code':'// source','name':'../CON; unsafe title'})
            exported = self.service.export_research_script(saved['id'])
            self.assertEqual(exported['filename'],'research-'+saved['id'][:12]+'.'+extension)
            self.assertNotIn('..',exported['filename'])

    def test_cli_writes_exact_new_files_and_preserves_existing_outputs(self):
        target = self.home/'export.py'
        capture = io.StringIO()
        arguments = ['--home',str(self.home),'research-export',self.draft['id'],'--output',str(target)]
        with contextlib.redirect_stdout(capture):
            execute(parser().parse_args(arguments))
        self.assertEqual(target.read_bytes(),self.code.encode('utf-8'))
        saved = json.loads(capture.getvalue())
        manifest = Path(saved['manifest_output']).read_bytes()
        self.assertEqual(manifest,canonical(saved['manifest']))
        with self.assertRaisesRegex(ValueError,'new output'):
            execute(parser().parse_args(arguments))
        self.assertEqual(target.read_bytes(),self.code.encode('utf-8'))
        self.assertEqual(Path(saved['manifest_output']).read_bytes(),manifest)

    def test_tampered_source_is_not_exported_under_the_original_identity(self):
        path = self.home/'blobs'/(self.draft['source_blob_hash']+'.json')
        path.write_bytes(b'{}')
        with self.assertRaises(RuntimeError):
            self.service.export_research_script(self.draft['id'])

    def test_http_export_authentication_and_exact_route(self):
        server, _ = make_server(0,self.home)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            base = 'http://127.0.0.1:'+str(server.server_port)
            client = APIClient(base,api_token(self.service.store))
            exported = client.export_research_script(self.draft['id'])
            self.assertEqual(exported['content'],self.code)
            url = base+'/api/research/scripts/'+self.draft['id']+'/export'
            with self.assertRaises(error.HTTPError) as rejected:
                request.urlopen(url)
            self.assertEqual(rejected.exception.code,401)
            rejected.exception.close()
            with self.assertRaises(error.HTTPError) as rejected:
                client.request('/api/research/scripts/'+self.draft['id']+'/extra/export')
            self.assertEqual(rejected.exception.code,400)
            rejected.exception.close()
        finally:
            server.shutdown();server.server_close();thread.join()


if __name__=='__main__':
    unittest.main()
