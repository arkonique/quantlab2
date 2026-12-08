import base64
import contextlib
import hashlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error, request

from quantlab import research_reports
from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import canonical, digest


PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jgZkAAAAASUVORK5CYII=')
ATTACK = '</pre><script src="https://evil.example/x.js">alert(1)</script><img onerror="alert(2)">'


class ReportHTML(HTMLParser):
    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.manifest = ''
        self.in_manifest = False
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag == 'pre' and attrs.get('id') == 'evidence-manifest':
            self.in_manifest = True

    def handle_endtag(self, tag):
        if tag == 'pre':
            self.in_manifest = False

    def handle_data(self, data):
        if self.in_manifest:
            self.manifest += data


class ResearchReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='quantlab-report-')
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = Service(self.home)
        self.store = self.service.store
        self.dataset = self.store.save_dataset({'source_id':'synthetic', 'simulated':True,
            'raw':{'private_source_rows':'PRIVATE-RAW-DO-NOT-EXPORT'},
            'records':[{'price':100,'event_time':'2026-01-01T00:00:00Z','available_at':None}]}, 'SIMULATED input')
        self.runs = [self.service.run({'method':'backtest', 'params':{'prices':[100,110,120,130,140,100,90,110,120],
            'fast':1, 'slow':slow, 'commission_bps':1}, 'hypothesis':'SIMULATED variant '+str(slow)}) for slow in [2,3]]
        self.draft = self.service.save_research_script({'code':'# private source is separate\nprint(1)', 'dataset_ids':[self.dataset['id']]})
        self.plot = self.service.plots({'spec':{'schema':'quantlab2.plot.v1','dataset_id':self.dataset['id'],
            'records_hash':self.dataset['records_hash'],'collection':'records','collection_path':[],
            'type':'line','mappings':{'x':['event_time'],'y':['price']},'options':{'limit':100}},'name':ATTACK})
        self.project = self.service.projects({'name':'SIMULATED report '+ATTACK,'hypothesis':ATTACK,'notes':'Assumptions\n'+ATTACK,
            'artifacts':[{'kind':'dataset','id':self.dataset['id']},{'kind':'script','id':self.draft['id']},
                         {'kind':'plot','id':self.plot['id']},*({'kind':'experiment','id':run['id']} for run in self.runs)]})

    def report(self, revision=1):
        return self.service.project_report(self.project['project_id'],revision)

    def test_exact_revision_comparison_manifest_and_no_provider_or_runtime_access(self):
        with (patch.object(self.store,'credentials',side_effect=AssertionError('No secret read')),
              patch('quantlab.research_runtime.run_script',side_effect=AssertionError('No execution')),
              patch.object(self.service,'fetch',side_effect=AssertionError('No source request'))):
            first = self.report()
            self.service.revise_project(self.project['project_id'],{'expected_revision':1,'notes':'Later revision'})
            again = LocalClient(self.home).project_report(self.project['project_id'],1)
        self.assertEqual(first,again)
        self.assertEqual(first['sha256'],hashlib.sha256(first['content'].encode()).hexdigest())
        manifest = first['manifest']
        self.assertEqual(first['manifest_json'].encode(),canonical(manifest))
        self.assertEqual(manifest['manifest_sha256'],digest({k:v for k,v in manifest.items() if k!='manifest_sha256'}))
        self.assertEqual(manifest['project']['receipt_hash'],self.project['receipt_hash'])
        self.assertEqual(manifest['plots'][0]['spec_hash'],self.plot['spec_hash'])
        self.assertEqual(len(manifest['comparison']['variants']),2)
        self.assertIn(['slow'],manifest['comparison']['differing_parameters'])
        for variant in manifest['comparison']['variants']:
            run = next(run for run in self.runs if run['id']==variant['experiment_id'])
            self.assertEqual(variant['params_hash'],digest(run['params']))
            self.assertEqual(variant['params']['prices'],{'omitted':True,'kind':'array','length':9,'sha256':digest(run['params']['prices'])})
        self.assertNotIn('PRIVATE-RAW-DO-NOT-EXPORT',first['content'])
        self.assertNotIn('private source is separate',first['content'])
        self.assertTrue(manifest['numeric_series'])

    def test_html_is_offline_inert_and_canonical_manifest_survives_escaping(self):
        result = self.report()
        parsed = ReportHTML(result['content'])
        self.assertEqual(parsed.manifest,result['manifest_json'])
        self.assertEqual(json.loads(parsed.manifest),result['manifest'])
        self.assertIn('&lt;script',result['content'])
        self.assertFalse({'script','iframe','object','embed','link','form'} & {tag for tag,attrs in parsed.tags})
        for tag,attrs in parsed.tags:
            self.assertFalse(any(key.lower().startswith('on') for key in attrs))
            for key in ['href','src']:
                if key in attrs:
                    self.assertTrue(attrs[key].startswith('data:'),(tag,attrs))
        csp = next(attrs['content'] for tag,attrs in parsed.tags if tag=='meta' and attrs.get('http-equiv')=='Content-Security-Policy')
        self.assertIn("default-src 'none'",csp)
        self.assertNotIn('script-src',csp)

    def test_actual_verified_image_bytes_and_output_download_are_embedded(self):
        runtime_receipt = {'status':'succeeded','stdout':'','stderr':'','metrics':{}}
        runtime_receipt['receipt_hash'] = digest(runtime_receipt)
        outputs = [{'name':'figure.png','data':PNG,'media_type':'image/png','sha256':hashlib.sha256(PNG).hexdigest(),'kind':'file'},
                   {'name':'summary.txt','data':b'SIMULATED output','media_type':'text/plain','sha256':hashlib.sha256(b'SIMULATED output').hexdigest(),'kind':'file'}]
        with patch('quantlab.research_runtime.run_script',return_value={'receipt':runtime_receipt,'artifacts':outputs}):
            saved = self.service.run_research_script({'code':'# controlled test runtime output','dataset_ids':[self.dataset['id']]})
        project = self.service.revise_project(self.project['project_id'],{'expected_revision':1,
            'artifacts':self.project['artifacts']+[{'kind':'script','id':saved['id']}]})
        result = self.report(project['revision'])
        self.assertEqual(result['manifest']['coverage']['embedded_figures'],1)
        self.assertEqual(result['manifest']['coverage']['embedded_downloads'],2)
        images = [attrs for tag,attrs in ReportHTML(result['content']).tags if tag=='img']
        self.assertEqual(len(images),1)
        self.assertEqual(base64.b64decode(images[0]['src'].split(',',1)[1]),PNG)
        original = saved['artifacts'][0]
        (self.home/'blobs'/(original['blob_hash']+'.json')).write_bytes(b'{}')
        with self.assertRaises((ValueError,RuntimeError,KeyError)):
            self.report(project['revision'])

    def test_embedding_and_output_caps_are_explicit_not_active_content_fallbacks(self):
        with patch.object(research_reports,'MAX_EMBEDDED_BYTES',0):
            result = self.report()
        self.assertEqual(result['manifest']['coverage']['embedded_bytes'],0)
        with patch.object(research_reports,'MAX_BYTES',100):
            with self.assertRaisesRegex(ValueError,'16 MiB'):
                self.report()
        self.assertFalse(research_reports._png_or_jpeg(b'<svg onload="alert(1)"/>','image/png'))
        drawing = research_reports._series_svg([1,None,2,3])
        self.assertEqual(drawing.count('<path '),2)
        self.assertNotIn('nan',research_reports._series_svg([1e308,-1e308,0]).lower())

    def test_tampered_plot_or_source_blocks_report_instead_of_exporting_old_identity(self):
        blob = self.home/'blobs'/(self.dataset['records_hash']+'.json')
        blob.write_bytes(b'[]')
        with self.assertRaises(RuntimeError):
            self.report()

    def test_empty_project_and_strict_revision_controls(self):
        empty = self.service.projects({'name':'Unrun hypothesis','hypothesis':'No result yet'})
        result = self.service.project_report(empty['project_id'],1)
        self.assertIsNone(result['manifest']['comparison'])
        self.assertIn('No experiment is linked',result['content'])
        for revision in [True,0,2,'1']:
            with self.assertRaises(ValueError):
                self.service.project_report(empty['project_id'],revision)

    def test_cli_exact_bytes_and_no_clobber_of_either_existing_output(self):
        target = self.home/'report.html'
        args = ['--home',str(self.home),'project-report',self.project['project_id'],'--revision','1','--output',str(target)]
        with contextlib.redirect_stdout(io.StringIO()):
            execute(parser().parse_args(args))
        self.assertEqual(target.read_bytes(),self.report()['content'].encode())
        companion = target.with_name(target.name+'.manifest.json')
        self.assertEqual(companion.read_bytes(),canonical(self.report()['manifest']))
        target.unlink()
        with self.assertRaisesRegex(ValueError,'existing reports'):
            execute(parser().parse_args(args))
        self.assertFalse(target.exists())
        self.assertEqual(companion.read_bytes(),canonical(self.report()['manifest']))

    def test_authenticated_exact_http_route_and_sdk_consistency(self):
        server,_ = make_server(0,self.home)
        thread = threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join()))
        base = 'http://127.0.0.1:'+str(server.server_port)
        api = APIClient(base,api_token(self.store))
        path = '/api/projects/'+self.project['project_id']+'/report'
        with self.assertRaises(error.HTTPError) as caught:
            request.urlopen(base+path,timeout=10)
        self.assertEqual(caught.exception.code,401);caught.exception.close()
        self.assertEqual(api.project_report(self.project['project_id'],1),self.report())
        for query in ['?revision=','?revision=1&revision=1','?revision=-1','?x=1','/extra']:
            with self.subTest(query=query),self.assertRaises(error.HTTPError) as caught:
                api.request(path+query)
            self.assertEqual(caught.exception.code,400);caught.exception.close()


if __name__=='__main__':
    unittest.main()
