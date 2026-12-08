import base64
import contextlib
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error, request

from quantlab import document_data as docs
from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import digest


UA={'user_agent':'QuantLab2 qa@example.invalid'}
HTML=b'''<html><head><title>Hidden metadata</title><script>doNotRun()</script></head><body>
<h1>SIMULATED earnings</h1><p>Revenue <b>USD 100 million</b>.</p><div hidden>secret-hidden</div>
<div style="display: none">not-visible</div><ix:hidden>future-hidden</ix:hidden>
<table><tr><th>Item</th><th>USD million</th></tr><tr><td>Income</td><td>20</td></tr></table></body></html>'''
RECENT={'accessionNumber':['0000320193-25-000001','0000320193-25-000002'],'filingDate':['2025-01-02','2025-01-03'],
        'acceptanceDateTime':['2025-01-02T12:00:00Z','2025-01-03T12:00:00Z'],'form':['10-Q','10-Q/A'],
        'primaryDocument':['report.htm','amendment.htm'],'reportDate':['2024-12-31','2024-12-31'],
        'primaryDocDescription':['Quarterly results','Amended quarterly results'],'isXBRL':[1,1],'isInlineXBRL':[1,1],'items':['','']}
SUBMISSIONS={'cik':320193,'name':'CURRENT SIMULATED ISSUER','filings':{'recent':RECENT,'files':[{'name':'CIK0000320193-submissions-001.json'}]}}
INDEX={'directory':{'item':[{'name':'report.htm'},{'name':'amendment.htm'},{'name':'ex99-1.htm'}]}}


def synthetic_pdf():
    pages=[b'BT /F1 12 Tf 72 720 Td (SIMULATED EARNINGS) Tj 0 -18 Td (Revenue USD 100 million.) Tj ET',
           b'BT /F1 12 Tf 72 720 Td (SIMULATED SECOND PAGE) Tj 0 -18 Td (Income USD 20 million.) Tj ET']
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Count 2 /Kids [3 0 R 5 0 R] >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 4 0 R >>',
        b'<< /Length '+str(len(pages[0])).encode()+b' >>\nstream\n'+pages[0]+b'\nendstream',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>',
        b'<< /Length '+str(len(pages[1])).encode()+b' >>\nstream\n'+pages[1]+b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    pdf=bytearray(b'%PDF-1.4\n');offsets=[]
    for n,item in enumerate(objects,1):
        offsets.append(len(pdf));pdf.extend(str(n).encode()+b' 0 obj\n'+item+b'\nendobj\n')
    xref=len(pdf);pdf.extend(b'xref\n0 8\n0000000000 65535 f \n')
    for offset in offsets:pdf.extend(f'{offset:010d} 00000 n \n'.encode())
    pdf.extend(b'trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n'+str(xref).encode()+b'\n%%EOF\n')
    return bytes(pdf)


class DocumentSourceTests(unittest.TestCase):
    def sec(self, params=None, submissions=None):
        with patch('quantlab.document_data._sec_json',side_effect=[deepcopy(submissions or SUBMISSIONS),deepcopy(INDEX)]) as metadata,patch('quantlab.document_data._download',return_value=(HTML,'text/html; charset=utf-8')) as download:
            result=docs.fetch('sec_archive',{'mode':'filing_text','cik':'320193',**(params or {})},UA)
        return result,metadata,download

    def test_full_filing_text_retains_document_accession_clocks_and_separate_xbrl_contract(self):
        result,metadata,download=self.sec()
        text=''.join(row['text'] for row in result['records'])
        self.assertIn('USD 100 million',text);self.assertIn('Income\t20',text)
        for hidden in ['doNotRun','secret-hidden','not-visible','future-hidden','Hidden metadata']:self.assertNotIn(hidden,text)
        row=result['records'][0]
        self.assertEqual(row['cik'],'0000320193');self.assertEqual(row['accession'],RECENT['accessionNumber'][0])
        self.assertEqual(row['accepted_at'],'2025-01-02T12:00:00+00:00')
        self.assertEqual(row['filed_date'],'2025-01-02');self.assertEqual(row['report_period'],'2024-12-31')
        self.assertNotEqual(row['available_at'],row['accepted_at'])
        self.assertIsNone(row['financial_unit']);self.assertEqual(row['related_facts_source_id'],'sec_companyfacts')
        self.assertEqual(base64.b64decode(result['raw']['asset_base64']),HTML)
        self.assertEqual(result['provenance']['document_sha256'],hashlib.sha256(HTML).hexdigest())
        self.assertNotIn(UA['user_agent'],json.dumps(result))
        self.assertTrue(download.call_args.kwargs['sec'])
        self.assertIn('/320193/000032019325000001/report.htm',download.call_args.args[0])

    def test_amendment_and_earnings_exhibit_are_explicit_accession_bound_documents(self):
        original,_,_=self.sec()
        amendment,_,_=self.sec({'accession':RECENT['accessionNumber'][1]})
        exhibit,_,download=self.sec({'accession':RECENT['accessionNumber'][0],'filename':'ex99-1.htm'})
        self.assertFalse(original['records'][0]['is_amendment'])
        self.assertTrue(amendment['records'][0]['is_amendment'])
        self.assertNotEqual(original['records'][0]['document_id'],amendment['records'][0]['document_id'])
        self.assertEqual(amendment['records'][0]['report_period'],original['records'][0]['report_period'])
        self.assertTrue(download.call_args.args[0].endswith('/ex99-1.htm'))
        self.assertNotEqual(exhibit['records'][0]['document_id'],original['records'][0]['document_id'])

    def test_historical_shards_require_issuer_listed_names_and_no_hidden_history_sweep(self):
        with patch('quantlab.document_data._sec_json',side_effect=[deepcopy(SUBMISSIONS),deepcopy(RECENT),deepcopy(INDEX)]) as metadata,patch('quantlab.document_data._download',return_value=(HTML,'text/html')):
            result=docs.fetch('sec_archive',{'mode':'filing_text','cik':'320193','submissions_file':'CIK0000320193-submissions-001.json'},UA)
        self.assertEqual(metadata.call_count,3)
        self.assertIn('submissions-001.json',metadata.call_args_list[1].args[0])
        self.assertTrue(result['records'])
        with patch('quantlab.document_data._sec_json',return_value=deepcopy(SUBMISSIONS)),patch('quantlab.document_data._download',side_effect=AssertionError('No download')):
            with self.assertRaises(ConnectorError):docs.fetch('sec_archive',{'mode':'filing_text','cik':'320193','submissions_file':'CIK9999999999-submissions-001.json'},UA)

    def test_bad_issuer_arrays_filenames_or_identity_do_not_download(self):
        bad=deepcopy(SUBMISSIONS);bad['filings']['recent']['filingDate']=[]
        for params,submissions in [({'filename':'../report.htm'},SUBMISSIONS),({'filename':'not-listed.htm'},SUBMISSIONS),({},bad),({},dict(SUBMISSIONS,cik=1))]:
            with self.subTest(params=params),patch('quantlab.document_data._sec_json',side_effect=[deepcopy(submissions),deepcopy(INDEX)]),patch('quantlab.document_data._download',side_effect=AssertionError('No download')):
                with self.assertRaises(ConnectorError):docs.fetch('sec_archive',{'mode':'document','cik':'320193',**params},UA)

    def test_sec_error_html_is_not_accepted_as_an_earnings_document(self):
        error=b'<html><title>SEC.gov | Request Rate Threshold Exceeded</title><p>Not a filing</p></html>'
        with patch('quantlab.document_data._sec_json',side_effect=[deepcopy(SUBMISSIONS),deepcopy(INDEX)]),patch('quantlab.document_data._download',return_value=(error,'text/html')):
            with self.assertRaisesRegex(ConnectorError,'access/error page'):docs.fetch('sec_archive',{'mode':'filing_text','cik':'320193'},UA)

    def test_issuer_document_does_not_infer_cik_or_forward_sec_identity(self):
        with patch('quantlab.document_data._safe_public_url',side_effect=lambda url:url),patch('quantlab.document_data._download',return_value=(HTML,'text/html')) as download:
            result=docs.fetch('issuer_ir',{'mode':'document','url':'https://issuer.example/report.html','title':'Selected report'})
        self.assertEqual(download.call_args.args,('https://issuer.example/report.html',))
        self.assertIsNone(result['records'][0]['cik']);self.assertIsNone(result['records'][0]['accepted_at'])
        with patch('quantlab.document_data._download',side_effect=AssertionError('No query')):
            for body in [{'mode':'document','url':'https://issuer.example/doc.pdf?api_key=private'}, {'mode':'document','url':'https://issuer.example/report.html','path':'C:/secret'}]:
                with self.assertRaises(ConnectorError):docs.fetch('issuer_ir',body)
            with self.assertRaises(ConnectorError):docs.fetch('issuer_ir',{'mode':'document','url':'https://issuer.example/doc.pdf'},UA)

    def test_pdf_is_exact_retained_data_until_explicit_extraction_and_html_depth_is_bounded(self):
        pdf=synthetic_pdf()
        with patch('quantlab.document_data._safe_public_url',side_effect=lambda url:url),patch('quantlab.document_data._download',return_value=(pdf,'application/pdf')):
            result=docs.fetch('issuer_ir',{'mode':'document','url':'https://issuer.example/report.pdf'})
        self.assertIsNone(result['records'][0]['text'])
        self.assertEqual(base64.b64decode(result['raw']['asset_base64']),pdf)
        with self.assertRaises(ConnectorError):docs._text(b'<div>'*300+b'text'+b'</div>'*300,'text/html')


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix='quantlab-document-');self.addCleanup(folder.cleanup)
        self.home=Path(folder.name);self.service=Service(self.home)

    def test_imported_html_to_builtin_text_reopens_with_parent_hashes_and_unknown_clocks(self):
        parent=self.service.import_research_file(HTML,'fixture.html',simulated=True)
        with patch('quantlab.research_runtime.run_script',side_effect=AssertionError('HTML needs no container')):
            result=self.service.extract_document({'dataset_id':parent['id']})
        self.assertIn('USD 100 million',result['records'][0]['text'])
        self.assertIsNone(result['records'][0]['available_at']);self.assertIsNone(result['script_id'])
        self.assertEqual(result['extraction']['parent']['raw_hash'],parent['raw_hash'])
        self.assertTrue(result['dataset']['simulated'])
        self.assertEqual(docs.get_extraction(self.service.store,result['dataset']['id'])['extraction'],result['extraction'])
        path=self.home/'blobs'/(parent['raw_hash']+'.json');path.write_bytes(b'{}')
        with self.assertRaises(RuntimeError):docs.get_extraction(self.service.store,result['dataset']['id'])

    def test_extraction_rejects_other_formats_paths_unknown_fields_and_bad_page_controls_before_runtime(self):
        parent=self.service.import_research_file(b'a,b\n1,2\n','data.csv')
        cases=[{'dataset_id':parent['id']},{'dataset_id':'../bad'},{'dataset_id':parent['id'],'path':'C:/private'},
               {'dataset_id':parent['id'],'start_page':True},{'dataset_id':parent['id'],'max_pages':101}]
        with patch('quantlab.research_runtime.run_script',side_effect=AssertionError('No runtime')):
            for body in cases:
                with self.subTest(body=body),self.assertRaises((ValueError,RuntimeError)):self.service.extract_document(body)

    def test_public_file_text_uses_the_same_verified_intake_and_extraction(self):
        from quantlab.research_files import prepare_file
        parent=self.service.store.save_dataset(prepare_file(HTML,filename='official.html',source_id='public_file'))
        result=self.service.extract_document({'dataset_id':parent['id']})
        self.assertEqual(result['extraction']['parent']['source_id'],'public_file')
        self.assertIn('USD 100 million',result['records'][0]['text'])
        self.assertIsNone(result['records'][0]['available_at'])
        self.assertEqual(docs.asset(self.service.store,parent['id'])[1],HTML)

    def test_html_replay_is_offline_and_exact_and_rejects_changed_extractor(self):
        parent=self.service.import_research_file(HTML,'fixture.html',simulated=True)
        original=self.service.extract_document({'dataset_id':parent['id'],'max_pages':2})
        with patch('quantlab.document_data.fetch',side_effect=AssertionError('Replay must not fetch')):
            replay=docs.reproduce(self.service.store,original['dataset']['id'])
        self.assertTrue(replay['matches']);self.assertTrue(replay['records_match'])
        self.assertEqual(replay['provider_requests'],0)
        self.assertEqual(replay['evidence']['parent']['raw_hash'],parent['raw_hash'])
        rerun=docs.get_extraction(self.service.store,replay['evidence']['rerun_dataset_id'])
        self.assertEqual(rerun['records'],original['records'])
        changed=self.home/'changed-extractor.py';changed.write_bytes(Path(docs.__file__).read_bytes()+b'\n# changed\n')
        with patch.object(docs,'__file__',str(changed)),patch('quantlab.document_data.extract',side_effect=AssertionError('Reject before extraction')):
            with self.assertRaisesRegex(RuntimeError,'implementation changed'):docs.reproduce(self.service.store,original['dataset']['id'])

    def test_text_feature_preview_consumes_builtin_text_without_user_authored_parser(self):
        parent=self.service.import_research_file(HTML,'fixture.html',simulated=True)
        result=self.service.extract_document({'dataset_id':parent['id']})
        preview=self.service.text_features({'action':'preview','dataset_ids':[result['dataset']['id']],'text_fields':['text'],'identifier_field':'document_id'})
        self.assertTrue(preview)
        self.assertIn(result['dataset']['id'],json.dumps(preview))

    def test_project_links_original_document_and_rejects_parent_tampering(self):
        parent=self.service.import_research_file(HTML,'fixture.html',simulated=True)
        result=self.service.extract_document({'dataset_id':parent['id']})
        project=self.service.projects({'name':'SIMULATED document graph','hypothesis':'Trace the evidence',
            'artifacts':[{'kind':'dataset','id':result['dataset']['id']}]})
        nodes={row['id']:row for row in project['artifact_graph']}
        self.assertIn(parent['id'],nodes)
        self.assertEqual(nodes[parent['id']]['hashes']['raw_hash'],parent['raw_hash'])
        (self.home/'blobs'/(parent['raw_hash']+'.json')).write_bytes(b'{}')
        with self.assertRaises(RuntimeError):self.service.project(project['project_id'])

    def test_cli_extract_document_uses_saved_id_and_same_frozen_output_hash(self):
        parent=self.service.import_research_file(HTML,'fixture.html',simulated=True)
        capture=io.StringIO()
        with contextlib.redirect_stdout(capture):
            execute(parser().parse_args(['--home',str(self.home),'extract-document',parent['id'],'--start-page','1','--max-pages','2']))
        result=json.loads(capture.getvalue())
        again=LocalClient(self.home).extract_document(parent['id'],max_pages=2)
        self.assertEqual(result['extraction']['output_hash'],again['extraction']['output_hash'])

    def test_authenticated_http_and_sdk_extraction_run_only_after_origin_checks(self):
        parent=self.service.import_research_file(HTML,'fixture.html')
        server,_=make_server(0,self.home);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join()))
        base='http://127.0.0.1:'+str(server.server_port);token=api_token(self.service.store)
        path='/api/research/documents/extract';body=json.dumps({'dataset_id':parent['id']}).encode()
        for headers,status in [({'X-QuantLab-Client':'dashboard'},401),({'Authorization':'Bearer '+token,'Origin':'https://evil.example'},403),({'Cookie':'quantlab_session='+token},403)]:
            with self.subTest(headers=list(headers)),self.assertRaises(error.HTTPError) as caught:
                request.urlopen(request.Request(base+path,data=body,headers={'Content-Type':'application/json',**headers}),timeout=10)
            code=caught.exception.code;caught.exception.close();self.assertEqual(code,status)
        result=APIClient(base,token).extract_document(parent['id'])
        self.assertIn('USD 100 million',result['records'][0]['text'])
        again=LocalClient(self.home).extract_document(parent['id'])
        self.assertEqual(result['extraction']['output_hash'],again['extraction']['output_hash'])


@unittest.skipUnless(os.environ.get('QUANTLAB_RESEARCH_LIVE_HOME'),'explicitly built Docker image required')
class DigitalPDFTests(unittest.TestCase):
    def test_actual_pdf_pages_spans_unknown_clocks_and_original_image_replay(self):
        with tempfile.TemporaryDirectory(prefix='quantlab-pdf-live-') as folder:
            home=Path(folder);receipt=home/'research-runtime/image-receipt.json';receipt.parent.mkdir()
            shutil.copyfile(Path(os.environ['QUANTLAB_RESEARCH_LIVE_HOME'])/'research-runtime/image-receipt.json',receipt)
            service=Service(home);parent=service.import_research_file(synthetic_pdf(),'SIMULATED.pdf',simulated=True)
            result=service.extract_document({'dataset_id':parent['id'],'start_page':1,'max_pages':2})
            self.assertEqual(len(result['records']),2)
            self.assertEqual([row['page'] for row in result['records']],[1,2])
            self.assertTrue(all(row['available_at'] is None for row in result['records']))
            self.assertIn('Revenue USD 100 million',result['records'][0]['text'])
            for row in result['records']:
                self.assertEqual(row['char_end'],len(row['text']))
                for span in row['spans']:self.assertNotIn('\n',row['text'][span['start']:span['end']])
            self.assertEqual(docs.get_extraction(service.store,result['dataset']['id'])['records'],result['records'])
            with patch('quantlab.document_data.fetch',side_effect=AssertionError('Replay must not fetch')):
                replay=docs.reproduce(service.store,result['dataset']['id'])
            self.assertTrue(replay['matches']);self.assertTrue(replay['outputs_match'])
            self.assertEqual(replay['provider_requests'],0)
            self.assertEqual(replay['evidence']['image_id'],service.research_script(result['script_id'])['image_id'])


ConnectorError=docs.ConnectorError
