"""Checks over real retained observations, clocks, NLP and native estimation."""
from copy import deepcopy
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from examples.multisource import bond_study as study
from quantlab.service import Service


class BondStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = study.build_study()
        cls.inputs, cls.manifest = study._load_inputs(study.DIRECTORY)
        cls.analysis = study.analyze_study(cls.document)

    def test_real_sources_exact_snapshot_hashes_and_original_rows(self):
        self.assertEqual(self.document['id'], 'tlt_news')
        self.assertEqual(len(self.document['sources']), 4)
        self.assertEqual(len(self.document['records']), 742)
        self.assertEqual(len(self.inputs['tiingo_tlt.json']['records']), 765)
        self.assertEqual(sum(row['divCash'] > 0 for row in self.inputs['tiingo_tlt.json']['records']), 37)
        for source in self.document['sources']:
            self.assertFalse(source['snapshot']['simulated'])
            self.assertEqual(len(source['snapshot']['records']), 742)
            for row, original in zip(source['snapshot']['records'], self.document['records']):
                for field in source['fields']:
                    self.assertEqual(row[field], original[field])
                self.assertIsNone(row['available_at'])

    def test_build_is_offline_and_does_not_read_environment(self):
        with (patch('socket.create_connection', side_effect=AssertionError('No network')),
              patch('quantlab.connectors._request', side_effect=AssertionError('No provider'))):
            actual = study.build_study()
        self.assertEqual(study._digest(actual['records']), study._digest(self.document['records']))

    def test_next_session_targets_use_actual_prices_and_not_calendar_fill(self):
        prices = {row['event_time']: row for row in self.inputs['tiingo_tlt.json']['records']}
        irregular = False
        for row in self.document['records']:
            day, following = row['session_date'], row['next_session']
            self.assertGreater(following, day)
            self.assertAlmostEqual(row['next_tlt_total_return'], prices[following]['adjClose']/prices[day]['adjClose']-1, places=15)
            self.assertEqual(row['label_end'][:10], following)
            irregular |= (date.fromisoformat(following)-date.fromisoformat(day)).days > 1
        self.assertTrue(irregular)

    def test_dividend_adjusted_returns_match_explicit_cash_actions(self):
        rows = self.document['records']
        self.assertTrue(any(row['div_cash'] > 0 for row in rows))
        self.assertTrue(all(row['split_factor'] == 1 for row in rows))
        self.assertLess(max(abs(row['adjustment_return_difference']) for row in rows), 2e-10)
        self.assertTrue(any(abs(row['tlt_total_return']-row['tlt_price_return']) > .001 for row in rows))

    def test_candles_are_exact_raw_provider_ohlc_with_valid_envelopes(self):
        prices = {row['event_time']: row for row in self.inputs['tiingo_tlt.json']['records']}
        for row in self.document['records']:
            original=prices[row['session_date']]
            for field in ('open','high','low','close'):
                self.assertEqual(row['tlt_'+field],original[field])
        changed=deepcopy(self.inputs)
        changed['tiingo_tlt.json']['records'][0]['high']=1.
        changed['tiingo_tlt.json']['raw'][0]['high']=1.
        with self.assertRaisesRegex(ValueError,'OHLC'):
            study._validate_originals(changed)

    def test_cad_identity_and_canadian_holidays_are_not_filled(self):
        rows = self.document['records']
        self.assertEqual(sum(row['fx_return'] is None for row in rows), 34)
        for row in rows:
            if row['fx_return'] is None:
                self.assertIsNone(row['tlt_cad_return'])
                self.assertIsNone(row['cad_decomposition_error'])
            else:
                self.assertAlmostEqual(row['tlt_cad_return'], row['tlt_total_return']+row['fx_return']+row['tlt_total_return']*row['fx_return'], places=14)
                self.assertLess(abs(row['cad_decomposition_error']), 1e-15)

    def test_24_original_statement_dates_clocks_and_numeric_spans(self):
        news = self.document['news']
        self.assertEqual(len(news['snapshot']['records']), 24)
        self.assertEqual(sum(len(doc['numeric_candidates']) for doc in news['documents']),145)
        self.assertEqual(sum(row['statement_flag'] for row in self.document['records']), 24)
        for doc in news['documents']:
            self.assertIsNone(doc['available_at'])
            self.assertEqual(hashlib.sha256(doc['text'].encode()).hexdigest(), doc['document_sha256'])
            self.assertNotIn('Main Menu', doc['text'])
            self.assertIn('Voting for the monetary policy action', doc['text'])
            self.assertIn(datetime.fromisoformat(doc['announced_release_at']).hour, (18, 19))
            for candidate in doc['numeric_candidates']:
                self.assertEqual(doc['text'][candidate['start']:candidate['end']], candidate['matched_text'])
                self.assertIsNone(candidate['available_at'])

    def test_unknown_market_clocks_are_not_invented_from_release_dates(self):
        for row in self.document['records']:
            self.assertIsNone(row['available_at'])
            self.assertGreater(row['known_from'], row['label_end'])
        statements = [row for row in self.document['records'] if row['statement_flag']]
        self.assertTrue(all(row['announced_release_at'] is not None and row['available_at'] is None for row in statements))

    def test_source_value_mismatch_rejected(self):
        changed = deepcopy(self.inputs)
        changed['tiingo_tlt.json']['records'][0]['close'] += 1
        with self.assertRaisesRegex(ValueError, 'TLT observations differ'):
            study._validate_originals(changed)

    def test_changed_file_or_manifest_rejected_before_analysis(self):
        with tempfile.TemporaryDirectory(prefix='quantlab-real-bond-inputs-') as temporary:
            folder = Path(temporary)
            shutil.copyfile(study.DIRECTORY/'input_manifest.json', folder/'input_manifest.json')
            for filename in self.manifest['files']:
                shutil.copyfile(study.DIRECTORY/filename, folder/filename)
            path = folder/'tiingo_tlt.json'
            path.write_bytes(path.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError, 'Retained bond-study input changed'):
                study.build_study(folder)
            manifest = folder/'input_manifest.json'
            manifest.write_bytes(manifest.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError, 'input manifest changed'):
                study.build_study(folder)

    def test_training_labels_end_before_frozen_holdout(self):
        split = self.document['split']
        training = [row for row in self.document['records'] if row['label_end'] <= split['train_end']]
        holdout = [row for row in self.document['records'] if row['event_time'] >= split['holdout_start']]
        self.assertEqual((len(training), len(holdout)), (494, 247))
        self.assertLess(max(row['label_end'] for row in training), min(row['event_time'] for row in holdout))
        crossing = [row for row in self.document['records'] if row['event_time'] <= split['train_end'] < row['label_end']]
        self.assertEqual(len(crossing), 1)
        self.assertEqual(crossing[0]['session_date'], '2023-12-29')

    def test_native_results_reproduce_and_news_failure_is_reported(self):
        retained = json.loads((study.DIRECTORY/'analysis.json').read_bytes())
        self.assertEqual(self.analysis, retained)
        self.assertTrue(self.analysis['strong_direction_supported'])
        self.assertFalse(self.analysis['incremental_news_holdout_improved'])
        self.assertLess(self.analysis['attribution']['coefficients'][1], 0)
        self.assertGreater(self.analysis['holdout']['news']['mse'], self.analysis['holdout']['baseline']['mse'])
        for result in self.analysis['nested'].values():
            self.assertEqual(len(result['folds']), 8)
            for fold in result['folds']:
                self.assertTrue(all(int(i)+1 < int(fold['test_start'])-1 for i in fold['outer_train_indices']))

    def test_holdout_target_changes_cannot_change_training_coefficients(self):
        changed = deepcopy(self.document)
        for row in changed['records']:
            if row['event_time'] >= changed['split']['holdout_start']:
                row['next_tlt_total_return'] += .1
        actual = study.analyze_study(changed)
        self.assertEqual(actual['fixed_training_fits'], self.analysis['fixed_training_fits'])
        self.assertNotEqual(actual['holdout']['news']['mse'], self.analysis['holdout']['news']['mse'])

    def test_strict_default_rejects_unknown_historical_publication(self):
        with tempfile.TemporaryDirectory(prefix='quantlab-real-bond-strict-') as temporary:
            service = Service(Path(temporary))
            dataset = service.store.save_dataset({'source_id':'real_bond_example','simulated':False,
                'records':self.document['records'],'raw':{'study_id':'tlt_news'}})
            with self.assertRaisesRegex(ValueError, 'mature, decision-available'):
                service.run({'method':'factor_model','params':{'hac_lags':0},'research_selection':{
                    'dataset_id':dataset['id'],'feature_fields':self.document['baseline_features'],
                    'target_field':self.document['target'],'decision_time_field':'event_time','label_end_field':'label_end',
                    'as_of':'2024-12-31T23:59:59Z'}})

    def test_actual_guided_nlp_preview_publication_and_restart(self):
        with tempfile.TemporaryDirectory(prefix='quantlab-real-bond-news-') as temporary:
            home=Path(temporary);service=Service(home)
            dataset=service.store.save_dataset(self.document['news']['snapshot'],'Real FOMC statement corpus')
            preview=service.text_features({'action':'preview','dataset_ids':[dataset['id']],
                'text_fields':['text'],'identifier_field':'document_id','url_field':'url',
                'event_time_field':'announced_release_at','terms':study.TERMS})
            self.assertEqual(len(preview['documents']),24)
            self.assertEqual(len(preview['candidates']),145)
            published=service.text_features({'action':'publish','preview_id':preview['preview_id'],
                'preview_hash':preview['preview_hash'],'documents':[{'document_id':doc['id'],
                'feature_keys':['word_count','number_count','term_0_count']} for doc in preview['documents']]})
            reopened=Service(home).store.dataset(published['id'])
            self.assertEqual(len(reopened['records']),72)
            self.assertTrue(all(row['available_at'] is None for row in reopened['records']))
            self.assertFalse(reopened['dataset']['simulated'])


if __name__ == '__main__':
    unittest.main()
