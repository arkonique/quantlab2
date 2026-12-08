from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import crypto_market_data as crypto
from quantlab.connectors import ConnectorError
from quantlab.service import Service
from quantlab.store import digest


BINANCE_TRADES=[{'id':9007199254740993,'price':'100.00000001','qty':'0.0100','quoteQty':'1.0000000001',
                 'time':1704067200123,'isBuyerMaker':True,'isBestMatch':True}]
KRAKEN_TRADES={'error':[],'result':{'BTC/USD':[['100.01','0.002',1704067200.123456,'b','l','',17]],'last':'1704067200123456789'}}
KRAKEN_QUOTE={'error':[],'result':{'BTC/USD':{'a':['101','2','2.125'],'b':['100','1','1.250'],'c':['100.5','0.1'],'v':['10','20']}}}
COINBASE_TRADES=[{'trade_id':18,'side':'buy','price':'101.0001','size':'0.01','time':'2024-01-01T00:00:00.123456789Z'}]
COINBASE_BOOK={'bids':[['100','2',3],['99','4',1]],'asks':[['101','3',2],['102','5',7]],
               'sequence':9007199254740993,'time':'2024-01-01T00:00:00.123456789Z','auction_mode':False,'auction':None}
STABLE=[{'date':'1704067200','totalCirculating':{'peggedEUR':4},'totalCirculatingUSD':{'peggedEUR':None}},
        {'date':'1704153600','totalCirculating':{'peggedEUR':5},'totalCirculatingUSD':{'peggedEUR':5.5}}]
FEES={'name':'SIMULATED protocol','totalDataChart':[[1704067200,-3],[1704153600,None],[1704240000,12]]}
POOL='747c1d2a-c668-4682-b9f9-296708a3dd90'
YIELDS={'status':'success','data':[{'timestamp':'2024-01-01T00:00:00Z','tvlUsd':100,'apy':3.6,'apyBase':3.6,'apyReward':None},
                                   {'timestamp':'2024-01-02T00:00:00Z','tvlUsd':110,'apy':-0.1,'apyBase':None,'apyReward':None}]}


class CryptoModesTests(unittest.TestCase):
    def fetch(self,source,raw,params):
        with patch('quantlab.crypto_market_data._request',return_value=deepcopy(raw)) as transport:
            result=crypto.fetch(source,params)
        self.assertEqual(result['raw'],raw)
        self.assertEqual(result['provenance']['mode'],params['mode'])
        for row in result['records']:
            self.assertEqual(row['available_at'],result['fetched_at'])
            self.assertEqual(row['known_from'],result['fetched_at'])
            self.assertFalse(row['historical_publication_known'])
            self.assertEqual(row['snapshot_hash'],digest(raw))
        self.assertFalse(transport.call_args.kwargs.get('retry_429',True))
        return result,transport

    def test_binance_trade_ids_decimal_precision_and_maker_direction(self):
        result,transport=self.fetch('binance',BINANCE_TRADES,{'mode':'trades','symbol':'BTCUSDT','limit':1})
        row=result['records'][0]
        self.assertEqual(row['trade_id'],'9007199254740993')
        self.assertEqual(row['price_text'],'100.00000001');self.assertEqual(row['quantity_text'],'0.0100')
        self.assertEqual((row['maker_side'],row['taker_side']),('buy','sell'))
        self.assertEqual(row['event_time'],'2024-01-01T00:00:00.123000+00:00')
        self.assertEqual(transport.call_args.args,('https://api.binance.com/api/v3/trades',{'symbol':'BTCUSDT','limit':1}))

    def test_binance_quote_has_no_invented_exchange_timestamp(self):
        raw={'symbol':'BTCUSDT','bidPrice':'100','bidQty':'1','askPrice':'101','askQty':'2'}
        result,_=self.fetch('binance',raw,{'mode':'quote'})
        self.assertIsNone(result['records'][0]['event_time']);self.assertEqual(result['records'][0]['ask_quantity'],2)
        raw['symbol']='OTHER'
        with self.assertRaises(ConnectorError):self.fetch('binance',raw,{'mode':'quote'})

    def test_binance_depth_ladder_sequence_and_requested_local_bound(self):
        raw={'lastUpdateId':9007199254740993,'bids':[['100','2'],['99','3']], 'asks':[['101','4'],['102','5']]}
        result,transport=self.fetch('binance',raw,{'mode':'order_book','depth':1})
        self.assertEqual(len(result['records']),2)
        self.assertEqual(transport.call_args.args[1]['limit'],5)
        self.assertTrue(result['provenance']['scope']['truncated'])
        self.assertTrue(all(row['sequence']=='9007199254740993' and row['event_time'] is None for row in result['records']))

    def test_kraken_trade_cursor_and_provider_pair_are_lossless(self):
        result,transport=self.fetch('kraken',KRAKEN_TRADES,{'mode':'trades','limit':1,'since':'1704067200000000000'})
        self.assertEqual(result['provenance']['scope']['next_cursor'],'1704067200123456789')
        self.assertEqual(result['records'][0]['provider_symbol'],'BTC/USD')
        self.assertEqual(result['records'][0]['taker_side'],'buy')
        self.assertEqual(transport.call_args.args[1],{'pair':'XBTUSD','assetVersion':1,'count':1,'since':'1704067200000000000'})

    def test_kraken_ticker_lot_fields_and_level_clocks_stay_distinct(self):
        result,_=self.fetch('kraken',KRAKEN_QUOTE,{'mode':'quote'})
        row=result['records'][0]
        self.assertEqual(row['ask_whole_lot_volume'],2);self.assertEqual(row['ask_lot_volume'],2.125)
        self.assertIsNone(row['event_time'])
        raw={'error':[],'result':{'BTC/USD':{'bids':[['100','1',1704067200]],'asks':[['101','2',1704067201]]}}}
        result,_=self.fetch('kraken',raw,{'mode':'order_book','depth':1})
        self.assertEqual(result['records'][0]['event_time_basis'],'provider_level_timestamp')
        self.assertIsNone(result['records'][0]['snapshot_time'])
        self.assertNotEqual(result['records'][0]['event_time'],result['records'][1]['event_time'])

    def test_coinbase_maker_side_and_nanosecond_source_clock(self):
        result,transport=self.fetch('coinbase',COINBASE_TRADES,{'mode':'trades','limit':1,'after':'999'})
        row=result['records'][0]
        self.assertEqual((row['maker_side'],row['taker_side']),('buy','sell'))
        self.assertEqual(row['provider_time'],'2024-01-01T00:00:00.123456789Z')
        self.assertEqual(row['event_time'],'2024-01-01T00:00:00.123456+00:00')
        self.assertEqual(transport.call_args.args[1]['after'],'999')

    def test_coinbase_ticker_does_not_label_last_trade_time_as_quote_time(self):
        raw={'bid':'100','ask':'101','price':'100.5','size':'0.2','trade_id':18,'volume':'10','time':'2024-01-01T00:00:00Z'}
        result,_=self.fetch('coinbase',raw,{'mode':'quote'})
        row=result['records'][0]
        self.assertIsNone(row['event_time']);self.assertEqual(row['last_trade_time'],'2024-01-01T00:00:00+00:00')

    def test_coinbase_book_aggregated_size_is_not_multiplied_by_order_count(self):
        result,transport=self.fetch('coinbase',COINBASE_BOOK,{'mode':'order_book','depth':2})
        self.assertEqual(transport.call_args.args[1],{'level':2})
        first=result['records'][0]
        self.assertEqual(first['quantity'],2);self.assertEqual(first['number_of_orders'],3)
        self.assertEqual(first['sequence'],'9007199254740993')
        self.assertEqual(first['provider_time'],'2024-01-01T00:00:00.123456789Z')
        self.assertTrue(all(row['aggregated_price_level'] for row in result['records']))

    def test_books_reject_duplicate_unordered_negative_or_malformed_levels(self):
        for change in [lambda x:x['bids'].append(x['bids'][0]),lambda x:x['asks'].reverse(),
                       lambda x:x['bids'][0].__setitem__(1,'-1'),lambda x:x['bids'][0].__setitem__(2,True)]:
            raw=deepcopy(COINBASE_BOOK);change(raw)
            with self.subTest(raw=raw),self.assertRaises(ConnectorError):self.fetch('coinbase',raw,{'mode':'order_book','depth':2})
        raw=deepcopy(COINBASE_BOOK);raw['bids']=[['1.00000000000000001','2',1],['1.00000000000000000','2',1]]
        result,_=self.fetch('coinbase',raw,{'mode':'order_book','depth':2})
        self.assertEqual(len(result['records']),4)

    def test_defi_stablecoin_supply_currency_nulls_and_explicit_date_paging(self):
        params={'mode':'stablecoins','stablecoin':2,'chain':'Ethereum','start':'2024-01-01','end':'2024-01-02','limit':1}
        result,transport=self.fetch('defillama',STABLE,params)
        row=result['records'][0]
        self.assertEqual(row['peg_type'],'peggedEUR');self.assertEqual(row['circulating_supply'],4)
        self.assertIsNone(row['market_cap_usd']);self.assertIsNone(row['unreleased_supply'])
        self.assertTrue(result['provenance']['scope']['has_more'])
        self.assertEqual(transport.call_args.args,('https://stablecoins.llama.fi/stablecoincharts/Ethereum',{'stablecoin':2}))
        second,_=self.fetch('defillama',STABLE,{**params,'offset':1})
        self.assertEqual(second['records'][0]['market_cap_usd'],5.5)
        self.assertFalse(second['provenance']['scope']['has_more'])

    def test_fees_keep_negative_and_missing_observations_and_not_only_current_summary(self):
        result,transport=self.fetch('defillama',FEES,{'mode':'fees','protocol':'example','data_type':'dailyRevenue','start':'2024-01-01','end':'2024-01-03'})
        self.assertEqual([row['value'] for row in result['records']],[-3,None,12])
        self.assertTrue(all(row['unit']=='USD' for row in result['records']))
        self.assertEqual(transport.call_args.args,('https://api.llama.fi/summary/fees/example',{'dataType':'dailyRevenue'}))

    def test_yield_pool_history_is_exact_percent_with_deprecation_disclosed(self):
        result,transport=self.fetch('defillama',YIELDS,{'mode':'yield_history','pool':POOL,'start':'2024-01-01','end':'2024-01-02'})
        self.assertEqual([row['apy_percent'] for row in result['records']],[3.6,-0.1])
        self.assertIsNone(result['records'][0]['apy_reward_percent'])
        self.assertTrue(result['provenance']['scope']['deprecated_free_endpoint'])
        self.assertTrue(any('deprecated' in warning for warning in result['warnings']))
        self.assertEqual(transport.call_args.args,('https://yields.llama.fi/chart/'+POOL,{}))

    def test_invalid_controls_credentials_and_paths_never_reach_transport(self):
        cases=[('binance',{'mode':'trades','symbol':'BTCUSDT&api_key=bad'}),('kraken',{'mode':'trades','since':1.2}),
            ('coinbase',{'mode':'trades','before':'1','after':'2'}),('coinbase',{'mode':'order_book','level':3}),
            ('coinbase',{'mode':'order_book','depth':True}),('coinbase',{'mode':'order_book','level':1,'depth':2}),
            ('defillama',{'mode':'yield_history','pool':'../../keys'}),('defillama',{'mode':'fees','protocol':'aave?key=x'}),
            ('defillama',{'mode':'fees','start':'2020-01-01','end':'2024-01-01'}),('defillama',{'mode':'fees','data_type':[]}),
            ('binance',{'mode':[]}),('binance',{'mode':'quote','endpoint':'https://evil.example'}),('binance',{'mode':'trades','limit':1001})]
        with patch('quantlab.crypto_market_data._request',side_effect=AssertionError('No request')):
            for source,params in cases:
                with self.subTest(source=source,params=params),self.assertRaises(ConnectorError):crypto.fetch(source,params)
            with self.assertRaises(ConnectorError):crypto.fetch('kraken',{'mode':'quote'},{'api_key':'never-forward'})

    def test_bad_provider_schema_duplicates_and_nonfinite_data_are_rejected(self):
        badtrade=deepcopy(BINANCE_TRADES);badtrade[0]['price']='NaN'
        cases=[('binance',badtrade,{'mode':'trades'}),('binance',BINANCE_TRADES*2,{'mode':'trades'}),
            ('kraken',{'error':['denied'],'result':{}},{'mode':'quote'}),
            ('defillama',{'status':'denied','data':[]},{'mode':'yield_history','pool':POOL}),
            ('defillama',{'totalDataChart':[[1704067200,1],[1704067200,2]]},{'mode':'fees','start':'2024-01-01','end':'2024-01-02'})]
        for source,raw,params in cases:
            with self.subTest(source=source),self.assertRaises(ConnectorError):self.fetch(source,raw,params)

    def test_access_denial_does_not_switch_hosts_or_substitute_another_feed(self):
        with patch('quantlab.crypto_market_data._request',side_effect=ConnectorError('Provider returned HTTP 451')) as transport:
            with self.assertRaisesRegex(ConnectorError,'451'):crypto.fetch('binance',{'mode':'trades','limit':1})
        self.assertEqual(transport.call_count,1)
        self.assertEqual(transport.call_args.args[0],'https://api.binance.com/api/v3/trades')

    def test_bounded_series_empty_window_is_explicit_and_snapshot_persists_exactly(self):
        result,_=self.fetch('defillama',FEES,{'mode':'fees','start':'2025-01-01','end':'2025-01-02'})
        self.assertEqual(result['records'],[]);self.assertTrue(result['provenance']['validated_empty_response'])
        with tempfile.TemporaryDirectory(prefix='quantlab-crypto-') as folder:
            service=Service(Path(folder))
            metadata=service.store.save_dataset(result,allow_empty=True)
            self.assertEqual(service.store.dataset_raw(metadata['id'])['raw'],FEES)
            self.assertEqual(metadata['raw_hash'],digest(FEES))

    def test_service_dispatch_keeps_candle_default_and_routes_explicit_modes(self):
        service_sources={row['id']:row for row in Service.catalog(None)}
        self.assertTrue(crypto.SOURCE_IDS<=set(service_sources))
        with patch('quantlab.crypto_market_data._request',return_value=COINBASE_TRADES):
            from quantlab.connectors import fetch
            result=fetch('coinbase',{'mode':'trades','limit':1})
        self.assertEqual(result['records'][0]['record_type'],'crypto_trade')
        with patch('quantlab.connectors._request',return_value=json.dumps([[1704067200,90,110,100,105,1]])) as transport:
            result=fetch('coinbase',{'symbol':'BTC-USD'})
        self.assertTrue(transport.call_args.args[0].endswith('/candles'))
        self.assertEqual(result['records'][0]['close'],105)
