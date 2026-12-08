import json
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

from quantlab import connectors as c
from quantlab import free_export_data as f


RSS = '<rss><channel><item><title>Earnings release</title><link>https://issuer.example/news/1</link><pubDate>Mon, 07 Dec 2026 12:00:00 -0500</pubDate><description>&lt;b&gt;Plain text only&lt;/b&gt;</description></item></channel></rss>'
CRUCIX = {'crucix': {'version': '2.0.0', 'timestamp': '2026-12-07T12:00:00Z', 'sourcesOk': 1}, 'sources': {'FRED': {'observations': [{'date': '2026-12-01', 'value': 4.5}]}}, 'errors': [{'name': 'AIS', 'error': 'No key'}]}
WORLD_MONITOR = {'countryCode': 'US', 'countryName': 'United States', 'advisoryLevel': 'level-1', 'cii': {'combinedScore': 42.5, 'components': {'newsActivity': 1.5}, 'computedAt': 1717200000000}, 'fetchedAt': 1717200001000, 'methodology_version': 'v14'}
OSIRIS = {'earthquakes': [{'id': 'event-1', 'lat': 40.1, 'lng': -120.3, 'depth': 3.5, 'magnitude': 4.2, 'place': 'Example', 'time': 1717200000000, 'url': 'https://earthquake.usgs.gov/earthquakes/eventpage/event-1', 'tsunami': 0}], 'total': 1, 'timestamp': '2026-12-07T12:00:00Z'}


class FreeExportDataTests(unittest.TestCase):
    def offline(self, source, parameter, content, **params):
        with patch.object(c, '_request') as transport:
            result = f.fetch(source, {'mode': 'import', parameter: content, **params})
            transport.assert_not_called()
        self.assertEqual(result['request']['method'], 'IMPORT')
        self.assertEqual(result['raw'], content)
        self.assertTrue(result['provenance']['schema_validated'])
        self.assertFalse(result['provenance']['import_origin_verified'])
        for row in result['records']:
            self.assertEqual(row['source_id'], source)
            self.assertEqual(row['retrieved_at'], result['fetched_at'])
            self.assertIn('available_at', row)
        return result

    def test_overlay_covers_exact_seven_sources_with_real_file_contracts(self):
        rows = json.loads((Path(__file__).parents[1] / 'data/free_export_sources.json').read_text())
        self.assertEqual({x['id'] for x in rows}, f.SOURCE_IDS)
        for row in rows:
            self.assertEqual(row['status'], 'implemented')
            self.assertTrue(row['docs_url'].startswith('https://'))
            self.assertEqual(row['file_import']['max_bytes'], 4194304)
            self.assertIn(row['file_import']['parameter'], ('csv_text', 'xml_text', 'json_text'))
        world = next(x for x in rows if x['id'] == 'world_monitor')
        self.assertIn('paid', world['access'].lower())
        self.assertFalse(world['key_required'])

    def test_sedar_actual_column_names_and_submission_not_publication(self):
        text = 'Profile name,Document type,Submitted date,Filing number,Document URL\nExample Inc.,Annual financial statements,11 Apr 2024 12:18 EDT,123456,https://www.sedarplus.ca/document/123\n'
        result = self.offline('sedar_plus', 'csv_text', text)
        row = result['records'][0]
        self.assertEqual(row['issuer_name'], 'Example Inc.')
        self.assertEqual(row['event_time'], '2024-04-11')
        self.assertEqual(row['submitted_at'], '2024-04-11T16:18:00Z')
        self.assertEqual(row['submitted_at_raw'], '11 Apr 2024 12:18 EDT')
        self.assertIsNone(row['available_at'])
        self.assertEqual(row['filing_number'], '123456')

    def test_sedar_mapping_is_named_and_preserves_timezone_timestamp(self):
        text = 'Émetteur,Type,Soumis\nEntreprise,Rapport,2026-12-07T12:00:00-05:00\n'
        result = self.offline('sedar_plus', 'csv_text', text, column_mapping={'issuer_name': 'Émetteur', 'document_type': 'Type', 'submitted_at': 'Soumis'})
        self.assertEqual(result['records'][0]['submitted_at'], '2026-12-07T17:00:00Z')
        self.assertIsNone(result['records'][0]['available_at'])
        for mapping in ({'issuer_name': 'not present'}, {'issuer_name': '__import__("os")'}, {'unknown': 'Type'}, {'issuer_name': 'Type', 'document_type': 'Type'}):
            with self.subTest(mapping=mapping), self.assertRaises(c.ConnectorError):
                f.fetch('sedar_plus', {'mode': 'import', 'csv_text': text, 'column_mapping': mapping})

    def test_reviews_typed_rating_count_price_and_currency(self):
        text = 'date,product,rating,review_count,price,currency\n2026-12-07,SKU-1,4.25,150,19.99,CAD\n'
        result = self.offline('product_reviews', 'csv_text', text, rating_max=5)
        row = result['records'][0]
        self.assertEqual((row['rating'], row['review_count'], row['price'], row['currency']), (4.25, 150, 19.99, 'CAD'))
        self.assertIsNone(row['available_at'])
        result = self.offline('product_reviews', 'csv_text', 'date,sku,price\n2026-12-07,X,0\n', currency='USD')
        self.assertEqual(result['records'][0]['price'], 0)

    def test_reviews_reject_invalid_scales_fractional_counts_and_unlabelled_currency(self):
        cases = [
            ('date,product,rating\n2026-12-07,X,6\n', {}),
            ('date,product,review_count\n2026-12-07,X,2.5\n', {}),
            ('date,product,price\n2026-12-07,X,10\n', {}),
            ('date,product,rating\n2026-12-07,X,2\n', {'rating_max': 0}),
            ('date,product,rating\n2026-12-07,X,Infinity\n', {}),
            ('date,product,rating\n2026-12-07,,2\n', {}),
            ('date,product,price,currency\n2026-12-07,X,"19,99",CAD\n', {}),
        ]
        for text, params in cases:
            with self.subTest(text=text, params=params), self.assertRaises(c.ConnectorError):
                f.fetch('product_reviews', {'mode': 'import', 'csv_text': text, **params})

    def test_trends_time_series_missing_censoring_partial_and_month_label(self):
        text = 'Category: All categories\n\nWeek,Canada:(Canada),Inflation:(Canada),isPartial\n2026-11-29,100,<1,false\n2026-12-06,,50,true\n'
        result = self.offline('google_trends', 'csv_text', text)
        records = result['records']
        self.assertEqual(records[0]['value'], 100)
        self.assertIsNone(records[1]['value'])
        self.assertTrue(records[1]['censored_below_one'])
        self.assertEqual(records[1]['value_upper_bound_exclusive'], 1)
        self.assertTrue(records[2]['missing'])
        self.assertTrue(records[3]['partial_period'])
        self.assertFalse(records[0]['partial_period'])
        self.assertTrue(all(x['available_at'] is None for x in records))
        result = self.offline('google_trends', 'csv_text', 'Month,Term\n2026-11,100\n2026-12,30\n', partial_last_period=True)
        self.assertEqual(result['records'][1]['event_time'], '2026-12-01')
        self.assertEqual(result['records'][1]['period_precision'], 'month')
        self.assertTrue(result['records'][1]['partial_period'])

    def test_trends_region_and_related_queries_do_not_become_time_series(self):
        result = self.offline('google_trends', 'csv_text', 'Region,Term\nOntario,100\nAlberta,40\n', dataset='interest_by_region')
        self.assertIsNone(result['records'][0]['event_time'])
        self.assertEqual(result['records'][0]['geography'], 'Ontario')
        related = 'Category: All categories\n\nTOP\nterm one,100\nterm two,50\n\nRISING\nterm three,Breakout\nterm four,"+5,000%"\n'
        top = self.offline('google_trends', 'csv_text', related, dataset='related_queries_top', query='Canada')
        rising = self.offline('google_trends', 'csv_text', related, dataset='related_queries_rising', query='Canada')
        self.assertEqual(len(top['records']), 2)
        self.assertEqual(top['records'][0]['unit'], 'relative_interest_0_100')
        self.assertTrue(rising['records'][0]['breakout'])
        self.assertIsNone(rising['records'][0]['value'])
        self.assertEqual(rising['records'][1]['value'], 5000)
        self.assertEqual(rising['records'][1]['unit'], 'growth_percent')

    def test_trends_invalid_interest_and_fake_api_modes_fail(self):
        for value in ('101', '-1', 'not a number'):
            with self.subTest(value=value), self.assertRaises(c.ConnectorError):
                f.fetch('google_trends', {'mode': 'import', 'csv_text': 'Day,Term\n2026-12-07,' + value})
        with patch.object(c, '_request') as transport:
            with self.assertRaises(c.ConnectorError):
                f.fetch('google_trends', {'mode': 'api', 'endpoint': 'https://trends.google.com/'})
            transport.assert_not_called()

    def test_issuer_public_feed_and_offline_import_share_publication_parser(self):
        offline = self.offline('issuer_ir', 'xml_text', RSS, source_url='https://issuer.example/rss')
        with patch.object(c, '_safe_public_url', side_effect=lambda value: value) as guard, patch.object(c, '_request', return_value=RSS) as transport:
            result = f.fetch('issuer_ir', {'mode': 'feed', 'feed_url': 'https://issuer.example/rss'})
        guard.assert_called_once_with('https://issuer.example/rss')
        self.assertEqual(transport.call_args.args[0], 'https://issuer.example/rss')
        self.assertEqual(result['records'][0]['available_at'], '2026-12-07T17:00:00Z')
        self.assertEqual(offline['records'][0]['description'], '<b>Plain text only</b>')

    def test_private_feeds_and_entity_expansion_are_rejected_without_network(self):
        local = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))]
        with patch.object(c.socket, 'getaddrinfo', return_value=local), patch.object(c, '_request') as transport:
            for source, params in [('issuer_ir', {'mode': 'feed', 'feed_url': 'https://localhost/rss'}), ('osiris_ai', {'mode': 'api', 'endpoint': 'https://localhost/api/earthquakes'})]:
                with self.subTest(source=source), self.assertRaises(c.ConnectorError):
                    f.fetch(source, params)
            transport.assert_not_called()
        with self.assertRaises(c.ConnectorError):
            f.fetch('issuer_ir', {'mode': 'import', 'source_url': 'https://issuer.example/rss', 'xml_text': '<!DOCTYPE x [<!ENTITY y "bad">]><rss/>'})

    def test_crucix_raw_sweep_import_preserves_source_data_without_fake_publication(self):
        result = self.offline('crucix_live', 'json_text', json.dumps(CRUCIX))
        row = result['records'][0]
        self.assertEqual(row['upstream_source'], 'FRED')
        self.assertEqual(row['reported_data'], CRUCIX['sources']['FRED'])
        self.assertEqual(row['snapshot_generated_at'], '2026-12-07T12:00:00Z')
        self.assertEqual(row['upstream_errors'], 1)
        self.assertIsNone(row['event_time'])
        self.assertIsNone(row['available_at'])
        with self.assertRaises(c.ConnectorError):
            f.fetch('crucix_live', {'mode': 'import', 'json_text': '{"meta":{"sourcesOk":1},"fred":[]}'})

    def test_world_monitor_typed_snapshot_and_hosted_api_key_redaction(self):
        result = self.offline('world_monitor', 'json_text', json.dumps(WORLD_MONITOR))
        row = result['records'][0]
        self.assertEqual(row['value'], 42.5)
        self.assertEqual(row['methodology_version'], 'v14')
        self.assertIsNone(row['available_at'])
        with patch.object(c, '_request', return_value=json.dumps(WORLD_MONITOR)) as transport:
            result = f.fetch('world_monitor', {'mode': 'api', 'country_code': 'US'}, {'api_key': 'private-example-key'})
        self.assertEqual(transport.call_args.args[0], 'https://api.worldmonitor.app/api/intelligence/v1/get-country-risk')
        self.assertEqual(transport.call_args.args[1], {'country_code': 'US'})
        self.assertEqual(transport.call_args.args[2]['X-WorldMonitor-Key'], 'private-example-key')
        self.assertNotIn('private-example-key', json.dumps(result))
        for document in ({**WORLD_MONITOR, 'upstreamUnavailable': True}, {**WORLD_MONITOR, 'cii': {'combinedScore': 200}}, {}):
            with self.subTest(document=document), self.assertRaises(c.ConnectorError):
                f.fetch('world_monitor', {'mode': 'import', 'json_text': json.dumps(document)})

    def test_osiris_exact_earthquake_contract_and_guarded_instance_route(self):
        result = self.offline('osiris_ai', 'json_text', json.dumps(OSIRIS))
        row = result['records'][0]
        self.assertEqual((row['latitude'], row['longitude'], row['magnitude']), (40.1, -120.3, 4.2))
        self.assertEqual(row['upstream'], 'USGS via Osiris')
        self.assertIsNone(row['available_at'])
        with patch.object(c, '_safe_public_url', side_effect=lambda value: value), patch.object(c, '_request', return_value=json.dumps(OSIRIS)) as transport:
            result = f.fetch('osiris_ai', {'mode': 'api', 'endpoint': 'https://my-instance.example/api/earthquakes'})
        self.assertEqual(transport.call_args.args[0], 'https://my-instance.example/api/earthquakes')
        with patch.object(c, '_safe_public_url', side_effect=lambda value: value), patch.object(c, '_request') as transport:
            for path in ('/api/scanner', '/api/earthquakes?url=https://localhost'):
                with self.subTest(path=path), self.assertRaises(c.ConnectorError):
                    f.fetch('osiris_ai', {'mode': 'api', 'endpoint': 'https://my-instance.example' + path})
            transport.assert_not_called()

    def test_imports_reject_server_paths_bad_json_credentials_and_truncate_explicitly(self):
        with patch.object(c, '_request') as transport:
            cases = [('crucix_live', {'mode': 'import', 'path': 'C:/private/.env'}, {}), ('osiris_ai', {'mode': 'import', 'json_text': '{"earthquakes":NaN}'}, {}), ('issuer_ir', {'mode': 'feed', 'feed_url': 'https://example.com/rss'}, {'api_key': 'key\nHeader'}), ('world_monitor', {'mode': 'api'}, {}), ('product_reviews', {'mode': 'import', 'csv_text': 'date,product,rating\n2026-12-07,X,2', 'limit': True}, {})]
            for source, params, credentials in cases:
                with self.subTest(source=source), self.assertRaises(c.ConnectorError):
                    f.fetch(source, params, credentials)
            transport.assert_not_called()
        result = self.offline('google_trends', 'csv_text', 'Day,Term A,Term B\n2026-12-07,10,20\n', limit=1)
        self.assertEqual(len(result['records']), 1)
        self.assertTrue(any('truncated' in x for x in result['warnings']))


if __name__ == '__main__':
    unittest.main()
