"""Dated source outcomes stay distinct from validation, imports and current uptime."""
from copy import deepcopy
import hashlib,json,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch

from quantlab import connectors, source_status
from quantlab.service import Service
from quantlab.store import ROOT,digest

ENTITLEMENT={"personal_use":True,"storage":True,"display":True,"redistribution":False}


class ValidationStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.s=Service(self.temp.name)

    def explicit(self,status,when,source="alpha_vantage"):
        r={"id":uuid.uuid4().hex,"sources":[{"source_id":source,"status":status,"checked_at":when,"reason":"Original fixed query result"}]}
        r['receipt_hash']=digest(r);folder=self.s.store.home/'evidence'/r['id'];folder.mkdir(parents=True)
        p=folder/'live-sources.json';p.write_text(json.dumps(r));return p

    def legacy(self,**changes):
        raw={"Meta Data":{"2. Symbol":"IBM"},"Time Series (Daily)":{
            "2026-12-04":{"1. open":"100","2. high":"104","3. low":"99","4. close":"103","5. volume":"1000"},
            "2026-12-03":{"1. open":"99","2. high":"101","3. low":"98","4. close":"100","5. volume":"1200"}}}
        rows,_=connectors._normalize('alpha_vantage',raw,{})
        when='2026-12-07T00:58:14Z'
        for row in rows:row.update(available_at=None,retrieved_at=when,source_id='alpha_vantage')
        sha=hashlib.sha256((ROOT/'quantlab/connectors.py').read_bytes()).hexdigest()
        data={"source_id":"alpha_vantage","fetched_at":when,"records":rows,"raw":json.dumps(raw),
          "request":{"url":"https://www.alphavantage.co/query","method":"GET","body":None,
                     "params":{"function":"TIME_SERIES_DAILY","symbol":"IBM","outputsize":"compact","apikey":"[REDACTED]"}},
          "provenance":{"normalizer_sha256":sha,"module_hashes":{"connectors.py":sha},"entitlement_at_ingestion":ENTITLEMENT}}
        data.update(changes);return self.s.store.save_dataset(data,'Retained source-bound fixture')

    def row(self,source='alpha_vantage'):
        return next(r for r in self.s.validation_status()['sources'] if r['source_id']==source)

    def test_later_verified_retained_download_supersedes_blocked_check_without_relabelling_it(self):
        receipt=self.explicit('blocked_credentials','2026-12-05T18:57:35+00:00');original=receipt.read_bytes();d=self.legacy()
        row=self.row();self.assertEqual(row['status'],'data_ingested');self.assertEqual(row['count'],2)
        self.assertEqual(row['checked_at'],d['fetched_at']);self.assertTrue(row['explicit_check_superseded'])
        self.assertEqual(row['last_explicit_check']['status'],'blocked_credentials')
        self.assertTrue(row['proof']['original_response_reproduces_records']);self.assertEqual(receipt.read_bytes(),original)
        self.assertNotIn('validation_id',row)

    def test_later_explicit_failure_wins_and_retained_ingestion_remains_separate(self):
        self.legacy();self.explicit('failed','2026-12-08T01:00:00Z')
        row=self.row();self.assertEqual(row['status'],'failed');self.assertEqual(row['basis'],'explicit_provider_check')
        self.assertEqual(row['latest_successful_ingestion']['status'],'data_ingested');self.assertFalse(row['explicit_check_superseded'])

    def test_receipt_order_uses_actual_instants_not_timezone_string_order(self):
        self.explicit('failed','2026-12-07T01:30:00+02:00',source='fred')
        self.explicit('passed','2026-12-07T00:00:00Z',source='fred')
        self.assertEqual(self.row('fred')['status'],'passed')

    def test_manual_import_and_unproven_named_provider_data_are_not_promoted(self):
        self.explicit('blocked_credentials','2026-12-05T00:00:00Z')
        self.s.store.save_dataset({'source_id':'alpha_vantage','fetched_at':'2026-12-09T00:00:00Z','raw':'manual CSV',
            'records':[{'event_time':'2026-12-04','close':100}]})
        self.assertEqual(self.row()['status'],'blocked_credentials')
        self.assertIsNone(self.row()['latest_successful_ingestion'])

    def test_unproven_manual_import_timestamp_does_not_break_explicit_receipts(self):
        self.explicit('blocked_credentials','2026-12-05T00:00:00Z')
        for when in ('2026-12-09T00:00:00','not-a-date'):
            self.s.store.save_dataset({'source_id':'alpha_vantage','fetched_at':when,'raw':'manual CSV',
                'records':[{'event_time':'2026-12-04','close':100}]})
        self.assertEqual(self.row()['status'],'blocked_credentials')
        self.assertIsNone(self.row()['latest_successful_ingestion'])

    def test_simulated_or_synthetic_retained_source_is_not_promoted(self):
        for changes in ({'simulated':True},{'provenance':{'synthetic':True}}):
            with self.subTest(changes=changes):
                d=self.legacy(**changes)
                self.assertIsNone(source_status._legacy_alpha(self.s.store,d))

    def test_legacy_wrong_source_request_symbol_raw_or_adapter_hash_reject(self):
        valid=self.legacy();saved=self.s.store.dataset(valid['id'])
        cases=[]
        for update in ({'url':'https://other.example/query'},{'method':'POST'}):
            bad=deepcopy(valid);bad['request'].update(update);cases.append(bad)
        bad=deepcopy(valid);bad['request']['params']['symbol']='MSFT';cases.append(bad)
        bad=deepcopy(valid);bad['provenance']['normalizer_sha256']='a'*64;bad['provenance']['module_hashes']={'connectors.py':'a'*64};cases.append(bad)
        bad=deepcopy(valid);bad['records_hash']=self.s.store.blob(saved['records'][:-1]);cases.append(bad)
        for bad in cases:
            with self.subTest(bad=bad['request']),patch.object(self.s.store,'dataset',return_value={'dataset':bad,'records':saved['records']}):
                self.assertIsNone(source_status._legacy_alpha(self.s.store,bad))

    def test_no_adapter_artifact_or_changed_normalizer_does_not_assert_legacy_transport(self):
        d=self.legacy()
        with patch.object(source_status,'_adapter_artifact',return_value=None):
            self.assertIsNone(source_status._legacy_alpha(self.s.store,d))
        with patch.object(source_status,'_adapter_artifact',return_value=(b'def _normalize(): pass','retained_release_adapter')):
            self.assertIsNone(source_status._legacy_alpha(self.s.store,d))

    def test_explicit_retained_proof_persists_portably_without_creating_fresh_check(self):
        p=self.explicit('blocked_credentials','2026-12-05T00:00:00Z');original=p.read_bytes();d=self.legacy()
        before=list((self.s.store.home/'evidence').glob('*/source-ingestion.json'))
        self.row();self.assertEqual(list((self.s.store.home/'evidence').glob('*/source-ingestion.json')),before)
        receipt=source_status.persist_verified_retained_ingestion(self.s.store,d['id'])
        self.assertEqual(receipt['checked_at'],d['fetched_at']);self.assertIn('verified_at',receipt)
        self.assertEqual(receipt['basis'],'verified_retained_ingestion');self.assertEqual(p.read_bytes(),original)
        self.assertNotIn('[REDACTED]',json.dumps(receipt));self.assertNotIn('params',json.dumps(receipt))
        with patch.object(source_status,'_adapter_artifact',return_value=None):
            row=self.row();self.assertEqual(row['status'],'data_ingested');self.assertEqual(row['dataset_id'],d['id'])
            self.assertEqual(row['last_explicit_check']['status'],'blocked_credentials')
            again=source_status.persist_verified_retained_ingestion(self.s.store,d['id'])
        self.assertEqual(again,receipt)
        self.assertEqual(len(list((self.s.store.home/'evidence').glob('*/source-ingestion.json'))),1)

    def test_persist_retained_proof_requires_independent_artifact_and_bound_response(self):
        d=self.legacy()
        with patch.object(source_status,'_adapter_artifact',return_value=None),self.assertRaisesRegex(ValueError,'independently verified'):
            source_status.persist_verified_retained_ingestion(self.s.store,d['id'])
        self.assertEqual(list((self.s.store.home/'evidence').glob('*/source-ingestion.json')),[])
        manual=self.s.store.save_dataset({'source_id':'alpha_vantage','records':[{'value':1}],'raw':'manual'})
        with self.assertRaisesRegex(ValueError,'independently verified'):
            source_status.persist_verified_retained_ingestion(self.s.store,manual['id'])

    def test_portable_retained_adapter_tampering_is_rejected(self):
        d=self.legacy();r=source_status.persist_verified_retained_ingestion(self.s.store,d['id'])
        p=self.s.store.home/'blobs'/(r['proof']['adapter_blob_hash']+'.json')
        p.write_text('"changed adapter"')
        with self.assertRaisesRegex(RuntimeError,'integrity'):
            self.s.validation_status()

    def test_public_export_preserves_separate_observations_and_omits_private_fields(self):
        from scripts.export_validation import source_summary
        self.explicit('blocked_credentials','2026-12-05T00:00:00Z');self.legacy();row=self.row()
        row['request']={'params':{'apikey':'SYNTHETIC-PRIVATE-KEY'}}
        row['last_explicit_check']['error']='URL with api_key=SYNTHETIC-PRIVATE-KEY'
        row['last_explicit_check']['headers']={'Authorization':'SYNTHETIC-PRIVATE-KEY'}
        row['proof']['raw_response']='SYNTHETIC-PRIVATE-KEY'
        public=source_summary(row)
        self.assertEqual(public['basis'],'verified_retained_ingestion')
        self.assertTrue(public['explicit_check_superseded'])
        self.assertEqual(public['last_explicit_check']['status'],'blocked_credentials')
        self.assertEqual(public['latest_ingestion']['status'],'data_ingested')
        self.assertEqual(public['latest_successful_ingestion']['status'],'data_ingested')
        self.assertNotIn('SYNTHETIC-PRIVATE-KEY',json.dumps(public))
        self.assertNotIn('request',public)

    def fetched(self,**changes):
        r={'source_id':'fred','fetched_at':'2026-12-07T01:00:00Z','raw':'{"observations":[{"date":"2026-12-04","value":"3"}]}',
           'records':[{'event_time':'2026-12-04','value':3}],
           'request':{'url':'https://api.stlouisfed.org/fred/series/observations','method':'GET','params':{'api_key':'[REDACTED]'}}}
        r.update(changes);return r

    def test_service_fetch_records_stored_ingestion_and_preserves_previous_explicit_check(self):
        self.s.save_connection({'source_id':'fred','credentials':{'api_key':'SYNTHETIC-PRIVATE-KEY'},'entitlement':ENTITLEMENT})
        self.explicit('blocked_credentials','2026-12-05T00:00:00Z','fred')
        with patch('quantlab.connectors.fetch',return_value=self.fetched()):d=self.s.fetch({'source_id':'fred','params':{}})
        row=self.row('fred');self.assertEqual(row['status'],'data_ingested');self.assertEqual(row['dataset_id'],d['id'])
        self.assertEqual(row['last_explicit_check']['status'],'blocked_credentials')
        self.assertEqual(len(list((self.s.store.home/'evidence').glob('*/source-ingestion.json'))),1)
        self.assertNotIn('SYNTHETIC-PRIVATE-KEY',json.dumps(self.s.validation_status()))

    def test_later_failed_ingestion_is_not_hidden_or_described_as_provider_outage(self):
        self.s.save_connection({'source_id':'fred','credentials':{'api_key':'SYNTHETIC-PRIVATE-KEY'},'entitlement':ENTITLEMENT})
        with patch('quantlab.connectors.fetch',return_value=self.fetched()):self.s.fetch({'source_id':'fred','params':{}})
        secret='SYNTHETIC-PRIVATE-KEY'
        with patch('quantlab.connectors.fetch',side_effect=ValueError('Untrusted echo '+secret)),self.assertRaises(ValueError):
            self.s.fetch({'source_id':'fred','params':{'bad':secret}})
        row=self.row('fred');self.assertEqual(row['status'],'ingestion_attempt_failed')
        self.assertFalse(row['provider_outage_established']);self.assertEqual(row['latest_successful_ingestion']['status'],'data_ingested')
        self.assertNotIn(secret,json.dumps(self.s.validation_status()))
        self.assertEqual(len(list((self.s.store.home/'evidence').glob('*/source-ingestion.json'))),2)

    def test_missing_raw_transport_or_declared_simulation_does_not_gain_ingested_status(self):
        for changes in ({'request':{}},{'raw':None},{'simulated':True},{'provenance':{'synthetic':True}}):
            d=self.s.store.save_dataset(self.fetched(**changes))
            self.assertIsNone(source_status.record_ingestion(self.s.store,d))
        self.assertEqual(self.s.validation_status()['sources'],[])

    def test_tampered_ingestion_receipt_and_metadata_are_rejected(self):
        d=self.s.store.save_dataset(self.fetched());r=source_status.record_ingestion(self.s.store,d)
        p=self.s.store.home/'evidence'/r['id']/'source-ingestion.json';original=p.read_text();p.write_text(original.replace('data_ingested','passed'))
        with self.assertRaisesRegex(RuntimeError,'integrity'):self.s.validation_status()
        p.write_text(original);bad=deepcopy(d);bad['request']['url']='https://other.example'
        with self.s.store.connect() as db:db.execute('UPDATE datasets SET metadata=? WHERE id=?',(json.dumps(bad),d['id']))
        with self.assertRaisesRegex(RuntimeError,'identity'):self.s.validation_status()

    def test_explicit_receipt_integrity_and_timezone_validation_fail_closed(self):
        p=self.explicit('passed','2026-12-07T00:00:00')
        with self.assertRaisesRegex(RuntimeError,'timezone'):self.s.validation_status()
        p.write_text(p.read_text().replace('passed','failed'))
        with self.assertRaisesRegex(RuntimeError,'integrity'):self.s.validation_status()

    def test_successful_empty_listing_does_not_claim_observations(self):
        d=self.s.store.save_dataset({'source_id':'alpha_listings','fetched_at':'2026-12-07T00:00:00Z','records':[],
            'raw':'symbol,name\n','request':{'url':'https://www.alphavantage.co/query','method':'GET'},
            'provenance':{'schema_validated':True,'validated_empty_response':True}},allow_empty=True)
        r=source_status.record_ingestion(self.s.store,d);self.assertEqual(r['status'],'ingestion_empty')
        row=self.row('alpha_listings');self.assertEqual(row['status'],'ingestion_empty');self.assertEqual(row['count'],0)
        self.assertIsNone(row['latest_successful_ingestion'])

    def test_explicit_completed_validation_supersedes_its_ingestion_observation(self):
        self.s.save_connection({'source_id':'fred','credentials':{'api_key':'SYNTHETIC-PRIVATE-KEY'},'entitlement':ENTITLEMENT})
        from quantlab.live_validation import validate_sources
        with patch('quantlab.live_validation.fetch',return_value=self.fetched()):
            report=validate_sources(self.temp.name,['fred'])
        row=self.row('fred');self.assertEqual(row['status'],'passed');self.assertEqual(row['basis'],'explicit_provider_check')
        self.assertEqual(row['validation_id'],report['id']);self.assertIsNotNone(row['latest_successful_ingestion'])
        self.assertIn('request_started_at',row)

    def test_new_explicit_failure_never_copies_exception_secrets(self):
        self.s.save_connection({'source_id':'fred','credentials':{'api_key':'SYNTHETIC-PRIVATE-KEY'},'entitlement':ENTITLEMENT})
        from quantlab.live_validation import validate_sources
        with patch('quantlab.live_validation.fetch',side_effect=ValueError('Untrusted echo SYNTHETIC-PRIVATE-KEY')):
            report=validate_sources(self.temp.name,['fred'])
        row=self.row('fred');self.assertEqual(row['status'],'failed');self.assertEqual(row['error'],'ValueError')
        self.assertNotIn('SYNTHETIC-PRIVATE-KEY',json.dumps(report))
        self.assertNotIn('SYNTHETIC-PRIVATE-KEY',json.dumps(self.s.validation_status()))


if __name__=='__main__':unittest.main()
