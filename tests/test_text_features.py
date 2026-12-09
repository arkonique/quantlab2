from copy import deepcopy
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

from quantlab import text_features as text
from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import make_server, api_token
from quantlab.service import Service
from quantlab.store import digest


class TextFeatureTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix='quantlab-text-features-');self.addCleanup(folder.cleanup)
        self.home=Path(folder.name);self.service=Service(self.home)
        self.body_text=('🧾 Microsoft revenue rose 12% to US$1.2 billion in Q3 2026. '
            'Guidance is C$3 to 5 million. Loss ($0.50). Rates rose 25 bps. '
            'Microsoft did not confirm forecasts on May 5, 2026. '
            '<script>secret(90000)</script> <b>Revenue</b> https://example.test/item/9999')
        self.parent=self.save([{'id':123,'title':'Microsoft earnings','body':self.body_text,'url':'https://example.test/news',
            'event_time':'2026-10-16T13:00:00Z','available_at':'2026-10-16T13:01:00Z',
            'retrieved_at':'2026-10-16T13:02:00Z','known_from':'2026-10-16T13:02:00Z'}])
        self.body={'action':'preview','dataset_ids':[self.parent['id']],'text_fields':['title','body'],
            'identifier_field':'id','url_field':'url','company_aliases':{'MSFT':['Microsoft']},'terms':['revenue','guidance']}

    def save(self,rows,simulated=False):
        return self.service.store.save_dataset({'source_id':'news_fixture','records':rows,'raw':{'source_rows':rows},'simulated':simulated})

    def preview(self,**changes):
        return self.service.text_features(self.body|changes)

    def candidate(self,preview,matched):
        return next(row for row in preview['candidates'] if row['matched_text']==matched)

    def number_review(self,preview,candidate,**changes):
        item={'candidate_id':candidate['id'],'feature_name':'reviewed_metric','unit':'reviewed_unit','entity_id':'MSFT'}|changes
        return {'action':'publish','preview_id':preview['preview_id'],'preview_hash':preview['preview_hash'],'numbers':[item]}

    def test_project_retains_preview_and_original_document_dependencies(self):
        preview=self.preview()
        published=self.service.text_features(self.number_review(preview,self.candidate(preview,'12%')))
        project=self.service.projects({'name':'Retained text evidence','artifacts':[{'kind':'dataset','id':published['id']}]})
        graph={item['id']:item for item in project['artifact_graph']}
        self.assertIn(self.parent['id'],graph)
        self.assertIn(preview['preview_id'],graph)
        self.assertEqual(graph[published['id']]['hashes']['text_preview_hash'],preview['preview_hash'])
        reopened=self.service.project(project['project_id'])
        self.assertEqual(reopened['artifact_graph_hash'],project['artifact_graph_hash'])
        raw=self.home/'blobs'/(self.parent['records_hash']+'.json')
        raw.write_bytes(b'[]')
        with self.assertRaises(RuntimeError):self.service.project(project['project_id'])

    def test_money_percent_magnitude_range_basis_points_and_accounting(self):
        preview=self.preview()
        self.assertEqual(self.candidate(preview,'12%')['value'],12.)
        money=self.candidate(preview,'US$1.2 billion');self.assertEqual((money['value'],money['currency']),(1.2e9,'USD'))
        bounds=self.candidate(preview,'C$3 to 5 million');self.assertEqual((bounds['low'],bounds['high'],bounds['currency']),(3e6,5e6,'CAD'))
        self.assertTrue(bounds['is_range']);self.assertIsNone(bounds['value'])
        loss=self.candidate(preview,'($0.50)');self.assertEqual(loss['value'],-.5);self.assertIsNone(loss['currency'])
        self.assertEqual(loss['unit_hint'],'currency_unresolved')
        self.assertTrue(self.candidate(preview,'25 bps')['basis_points'])
        self.assertEqual(len(preview['candidates']),5)

    def test_exact_unicode_offsets_context_dates_entities_and_html_stay_inert(self):
        preview=self.preview();document=preview['documents'][0]
        self.assertIn('🧾',document['text'])
        self.assertEqual(document['document_sha256'],hashlib.sha256(document['text'].encode()).hexdigest())
        self.assertEqual(document['identifier'],'123')
        for candidate in preview['candidates']:
            self.assertEqual(document['text'][candidate['start']:candidate['end']],candidate['matched_text'])
            self.assertIn(candidate['matched_text'],candidate['context'])
            self.assertNotIn(candidate['value'],(90000.,9999.,2026.))
        self.assertIn('Q3 2026',[item['text'] for item in document['date_mentions']])
        self.assertTrue(all(item['entity_id']=='MSFT' for item in document['company_mentions']))
        self.assertTrue(any(item['negation_hint'] for item in preview['candidates']))
        self.assertTrue(any(item['forecast_hint'] for item in preview['candidates']))

    def test_standard_document_counts_need_no_custom_code_and_survive_saved_config_order(self):
        source=self.save([{'body':'Microsoft Microsoft Apple revenue revenue earnings','available_at':None}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={'MSFT':['Microsoft'],'AAPL':['Apple']})
        definitions={item['label']:item['key'] for item in preview['feature_definitions']}
        key=definitions['Company aliases: MSFT']
        body={'action':'publish','preview_id':preview['preview_id'],'preview_hash':preview['preview_hash'],
              'documents':[{'document_id':preview['documents'][0]['id'],'entity_id':'MSFT','feature_keys':['word_count',key,'term_0_count']}]}
        metadata=self.service.text_features(body)
        rows=self.service.store.dataset(metadata['id'])['records'];values={row['feature']:row['value'] for row in rows}
        self.assertEqual(values[key],2);self.assertEqual(values['term_0_count'],2)
        self.assertTrue(all(row['available_at'] is None and row['unit']=='count' for row in rows))
        self.assertTrue(all('symbol' not in row for row in rows))

    def test_unknown_publication_is_not_replaced_and_source_clocks_are_preserved(self):
        source=self.save([{'body':'Microsoft revenue was USD 3 million','event_time':None,'available_at':None,
                           'retrieved_at':'2026-10-16T13:02:00Z','known_from':'2026-10-16T13:02:00Z'}],simulated=True)
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'])
        candidate=self.candidate(preview,'USD 3 million')
        metadata=self.service.text_features(self.number_review(preview,candidate,unit='USD'))
        row=self.service.store.dataset(metadata['id'])['records'][0]
        self.assertIsNone(row['available_at']);self.assertIsNone(row['event_time'])
        self.assertEqual(row['known_from'],'2026-10-16T13:02:00Z')
        self.assertTrue(metadata['simulated'])
        self.assertEqual(metadata['provenance']['parents'][1]['id'],source['id'])

    def test_review_requires_exact_preview_explicit_units_and_evidenced_entity_period(self):
        preview=self.preview();candidate=self.candidate(preview,'US$1.2 billion')
        for change in ({'preview_hash':'0'*64},{'numbers':[]},
                       {'numbers':[{'candidate_id':candidate['id'],'feature_name':'revenue','entity_id':'MSFT'}]},
                       {'numbers':[{'candidate_id':candidate['id'],'feature_name':'revenue','unit':'USD','entity_id':'invented'}]},
                       {'numbers':[{'candidate_id':candidate['id'],'feature_name':'revenue','unit':'USD','date_mention_id':'invented'}]}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.service.text_features(self.number_review(preview,candidate)|change)
        period=next(item for item in preview['documents'][0]['date_mentions'] if item['kind']=='quarter')
        metadata=self.service.text_features(self.number_review(preview,candidate,unit='USD',date_mention_id=period['id']))
        row=self.service.store.dataset(metadata['id'])['records'][0]
        self.assertEqual(row['period_evidence'],'Q3 2026')
        self.assertEqual(row['event_time'],'2026-10-16T13:00:00Z')

    def test_range_requires_reviewed_bound_and_never_infers_midpoint(self):
        preview=self.preview();candidate=self.candidate(preview,'C$3 to 5 million')
        with self.assertRaisesRegex(ValueError,'range bound'):self.service.text_features(self.number_review(preview,candidate,unit='CAD'))
        metadata=self.service.text_features(self.number_review(preview,candidate,unit='CAD',value_choice='high'))
        self.assertEqual(self.service.store.dataset(metadata['id'])['records'][0]['value'],5e6)

    def test_retained_utf8_text_bytes_and_bom_are_the_document_identity(self):
        data=b'\xef\xbb\xbf'+ 'Microsoft revenue €2 million\r\n'.encode()
        source=self.service.import_research_file(data,'earnings.txt')
        preview=self.preview(dataset_ids=[source['id']],text_fields=[])
        self.assertEqual(preview['documents'][0]['document_sha256'],hashlib.sha256(data).hexdigest())
        self.assertEqual(preview['candidates'][0]['value'],2e6)
        pdf=self.service.import_research_file(b'%PDF-1.7\nopaque','earnings.pdf')
        with self.assertRaisesRegex(ValueError,'PDF/OCR'):self.preview(dataset_ids=[pdf['id']],text_fields=[])

    def test_may_date_is_not_forecast_and_numeric_company_alias_is_not_money(self):
        source=self.save([{'body':'3M reported 5 percent on May 5, 2026.'}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={'MMM':['3M']},terms=[])
        self.assertEqual([item['value'] for item in preview['candidates']],[5.])
        self.assertEqual(preview['documents'][0]['features']['forecast_count'],0)
        self.assertFalse(preview['candidates'][0]['forecast_hint'])

    def test_plain_ranges_and_suffix_currencies_keep_units_and_no_false_precision(self):
        source=self.save([{'body':'Revenue 1,234.50 CAD, ratio 3e-2 and growth 10 to 12 per cent. Costs rose 5 bp.'}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={},terms=[])
        currency=self.candidate(preview,'1,234.50 CAD');self.assertEqual((currency['value'],currency['currency']),(1234.5,'CAD'))
        self.assertEqual(self.candidate(preview,'3e-2')['value'],.03)
        bounds=self.candidate(preview,'10 to 12 per cent');self.assertEqual((bounds['low'],bounds['high'],bounds['unit_hint']),(10.,12.,'percent'))
        self.assertTrue(self.candidate(preview,'5 bp')['basis_points'])

    def test_fractional_fed_rate_ranges_preserve_exact_bounds_units_and_spans(self):
        body='The range is 0 to 1/4 percent, then 1/4 to 1/2 percent and 3/4 to 1 percent.'
        source=self.save([{'body':body,'available_at':None,'event_time':'2022-01-26T19:00:00Z'}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={},terms=[])
        expected=[('0 to 1/4 percent',0.,.25),('1/4 to 1/2 percent',.25,.5),('3/4 to 1 percent',.75,1.)]
        self.assertEqual(len(preview['candidates']),len(expected))
        for candidate,(matched,low,high) in zip(preview['candidates'],expected):
            self.assertEqual((candidate['matched_text'],candidate['low'],candidate['high'],candidate['unit_hint']),(matched,low,high,'percent'))
            self.assertEqual(body[candidate['start']:candidate['end']],matched)
            self.assertIsNone(candidate['value']);self.assertIsNone(candidate['available_at'])
            self.assertEqual(candidate['event_time'],'2022-01-26T19:00:00Z')

    def test_mixed_unicode_and_signed_fractions_keep_existing_decimal_and_money_grammar(self):
        body='Rates 5-1/4 to 5-1/2 percent; 5 1/4 to 5 1/2 percent; ¼ to ½ percent; 5¼ to 5½ percent. Change −¾ percent. USD 1 1/2 million. Ratio 3e-2.'
        source=self.save([{'body':body}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={},terms=[])
        for matched in ('5-1/4 to 5-1/2 percent','5 1/4 to 5 1/2 percent','5¼ to 5½ percent'):
            row=self.candidate(preview,matched);self.assertEqual((row['low'],row['high'],row['unit_hint']),(5.25,5.5,'percent'))
        row=self.candidate(preview,'¼ to ½ percent');self.assertEqual((row['low'],row['high']),(.25,.5))
        self.assertEqual(self.candidate(preview,'−¾ percent')['value'],-.75)
        self.assertEqual(self.candidate(preview,'USD 1 1/2 million')['value'],1.5e6)
        self.assertEqual(self.candidate(preview,'3e-2')['value'],.03)

    def test_invalid_fraction_is_never_reported_as_its_denominator(self):
        source=self.save([{'body':'Invalid 1/0 percent; 1//4 percent; 1 / / 4 percent; 1.2/4 percent. Valid 25 bps.'}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={},terms=[])
        self.assertEqual([(row['matched_text'],row['value']) for row in preview['candidates']],[('25 bps',25.)])
        self.assertTrue(any('1 numeric tokens' in warning for warning in preview['warnings']))

    def test_fraction_range_publication_still_requires_reviewed_bound_and_preserves_unknown_clock(self):
        source=self.save([{'body':'The target range is 1/4 to 1/2 percent.','available_at':None}])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],company_aliases={},terms=[])
        candidate=self.candidate(preview,'1/4 to 1/2 percent')
        with self.assertRaisesRegex(ValueError,'range bound'):
            self.service.text_features(self.number_review(preview,candidate,entity_id=None,unit='percent'))
        metadata=self.service.text_features(self.number_review(preview,candidate,entity_id=None,unit='percent',value_choice='high'))
        row=self.service.store.dataset(metadata['id'])['records'][0]
        self.assertEqual(row['value'],.5);self.assertIsNone(row['available_at'])
        self.assertEqual(row['evidence']['matched_text'],'1/4 to 1/2 percent')

    def test_original_retained_fomc_statements_extract_quarter_rate_targets(self):
        folder=Path(__file__).resolve().parents[1]/'examples/multisource/bonds'
        for stamp,matched,bounds in [('20220126','0 to 1/4 percent',(0.,.25)),
                                     ('20220316','1/4 to 1/2 percent',(.25,.5)),
                                     ('20230726','5-1/4 to 5-1/2 percent',(5.25,5.5))]:
            record=json.loads((folder/('fed_'+stamp+'.json')).read_bytes())['records'][0]
            source=self.save([record])
            preview=self.preview(dataset_ids=[source['id']],text_fields=['text'],company_aliases={},terms=[])
            candidate=self.candidate(preview,matched)
            self.assertEqual((candidate['low'],candidate['high']),bounds)
            self.assertEqual(candidate['unit_hint'],'percent');self.assertIsNone(candidate['available_at'])
            self.assertEqual(record['text'][candidate['start']:candidate['end']],matched)

    def test_metadata_lengths_and_unclosed_html_do_not_expand_or_execute(self):
        source=self.save([{'body':'<'*10000+' Microsoft revenue USD 3 million <script>run(9999)','url':'x'*2049}])
        with self.assertRaisesRegex(ValueError,'length bound'):self.preview(dataset_ids=[source['id']],text_fields=['body'])
        preview=self.preview(dataset_ids=[source['id']],text_fields=['body'],url_field=None)
        self.assertEqual(len(preview['candidates']),1)
        self.assertEqual(preview['candidates'][0]['value'],3e6)

    def test_bounds_and_no_network_or_vault_access(self):
        with patch.object(self.service,'fetch',side_effect=AssertionError('no fetch')),patch.object(self.service.store,'credentials',side_effect=AssertionError('no credentials')):
            self.preview()
        for control,value in [('MAX_TEXT_BYTES',3),('MAX_DOCUMENT_BYTES',3),('MAX_CANDIDATES',2)]:
            with patch.object(text,control,value),self.subTest(control=control),self.assertRaises(ValueError):self.preview()
        for change in ({'dataset_ids':[]},{'text_fields':['body','body']},{'terms':['revenue','Revenue']},{'host_path':'secret'},
                       {'company_aliases':{'MSFT':['Microsoft','microsoft']}}):
            with self.subTest(change=change),self.assertRaises(ValueError):self.preview(**change)

    def test_source_and_preview_tampering_cannot_publish_new_facts(self):
        preview=self.preview();candidate=preview['candidates'][0]
        metadata,receipt=text.get_preview(self.service.store,preview['preview_id'])
        forged=deepcopy(receipt);forged['candidates'][0]['value']=999.
        forged['preview_hash']=digest({key:value for key,value in forged.items() if key!='preview_hash'})
        metadata['raw_hash']=self.service.store.blob({'preview':forged})
        metadata['provenance']['text_preview_hash']=forged['preview_hash']
        with self.service.store.connect() as db:db.execute('UPDATE datasets SET metadata=?,raw_hash=? WHERE id=?',(json.dumps(metadata),metadata['raw_hash'],metadata['id']))
        body=self.number_review(preview,candidate);body['preview_hash']=forged['preview_hash']
        with self.assertRaisesRegex(RuntimeError,'extraction evidence'):self.service.text_features(body)
        parent=self.service.store.dataset(self.parent['id'])['dataset'];parent['name']='changed source identity'
        with self.service.store.connect() as db:db.execute('UPDATE datasets SET metadata=? WHERE id=?',(json.dumps(parent),parent['id']))
        with self.assertRaisesRegex(RuntimeError,'parent identity'):self.service.text_features(body)

    def test_sdk_and_cli_use_saved_inputs_without_custom_code(self):
        client=LocalClient(self.home)
        preview=client.text_features('preview',**{key:value for key,value in self.body.items() if key!='action'})
        spec=self.home/'review.json'
        spec.write_text(json.dumps({'action':'publish','preview_id':preview['preview_id'],'preview_hash':preview['preview_hash'],
            'documents':[{'document_id':preview['documents'][0]['id'],'feature_keys':['word_count','term_0_count'],'entity_id':'MSFT'}]}))
        stream=io.StringIO()
        with contextlib.redirect_stdout(stream):execute(parser().parse_args(['--home',str(self.home),'text-features','--file',str(spec)]))
        self.assertEqual(json.loads(stream.getvalue())['count'],2)


class TextFeatureAPITests(unittest.TestCase):
    def test_authenticated_preview_publish_and_origin_rejection(self):
        with tempfile.TemporaryDirectory() as folder:
            service=Service(folder);parent=service.import_research_file(b'Microsoft revenue US$2 million.','news.txt')
            server,_=make_server(0,folder);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                base='http://127.0.0.1:'+str(server.server_port);client=APIClient(base,api_token(service.store))
                preview=client.text_features('preview',dataset_ids=[parent['id']],text_fields=[],company_aliases={'MSFT':['Microsoft']},terms=['revenue'])
                candidate=preview['candidates'][0]
                metadata=client.text_features('publish',preview_id=preview['preview_id'],preview_hash=preview['preview_hash'],
                    numbers=[{'candidate_id':candidate['id'],'feature_name':'reported_revenue','unit':'USD','entity_id':'MSFT'}])
                self.assertEqual(service.store.dataset(metadata['id'])['records'][0]['value'],2e6)
                for headers,status in [({'Content-Type':'application/json'},403),
                                       ({'Content-Type':'application/json','Authorization':'Bearer '+api_token(service.store),'Origin':'https://evil.test'},403)]:
                    headers['Connection']='close'
                    req=request.Request(base+'/api/research/text-features',data=b'{"action":"preview"}',headers=headers)
                    with self.assertRaises(error.HTTPError) as caught:request.urlopen(req,timeout=10)
                    self.assertEqual(caught.exception.code,status);caught.exception.close()
            finally:server.shutdown();server.server_close();thread.join()


if __name__=='__main__':unittest.main()
