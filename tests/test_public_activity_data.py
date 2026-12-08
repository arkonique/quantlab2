from copy import deepcopy
import json
import tempfile
import unittest
from unittest.mock import patch

from quantlab import public_activity_data as data
from quantlab.connectors import ConnectorError, fetch
from quantlab.service import Service


class PublicActivityTests(unittest.TestCase):
    def fda(self, rows=None, total=8):
        return {'meta': {'results': {'skip': 0, 'limit': 1, 'total': total}},
                'results': [{'id': 'label-1', 'effective_time': '20260203',
                             'description': ['Acme reported USD 3 million.', 'Another paragraph.']}]
                if rows is None else rows}

    def test_fda_label_sections_and_source_date_are_evidence_not_publication(self):
        original=self.fda()
        with patch.object(data,'_request',return_value=deepcopy(original)) as network:
            result=fetch('openfda',{'mode':'drug_labels','limit':1},{})
        row=result['records'][0]
        self.assertEqual(row['provider_record'],original['results'][0])
        self.assertEqual(row['description_text'],'Acme reported USD 3 million.\n\nAnother paragraph.')
        self.assertEqual(row['event_time'],'2026-02-03')
        self.assertEqual(row['source_date_meaning'],'label_effective_date')
        self.assertIsNone(row['available_at'])
        self.assertEqual(row['known_from'],result['fetched_at'])
        self.assertEqual(network.call_args.args[0],'https://api.fda.gov/drug/label.json')
        self.assertEqual(result['provenance']['selection']['next_skip'],1)

    def test_fda_invalid_provider_date_stays_raw_and_key_never_leaves_receipt(self):
        original=self.fda([{'id':'test','receivedate':'20260230','echo':'private-fda-key'}])
        with patch.object(data,'_request',return_value=original) as network:
            result=fetch('openfda',{'mode':'drug_events','limit':1},{'api_key':'private-fda-key'})
        self.assertEqual(network.call_args.args[1]['api_key'],'private-fda-key')
        self.assertNotIn('private-fda-key',json.dumps(result))
        self.assertIsNone(result['records'][0]['event_time'])
        self.assertEqual(result['records'][0]['source_date_value'],'20260230')

    def test_each_fda_mode_maps_to_its_own_declared_dataset(self):
        for mode,(path,date_field,meaning) in data.FDA.items():
            with self.subTest(mode=mode),patch.object(data,'_request',return_value=self.fda([{'id':'test',date_field:'20260102'}])) as network:
                result=fetch('openfda',{'mode':mode,'limit':1},{})
            self.assertEqual(network.call_args.args[0],'https://api.fda.gov/'+path+'.json')
            self.assertEqual(result['records'][0]['event_time'],'2026-01-02')
            self.assertEqual(result['records'][0]['source_date_meaning'],meaning)

    def test_malformed_pages_and_unbounded_controls_fail(self):
        bad=[{}, {'results':[]}, self.fda([None]), self.fda([{'id':1},{'id':2}])]
        wrong=self.fda();wrong['meta']['results']['skip']=1;bad.append(wrong)
        for raw in bad:
            with self.subTest(raw=raw),patch.object(data,'_request',return_value=raw),self.assertRaises(ConnectorError):
                fetch('openfda',{'mode':'drug_labels','limit':1},{})
        for params in ({'mode':'unknown'},{'mode':'drug_labels','limit':True},{'mode':'drug_labels','skip':25001},
                       {'mode':'drug_labels','url':'https://other.test'}, {'mode':'drug_labels','search':'bad\nquery'}):
            with self.subTest(params=params),patch.object(data,'_request') as network,self.assertRaises(ConnectorError):
                fetch('openfda',params,{})
            network.assert_not_called()

    def test_valid_empty_and_failed_http_are_distinct_at_store(self):
        with tempfile.TemporaryDirectory() as home:
            service=Service(home)
            service.save_connection({'source_id':'openfda','credentials':{},'entitlement':{'personal_use':True,'storage':True,'display':True}})
            with patch.object(data,'_request',return_value=self.fda([],total=0)):
                metadata=service.fetch({'source_id':'openfda','params':{'mode':'drug_labels','limit':1}})
            self.assertEqual(metadata['count'],0)
            with patch.object(data,'_request',side_effect=ConnectorError('Provider returned HTTP 404')),self.assertRaises(ConnectorError):
                service.fetch({'source_id':'openfda','params':{'mode':'drug_labels','limit':1}})
            self.assertEqual(len(service.store.datasets()),1)

    def test_github_commit_clock_is_not_first_public_time(self):
        raw=[{'sha':'a'*40,'html_url':'https://github.com/example/repo/commit/abc',
              'commit':{'committer':{'date':'2026-01-02T03:04:05-05:00'},'author':None,'message':'Revenue up 12 percent'}}]
        with patch.object(data,'_request',return_value=raw) as network:
            result=fetch('github',{'mode':'commits','repository':'example/repo','limit':1,'page':2},{'api_key':'private-github-token'})
        row=result['records'][0]
        self.assertEqual(row['event_time'],'2026-01-02T08:04:05+00:00')
        self.assertIsNone(row['available_at'])
        self.assertEqual(network.call_args.kwargs['headers']['Authorization'],'Bearer private-github-token')
        self.assertNotIn('private-github-token',json.dumps(result))
        self.assertEqual(result['provenance']['selection']['next_page_candidate'],3)
        self.assertFalse(result['provenance']['selection']['has_more_verified'])

    def test_github_issues_mark_pull_requests_and_preserve_current_editable_text(self):
        raw=[{'id':1,'number':2,'created_at':'2026-01-01T00:00:00Z','updated_at':'2026-01-03T00:00:00Z',
              'title':'Quarterly report','body':'<script>inert()</script>','state':'open','pull_request':{'url':'https://example.test'}}]
        with patch.object(data,'_request',return_value=raw):
            row=fetch('github',{'mode':'issues','repository':'example/repo'},{})['records'][0]
        self.assertTrue(row['is_pull_request'])
        self.assertEqual(row['body'],raw[0]['body'])
        self.assertIsNone(row['available_at'])
        with patch.object(data,'_request',return_value=[{k:v for k,v in raw[0].items() if k!='pull_request'}]):
            self.assertTrue(fetch('github',{'mode':'pulls','repository':'example/repo'},{})['records'][0]['is_pull_request'])

    def test_repository_counts_are_current_snapshots_not_creation_date_data(self):
        raw={'id':1,'full_name':'example/repo','created_at':'2008-01-01T00:00:00Z','stargazers_count':50,'forks_count':2,'open_issues_count':4}
        with patch.object(data,'_request',return_value=raw):
            row=fetch('github',{'mode':'repository','repository':'example/repo'},{})['records'][0]
        self.assertEqual((row['stars'],row['forks'],row['open_issues']),(50,2,4))
        self.assertIsNone(row['event_time'])
        self.assertIsNone(row['available_at'])

    def test_github_traversal_unexpected_modes_and_naive_filters_fail_before_network(self):
        cases=[{'mode':'commits','repository':'example/..'}, {'mode':'commits','repository':'example/repo/path'},
               {'mode':'commits','since':'2026-01-01'}, {'mode':'commits','since':'2026-02-01T00:00:00Z','until':'2026-01-01T00:00:00Z'},
               {'mode':'issues','state':'invalid'},{'mode':'pulls','limit':101},{'mode':'stargazers'},{'mode':'commits','page':0}]
        for params in cases:
            with self.subTest(params=params),patch.object(data,'_request') as network,self.assertRaises(ConnectorError):
                fetch('github',params,{})
            network.assert_not_called()
        for raw in ({'message':'Not Found'},[{'sha':'missing-commit'}]):
            with self.subTest(raw=raw),patch.object(data,'_request',return_value=raw),self.assertRaises(ConnectorError):
                fetch('github',{'mode':'commits'},{})

    def test_label_text_can_feed_builtin_numeric_extraction(self):
        with tempfile.TemporaryDirectory() as home:
            service=Service(home)
            service.save_connection({'source_id':'openfda','credentials':{},'entitlement':{'personal_use':True,'storage':True,'display':True}})
            with patch.object(data,'_request',return_value=self.fda()):
                parent=service.fetch({'source_id':'openfda','params':{'mode':'drug_labels','limit':1}})
            preview=service.text_features({'action':'preview','dataset_ids':[parent['id']],'text_fields':['description_text']})
            self.assertEqual(preview['candidates'][0]['value'],3e6)
            self.assertIsNone(preview['documents'][0]['available_at'])


if __name__=='__main__':unittest.main()
