import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import connectors
from quantlab.connectors import ConnectorError
from quantlab.service import Service
from quantlab.store import digest


PLACEHOLDERS={"broker_apis","earnings_calendar","reddit","x_api","planet","maxar","airbus","placer_ai","consumer_edge","similarweb"}


class SourceImplementationTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix='quantlab-source-audit-');self.addCleanup(folder.cleanup)
        self.service=Service(folder.name)

    def test_working_catalog_excludes_only_unimplemented_rows_not_topics_or_paid_adapters(self):
        from quantlab.reference_data import definitions
        raw=connectors.catalog()+definitions()
        expected={row['id'] for row in raw if row.get('status') in {'implemented','configurable'}}
        actual={row['id'] for row in self.service.catalog()}
        self.assertEqual(actual,expected)
        self.assertFalse(actual & PLACEHOLDERS)
        self.assertEqual({row['id'] for row in raw}-actual,PLACEHOLDERS)
        self.assertTrue({'custom_rest','bluegamma_curves','sharadar_stocks','sedar_plus','aqr','google_trends',
                         'marine_cadastre','copernicus','news_rss','guardian','safecast','crucix_live','osiris_ai'}<=actual)
        self.assertEqual(len(actual),len(self.service.catalog()))

    def test_unimplemented_requirements_remain_in_raw_audit_and_do_not_claim_import_adapters(self):
        raw={row['id']:row for row in connectors.catalog()}
        for identifier in PLACEHOLDERS:
            self.assertEqual(raw[identifier]['status'],'manual')
            with self.assertRaises(ValueError):self.service.source(identifier)
            with patch('quantlab.connectors._request',side_effect=AssertionError('No query')):
                with self.assertRaises(ConnectorError):connectors.fetch(identifier,{},{})

    def test_saved_legacy_manual_connection_is_retained_without_startup_login_or_key_read(self):
        entitlement={'personal_use':True,'storage':True,'display':True}
        self.service.store.save_connection('reddit',{'api_key':'SYNTHETIC-LEGACY'},entitlement)
        self.service.store.save_connection('bank_of_canada',{},entitlement)
        original=self.service.store.credentials
        def credentials(identifier):
            if identifier=='reddit':raise AssertionError('Inactive placeholder key should not be read')
            return original(identifier)
        with patch.object(self.service.store,'credentials',side_effect=credentials):
            rows=self.service.connections();sessions=self.service.session_setup()
        legacy=next(row for row in rows if row['source_id']=='reddit')
        self.assertFalse(legacy['available']);self.assertIsNone(legacy['session_auth'])
        self.assertEqual(legacy['implementation_state'],'not_implemented')
        self.assertNotIn('session_auth_error',legacy)
        self.assertEqual(sessions['pending_count'],0)
        self.assertEqual([row['source_id'] for row in sessions['entries']],['bank_of_canada'])
        self.assertEqual(original('reddit'),{'api_key':'SYNTHETIC-LEGACY'})

    def test_wizard_and_learning_counts_share_working_catalog_without_losing_broad_feed_registry(self):
        from quantlab.news_data import registry
        catalog_ids={row['id'] for row in self.service.catalog()}
        wizard=self.service.setup_wizard()
        self.assertEqual({row['id'] for row in wizard['sources']},catalog_ids)
        self.assertTrue(all(row['selectable'] for row in wizard['sources']))
        learning=self.service.learning()
        self.assertEqual(learning['coverage']['sources'],len(catalog_ids))
        for chapter in learning['chapters']:
            for step in chapter['steps']:
                if 'source_id' in step:self.assertIn(step['source_id'],catalog_ids)
        self.assertEqual(len(registry()),1377)

    def test_machine_audit_covers_every_named_requirement_and_working_dispatch_without_live_claims(self):
        from quantlab.reference_data import definitions
        root=Path(__file__).resolve().parents[1]
        audit=json.loads((root/'docs/evidence/source-implementation-audit.json').read_text(encoding='utf-8'))
        self.assertEqual(audit['receipt_hash'],digest({key:value for key,value in audit.items() if key!='receipt_hash'}))
        rows={row['source_id']:row for row in audit['sources']}
        self.assertEqual(set(rows),{row['id'] for row in connectors.catalog()+definitions()})
        self.assertEqual(set(audit['excluded_from_working_selection']),PLACEHOLDERS)
        self.assertEqual(audit['counts']['route_review_failed'],0)
        for row in rows.values():
            if row['listed_in_working_catalog']:
                self.assertEqual(row['dispatch']['status'],'resolved')
                self.assertTrue(row['dispatch']['routes'])
                for route in row['dispatch']['routes']:
                    self.assertTrue((root/route['file']).is_file())
                    self.assertGreater(route['line'],0)
            else:
                self.assertEqual(row['dispatch']['status'],'not_implemented')
                self.assertFalse(row['capabilities'])
                self.assertTrue(row['requirement_note'])
            self.assertIn('No provider was queried',row['evidence_limit'])


if __name__=='__main__':unittest.main()
