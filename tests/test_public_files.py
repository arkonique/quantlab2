import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import public_files
from quantlab.research_files import get
from quantlab.service import Service
from quantlab.connectors import ConnectorError


class PublicFileTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.service=Service(folder.name)
        self.service.save_connection({'source_id':'public_file','credentials':{},'entitlement':{'personal_use':True,'storage':True,'display':True}})
        self.csv=b'id,score,event_time,available_at\r\n001,2.5,2026-01-01,2026-01-02T01:00:00Z\r\n'
        self.params={'url':'https://example.test/series.csv','column_types':{'score':'number'}}

    def test_real_parser_and_store_preserve_exact_original_bytes_types_and_unknown_clocks(self):
        with patch.object(public_files,'_bytes_request',return_value=self.csv) as network:
            metadata=self.service.fetch({'source_id':'public_file','params':self.params})
        info,data=get(self.service.store,metadata['id'])
        self.assertEqual(data,self.csv)
        self.assertEqual(info['sha256'],hashlib.sha256(self.csv).hexdigest())
        row=self.service.store.dataset(metadata['id'])['records'][0]
        self.assertEqual((row['id'],row['score']),('001',2.5))
        self.assertEqual(row['source_id'],'public_file')
        self.assertIsNone(row['available_at'])
        self.assertEqual(metadata['provenance']['public_url'],self.params['url'])
        self.assertEqual(network.call_args.kwargs['maximum'],8*1024*1024)

    def test_explicit_auth_urls_filenames_size_and_options_fail_before_network(self):
        cases=[{'url':'http://example.test/file.csv'},{'url':'https://user:password@example.test/file.csv'},
            {'url':'https://example.test/file.csv?%61pi_key=secret'},{'url':'https://example.test/file.csv?sig=secret'},
            {'url':'https://example.test/file.csv#secret'},{'url':'https://example.test:8443/file.csv'},
            {'filename':'../escape.csv'},{'maximum_bytes':True},{'maximum_bytes':64*1024*1024+1},{'extra':'ignored'}]
        for change in cases:
            with self.subTest(change=change),patch.object(public_files,'_bytes_request') as network,self.assertRaises(ValueError):
                public_files.fetch('public_file',self.params|change)
            network.assert_not_called()
        with patch.object(public_files,'_bytes_request') as network,self.assertRaises(ConnectorError):
            public_files.fetch('public_file',self.params,{'api_key':'private'})
        network.assert_not_called()

    def test_nested_json_rows_are_selected_without_changing_the_original_asset(self):
        original=json.dumps({'data':{'observations':[{'x':1,'label':'first','when':'2026-01-01'},{'x':2,'label':'second','when':'2026-01-02'}]},'version':3}).encode()
        with patch.object(public_files,'_bytes_request',return_value=original):
            metadata=self.service.fetch({'source_id':'public_file','params':{'url':'https://example.test/data.json','json_path':['data','observations'],'clock_columns':{'event_time':'when'}}})
        snapshot=self.service.store.dataset(metadata['id'])
        self.assertEqual([row['x']for row in snapshot['records']],[1,2])
        info,data=get(self.service.store,metadata['id'])
        self.assertEqual(data,original)
        self.assertEqual(info['json_path'],['data','observations'])
        with patch.object(public_files,'_bytes_request',return_value=original),self.assertRaises(ValueError):
            public_files.fetch('public_file',{'url':'https://example.test/data.json','json_path':['missing']})

    def test_public_text_can_use_builtin_counts_without_custom_code(self):
        with patch.object(public_files,'_bytes_request',return_value='Acme revenue grew 12% to USD 3 million.'.encode()):
            metadata=self.service.fetch({'source_id':'public_file','params':{'url':'https://example.test/report.txt'}})
        preview=self.service.text_features({'action':'preview','dataset_ids':[metadata['id']],'terms':['revenue']})
        self.assertTrue(any(candidate['value']==3000000 for candidate in preview['candidates']))
        self.assertTrue(any(candidate['value']==12 for candidate in preview['candidates']))

    def test_failed_http_or_parse_never_saves_a_healthy_dataset(self):
        with patch.object(public_files,'_bytes_request',side_effect=ConnectorError('HTTP 404')),self.assertRaises(ConnectorError):
            self.service.fetch({'source_id':'public_file','params':self.params})
        with patch.object(public_files,'_bytes_request',return_value=b'\xff\x00'),self.assertRaises(ValueError):
            self.service.fetch({'source_id':'public_file','params':self.params})
        self.assertEqual(self.service.store.datasets(),[])


if __name__=='__main__':unittest.main()
