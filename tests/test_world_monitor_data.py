import copy
import json
import unittest
from unittest.mock import patch

from quantlab import world_monitor_data as world
from quantlab.connectors import ConnectorError


RAW={"data":{"weatherAlerts":{"alerts":[{"id":"alert-1","event":"Rainstorm","severity":"Extreme","onset":"2026-12-08T04:51:00Z","expires":"","countryCode":"CN","centroid":[104.195397,35.86166],"geometryPrecision":"country","source":"swic","authority":"China Meteorological Administration"}]}},"missing":[]}


class WorldMonitorPublicTests(unittest.TestCase):
    def test_public_groups_use_the_exact_anonymous_tier_and_retain_original_fields(self):
        raw={'data':{'shippingStress':{'carriers':[{'name':'example','stress':3,'available_at':'unverified'}],'fetchedAt':'2026-01-01'}},'missing':[]}
        with patch.object(world,'_request',return_value=raw) as request:
            result=world.fetch('world_monitor',{'mode':'public_snapshot','key':'shippingStress','collection_path':['carriers'],'limit':1},{'api_key':'private-key'})
        self.assertEqual(request.call_args.args,(world.URL,{'tier':'fast','public':1}))
        self.assertNotIn('private-key',str(request.call_args))
        self.assertEqual(result['records'][0]['stress'],3)
        self.assertEqual(result['records'][0]['provider_record']['available_at'],'unverified')
        self.assertIsNone(result['records'][0]['available_at'])
        self.assertIsNone(result['records'][0]['event_time'])
        self.assertEqual(result['provenance']['authentication'],'anonymous_no_cookies_or_keys')
        self.assertEqual(result['provenance']['collections'],[{'path':['carriers'],'rows':1}])

    def test_on_demand_single_key_empty_collection_is_marked_and_never_substituted(self):
        raw={'data':{'ukmtoIncidents':{'incidents':[]}},'missing':[]}
        with patch.object(world,'_request',return_value=raw) as request:
            result=world.fetch('world_monitor',{'mode':'public_snapshot','key':'ukmtoIncidents','collection_path':['incidents']})
        self.assertEqual(request.call_args.args,(world.URL,{'keys':'ukmtoIncidents','public':1}))
        self.assertEqual(result['provenance']['normalized_rows'],0)
        self.assertTrue(result['provenance']['empty_collection'])
        self.assertEqual(result['records'],[])
        self.assertTrue(result['provenance']['validated_empty_response'])
        for invalid in ({'data':{},'missing':['ukmtoIncidents']},{'data':{'ukmtoIncidents':None}},{**raw,'sandbox':True}):
            with patch.object(world,'_request',return_value=invalid),self.assertRaises(ConnectorError):
                world.fetch('world_monitor',{'mode':'public_snapshot','key':'ukmtoIncidents'})

    def test_bounded_group_selection_refuses_arbitrary_paths_and_routes_before_request(self):
        for change in ({'key':'../private'},{'limit':True},{'limit':10001},{'collection_path':'carriers'},{'collection_path':['a']*9},{'url':'https://elsewhere.invalid'}):
            with patch.object(world,'_request') as request,self.assertRaises(ConnectorError):
                world.fetch('world_monitor',{'mode':'public_snapshot','key':'shippingStress',**change})
            request.assert_not_called()
        raw={'data':{'shippingStress':{'carriers':[{'x':1},{'x':2}]}},'missing':[]}
        with patch.object(world,'_request',return_value=raw):
            limited=world.fetch('world_monitor',{'mode':'public_snapshot','key':'shippingStress','collection_path':['carriers'],'limit':1})
            self.assertTrue(limited['provenance']['truncated'])
            self.assertEqual(len(json.loads(limited['raw'])['data']['shippingStress']['carriers']),2)
            with self.assertRaises(ConnectorError):world.fetch('world_monitor',{'mode':'public_snapshot','key':'shippingStress','collection_path':['absent']})

    def test_documented_weather_exception_never_sends_optional_paid_key(self):
        with patch.object(world,'_request',return_value=RAW) as request:
            result=world.fetch('world_monitor',{'mode':'public_weather','limit':1},{'api_key':'private-paid-key'})
        self.assertEqual(request.call_args.args,(world.URL,{'keys':'weatherAlerts','public':1}))
        self.assertNotIn('private-paid-key',str(request.call_args));self.assertNotIn('private-paid-key',json.dumps(result))
        row=result['records'][0];self.assertEqual(row['geometry_precision'],'country');self.assertEqual(row['upstream_source'],'swic')
        self.assertEqual(row['event_time'],'2026-12-08T04:51:00+00:00');self.assertIsNone(row['available_at']);self.assertIsNone(row['expires_at'])

    def test_missing_synthetic_duplicate_and_bad_coordinates_are_refused(self):
        cases=[{**RAW,'sandbox':True},{**RAW,'missing':['weatherAlerts']}]
        duplicate=copy.deepcopy(RAW);duplicate['data']['weatherAlerts']['alerts']*=2;cases.append(duplicate)
        for value in ([200,90],[],0,''):
            invalid=copy.deepcopy(RAW);invalid['data']['weatherAlerts']['alerts'][0]['centroid']=value;cases.append(invalid)
        for raw in cases:
            with self.subTest(raw=raw),patch.object(world,'_request',return_value=raw),self.assertRaises(ConnectorError):world.fetch('world_monitor',{'mode':'public_weather'})

    def test_unknown_route_bad_limits_and_country_make_no_request(self):
        with patch.object(world,'_request') as request:
            for params in ({'mode':'api'},{'mode':'public_weather','limit':True},{'mode':'public_weather','endpoint':'https://private.example'},{'mode':'public_weather','country_code':'Canada'}):
                with self.subTest(params=params),self.assertRaises(ConnectorError):world.fetch('world_monitor',params)
        request.assert_not_called()


if __name__=='__main__':unittest.main()
