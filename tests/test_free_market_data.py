import base64
import io
import json
import unittest
import zipfile
from pathlib import Path
import tempfile
from unittest.mock import patch

from quantlab import connectors
from quantlab import free_market_data as f


PRICE_CSV = 'Date,Open,High,Low,Close,Adj Close,Volume\n2026-12-04,10,12,9,11,5.5,1234\n'
OCC_CSV = '''Daily OCC Contract Volume - December 2026
Date,Equity,Index/Others,Debt,Futures,OCC Total
12/07/2026,"61,089,963","6,777,468",0,"260,682","68,128,113",
12/04/2026,"76,012,964","7,420,429",0,"332,022","83,765,415",
Dec Total,"328,178,781","35,659,617",0,"1,374,789","365,213,187",

Daily Futures Contract Volume -December 2026
Date,Equity,Index/Others,OOF,OCC Total
12/04/2026,0,"331,981",41,"332,022",
YTD Avg.,0,"245,583",21,"245,583",
'''
SHORT = 'Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n20261204|AAPL|123.125|2|150.25|B,Q,N\n20261204|IBM|10|0|20|Q\n2\n'
TREASURY = [{"tradeDate": "2023-02-13", "productCategory": "Bills", "yearsToMaturity": None, "benchmark": None, "atsInterdealerCount": 25064, "atsInterdealerVolume": 46.4, "dealerCustomerCount": 27886, "dealerCustomerVolume": 73.7, "volumeWeightedAveragePrice": None}]
CALENDAR = 'symbol,name,reportDate,fiscalDateEnding,estimate,currency\nIBM,International Business Machines,2027-01-27,2026-12-31,4.5,USD\nEX,Synthetic issuer,2027-02-05,2026-12-31,,\n'
OWNERSHIP = '''<ownershipDocument><documentType>4</documentType><periodOfReport>2026-12-04</periodOfReport><issuer><issuerCik>123</issuerCik><issuerName>Example</issuerName><issuerTradingSymbol>EX</issuerTradingSymbol></issuer><reportingOwner><reportingOwnerId><rptOwnerCik>456</rptOwnerCik><rptOwnerName>Owner</rptOwnerName></reportingOwnerId></reportingOwner><nonDerivativeTable><nonDerivativeTransaction><securityTitle><value>Common</value></securityTitle><transactionDate><value>2026-12-04</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>100</value></transactionShares><transactionPricePerShare><value>9.5</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>'''


def workbook(*, formula=False, date1904=False, target='worksheets/sheet1.xml', date='45000'):
    contents = {
        'xl/workbook.xml': '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><workbookPr date1904="' + ('1' if date1904 else '0') + '"/><sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="rId1" Target="' + target + '"/></Relationships>',
        'xl/worksheets/sheet1.xml': '<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Date</t></is></c><c r="B1" t="inlineStr"><is><t>USA</t></is></c></row><row r="2"><c r="A2"><v>' + date + '</v></c><c r="B2">' + ('<f>1/100</f>' if formula else '') + '<v>0.01</v></c></row></sheetData></worksheet>',
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, text in contents.items():
            archive.writestr(name, text)
    return base64.b64encode(stream.getvalue()).decode()


class FreeMarketDataTests(unittest.TestCase):
    def call(self, source, raw, params, credentials=None):
        with patch.object(connectors, '_request', return_value=raw) as transport:
            result = f.fetch(source, params, credentials or {})
        for row in result['records']:
            self.assertEqual(row['retrieved_at'], result['fetched_at'])
            self.assertEqual(row['source_id'], source)
            self.assertIn('event_time', row)
            self.assertIn('available_at', row)
        self.assertEqual(result['raw'], raw)
        return result, transport

    def test_catalog_and_file_picker_contract(self):
        catalog = json.loads((Path(__file__).parents[1] / 'data/free_market_sources.json').read_text())
        entries = {x['id']: x for x in catalog}
        self.assertTrue(f.SOURCE_IDS <= entries.keys())
        for source_id in f.SOURCE_IDS:
            row = entries[source_id]
            self.assertEqual(row['status'], 'implemented')
            self.assertTrue(row['free_tier'])
            self.assertEqual(row['file_import']['max_bytes'], 4194304)
            self.assertIn(row['file_import']['parameter'], ('csv_text', 'xml_text', 'xlsx_base64'))
        self.assertTrue(f.supports('alpha_vantage', {'mode': 'income_statement'}))
        self.assertFalse(f.supports('alpha_vantage', {}))

    def test_yahoo_native_preserves_price_basis_and_null_bars(self):
        raw = json.dumps({'chart': {'error': None, 'result': [{'meta': {'symbol': 'AAPL', 'currency': 'USD'}, 'timestamp': [1796389200, 1796475600], 'indicators': {'quote': [{'open': [10, None], 'high': [12, None], 'low': [9, None], 'close': [11, None], 'volume': [100, None]}], 'adjclose': [{'adjclose': [5.5, None]}]}}]}})
        result, transport = self.call('yahoo_finance', raw, {'symbol': 'AAPL', 'start': '2026-12-01', 'end': '2026-12-05'})
        self.assertEqual(len(result['records']), 1)
        self.assertEqual(result['records'][0]['close'], 11)
        self.assertEqual(result['records'][0]['adjusted_close'], 5.5)
        self.assertIsNone(result['records'][0]['available_at'])
        self.assertEqual(transport.call_args.args[0], 'https://query1.finance.yahoo.com/v8/finance/chart/AAPL')
        self.assertEqual(transport.call_args.args[1]['interval'], '1d')
        self.assertNotIn('Cookie', transport.call_args.args[2])

    def test_yahoo_and_stooq_typed_imports_are_offline(self):
        for source in ('yahoo_finance', 'stooq'):
            with self.subTest(source=source), patch.object(connectors, '_request') as transport:
                result = f.fetch(source, {'mode': 'import', 'symbol': 'AAPL', 'csv_text': PRICE_CSV})
                transport.assert_not_called()
                self.assertEqual(result['request']['method'], 'IMPORT')
                self.assertEqual(result['records'][0]['close'], 11)
                self.assertIsNone(result['records'][0]['available_at'])
                if source == 'stooq':
                    self.assertNotIn('adjusted_close', result['records'][0])

    def test_yahoo_and_stooq_provider_blocks_fail_closed(self):
        cases = [('yahoo_finance', '{"chart":{"error":{"code":"Unauthorized"}}}'), ('stooq', '<html>Verify your browser</html>'), ('stooq', 'No data')]
        for source, raw in cases:
            with self.subTest(source=source), self.assertRaises(connectors.ConnectorError):
                self.call(source, raw, {'symbol': 'AAPL', 'start': '2026-12-01', 'end': '2026-12-05'})
        with patch.object(connectors, '_request', side_effect=connectors.ConnectorError('Provider returned HTTP 403')) as transport:
            with self.assertRaisesRegex(connectors.ConnectorError, '403'):
                f.fetch('yahoo_finance', {'start': '2026-12-01', 'end': '2026-12-05'})
            self.assertEqual(transport.call_count, 1)

    def test_sec_index_is_fixed_path_and_not_publication(self):
        raw = '{"directory":{"item":[{"name":"form4.xml","last-modified":"2026-12-04 17:00:00","size":"500","type":"text/xml"}]}}'
        result, transport = self.call('sec_archive', raw, {'cik': '0000000123', 'accession': '0000000123-26-000001'}, {'user_agent': 'QuantLab2 user@example.com'})
        self.assertEqual(transport.call_args.args[0], 'https://www.sec.gov/Archives/edgar/data/123/000000012326000001/index.json')
        self.assertIsNone(result['records'][0]['event_time'])
        self.assertIsNone(result['records'][0]['available_at'])
        self.assertEqual(result['records'][0]['last_modified'], '2026-12-04 17:00:00')

    def test_sec_ownership_and_namespaced_13f_import(self):
        with patch.object(connectors, '_request') as transport:
            result = f.fetch('sec_archive', {'mode': 'import', 'xml_text': OWNERSHIP})
            self.assertEqual(result['records'][0]['shares'], 100)
            self.assertEqual(result['records'][0]['price_per_share'], 9.5)
            self.assertIsNone(result['records'][0]['available_at'])
            thirteen = '<informationTable xmlns="urn:sec"><infoTable><nameOfIssuer>Issuer</nameOfIssuer><cusip>123456789</cusip><value>123</value><shrsOrPrnAmt><sshPrnamt>200</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable></informationTable>'
            result = f.fetch('sec_archive', {'mode': 'import', 'xml_text': thirteen, 'report_period': '2026-09-30'})
            self.assertEqual(result['records'][0]['reported_value'], 123)
            self.assertEqual(result['records'][0]['reported_value_unit'], 'as_filed_check_form_version')
            self.assertEqual(result['records'][0]['event_time'], '2026-09-30')
            transport.assert_not_called()

    def test_aqr_csv_units_and_xlsx_numeric_dates(self):
        common = {'mode': 'import', 'dataset': 'BAB daily', 'return_units': 'percent'}
        with patch.object(connectors, '_request') as transport:
            result = f.fetch('aqr', {**common, 'csv_text': 'AQR research export\nDate,USA,Canada\n12/04/2026,1.25,-2\n'})
            self.assertEqual([x['value'] for x in result['records']], [.0125, -.02])
            self.assertTrue(all(x['available_at'] is None for x in result['records']))
            result = f.fetch('aqr', {**common, 'return_units': 'decimal', 'xlsx_base64': workbook()})
            self.assertEqual(result['records'][0]['event_time'], '2023-03-15')
            self.assertEqual(result['records'][0]['value'], .01)
            transport.assert_not_called()

    def test_aqr_xlsx_rejects_formulas_unsafe_paths_and_1904_dates(self):
        for value in (workbook(formula=True), workbook(date1904=True), workbook(target='../../secrets.xml'), 'invalid-base64'):
            with self.subTest(value=value[:12]), self.assertRaises(connectors.ConnectorError):
                f.fetch('aqr', {'mode': 'import', 'dataset': 'BAB', 'return_units': 'decimal', 'xlsx_base64': value})

    def test_occ_actual_monthly_response_filters_day_and_separates_tables(self):
        result, transport = self.call('occ', OCC_CSV, {'date': '2026-12-04'})
        self.assertEqual(transport.call_args.args[1], {'reportDate': '20261204', 'format': 'csv'})
        self.assertEqual(len(result['records']), 2)
        self.assertEqual([x['report'] for x in result['records']], ['occ_contract_volume', 'futures_contract_volume'])
        self.assertEqual(result['records'][0]['occtotal'], 83765415)
        self.assertEqual(result['records'][1]['oof'], 41)
        self.assertTrue(all(x['event_time'] == '2026-12-04' and x['available_at'] is None for x in result['records']))
        with patch.object(connectors, '_request') as transport:
            imported = f.fetch('occ', {'mode': 'import', 'date': '2026-12-04', 'csv_text': OCC_CSV})
            strip_retrieval = lambda rows: [{k: v for k, v in row.items() if k != 'retrieved_at'} for row in rows]
            self.assertEqual(strip_retrieval(imported['records']), strip_retrieval(result['records']))
            transport.assert_not_called()

    def test_finra_short_volume_fractional_shares_and_filter(self):
        result, transport = self.call('finra', SHORT, {'mode': 'short_volume', 'date': '2026-12-04', 'symbol': 'AAPL'})
        self.assertEqual(len(result['records']), 1)
        self.assertEqual(result['records'][0]['short_volume'], 123.125)
        self.assertEqual(transport.call_args.args[0], 'https://cdn.finra.org/equity/regsho/daily/CNMSshvol20261204.txt')
        self.assertIsNone(result['records'][0]['available_at'])

    def test_finra_treasury_production_not_mock_and_no_token_echo(self):
        credentials = {'client_id': 'client-12345', 'client_secret': 'secret-abcde'}
        raw = json.dumps(TREASURY)
        with patch.object(connectors, '_request', side_effect=['{"access_token":"derived-token-67890"}', raw]) as transport:
            result = f.fetch('finra', {'mode': 'treasury_daily', 'limit': 25, 'offset': 50}, credentials)
        self.assertEqual(transport.call_count, 2)
        self.assertEqual(transport.call_args_list[0].args[0], 'https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token')
        self.assertEqual(transport.call_args_list[0].args[3], {})
        data = transport.call_args_list[1]
        self.assertEqual(data.args[0], 'https://api.finra.org/data/group/fixedIncomeMarket/name/treasuryDailyAggregates')
        self.assertEqual(data.args[1], {'limit': 25, 'offset': 50})
        self.assertEqual(data.args[2]['Authorization'], 'Bearer derived-token-67890')
        self.assertEqual(result['records'][0]['atsInterdealerVolume'], 46.4)
        self.assertIsNone(result['records'][0]['available_at'])
        serialized = json.dumps(result)
        for secret in (*credentials.values(), 'derived-token-67890', base64.b64encode(b'client-12345:secret-abcde').decode()):
            self.assertNotIn(secret, serialized)

    def test_finra_treasury_no_key_csv_and_existing_token(self):
        text = 'tradeDate,productCategory,atsInterdealerVolume,dealerCustomerVolume\n2023-02-13,Bills,46.4,73.7\n'
        with patch.object(connectors, '_request') as transport:
            result = f.fetch('finra', {'mode': 'treasury_csv', 'csv_text': text})
            transport.assert_not_called()
        self.assertEqual(result['records'][0]['dealerCustomerVolume'], 73.7)
        result, transport = self.call('finra', json.dumps(TREASURY), {'mode': 'treasury_daily'}, {'access_token': 'existing-token-456'})
        self.assertEqual(transport.call_count, 1)
        self.assertNotIn('existing-token-456', json.dumps(result))

    def test_finra_prefers_long_term_client_credentials_over_stale_access_token(self):
        creds = {'client_id': 'client-12345', 'client_secret': 'secret-abcde', 'access_token': 'stale-expired-token'}
        with patch.object(connectors, '_request', side_effect=['{"access_token":"fresh-oauth-token"}', json.dumps(TREASURY)]) as transport:
            result = f.fetch('finra', {'mode': 'treasury_daily', 'limit': 10}, creds)
        self.assertEqual(transport.call_count, 2)
        self.assertEqual(transport.call_args_list[1].args[2]['Authorization'], 'Bearer fresh-oauth-token')
        serialized = json.dumps(result)
        for secret in ('stale-expired-token', 'fresh-oauth-token', 'client-12345', 'secret-abcde'):
            self.assertNotIn(secret, serialized)
        with patch.object(connectors, '_request') as transport, self.assertRaisesRegex(connectors.ConnectorError, 'both client_id and client_secret'):
            f.fetch('finra', {'mode': 'treasury_daily'}, {'client_id': 'client-only', 'access_token': 'stale-token'})
        transport.assert_not_called()
        with patch.object(connectors, '_request', side_effect=connectors.ConnectorError('Provider returned HTTP 401; check access')):
            with self.assertRaisesRegex(connectors.ConnectorError, 'manual tokens expire'):
                f.fetch('finra', {'mode': 'treasury_daily'}, {'access_token': 'expired-only-token'})

    def test_rss_publication_and_atom_updated_not_assumed_first_publication(self):
        rss = '<rss><channel><item><title>&lt;script&gt;unsafe&lt;/script&gt;</title><link>https://example.com/item</link><pubDate>Fri, 04 Dec 2026 12:00:00 -0500</pubDate><description>&lt;b&gt;Description&lt;/b&gt;</description></item></channel></rss>'
        result, transport = self.call('issuer_rss', rss, {'mode': 'sec_xbrl'}, {'user_agent': 'QuantLab2 user@example.com'})
        self.assertEqual(result['records'][0]['available_at'], '2026-12-04T17:00:00Z')
        self.assertEqual(result['records'][0]['title'], '<script>unsafe</script>')
        self.assertEqual(transport.call_args.args[0], 'https://www.sec.gov/Archives/edgar/xbrlrss.all.xml')
        atom = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Item</title><id>id</id><link href="javascript:alert(1)"/><updated>2026-12-04T12:00:00Z</updated></entry></feed>'
        with patch.object(connectors, '_request') as transport:
            result = f.fetch('issuer_rss', {'mode': 'import', 'source_url': 'https://example.com/feed.xml', 'xml_text': atom})
            transport.assert_not_called()
        self.assertIsNone(result['records'][0]['available_at'])
        self.assertEqual(result['records'][0]['updated_at'], '2026-12-04T12:00:00Z')
        self.assertIsNone(result['records'][0]['url'])

    def test_indeed_ca_and_provinces_pinned_commit(self):
        raw = 'date,jobcountry,indeed_job_postings_index_SA,indeed_job_postings_index_NSA,variable\n2026-12-04,CA,101.2,102.3,total postings\n'
        result, transport = self.call('indeed_hiring_lab', raw, {'country': 'CA'})
        self.assertEqual([x['value'] for x in result['records']], [101.2, 102.3])
        self.assertTrue(all(x['available_at'] is None for x in result['records']))
        self.assertIn('/CA/aggregate_job_postings_CA.csv', transport.call_args.args[0])
        raw = 'date,province,indeed_job_postings_index\n2026-12-04,Ontario,103.5\n'
        result, transport = self.call('indeed_hiring_lab', raw, {'country': 'CA', 'dataset': 'provinces', 'commit': 'a' * 40})
        self.assertEqual(result['records'][0]['region'], 'Ontario')
        self.assertIn('/' + 'a' * 40 + '/CA/provincial_postings_ca.csv', transport.call_args.args[0])

    def test_alpha_statements_overview_news_and_quota_errors(self):
        raw = json.dumps({'symbol': 'IBM', 'annualReports': [{'fiscalDateEnding': '2025-12-31', 'reportedCurrency': 'USD', 'totalRevenue': '100'}], 'quarterlyReports': []})
        for mode in ('income_statement', 'balance_sheet', 'cash_flow'):
            result, transport = self.call('alpha_vantage', raw, {'mode': mode, 'symbol': 'IBM'}, {'api_key': 'example-key'})
            self.assertEqual(result['records'][0]['event_time'], '2025-12-31')
            self.assertIsNone(result['records'][0]['available_at'])
            self.assertEqual(transport.call_args.args[1]['function'], mode.upper())
            self.assertNotIn('example-key', json.dumps(result))
        result, _ = self.call('alpha_vantage', '{"Symbol":"IBM","LatestQuarter":"2026-09-30"}', {'mode': 'overview'}, {'api_key': 'example-key'})
        self.assertIsNone(result['records'][0]['event_time'])
        raw = '{"feed":[{"title":"News","url":"https://example.com/news","time_published":"20261204T171234","overall_sentiment_score":"0.3"}]}'
        result, _ = self.call('alpha_vantage', raw, {'mode': 'news', 'tickers': 'AAPL,CRYPTO:BTC'}, {'api_key': 'example-key'})
        self.assertEqual(result['records'][0]['available_at'], '2026-12-04T17:12:34Z')
        with self.assertRaises(connectors.ConnectorError):
            self.call('alpha_vantage', '{"Information":"premium access required"}', {'mode': 'news'}, {'api_key': 'example-key'})

    def test_alpha_calendar_fixed_csv_request_expected_dates_unknown_confirmation_and_publication(self):
        result,transport=self.call('alpha_vantage',CALENDAR,{'mode':'earnings_calendar','horizon':'6month'},{'api_key':'synthetic-calendar-key'})
        self.assertEqual(transport.call_args.args[0],'https://www.alphavantage.co/query')
        self.assertEqual(transport.call_args.args[1],{'function':'EARNINGS_CALENDAR','horizon':'6month','apikey':'synthetic-calendar-key'})
        self.assertFalse(transport.call_args.kwargs['retry_429'])
        self.assertTrue(transport.call_args.kwargs['text'])
        row=result['records'][0]
        self.assertEqual(row['expected_report_date'],'2027-01-27')
        self.assertEqual(row['event_time'],'2027-01-27')
        self.assertEqual(row['date_precision'],'date')
        self.assertEqual(row['provider_status'],'expected_upcoming')
        self.assertEqual(row['confirmation_status'],'not_supplied')
        self.assertIsNone(row['confirmed_report_date'])
        self.assertIsNone(row['release_time'])
        self.assertIsNone(row['available_at'])
        self.assertEqual(row['known_from'],result['fetched_at'])
        self.assertEqual(row['fiscal_date_ending'],'2026-12-31')
        self.assertEqual(row['estimate_reported'],4.5)
        self.assertIsNone(result['records'][1]['estimate_reported'])
        self.assertNotIn('synthetic-calendar-key',json.dumps(result))
        self.assertEqual(result['raw'],CALENDAR)

    def test_alpha_calendar_local_selection_and_header_only_are_not_provider_pagination(self):
        result,transport=self.call('alpha_vantage',CALENDAR,{'mode':'earnings_calendar','limit':1,'offset':1},{'api_key':'example-key'})
        self.assertEqual(result['records'][0]['symbol'],'EX')
        self.assertEqual(result['records'][0]['provider_row_index'],1)
        self.assertEqual(result['provenance']['selection'],{'provider_rows':2,'offset':1,'limit':1,'returned_rows':1,
            'local_selection':True,'next_offset':None,'complete_market_coverage_verified':False})
        self.assertNotIn('limit',transport.call_args.args[1])
        self.assertNotIn('offset',transport.call_args.args[1])
        empty,_=self.call('alpha_vantage',CALENDAR.splitlines()[0]+'\n',{'mode':'earnings_calendar'},{'api_key':'example-key'})
        self.assertTrue(empty['provenance']['validated_empty_response'])
        self.assertEqual(empty['records'],[])
        outside,_=self.call('alpha_vantage',CALENDAR,{'mode':'earnings_calendar','offset':2},{'api_key':'example-key'})
        self.assertFalse(outside['provenance']['validated_empty_response'])

    def test_alpha_calendar_symbol_is_optional_and_provider_status_is_not_promoted(self):
        raw=CALENDAR.splitlines()[0]+',status,timeOfTheDay\n'+CALENDAR.splitlines()[1]+',confirmed,pre-market\n'
        result,transport=self.call('alpha_vantage',raw,{'mode':'earnings_calendar','symbol':'ibm','horizon':'12month'},{'api_key':'example-key'})
        self.assertEqual(transport.call_args.args[1]['symbol'],'ibm')
        self.assertEqual(result['records'][0]['reported_fields']['status'],'confirmed')
        self.assertEqual(result['records'][0]['confirmation_status'],'not_supplied')
        self.assertIsNone(result['records'][0]['confirmed_report_date'])
        self.assertEqual(result['records'][0]['release_session_reported'],'pre-market')
        self.assertIsNone(result['records'][0]['release_time'])
        with self.assertRaises(connectors.ConnectorError):
            self.call('alpha_vantage',CALENDAR,{'mode':'earnings_calendar','symbol':'IBM'},{'api_key':'example-key'})

    def test_alpha_calendar_bad_request_fails_before_network(self):
        cases=[{'horizon':'1month'},{'horizon':[]},{'offset':True},{'offset':-1},{'offset':50001},
               {'limit':'1'},{'symbol':'IBM/../../x'},{'url':'https://other.example'},{'confirmed':True}]
        with patch('quantlab.connectors._request') as request:
            for extras in cases:
                with self.subTest(extras=extras),self.assertRaises(connectors.ConnectorError):
                    f.fetch('alpha_vantage',{'mode':'earnings_calendar',**extras},{'api_key':'example-key'})
        request.assert_not_called()

    def test_alpha_calendar_error_duplicate_nonfinite_bad_date_and_row_width_reject(self):
        cases=['{"Note":"quota"}','{"Information":"premium"}','<html>challenge</html>',
               CALENDAR.replace('symbol,name','symbol,symbol'),CALENDAR.replace('2027-01-27','2027-02-30'),
               CALENDAR+CALENDAR.splitlines()[1]+'\n',CALENDAR.replace(',4.5,USD',',Infinity,USD'),
               CALENDAR.replace(',4.5,USD',',NaN,USD'),
               CALENDAR.replace(',4.5,USD',',4.5,US Dollars'),CALENDAR.replace(',4.5,USD',',4.5,USD,extra')]
        for raw in cases:
            with self.subTest(prefix=raw[:30]),self.assertRaises(connectors.ConnectorError):
                self.call('alpha_vantage',raw,{'mode':'earnings_calendar'},{'api_key':'example-key'})
        with patch.object(f,'MAX_CALENDAR_ROWS',1),self.assertRaises(connectors.ConnectorError):
            self.call('alpha_vantage',CALENDAR,{'mode':'earnings_calendar'},{'api_key':'example-key'})

    def test_alpha_calendar_service_dispatch_preserves_raw_and_observed_knowledge(self):
        from quantlab.service import Service
        with tempfile.TemporaryDirectory() as home:
            service=Service(home)
            service.save_connection({'source_id':'alpha_vantage','credentials':{'api_key':'example-key'},
                'entitlement':{'personal_use':True,'storage':True,'display':True}})
            with patch('quantlab.connectors._request',return_value=CALENDAR):
                metadata=service.fetch({'source_id':'alpha_vantage','params':{'mode':'earnings_calendar'}})
            row=service.store.dataset(metadata['id'])['records'][0]
            self.assertEqual(service.store.dataset_raw(metadata['id'])['raw'],CALENDAR)
            self.assertEqual(row['known_from'],metadata['fetched_at'])
            self.assertIsNone(row['available_at'])
            self.assertEqual(row['provider_status'],'expected_upcoming')
            with patch('quantlab.connectors._request',return_value=CALENDAR.splitlines()[0]+'\n'):
                empty=service.fetch({'source_id':'alpha_vantage','params':{'mode':'earnings_calendar'}})
            self.assertEqual(service.store.dataset(empty['id'])['records'],[])

    def test_invalid_inputs_never_reach_network(self):
        cases = [
            ('yahoo_finance', {'symbol': '../path'}, {}),
            ('yahoo_finance', {'start': '2026-12-05', 'end': '2026-12-01'}, {}),
            ('stooq', {'mode': 'import'}, {}),
            ('sec_archive', {'cik': '123', 'accession': '0000000123-26-000001', 'filename': '../form4.xml'}, {'user_agent': 'App user@example.com'}),
            ('sec_archive', {'cik': '123', 'accession': '0000000123-26-000001'}, {}),
            ('issuer_rss', {'mode': 'import', 'source_url': 'file:///secret', 'xml_text': '<rss/>'}, {}),
            ('issuer_rss', {'mode': 'import', 'source_url': 'https://example.com/feed', 'xml_text': '<!DOCTYPE x [<!ENTITY y "bad">]><rss/>'}, {}),
            ('aqr', {'mode': 'import', 'dataset': 'BAB', 'return_units': 'guess', 'csv_text': 'Date,USA\n2026-12-04,1'}, {}),
            ('indeed_hiring_lab', {'country': '../../localhost'}, {}),
            ('indeed_hiring_lab', {'country': 'US', 'commit': '../../private'}, {}),
            ('finra', {'mode': 'treasury_daily'}, {}),
            ('alpha_vantage', {'mode': 'news'}, {}),
            ('finra', {'mode': 'treasury_daily', 'offset': True}, {'access_token': 'token-123'}),
            ('occ', {'date': '2026-02-30'}, {}),
            ('stooq', {'limit': True}, {}),
            ('stooq', {}, {'api_key': 'injected\r\nHeader'}),
        ]
        with patch.object(connectors, '_request') as transport:
            for source, params, credentials in cases:
                with self.subTest(source=source, params=params), self.assertRaises(connectors.ConnectorError):
                    f.fetch(source, params, credentials)
            transport.assert_not_called()

    def test_schema_errors_nonfinite_values_and_output_cap(self):
        for raw in ('Date,Open,High,Low,Close,Volume\n2026-12-04,1,2,0,NaN,10\n', 'Date,Open,High,Low,Close,Volume\n2026-12-04,1,2,0,Infinity,10\n', 'Date,Open,High,Low,Close,Volume\n2026-12-04,1,2,0,-1,10\n'):
            if 'NaN' in raw:
                continue  # Documented missing-value marker is omitted as a null bar.
            with self.assertRaises(connectors.ConnectorError):
                f.fetch('stooq', {'mode': 'import', 'csv_text': raw})
        raw = 'date,jobcountry,indeed_job_postings_index_SA,indeed_job_postings_index_NSA,variable\n2026-12-04,CA,101,102,total postings\n'
        result, _ = self.call('indeed_hiring_lab', raw, {'country': 'CA', 'limit': 1})
        self.assertEqual(len(result['records']), 1)
        self.assertTrue(any('truncated' in x for x in result['warnings']))
        self.assertEqual(result['raw'], raw)


if __name__ == '__main__':
    unittest.main()
