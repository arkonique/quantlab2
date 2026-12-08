"""An empty validated event query is evidence, never a fabricated observation."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab.service import Service
from quantlab.store import Store, digest


class EmptySnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home=Path(temporary.name)
        self.fetched={'source_id':'usgs_earthquakes','records':[], 'raw':{'type':'FeatureCollection','features':[]},
            'provenance':{'schema_validated':True,'validated_empty_response':True}}

    def test_store_requires_explicit_opt_in_and_both_boolean_validation_flags(self):
        store=Store(self.home)
        with self.assertRaises(ValueError):store.save_dataset(self.fetched)
        for key in ('schema_validated','validated_empty_response'):
            for value in (None,False,1,'true'):
                invalid=deepcopy(self.fetched);invalid['provenance'][key]=value
                with self.assertRaises(ValueError):store.save_dataset(invalid,allow_empty=True)
        self.assertEqual(store.datasets(),[])

    def test_zero_count_retains_exact_raw_evidence_and_empty_normalized_hash(self):
        store=Store(self.home)
        dataset=store.save_dataset(self.fetched,allow_empty=True)
        self.assertEqual(dataset['count'],0)
        self.assertEqual(dataset['records_hash'],digest([]))
        self.assertEqual(store.dataset(dataset['id'])['records'],[])
        self.assertEqual(store.dataset_raw(dataset['id'])['raw'],self.fetched['raw'])

    def test_service_opt_in_does_not_allow_unverified_or_unrelated_empty_provider_data(self):
        service=Service(self.home)
        permission={'personal_use':True,'storage':True,'display':True,'redistribution':False}
        service.save_connection({'source_id':'usgs_earthquakes','credentials':{},'entitlement':permission})
        with patch('quantlab.connectors.fetch',return_value=self.fetched):
            saved=service.fetch({'source_id':'usgs_earthquakes','params':{}})
        self.assertEqual(saved['count'],0)
        unverified=deepcopy(self.fetched);unverified['provenance']={}
        with patch('quantlab.connectors.fetch',return_value=unverified),self.assertRaises(ValueError):
            service.fetch({'source_id':'usgs_earthquakes','params':{}})
        service.save_connection({'source_id':'fred','credentials':{'api_key':'SYNTHETIC-EMPTY-TEST'},'entitlement':permission})
        unrelated=self.fetched|{'source_id':'fred'}
        with patch('quantlab.connectors.fetch',return_value=unrelated),self.assertRaises(ValueError):
            service.fetch({'source_id':'fred','params':{}})
        self.assertEqual(len(service.store.datasets()),1)


if __name__=='__main__':unittest.main()
