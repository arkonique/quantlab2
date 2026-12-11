import io
import json
import socket
import unittest
from unittest.mock import patch
from urllib import error

from quantlab import connectors as c


class ConnectorTests(unittest.TestCase):
    def fetch(self, source, raw, params=None, credentials=None):
        metadata = next(x for x in c.catalog() if x['id'] == source)
        credentials = credentials if credentials is not None else {f['name']: ('QuantLab2 owner@example.com' if f['name']=='user_agent' else 'secret-123') for f in metadata['credential_fields'] if f['required']}
        content = raw if isinstance(raw, str) else json.dumps(raw)
        with patch.object(c, '_request', return_value=content) as transport:
            result = c.fetch(source, params or metadata['sample_params'], credentials)
        self.assertIsInstance(result['raw'], str)
        for row in result['records']:
            self.assertIn('event_time', row)
            self.assertIn('available_at', row)
            self.assertEqual(row['retrieved_at'], result['fetched_at'])
            self.assertEqual(row['source_id'], source)
        return result, transport

    def test_complete_catalog_and_key_metadata(self):
        entries = c.catalog()
        self.assertGreaterEqual(len(entries),70)
        self.assertEqual(len(entries),len({x['id'] for x in entries}))
        for source in entries:
            self.assertIn(source['status'],('implemented','configurable','manual','candidate'))
            self.assertTrue(source['docs_url'].startswith('https://'))
            for field in source['credential_fields']:
                self.assertTrue({'name','label','required','secret'} <= set(field))
                self.assertFalse(set(field)-{'name','label','required','secret','required_for_api','required_for_modes'})
                if 'required_for_api' in field:self.assertIs(type(field['required_for_api']),bool)
                if 'required_for_modes' in field:
                    self.assertIsInstance(field['required_for_modes'],list)
                    self.assertTrue(all(isinstance(mode,str) and mode for mode in field['required_for_modes']))

    def test_observation_date_is_not_publication(self):
        result,_=self.fetch('bank_of_canada',{'observations':[{'d':'2026-11-30','FXUSDCAD':{'v':'1.4'}}]})
        self.assertEqual(result['records'][0]['value'],1.4)
        self.assertIsNone(result['records'][0]['available_at'])

    def test_vintage_preserved_without_midnight_fabrication(self):
        raw={'observations':[{'date':'2025-01-01','value':'2.5','realtime_start':'2025-01-30','realtime_end':'2025-01-30'}]}
        result,_=self.fetch('alfred',raw)
        self.assertEqual(result['records'][0]['vintage_start'],'2025-01-30')
        self.assertIsNone(result['records'][0]['available_at'])
        with self.assertRaises(c.ConnectorError): c.fetch('alfred',{'series':'GDP'},{'api_key':'secret'})

    def test_sec_actual_acceptance_time(self):
        raw={'name':'Issuer','filings':{'recent':{'filingDate':['2026-11-30'],'acceptanceDateTime':['2026-11-30T20:15:00Z'],'accessionNumber':['000-26-1'],'form':['10-K'],'primaryDocument':['report.htm']}}}
        result,transport=self.fetch('sec_edgar',raw)
        self.assertEqual(result['records'][0]['available_at'],'2026-11-30T20:15:00Z')
        self.assertIn('@',transport.call_args.args[2]['User-Agent'])
        with self.assertRaises(c.ConnectorError):c.fetch('sec_edgar',{}, {'user_agent':'anonymous'})

    def test_crypto_unfinished_and_order(self):
        candle=[1700000000,'1','3','0.5','2','1.5','10',20]
        result,_=self.fetch('kraken',{'error':[],'result':{'XXBTZUSD':[candle,candle],'last':1700000000}})
        self.assertEqual(len(result['records']),1)
        self.assertEqual(result['records'][0]['close'],2)
        result,_=self.fetch('coinbase',[[1700001000,1,3,2,2.5,10],[1700000000,1,3,2,2.5,10]])
        self.assertLess(result['records'][0]['event_time'],result['records'][1]['event_time'])
        result,_=self.fetch('binance',[[1700000000000,'1','3','.5','2','10',1700000059999],[4102444800000,'1','3','.5','2','10',4102444859999]])
        self.assertEqual(len(result['records']),1)

    def test_api_credentials_never_in_returned_metadata(self):
        result,_=self.fetch('fred',{'observations':[], 'echo':'secret-123'})
        self.assertNotIn('secret-123',json.dumps(result))
        self.assertEqual(result['request']['params']['api_key'],'[REDACTED]')
        raw=' { "observations" : [] } \n'
        result,_=self.fetch('fred',raw)
        self.assertEqual(result['raw'],raw)
        with patch.object(c, '_request') as transport:
            for source in ('fred', 'openfigi', 'custom_rest'):
                with self.subTest(source=source), self.assertRaises(c.ConnectorError):
                    c.fetch(source, {}, {'api_key':'xy'})
            transport.assert_not_called()

    def test_provider_errors_and_schema_do_not_enter_store(self):
        with self.assertRaises(c.ConnectorError): self.fetch('alpha_vantage',{'Information':'quota exceeded'})
        with self.assertRaises(c.ConnectorError): self.fetch('kraken',{'error':['EQuery:Unknown asset pair']})
        with self.assertRaises(c.ConnectorError): self.fetch('bank_of_canada',{'unexpected':'shape'})
        with self.assertRaises(c.ConnectorError): self.fetch('bank_of_canada','<html>browser check</html>')

    def test_invalid_query_or_missing_key_fails_before_network(self):
        cases=[('fred',{},{}),('bank_of_canada',{'series':'../../secret'},{}),('coinbase',{'granularity':7},{}),('bank_of_canada',{'limit':1000000},{}),('massive',{'start':'2026-02-30'},{'api_key':'abc'}),('custom_rest',{'endpoint':'https://localhost'},{}),('fred',{}, {'api_key':'bad\r\nAuthorization: leak'})]
        with patch.object(c,'_request') as transport:
            for source,params,creds in cases:
                with self.subTest(source=source,params=params),self.assertRaises(c.ConnectorError):c.fetch(source,params,creds)
            transport.assert_not_called()

    def test_manual_candidate_and_unknown_are_not_fake_adapters(self):
        with patch.object(c,'_request') as transport:
            for source in ('planet','maxar','x_api','broker_apis','missing'):
                with self.subTest(source=source),self.assertRaises(c.ConnectorError):c.fetch(source)
            transport.assert_not_called()

    def test_custom_endpoint_rejects_private_and_rebinding(self):
        local=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]
        with patch.object(socket,'getaddrinfo',return_value=local):
            with self.assertRaises(c.ConnectorError):c._safe_public_url('https://example.com/private')
            conn=c._PublicHTTPSConnection('example.com')
            with self.assertRaises(c.ConnectorError):conn.connect()
        for url in ('http://example.com','https://user:pass@example.com','https://example.com:1234','https://example.com/#fragment'):
            with self.subTest(url=url),self.assertRaises(c.ConnectorError):c._safe_public_url(url)

    def test_custom_records_path_and_header_secret(self):
        with patch.object(c,'_safe_public_url',side_effect=lambda x:x):
            result,transport=self.fetch('custom_rest',{'payload':{'rows':[{'price':12}]}},{'endpoint':'https://example.com/v1','auth':'header','auth_name':'X-Feed-Key','records_path':'payload.rows'},{'api_key':'secret-123'})
        self.assertEqual(result['records'][0]['price'],12)
        self.assertEqual(transport.call_args.args[2]['X-Feed-Key'],'secret-123')
        self.assertNotIn('secret-123',json.dumps(result))

    def test_custom_rest_oauth2_client_credentials_and_scrubbing(self):
        creds={'client_id':'longterm-client','client_secret':'longterm-secret-999'}
        params={'endpoint':'https://api.example.com/v1/data','auth':'oauth2_client_credentials',
                'token_url':'https://auth.example.com/oauth2/token','token_scope':'read:market','records_path':'rows'}
        with patch.object(c,'_safe_public_url',side_effect=lambda x:x), \
             patch.object(c,'_oauth2_client_credentials_token',return_value=('ephemeral-bearer-777',{'derived_access_token':'ephemeral-bearer-777'})) as oauth, \
             patch.object(c,'_request',return_value=json.dumps({'rows':[{'price':42}],'echo':'ephemeral-bearer-777'})) as transport:
            result=c.fetch('custom_rest',params,creds)
        oauth.assert_called_once_with('https://auth.example.com/oauth2/token','longterm-client','longterm-secret-999',scope='read:market',token_auth='basic')
        self.assertEqual(transport.call_args.args[2]['Authorization'],'Bearer ephemeral-bearer-777')
        self.assertEqual(result['records'][0]['price'],42)
        serialized=json.dumps(result)
        for secret in ('longterm-client','longterm-secret-999','ephemeral-bearer-777'):
            self.assertNotIn(secret,serialized)
        # Private token_url is rejected before any token request
        local=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]
        with patch.object(socket,'getaddrinfo',return_value=local), self.assertRaises(c.ConnectorError):
            c._oauth2_client_credentials_token('https://auth.example.com/token','cid-123','csec-456')

    def test_public_https_connection_failover_across_verified_global_ips(self):
        addrs=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('93.184.216.34',443)),
               (socket.AF_INET,socket.SOCK_STREAM,6,'',('93.184.216.35',443))]
        calls=[]
        class DummySock:
            def close(self):pass
        def fake_create(addr,timeout,source):
            calls.append(addr[0])
            if addr[0]=='93.184.216.34':raise OSError('first IP unreachable')
            return DummySock()
        conn=c._PublicHTTPSConnection('example.com')
        with patch.object(socket,'getaddrinfo',return_value=addrs), \
             patch.object(socket,'create_connection',side_effect=fake_create), \
             patch.object(conn._context,'wrap_socket',side_effect=lambda s,server_hostname:s):
            conn.connect()
        self.assertEqual(calls,['93.184.216.34','93.184.216.35'])
        # Mixed public + private DNS must still reject completely
        mixed=[addrs[0],(socket.AF_INET,socket.SOCK_STREAM,6,'',('10.0.0.1',443))]
        with patch.object(socket,'getaddrinfo',return_value=mixed), self.assertRaises(c.ConnectorError):
            c._PublicHTTPSConnection('example.com').connect()

    def test_every_implemented_normalizer_has_fixture(self):
        fixtures={
            'bank_of_canada':{'observations':[]},'fred':{'observations':[]},'alfred':{'observations':[]},
            'world_bank':[{'page':1,'pages':1},[{'date':'2025','country':{'value':'Canada'},'indicator':{'id':'GDP'},'value':10}]],
            'kraken':{'error':[],'result':{'BTC':[],'last':1}},'coinbase':[],'binance':[],
            'defillama':[{'date':1700000000,'tvl':10}], 'sec_edgar':{'filings':{'recent':{}}},
            'alpha_vantage':{'Time Series (Daily)':{'2026-11-30':{'1. open':'1','2. high':'2','3. low':'.5','4. close':'1.5','5. volume':'20'}}},
            'alpaca':{'bars':[]},'tiingo':[{'date':'2026-11-30','close':1,'adjClose':1}],
            'massive':{'results':[]},'twelve_data':{'values':[]},'nasdaq_data_link':{'dataset':{'column_names':['Date','Value'],'data':[['2026-01-01',10]]}},
            'openfigi':[{'data':[{'figi':'BBG1'}]}],'finnhub':[{'datetime':1700000000,'headline':'Example'}],
            'bls':{'status':'REQUEST_SUCCEEDED','Results':{'series':[{'seriesID':'ABC','data':[{'year':'2025','period':'M01','value':'2'}]}]}},
            'bea':{'BEAAPI':{'Results':{'Data':[{'TimePeriod':'2025Q1','DataValue':'1,000'}]}}},
            'census':[['NAME','B01003_001E','state'],['Example','100','01']],
            'eia':{'response':{'data':[{'period':'2026-01-01','value':'50'}]}},
            'usda_nass':{'data':[{'year':'2025','Value':'1,000'}]},'cftc':[{'report_date_as_yyyy_mm_dd':'2026-01-01'}],
            'ecb':'TIME_PERIOD,OBS_VALUE\n2026-01-01,1.2\n','gdelt':{'articles':[]},'github':[],
            'npm':{'downloads':1000,'start':'2026-11-01','end':'2026-11-30','package':'react'},
            'clinicaltrials':{'studies':[{'protocolSection':{'identificationModule':{'nctId':'NCT1','briefTitle':'Test'},'statusModule':{'overallStatus':'RECRUITING','lastUpdatePostDateStruct':{'date':'2026-01-01'}}}}]},
            'openfda':{'results':[]},'federal_register':{'results':[]},'usaspending':{'results':[]},'noaa':{'results':[]},'tfl':[],'bluesky':{'posts':[]},'ontario_511':[]}
        implemented={x['id'] for x in c.catalog() if x['status']=='implemented'}
        delegated={'marine_cadastre','imf_portwatch','global_fishing_watch','yahoo_finance','stooq','sec_archive','aqr','occ','finra','issuer_rss','indeed_hiring_lab','copernicus','landsat','nasa_earthdata','municipal_open_data','uspto','opensky','sedar_plus','issuer_ir','product_reviews','google_trends','crucix_live','world_monitor','osiris_ai','statcan','canadabuys','adsb_lol','faa_nas_status','aviation_weather','bts_transportation','us_wzdx','caltrans','iowa_511','wsdot','wisconsin_511','new_york_511'}
        from quantlab.us_traffic_data import SOURCE_IDS as us_traffic_ids
        delegated.update(us_traffic_ids)
        delegated.add('us_road_activity')
        # These families exercise their provider schemas in dedicated suites.
        delegated.update({'news_rss','guardian','usgs_earthquakes','usgs_water','nasa_eonet','noaa_ndbc',
            'noaa_nhc','nws_alerts','nasa_firms','open_meteo','openaq','celestrak','noaa_space_weather',
            'cisa_kev','openstreetmap','safecast','gdacs','ofac_sdn','reliefweb','usda_fas','un_comtrade',
            'planetary_computer','nasa_cmr','public_file','public_arcgis','barentswatch_ais'})
        self.assertEqual(set(fixtures),implemented-delegated)
        for source,raw in fixtures.items():
            params={'mode':'doc','query':'inflation','limit':10} if source=='gdelt' else None
            if source=='nasdaq_data_link':params={'dataset':'FRED/GDP','limit':5}
            with self.subTest(source=source):self.fetch(source,raw,params)


if __name__=='__main__':unittest.main()
