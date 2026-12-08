import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import connectors
from quantlab.service import Service

RAW={"results":[{"recall_number":"D-0001-2026","report_date":"20261201","recall_initiation_date":"20261120","reason_for_recall":"Test"}]}

class OpenFDAOptionalKeyTests(unittest.TestCase):
    def test_anonymous_query_omits_key_and_preserves_provider_report_date(self):
        with patch.object(connectors,'_request',return_value=json.dumps(RAW)) as request:
            result=connectors.fetch('openfda',{'limit':1},{})
        self.assertEqual(request.call_args.args[1],{'limit':1})
        self.assertEqual(len(result['records']),1)
        self.assertEqual(result['records'][0]['event_time'],'20261201')
        self.assertIsNone(result['records'][0]['available_at'])

    def test_configured_key_is_sent_only_to_fda_and_redacted(self):
        secret='example-private-fda-key'
        with patch.object(connectors,'_request',return_value='{"results":[]}') as request:
            result=connectors.fetch('openfda',{'limit':1},{'api_key':secret})
        self.assertEqual(request.call_args.args[0],'https://api.fda.gov/drug/enforcement.json')
        self.assertEqual(request.call_args.args[1]['api_key'],secret)
        self.assertNotIn(secret,json.dumps(result))

    def test_setup_and_normal_ingestion_work_without_optional_key(self):
        source=next(row for row in connectors.catalog() if row['id']=='openfda')
        self.assertFalse(source['key_required'])
        self.assertFalse(source['credential_fields'][0]['required'])
        with tempfile.TemporaryDirectory() as home:
            service=Service(Path(home))
            service.save_connection({'source_id':'openfda','credentials':{},'entitlement':{'personal_use':True,'storage':True,'display':True}})
            with patch.object(connectors,'_request',return_value=json.dumps(RAW)):
                saved=service.fetch({'source_id':'openfda','params':{'limit':1}})
            self.assertEqual(saved['count'],1)
            self.assertEqual(service.store.dataset(saved['id'])['records'][0]['recall_number'],'D-0001-2026')


if __name__=='__main__':
    unittest.main()
