from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from quantlab import crucix_data
from quantlab.connectors import ConnectorError


PAYLOAD = {'meta':{'version':'2.0.0','timestamp':'2026-01-01T12:00:00Z','sourcesQueried':3,'sourcesOk':2,'sourcesFailed':1},
           'newsFeed':[{'title':'Public fixture','timestamp':'2025-12-01T00:00:00Z'}],
           'markets':{'price':100},'ideas':[{'claim':'Upstream interpretation'}],'chokepoints':[{'lat':26.5,'lon':56.5}]}


def html(data=None):
    return '<html><script>\nlet D = '+json.dumps(PAYLOAD if data is None else data)+';\nthrow Error("This script must never run");</script></html>'


class CrucixDataTests(unittest.TestCase):
    def fetch(self, params=None, raw=None):
        with patch('quantlab.crucix_data._request',return_value=html() if raw is None else raw) as transport:
            result = crucix_data.fetch('crucix_live',{'mode':'public_dashboard',**(params or {})})
        return result,transport

    def test_exact_public_html_and_group_values_are_retained_without_execution(self):
        result,transport = self.fetch()
        self.assertEqual(transport.call_args.args[0],'https://www.crucix.live/')
        self.assertEqual(result['raw']['public_dashboard_html'],html())
        self.assertEqual(result['raw']['public_payload'],PAYLOAD)
        self.assertEqual(result['provenance']['source_html_sha256'],hashlib.sha256(html().encode()).hexdigest())
        self.assertEqual(len(result['records']),4)
        for row in result['records']:
            self.assertEqual(row['reported_data'],PAYLOAD[row['upstream_group']])
            self.assertIsNone(row['event_time'])
            self.assertEqual(row['available_at'],result['fetched_at'])
        scopes={row['upstream_group']:row['group_scope'] for row in result['records']}
        self.assertEqual(scopes['ideas'],'upstream_interpretation')
        self.assertEqual(scopes['chokepoints'],'upstream_reference')
        self.assertFalse(result['provenance']['underlying_provider_origin_verified'])

    def test_explicit_groups_and_truncation_do_not_discard_original_payload(self):
        result,_ = self.fetch({'groups':['newsFeed','markets'],'limit':1})
        self.assertEqual(result['records'][0]['upstream_group'],'newsFeed')
        self.assertTrue(result['provenance']['output_truncated'])
        self.assertEqual(result['raw']['public_payload'],PAYLOAD)

    def test_javascript_expressions_duplicate_fields_and_nonfinite_data_are_rejected(self):
        for raw in [html().replace('let D =','let D = fetch("https://example.org");'),
                    html().replace('let D =','let D = (()=>'),
                    html()+'\nlet D = {};', '<html>no public data</html>',
                    '\nlet D = {"meta":{},"meta":{}};', '\nlet D = {"x": NaN};']:
            with self.subTest(raw=raw[:60]),self.assertRaises(ConnectorError):
                self.fetch(raw=raw)

    def test_wrong_schema_or_unknown_clock_never_becomes_success(self):
        for change in [{'timestamp':'2026-01-01T12:00:00'},{'timestamp':None},{'version':None},{'sourcesOk':True}]:
            data=deepcopy(PAYLOAD);data['meta'].update(change)
            with self.subTest(change=change),self.assertRaises(ConnectorError):
                self.fetch(raw=html(data))
        with self.assertRaises(ConnectorError):
            self.fetch({'groups':['not_present']})

    def test_parameters_and_credentials_cannot_select_other_network_destinations(self):
        for params in [{'mode':'import'},{'url':'https://127.0.0.1/'},{'limit':0},{'limit':True},
                       {'groups':['meta']},{'groups':['newsFeed','newsFeed']},{'groups':'newsFeed'}]:
            with self.subTest(params=params),patch('quantlab.crucix_data._request',side_effect=AssertionError('No request')):
                with self.assertRaises(ConnectorError):
                    crucix_data.fetch('crucix_live',{'mode':'public_dashboard',**params})
        with patch('quantlab.crucix_data._request',side_effect=AssertionError('No credential forwarding')):
            with self.assertRaises(ConnectorError):
                crucix_data.fetch('crucix_live',{'mode':'public_dashboard'},{'api_key':'DO-NOT-FORWARD'})

    def test_size_bound_and_provider_failure_remain_visible(self):
        with patch.object(crucix_data,'MAX_BYTES',10),self.assertRaises(ConnectorError):
            self.fetch()
        with patch('quantlab.crucix_data._request',side_effect=ConnectorError('Provider HTTP 404')):
            with self.assertRaisesRegex(ConnectorError,'404'):
                crucix_data.fetch('crucix_live',{'mode':'public_dashboard'})


if __name__=='__main__':
    unittest.main()
