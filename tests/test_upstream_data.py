from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantlab import upstream_data as data
from quantlab.connectors import ConnectorError
from quantlab.service import Service


GP={'OBJECT_NAME':'SYNTHETIC ORBIT','NORAD_CAT_ID':25544,'EPOCH':'2026-01-02T12:00:00.123456',
    'MEAN_MOTION':15.5,'ECCENTRICITY':.001,'INCLINATION':51.6,'RA_OF_ASC_NODE':100.,
    'ARG_OF_PERICENTER':120.,'MEAN_ANOMALY':30.}


class UpstreamDataTests(unittest.TestCase):
    def test_openaq_v3_header_units_coordinates_clock_and_raw_are_preserved(self):
        raw={'meta':{'page':1,'limit':2,'found':2},'results':[{'value':4.5,'coordinates':{'latitude':43.,'longitude':-79.},
             'parameter':{'name':'pm25','units':'µg/m³'},'period':{'datetimeFrom':{'utc':'2026-01-01T10:00:00Z'}}}]}
        with patch.object(data,'_request',return_value=raw) as request:
            result=data.fetch('openaq',{'mode':'measurements','sensor_id':3917,'start':'2024-01-01','end':'2024-01-07','limit':2},{'api_key':'SYNTHETIC-OPENAQ-PRIVATE'})
        self.assertEqual(request.call_args.args[0],'https://api.openaq.org/v3/sensors/3917/measurements')
        self.assertEqual(request.call_args.args[1]['date_to'],'2024-01-07')
        self.assertEqual(request.call_args.args[2],{'X-API-Key':'SYNTHETIC-OPENAQ-PRIVATE'})
        row=result['records'][0]
        self.assertEqual((row['value'],row['unit'],row['latitude']),(4.5,'µg/m³',43.))
        self.assertEqual(row['event_time'],'2026-01-01T10:00:00+00:00')
        self.assertIsNone(row['available_at'])
        self.assertNotIn('SYNTHETIC-OPENAQ-PRIVATE',json.dumps(result))
        self.assertEqual(json.loads(result['raw']),raw)

    def test_openaq_modes_do_not_silently_drop_inapplicable_filters(self):
        bad=[{'mode':'latest','location_id':2,'sensor_id':3},{'mode':'locations','start':'2024-01-01'},
             {'mode':'measurements','sensor_id':1,'bbox':[0,0,1,1]}, {'mode':'countries','country':'CA'},
             {'mode':'locations','country':'Canada'},{'mode':'locations','limit':True},
             {'mode':'measurements','sensor_id':1,'start':'2024-01-01'}, {'mode':'locations','endpoint':'https://private.invalid'}]
        for params in bad:
            with self.subTest(params=params),patch.object(data,'_request') as request,self.assertRaises(ConnectorError):
                data.fetch('openaq',params,{'api_key':'SYNTHETIC-KEY'})
            request.assert_not_called()

    def test_celestrak_omm_has_typed_elements_and_explicit_utc_epoch_without_positions(self):
        with patch.object(data,'_request',return_value=[GP]) as request:
            result=data.fetch('celestrak',{'norad_id':25544,'limit':2})
        self.assertEqual(request.call_args.args[1],{'FORMAT':'JSON','CATNR':25544})
        row=result['records'][0]
        self.assertEqual(row['event_time'],'2026-01-02T12:00:00.123456+00:00')
        self.assertEqual(row['norad_id'],25544)
        self.assertEqual(row['INCLINATION'],51.6)
        self.assertNotIn('latitude',row)
        self.assertIsNone(row['available_at'])
        for changes in ({'NORAD_CAT_ID':True},{'MEAN_MOTION':0},{'ECCENTRICITY':1},{'TIME_SYSTEM':'GPS'}, {'EPOCH':'bad'}):
            with patch.object(data,'_request',return_value=[GP|changes]),self.assertRaises(ConnectorError):
                data.fetch('celestrak',{'group':'stations'})

    def test_space_weather_header_tables_sentinels_forecasts_and_recent_selection(self):
        raw=[['time_tag','speed','density'],['2026-01-01 00:00:00','300','-9999'],['2026-01-01 00:01:00','350','4']]
        with patch.object(data,'_request',return_value=raw):
            result=data.fetch('noaa_space_weather',{'product':'solar_wind_plasma','limit':1})
        row=result['records'][0]
        self.assertEqual(row['speed'],350)
        self.assertEqual(row['event_time'],'2026-01-01T00:01:00+00:00')
        self.assertTrue(result['provenance']['truncated'])
        self.assertEqual(json.loads(result['raw']),raw)
        with patch.object(data,'_request',return_value=raw):
            result=data.fetch('noaa_space_weather',{'product':'solar_wind_plasma'})
        self.assertIsNone(result['records'][0]['density'])
        with patch.object(data,'_request',return_value=[['time_tag','speed'],['2026-01-01']]),self.assertRaises(ConnectorError):
            data.fetch('noaa_space_weather',{})

    def test_cisa_filters_do_not_imply_issuer_exposure_or_exact_publication(self):
        rows=[{'cveID':'CVE-2026-12345','dateAdded':'2026-01-01','vendorProject':'Example','product':'Server'},
              {'cveID':'CVE-2026-12346','dateAdded':'2026-01-02','vendorProject':'Other','product':'Client'}]
        raw={'catalogVersion':'2026.01.02','vulnerabilities':rows}
        with patch.object(data,'_request',return_value=raw):
            result=data.fetch('cisa_kev',{'vendor':'example','start':'2026-01-01','end':'2026-01-02'})
        self.assertEqual(len(result['records']),1)
        self.assertEqual(result['records'][0]['event_time_precision'],'date')
        self.assertIsNone(result['records'][0]['event_time'])
        self.assertIsNone(result['records'][0]['available_at'])
        self.assertEqual(json.loads(result['raw']),raw)

    def test_osm_tag_values_are_literals_and_centers_keep_provenance(self):
        raw={'elements':[{'type':'way','id':123,'center':{'lat':43.65,'lon':-79.4},'tags':{'shop':'supermarket'}}]}
        with patch.object(data,'_bytes_request',return_value=json.dumps(raw).encode()) as request:
            result=data.fetch('openstreetmap',{'bbox':[-79.5,43.6,-79.3,43.8],'tags':{'brand':'A";out;'}})
        query=request.call_args.kwargs['form']['data']
        self.assertIn('["brand"="A\\";out;"]',query)
        self.assertIn('(43.6,-79.5,43.8,-79.3)',query)
        self.assertEqual(result['records'][0]['latitude'],43.65)
        self.assertEqual(result['request']['method'],'POST')
        self.assertIsNone(result['records'][0]['available_at'])
        for params in ({'bbox':[-100,0,100,80],'tags':{'shop':'supermarket'}},
                       {'bbox':[0,0,1,1],'tags':{}},{'bbox':[0,0,.1,.1],'tags':{'url':'https://localhost'}}):
            with patch.object(data,'_bytes_request') as request,self.assertRaises(ConnectorError):data.fetch('openstreetmap',params)
            request.assert_not_called()

    def test_valid_empty_results_keep_zero_rows_and_failed_schemas_do_not(self):
        with tempfile.TemporaryDirectory() as folder:
            service=Service(folder)
            service.save_connection({'source_id':'celestrak','credentials':{},'entitlement':{'personal_use':True,'storage':True,'display':True}})
            with patch.object(data,'_request',return_value=[]):
                result=service.fetch({'source_id':'celestrak','params':{'norad_id':25544}})
            self.assertEqual(result['count'],0)
            self.assertEqual(service.store.dataset(result['id'])['records'],[])
            with patch.object(data,'_request',return_value={'error':'no access'}),self.assertRaises(ConnectorError):
                service.fetch({'source_id':'celestrak','params':{'norad_id':25544}})
            self.assertEqual(len(service.store.datasets()),1)


if __name__=='__main__':unittest.main()
