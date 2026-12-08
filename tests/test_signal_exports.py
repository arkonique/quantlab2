"""Frozen signals remain portable without becoming inferred trading rules."""
from copy import deepcopy
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import error, request
from unittest.mock import patch

from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.signal_exports import export_signals
from quantlab.store import canonical, digest


class SignalExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.service = Service(self.home)
        self.rows = [
            {'when':'2026-01-02T21:00:00Z','known':'2026-01-02T20:59:00Z','weight':-.5,'ticker':'TSX:RY'},
            {'when':'2026-01-05T21:00:00Z','known':'2026-01-05T20:58:00Z','weight':.25,'ticker':'TSX:RY'}]
        self.dataset = self.save(self.rows)
        self.body = {'target':'ibkr','dataset_id':self.dataset['id'],'symbol':'TSX:RY','timeframe':'D',
                     'fields':{'effective_at':'when','available_at':'known','target_weight':'weight','symbol':'ticker'}}

    def save(self, rows):
        return self.service.store.save_dataset({'source_id':'research_artifact','simulated':True,
            'raw':{'records':rows},'records':rows,'provenance':{'script_id':'synthetic-user-model'}})

    def test_all_targets_bind_exact_source_hashes_and_canonical_manifests(self):
        for target in ('tradingview','ibkr','questrade'):
            result = self.service.signal_export(self.body | {'target':target})
            manifest = result['manifest']
            self.assertEqual(manifest['content_sha256'],hashlib.sha256(result['content'].encode()).hexdigest())
            self.assertEqual(manifest['manifest_sha256'],digest({k:v for k,v in manifest.items() if k!='manifest_sha256'}))
            self.assertEqual(result['manifest_json'].encode(),canonical(manifest))
            self.assertEqual(manifest['origin']['records_sha256'],self.dataset['records_hash'])
            self.assertTrue(manifest['origin']['simulated'])
            self.assertFalse(manifest['recomputes_model'])
            self.assertFalse(manifest['live_orders'])
            self.assertEqual(manifest['signal_count'],2)
            self.assertNotIn(str(self.home),result['content'])

    def test_broker_companions_resolve_exact_times_without_network_or_quantities(self):
        for target, field in [('ibkr','conid'),('questrade','symbolId')]:
            artifact = export_signals(self.service.store,self.body | {'target':target})
            scope = {'__name__':'signal_review_test'}
            exec(compile(artifact['content'],artifact['filename'],'exec'),scope)
            result = scope['review']('2026-01-02T16:00:00-05:00','123456')
            self.assertEqual(result[field],123456)
            self.assertEqual(result['target_weight'],-.5)
            self.assertEqual(result['network_requests'],0)
            self.assertFalse(result['quantity_inferred'])
            self.assertFalse(result['live_orders'])
            self.assertEqual(digest(scope['SIGNALS']),scope['SIGNAL_SHA256'])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(scope['main'](['--list']),0)
            self.assertEqual(len(json.loads(output.getvalue())['signals']),2)
            for stamp in ('2026-01-02T21:00:01Z','2026-01-02T21:00:00.000001Z','2026-01-02T21:00:00'):
                with self.assertRaises(ValueError):scope['review'](stamp,'123456')
            for invalid in (None,'0','-1','account 12','1;print(2)'):
                with self.assertRaises(ValueError):scope['review']('2026-01-02T21:00:00Z',invalid)

    def test_pine_uses_exact_confirmed_close_and_instrument_without_strategy_orders(self):
        content = export_signals(self.service.store,self.body | {'target':'tradingview'})['content']
        self.assertIn('//@version=6',content)
        self.assertIn('array.get(qlTimes, qlCursor) == time_close',content)
        self.assertIn('barstate.isconfirmed',content)
        self.assertIn('syminfo.tickerid != "TSX:RY"',content)
        self.assertIn('timeframe.period != "1D"',content)
        self.assertNotIn('strategy(',content)
        self.assertNotIn('strategy.entry',content)
        self.assertNotIn('request.',content)

    def test_pine_v6_timeframe_aliases_match_actual_chart_period_format(self):
        for supplied, expected in [('D','1D'),('W','1W'),('M','1M'),('S','1S'),('60','60'),('3M','3M')]:
            artifact=export_signals(self.service.store,self.body | {'target':'tradingview','timeframe':supplied})
            self.assertEqual(artifact['manifest']['timeframe'],supplied)
            self.assertEqual(artifact['manifest']['chart_timeframe'],expected)
            self.assertIn('timeframe.period != "'+expected+'"',artifact['content'])
        for invalid in ('3S','1441','366D','53W','13M'):
            with self.subTest(timeframe=invalid),self.assertRaises(ValueError):
                export_signals(self.service.store,self.body | {'timeframe':invalid})

    def test_submillisecond_timezone_offsets_cannot_be_silently_truncated(self):
        for field in ('when','known'):
            rows=deepcopy(self.rows)
            rows[0][field]='2026-01-02T21:00:00+00:00:00.000001'
            dataset=self.save(rows)
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'millisecond'):
                export_signals(self.service.store,self.body | {'dataset_id':dataset['id']})
        artifact=export_signals(self.service.store,self.body)
        scope={'__name__':'signal_review_test'}
        exec(compile(artifact['content'],artifact['filename'],'exec'),scope)
        with self.assertRaisesRegex(ValueError,'millisecond'):
            scope['review']('2026-01-02T21:00:00+00:00:00.000001','123456')

    def test_clocks_weights_order_symbol_and_missing_fields_are_not_inferred(self):
        changes = [{'when':'2026-01-02'}, {'when':'1969-01-01T00:00:00Z'},
                   {'when':'2026-01-02T21:00:00.000001Z'}, {'known':'2026-01-02T21:00:01Z'},
                   {'known':None}, {'weight':True}, {'weight':float('nan')},
                   {'weight':float('inf')}, {'weight':1.01}, {'ticker':'NASDAQ:AAPL'}]
        for change in changes:
            rows = deepcopy(self.rows)
            rows[0].update(change)
            # Non-finite input never enters the immutable JSON store.
            with self.subTest(change=str(change)),self.assertRaises(ValueError):
                dataset = self.save(rows)
                export_signals(self.service.store,self.body | {'dataset_id':dataset['id']})
        for rows in (list(reversed(self.rows)),self.rows+self.rows,self.rows*251,[{'weight':0}]):
            dataset = self.save(rows)
            with self.assertRaises(ValueError):export_signals(self.service.store,self.body | {'dataset_id':dataset['id']})

    def test_strict_controls_reject_code_paths_unknown_fields_and_ambiguous_maps(self):
        for change in ({'symbol':'AAPL"\nalert(1)'},{'timeframe':'0'}, {'target':'../x'},
                       {'dataset_id':'../x'}, {'key':'secret'}, {'fields':{'effective_at':'when','available_at':'when','target_weight':'weight'}},
                       {'fields':{'effective_at':'when','available_at':'known','target_weight':'weight[0]'}}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                export_signals(self.service.store,self.body | change)
        with patch.object(self.service.store,'credentials',side_effect=AssertionError('must not read vault')):
            self.service.signal_export(self.body)

    def test_tampered_source_cannot_be_exported_with_old_identity(self):
        path = self.home/'blobs'/(self.dataset['records_hash']+'.json')
        path.write_bytes(b'[]')
        with self.assertRaises(RuntimeError):self.service.signal_export(self.body)

    def test_cli_preserves_bytes_and_existing_files(self):
        selection = self.home/'selection.json'
        selection.write_text(json.dumps(self.body))
        source = self.home/'review.py'
        args = parser().parse_args(['--home',str(self.home),'export-signals','--file',str(selection),'--output',str(source)])
        with contextlib.redirect_stdout(io.StringIO()):execute(args)
        artifact = self.service.signal_export(self.body)
        self.assertEqual(source.read_bytes(),artifact['content'].encode())
        self.assertEqual(source.with_name(source.name+'.manifest.json').read_bytes(),canonical(artifact['manifest']))
        with self.assertRaisesRegex(ValueError,'new output'):execute(args)

    def test_authenticated_api_and_both_clients_use_the_same_selection(self):
        server,_ = make_server(0,self.home)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            base = 'http://127.0.0.1:'+str(server.server_port)
            client = APIClient(base,api_token(self.service.store))
            selection = {k:v for k,v in self.body.items() if k!='dataset_id'}
            self.assertEqual(client.signal_export(self.dataset['id'],**selection),LocalClient(self.home).signal_export(self.dataset['id'],**selection))
            anonymous = request.Request(base+'/api/signal-exports',data=canonical(self.body),headers={'Content-Type':'application/json'})
            with self.assertRaises(error.HTTPError) as caught:request.urlopen(anonymous)
            try:
                self.assertEqual(caught.exception.code,403)
            finally:
                caught.exception.close()
        finally:
            server.shutdown();server.server_close();thread.join()


if __name__=='__main__':unittest.main()
