from copy import deepcopy
import csv
from email.message import Message
import hashlib
import io
import json
import unittest
from unittest.mock import Mock, patch
from urllib import error, parse

from quantlab import public_context_data as ctx
from quantlab.connectors import ConnectorError


MEASUREMENT={'id':1,'original_id':1,'value':42.5,'unit':'cpm','latitude':0.0,'longitude':0.0,
             'captured_at':'2025-01-01T00:00:00Z','device_id':7,'height':2,'location_name':None}
EVENT={'type':'Feature','geometry':{'type':'Point','coordinates':[40.1,9.2]},'properties':{
    'eventtype':'EQ','eventid':123,'episodeid':456,'name':'Fixture earthquake','country':'Ethiopia','iso3':'ETH',
    'alertlevel':'Orange','fromdate':'2025-01-01T12:00:00','todate':'2025-01-01T12:00:00',
    'datemodified':'2025-01-01T13:00:00','severitydata':{'severity':5.2,'severityunit':'M','severitytext':'Magnitude 5.2'}}}
RSS='''<rss version="2.0"><channel><item><title>Humanitarian fixture</title><link>https://reliefweb.int/report/fixture</link>
<guid>report-1</guid><pubDate>Wed, 01 Jan 2025 00:00:00 GMT</pubDate><description><![CDATA[<p>Report summary.</p>]]></description></item></channel></rss>'''
TOKEN='SYNTHETIC-PUBLIC-SIGNED-DOWNLOAD-TOKEN'
SIGNED='https://'+ctx.OFAC_HOST+'/Published/11111111-1111-1111-1111-111111111111/2026-01-01/22222222-2222-2222-2222-222222222222/SDN.CSV?'+parse.urlencode({
    'X-Amz-Algorithm':'AWS4-HMAC-SHA256','X-Amz-Credential':'PUBLIC-QA','X-Amz-Date':'20260101T000000Z','X-Amz-Expires':'300',
    'X-Amz-Signature':'1234','X-Amz-SignedHeaders':'host','X-Amz-Security-Token':TOKEN})


def csv_bytes():
    target=io.StringIO(newline='');writer=csv.writer(target)
    writer.writerow(['1','SIMULATED ENTITY','Entity','TEST','-0-','-0-','-0-','-0-','-0-','-0-','-0-','Research fixture only'])
    writer.writerow(['2','SECOND FIXTURE','Individual','OTHER','-0-','-0-','-0-','-0-','-0-','-0-','-0-','Not a real designation'])
    return target.getvalue().encode('utf-8')


class Response:
    def __init__(self,data,headers=None):self.data=data;self.headers=headers or {};self.read=Mock(return_value=data)
    def __enter__(self):return self
    def __exit__(self,*args):pass


def redirect(location):
    headers=Message();headers['Location']=location
    return error.HTTPError(ctx.OFAC,302,'Found',headers,None)


class PublicContextTests(unittest.TestCase):
    def test_safecast_zero_coordinates_units_raw_and_capture_are_not_confused_with_availability(self):
        with patch('quantlab.public_context_data._request',return_value=[deepcopy(MEASUREMENT)]) as transport:
            receipt=ctx.fetch('safecast',{'latitude':0,'longitude':0,'radius_km':1,'limit':1,'captured_after':'2024-01-01T00:00:00Z'})
        query=transport.call_args.args[1]
        self.assertEqual(query['latitude'],0);self.assertEqual(query['longitude'],0);self.assertEqual(query['distance'],1000)
        self.assertEqual(query['per_page'],1)
        row=receipt['records'][0]
        self.assertEqual(row['unit'],'cpm');self.assertEqual(row['value'],42.5)
        self.assertEqual(row['event_time'],'2025-01-01T00:00:00+00:00')
        self.assertNotEqual(row['event_time'],row['available_at'])
        self.assertEqual(row['available_at'],receipt['fetched_at'])
        self.assertEqual(json.loads(receipt['raw']),[MEASUREMENT])
        self.assertEqual(receipt['provenance']['pagination']['next_page_if_full'],2)

    def test_safecast_bbox_filters_only_selected_radius_page_and_missing_value_stays_null(self):
        missing={**MEASUREMENT,'value':None}
        outside={**MEASUREMENT,'id':2,'latitude':1}
        with patch('quantlab.public_context_data._request',return_value=[missing,outside]):
            receipt=ctx.fetch('safecast',{'bbox':[-.1,-.1,.1,.1],'limit':2})
        self.assertEqual(len(receipt['records']),1)
        self.assertIsNone(receipt['records'][0]['value'])
        self.assertEqual(receipt['provenance']['pagination']['returned_before_bbox'],2)
        with patch('quantlab.public_context_data._request',return_value=[]):
            empty=ctx.fetch('safecast',{'latitude':0,'longitude':0})
        self.assertTrue(empty['provenance']['schema_validated'])
        self.assertTrue(empty['provenance']['validated_empty_response'])

    def test_gdacs_retains_point_geometry_and_unqualified_dates_without_assuming_utc(self):
        raw={'type':'FeatureCollection','features':[deepcopy(EVENT)]}
        with patch('quantlab.public_context_data._request',return_value=raw) as transport:
            receipt=ctx.fetch('gdacs',{'event_types':['EQ'],'alert_levels':['orange'],'from_date':'2025-01-01','to_date':'2025-02-01','limit':1,'page':2})
        self.assertEqual(transport.call_args.args[1]['pageNumber'],2)
        self.assertEqual(transport.call_args.args[1]['eventlist'],'EQ')
        row=receipt['records'][0]
        self.assertIsNone(row['event_time'])
        self.assertEqual(row['start_reported'],'2025-01-01T12:00:00')
        self.assertEqual(row['geometry'],EVENT['geometry'])
        self.assertEqual(row['severity_unit'],'M')
        self.assertEqual(json.loads(receipt['raw']),raw)

    def test_gdacs_bbox_and_schema_checks_do_not_invent_events(self):
        raw={'type':'FeatureCollection','features':[deepcopy(EVENT)]}
        with patch('quantlab.public_context_data._request',return_value=raw):
            empty=ctx.fetch('gdacs',{'bbox':[-80,40,-70,50]})
        self.assertEqual(empty['records'],[])
        self.assertTrue(empty['provenance']['validated_empty_response'])
        # HTTP 204 No Content from GDACS yields a clean empty FeatureCollection
        with patch('quantlab.public_context_data._request',return_value=None):
            empty204=ctx.fetch('gdacs',{'event_types':['EQ']})
        self.assertEqual(empty204['records'],[])
        self.assertTrue(empty204['provenance']['validated_empty_response'])
        raw['features'][0]['geometry']['coordinates']=[True,9]
        with patch('quantlab.public_context_data._request',return_value=raw),self.assertRaises(ConnectorError):
            ctx.fetch('gdacs',{})

    def test_ofac_download_follows_only_official_single_artifact_and_never_retains_public_token(self):
        opener=Mock();opener.open.side_effect=[redirect(SIGNED),Response(csv_bytes())]
        with patch('quantlab.public_context_data.request.build_opener',return_value=opener):
            receipt=ctx.fetch('ofac_sdn',{'limit':1})
        self.assertEqual(opener.open.call_count,2)
        self.assertEqual(opener.open.call_args_list[0].args[0].full_url,ctx.OFAC)
        self.assertEqual(opener.open.call_args_list[1].args[0].full_url,SIGNED)
        for call in opener.open.call_args_list:
            headers=dict(call.args[0].header_items())
            self.assertNotIn('Authorization',headers);self.assertNotIn('Cookie',headers)
        self.assertNotIn(TOKEN,json.dumps(receipt))
        self.assertNotIn('X-Amz-Credential',json.dumps(receipt))
        self.assertIsNone(receipt['records'][0]['title'])
        self.assertEqual(receipt['records'][0]['entry_id'],1)
        self.assertEqual(receipt['provenance']['pagination']['total_entries'],2)
        self.assertEqual(json.loads(receipt['raw'])['csv_sha256'],hashlib.sha256(csv_bytes()).hexdigest())

    def test_ofac_redirect_host_path_query_and_second_redirect_are_strict(self):
        for location in [SIGNED.replace(ctx.OFAC_HOST,'127.0.0.1'),SIGNED.replace('/SDN.CSV','/OTHER.CSV'),
                         SIGNED.replace('/Published/','/private/'),SIGNED+'&unexpected=x',SIGNED.replace('https://','http://')]:
            opener=Mock();opener.open.side_effect=[redirect(location)]
            with self.subTest(location=location.split('?',1)[0]),patch('quantlab.public_context_data.request.build_opener',return_value=opener):
                with self.assertRaises(ConnectorError):ctx.fetch('ofac_sdn',{})
            self.assertEqual(opener.open.call_count,1)
        opener=Mock();opener.open.side_effect=[redirect(SIGNED),redirect(SIGNED)]
        with patch('quantlab.public_context_data.request.build_opener',return_value=opener),self.assertRaises(ConnectorError):
            ctx.fetch('ofac_sdn',{})
        self.assertEqual(opener.open.call_count,2)

    def test_ofac_current_local_filter_pagination_exact_bytes_and_bad_rows(self):
        with patch('quantlab.public_context_data._ofac_download',return_value=(csv_bytes(),{})):
            receipt=ctx.fetch('ofac_sdn',{'program':'OTHER','limit':1})
        self.assertEqual(receipt['records'][0]['name'],'SECOND FIXTURE')
        self.assertEqual(receipt['provenance']['pagination']['matching_entries'],1)
        self.assertEqual(__import__('base64').b64decode(json.loads(receipt['raw'])['csv_base64']),csv_bytes())
        for data in [b'1,missing,columns\n',csv_bytes()+csv_bytes()]:
            with patch('quantlab.public_context_data._ofac_download',return_value=(data,{})),self.assertRaises(ConnectorError):
                ctx.fetch('ofac_sdn',{})
        response=Response(b'',{'Content-Length':str(ctx.MAX_BYTES+1)})
        with self.assertRaises(ConnectorError):ctx._read_bytes(response)
        response.read.assert_not_called()

    def test_official_ofac_terminal_dos_eof_marker_is_framing_not_an_extra_entity(self):
        data=csv_bytes()+b'\x1a'
        with patch('quantlab.public_context_data._ofac_download',return_value=(data,{})):
            receipt=ctx.fetch('ofac_sdn',{'limit':2})
        self.assertEqual(len(receipt['records']),2)
        self.assertEqual(receipt['provenance']['pagination']['total_entries'],2)
        self.assertEqual(__import__('base64').b64decode(json.loads(receipt['raw'])['csv_base64']),data)

    def test_reliefweb_keyless_rss_is_separate_from_approved_historical_api(self):
        with patch('quantlab.public_context_data._request',return_value=RSS) as transport:
            receipt=ctx.fetch('reliefweb',{'mode':'rss'},{'appname':'APPROVED-ORGANIZATION'})
        self.assertEqual(transport.call_args.args,(ctx.RELIEF_RSS,))
        self.assertNotIn('APPROVED-ORGANIZATION',json.dumps(receipt))
        self.assertEqual(receipt['records'][0]['text'],'Report summary.')
        self.assertEqual(receipt['provenance']['mode'],'public_rss')
        with patch('quantlab.public_context_data._request',side_effect=AssertionError('No approved API request')):
            with self.assertRaises(ConnectorError):ctx.fetch('reliefweb',{'mode':'reports'})
            with self.assertRaises(ConnectorError):ctx.fetch('reliefweb',{'mode':'rss','from_date':'2025-01-01'})

    def test_reliefweb_v2_read_filters_and_authentication_stay_with_fixed_source(self):
        appname='SYNTHETIC-APPROVED-ORG'
        raw={'totalCount':100,'data':[{'id':7,'fields':{'title':'Fixture report','body':'Markdown report body',
             'date':{'created':'2025-01-02T00:00:00Z','original':'2025-01-01T00:00:00Z'},'country':[{'iso3':'ETH'}]}}]}
        with patch('quantlab.public_context_data._request',return_value=raw) as transport:
            receipt=ctx.fetch('reliefweb',{'mode':'reports','country':'ETH','from_date':'2025-01-01','limit':1},{'appname':appname})
        self.assertEqual(transport.call_args.args,(ctx.RELIEF_API,{'appname':appname}))
        body=transport.call_args.kwargs['body']
        self.assertIn({'field':'primary_country.iso3','value':'ETH'},body['filter']['conditions'])
        self.assertIn('body',body['fields']['include'])
        self.assertEqual(receipt['records'][0]['text'],'Markdown report body')
        self.assertNotIn(appname,json.dumps(receipt))
        self.assertEqual(receipt['provenance']['mode'],'approved_v2_reports')

    def test_invalid_parameters_credentials_limits_and_clocks_do_not_query(self):
        cases=[('safecast',{}),('safecast',{'latitude':True,'longitude':0}),('safecast',{'latitude':0,'longitude':0,'radius_km':501}),
               ('safecast',{'latitude':0,'longitude':0,'captured_after':'2025-01-01'}),('safecast',{'bbox':[-180,-90,180,90]}),
               ('gdacs',{'event_types':['not-known']}),('gdacs',{'alert_levels':[True]}),('gdacs',{'from_date':'2025-02-01','to_date':'2025-01-01'}),
               ('ofac_sdn',{'limit':True}),('ofac_sdn',{'url':'https://evil.example/'}),('reliefweb',{'mode':'bad'})]
        for source,params in cases:
            with self.subTest(source=source,params=params),patch('quantlab.public_context_data._request',side_effect=AssertionError('No query')):
                with self.assertRaises(ConnectorError):ctx.fetch(source,params)
        for source in ['safecast','gdacs','ofac_sdn']:
            with self.subTest(source=source),patch('quantlab.public_context_data._request',side_effect=AssertionError('No credential forwarding')):
                with self.assertRaises(ConnectorError):ctx.fetch(source,{}, {'api_key':'DO-NOT-FORWARD'})


if __name__=='__main__':
    unittest.main()
