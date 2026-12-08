from copy import deepcopy
from datetime import datetime
import json
import tempfile
import unittest
from unittest.mock import patch

from quantlab.connectors import ConnectorError
from quantlab import news_data
from quantlab.service import Service


SECRET = 'SYNTHETIC-NEWS-KEY-DO-NOT-RETAIN'
RSS = '''<?xml version="1.0"?><rss version="2.0"><channel><title>Fixture</title>
<item><title>Markets &amp; policy</title><link>https://example.org/story?utm_source=feed</link><guid>story-1</guid>
<pubDate>Mon, 01 Dec 2025 12:00:00 GMT</pubDate><description><![CDATA[<p>Policy <b>summary</b></p><script>secret script</script>]]></description></item>
<item><title>Missing date</title><link>https://example.org/other</link><description>Other text</description></item>
</channel></rss>'''
ATOM = '''<feed xmlns="http://www.w3.org/2005/Atom"><title>Fixture</title><entry>
<title>Economic update</title><id>urn:story:2</id><link rel="alternate" href="https://example.org/atom"/>
<published>2025-12-01T13:00:00+01:00</published><updated>2025-12-02T10:00:00Z</updated><summary>Summary</summary>
</entry></feed>'''


def guardian():
    return {'response':{'status':'ok','total':8,'pages':4,'currentPage':1,'results':[
        {'id':'business/2025/dec/01/policy','type':'article','sectionId':'business','sectionName':'Business',
         'webTitle':'Economic policy','webUrl':'https://www.theguardian.com/business/2025/dec/01/policy',
         'webPublicationDate':'2025-12-01T12:00:00Z','fields':{'headline':'Economic policy',
         'trailText':'<p>Summary</p>','bodyText':'Article body for user-authored NLP.\nSecond paragraph.',
         'byline':'A. Reporter','firstPublicationDate':'2025-12-01T12:00:00Z','lastModified':'2025-12-02T14:00:00Z','wordcount':'10'}}]}}


class NewsDataTests(unittest.TestCase):
    def fetch_rss(self, body=None, response=RSS):
        with patch('quantlab.news_data._request',return_value=response) as request:
            receipt = news_data.fetch('news_rss',{'feed_ids':['bbc_world'],'limit':20,**(body or {})})
        return receipt, request

    def test_registry_exact_sources_languages_and_official_fixed_endpoints(self):
        rows = news_data.registry()
        self.assertEqual(len(rows),1377)
        primary = [row for row in rows if row['live_sample_verified']]
        self.assertEqual(len(primary),23)
        self.assertEqual(len({row['publisher'] for row in primary}),12)
        self.assertEqual({language for row in primary for language in row['languages']},{'en','fr','es','ar','ru','ja'})
        self.assertEqual(len([row for row in rows if not row['live_sample_verified']]),1354)
        with patch('quantlab.news_data._request',side_effect=AssertionError('Registry does not fetch')):
            receipt = news_data.fetch('news_rss',{'mode':'feeds','countries':['CA'],'limit':100})
        self.assertTrue(receipt['records'])
        self.assertTrue(all('CA' in row['countries'] for row in receipt['records']))
        self.assertFalse(receipt['provenance']['provider_origin_verified'])

    def test_rss_plain_summary_retains_raw_and_observed_not_backdated_availability(self):
        receipt, transport = self.fetch_rss()
        self.assertEqual(transport.call_args.args[0],'https://feeds.bbci.co.uk/news/world/rss.xml')
        self.assertNotIn('Authorization',transport.call_args.kwargs.get('headers',{}))
        self.assertNotIn('Cookie',transport.call_args.kwargs.get('headers',{}))
        records = receipt['records']
        dated = next(row for row in records if row['reported_id']=='story-1')
        self.assertEqual(dated['title'],'Markets & policy')
        self.assertEqual(dated['summary'],'Policy summary')
        self.assertIsNone(dated['body_text'])
        self.assertEqual(dated['published_at'],'2025-12-01T12:00:00+00:00')
        self.assertEqual(dated['available_at'],receipt['fetched_at'])
        self.assertNotEqual(dated['available_at'],dated['published_at'])
        self.assertIsNone(dated['historical_text_version_available_at'])
        self.assertIsNone(dated['article_country'])
        self.assertEqual(dated['url'],'https://example.org/story')
        self.assertEqual(json.loads(receipt['raw'])['feeds'][0]['xml'],RSS)
        missing = next(row for row in records if row['title']=='Missing date')
        self.assertIsNone(missing['published_at'])

    def test_upstream_endpoint_facts_are_selectable_but_not_mislabelled_as_live_or_geocoded(self):
        candidate = next(row for row in news_data.registry() if not row['live_sample_verified'])
        with patch('quantlab.news_data._request',return_value=RSS) as transport:
            receipt = news_data.fetch('news_rss',{'feed_ids':[candidate['id']]})
        self.assertEqual(transport.call_args.args[0],candidate['url'])
        self.assertFalse(receipt['records'][0]['publisher_identity_verified'])
        self.assertEqual(receipt['records'][0]['coverage_countries'],['UNSPECIFIED'])
        self.assertEqual(json.loads(receipt['raw'])['feeds'][0]['feed_definition']['source_provenance'],candidate['source_provenance'])
        with patch('quantlab.news_data._request',side_effect=AssertionError('Local registry only')):
            pages = [news_data.fetch('news_rss',{'mode':'feeds','limit':500,'offset':offset}) for offset in [0,500,1000]]
        self.assertEqual(len({row['id'] for page in pages for row in page['records']}),1377)
        self.assertEqual(pages[-1]['provenance']['pagination']['next_offset'],None)

    def test_atom_source_update_is_separate_and_queries_filter_titles_summaries_locally(self):
        receipt, transport = self.fetch_rss({'query':'economic'},ATOM)
        self.assertEqual(len(receipt['records']),1)
        row = receipt['records'][0]
        self.assertEqual(row['published_at'],'2025-12-01T12:00:00+00:00')
        self.assertEqual(row['updated_at'],'2025-12-02T10:00:00+00:00')
        self.assertEqual(row['url'],'https://example.org/atom')
        self.assertNotIn('query',transport.call_args.kwargs)

    def test_deduplication_combines_feed_coverage_and_partial_failure_is_visible(self):
        with patch('quantlab.news_data._request',return_value=RSS):
            receipt = news_data.fetch('news_rss',{'feed_ids':['bbc_world','bbc_business']})
        self.assertEqual(len(receipt['records']),2)
        self.assertEqual(set(receipt['records'][0]['feed_ids']),{'bbc_world','bbc_business'})
        self.assertEqual(receipt['provenance']['coverage']['matched_entries'],4)
        with patch('quantlab.news_data._request',side_effect=[RSS,ConnectorError('Provider HTTP 403')]):
            partial = news_data.fetch('news_rss',{'feed_ids':['bbc_world','bbc_business']})
        coverage = partial['provenance']['coverage']
        self.assertEqual(coverage['successful_feeds'],1)
        self.assertEqual(len(coverage['failed_feeds']),1)
        self.assertTrue(partial['records'])

    def test_language_category_country_filters_and_bounds_are_explicit(self):
        with patch('quantlab.news_data._request',return_value=ATOM) as request:
            receipt = news_data.fetch('news_rss',{'languages':['fr'],'categories':['world'],'limit':1})
        permitted = {row['url'] for row in news_data.registry() if 'fr' in row['languages'] and 'world' in row['categories']}
        self.assertTrue(all(call.args[0] in permitted for call in request.call_args_list))
        self.assertEqual(len(receipt['records']),1)
        self.assertTrue(receipt['provenance']['coverage']['output_truncated'])
        with patch('quantlab.news_data._request',return_value=RSS):
            truncated = news_data.fetch('news_rss',{'categories':['world']})
        self.assertTrue(truncated['provenance']['coverage']['selection_truncated'])
        self.assertEqual(len(truncated['provenance']['coverage']['selected_feed_ids']),8)

    def test_invalid_urls_modes_limits_keys_and_xml_fail_without_source_queries(self):
        bad = [{'url':'https://127.0.0.1/'},{'feed_ids':['unknown']},{'limit':True},{'per_feed_limit':0},
               {'mode':[]},{'languages':['xx']},{'countries':['ZZ']},{'categories':['unknown']},{'query':'x\ny'}]
        for body in bad:
            with self.subTest(body=body),patch('quantlab.news_data._request',side_effect=AssertionError('No query')):
                with self.assertRaises(ConnectorError):
                    news_data.fetch('news_rss',body)
        with patch('quantlab.news_data._request',side_effect=AssertionError('No key forwarding')):
            with self.assertRaises(ConnectorError):
                news_data.fetch('news_rss',{}, {'api_key':SECRET})
        for raw in ['<!DOCTYPE rss [<!ENTITY x "expanded">]><rss/>','<html>Not feed</html>','<rss><invalid>']:
            with self.subTest(raw=raw),patch('quantlab.news_data._request',return_value=raw):
                with self.assertRaisesRegex(ConnectorError,'All selected'):
                    news_data.fetch('news_rss',{'feed_ids':['bbc_world']})

    def test_response_and_output_limits_keep_detailed_coverage(self):
        receipt,_ = self.fetch_rss({'per_feed_limit':1})
        self.assertEqual(len(receipt['records']),1)
        self.assertEqual(json.loads(receipt['raw'])['feeds'][0]['examined_entries'],1)
        with patch.object(news_data,'MAX_FEED_BYTES',10):
            with patch('quantlab.news_data._request',return_value=RSS),self.assertRaises(ConnectorError):
                news_data.fetch('news_rss',{'feed_ids':['bbc_world']})
        no_matches,_ = self.fetch_rss({'query':'not present at all'})
        self.assertEqual(no_matches['records'],[])
        self.assertEqual(no_matches['provenance']['coverage']['successful_feeds'],1)

    def test_guardian_body_byline_and_provider_clocks_are_retained_without_key_leakage(self):
        raw = guardian()
        raw['response'][SECRET] = 'echo '+SECRET
        raw['response']['results'][0]['fields']['bodyText'] += ' '+SECRET
        with patch('quantlab.news_data._request',return_value=raw) as transport:
            receipt = news_data.fetch('guardian',{'query':'economic','limit':2,'section':['business'],'from_date':'2025-01-01'}, {'api_key':SECRET})
        self.assertEqual(transport.call_args.args[0],news_data.GUARDIAN)
        self.assertEqual(transport.call_args.args[1]['api-key'],SECRET)
        self.assertIn('bodyText',transport.call_args.args[1]['show-fields'])
        self.assertNotIn(SECRET,json.dumps(receipt))
        self.assertNotIn('api-key',receipt['request']['params'])
        row = receipt['records'][0]
        self.assertIn('Article body for user-authored NLP',row['text'])
        self.assertEqual(row['byline'],'A. Reporter')
        self.assertEqual(row['published_at'],'2025-12-01T12:00:00+00:00')
        self.assertEqual(row['updated_at'],'2025-12-02T14:00:00+00:00')
        self.assertEqual(row['available_at'],receipt['fetched_at'])
        self.assertEqual(receipt['provenance']['pagination']['next_page'],2)

    def test_guardian_headlines_mode_does_not_retain_body_as_normalized_text(self):
        with patch('quantlab.news_data._request',return_value=guardian()) as transport:
            receipt = news_data.fetch('guardian',{'include_body':False,'limit':2},{'api_key':SECRET})
        self.assertNotIn('bodyText',transport.call_args.args[1]['show-fields'])
        self.assertIsNone(receipt['records'][0]['body_text'])
        self.assertEqual(receipt['records'][0]['text'],'Economic policy\nSummary')

    def test_guardian_invalid_inputs_fail_before_keyed_query(self):
        for body in [{'limit':51},{'limit':True},{'page':0},{'page':101},{'mode':'article'},{'order':[]},
                     {'section':'business'},{'section':['../private']},{'query':''},{'query':'x\ny'},
                     {'from_date':'2025-02-30'},{'from_date':'2025-02-01','to_date':'2025-01-01'},
                     {'include_body':'yes'},{'url':'https://evil.example/'}]:
            with self.subTest(body=body),patch('quantlab.news_data._request',side_effect=AssertionError('No query')):
                with self.assertRaises(ConnectorError):
                    news_data.fetch('guardian',body,{'api_key':SECRET})

    def test_guardian_missing_keys_and_bad_provider_schemas_do_not_become_empty_success(self):
        for credentials in [{},{'api_key':'x'},{'api_key':SECRET,'url':'https://example.org'},{'api_key':'abc\n'}]:
            with self.subTest(fields=list(credentials)),patch('quantlab.news_data._request',side_effect=AssertionError('No query')):
                with self.assertRaises(ConnectorError):
                    news_data.fetch('guardian',{},credentials)
        for raw in [{'error':SECRET},{'response':{'status':'error','message':SECRET}},
                    {'response':{'status':'ok','results':[],'total':True,'pages':0,'currentPage':1}}]:
            with patch('quantlab.news_data._request',return_value=raw),self.assertRaises(ConnectorError) as caught:
                news_data.fetch('guardian',{}, {'api_key':SECRET})
            self.assertNotIn(SECRET,str(caught.exception))


class NewsServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='quantlab-news-')
        self.addCleanup(folder.cleanup)
        self.service = Service(folder.name)
        self.entitlement = {'personal_use':True,'storage':True,'display':True}

    def test_catalog_setup_and_dispatch_preserve_raw_and_keys_remain_masked(self):
        source = self.service.source('guardian')
        self.assertTrue(source['free_tier'])
        self.assertTrue(source['credential_fields'][0]['required'])
        self.service.save_connection({'source_id':'guardian','credentials':{'api_key':SECRET},'entitlement':self.entitlement})
        with patch('quantlab.news_data._request',return_value=guardian()):
            metadata = self.service.fetch({'source_id':'guardian','params':{'limit':2}})
        snapshot = self.service.store.dataset(metadata['id'])
        self.assertEqual(snapshot['records'][0]['body_text'],guardian()['response']['results'][0]['fields']['bodyText'])
        self.assertIn('news_data.py',metadata['provenance']['module_hashes'])
        self.assertNotIn(SECRET,json.dumps(metadata))
        self.assertNotIn(SECRET,json.dumps(self.service.connections()))
        self.assertEqual(self.service.store.dataset_raw(metadata['id'])['raw'],json.dumps(guardian(),ensure_ascii=False,allow_nan=False))

    def test_public_feed_setup_has_no_key_and_provider_failure_is_recorded_without_snapshot(self):
        self.service.save_connection({'source_id':'news_rss','credentials':{},'entitlement':self.entitlement})
        with patch('quantlab.news_data._request',return_value=RSS):
            metadata = self.service.fetch({'source_id':'news_rss','params':{'feed_ids':['bbc_world'],'limit':2}})
        self.assertEqual(metadata['count'],2)
        with patch('quantlab.news_data._request',side_effect=ConnectorError('Provider HTTP 403')):
            with self.assertRaises(ConnectorError):
                self.service.fetch({'source_id':'news_rss','params':{'feed_ids':['bbc_world']}})
        self.assertEqual(len(self.service.store.datasets()),1)


if __name__=='__main__':
    unittest.main()
