from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from quantlab import portwatch_global as portwatch
from quantlab.connectors import ConnectorError


def reference(choke=False):
    numeric={'lat','lon',*portwatch.COUNTS,'share_country_maritime_import','share_country_maritime_export'}
    fields=[{'name':field,'type':'esriFieldTypeOID' if field=='ObjectId' else 'esriFieldTypeDouble' if field in numeric else 'esriFieldTypeString'} for field in portwatch.REF_FIELDS]
    attributes={field:None for field in portwatch.REF_FIELDS}
    attributes.update(portid='chokepoint1' if choke else 'port1',portname='SIMULATED reference',country=None if choke else 'Canada',
                      ISO3=None if choke else 'CAN',lat=43.7,lon=-79.4,ObjectId=1,vessel_count_total=12.5,vessel_count_RoRo=0)
    return {'fields':fields,'objectIdFieldName':'ObjectId','geometryType':'esriGeometryPoint','spatialReference':{'wkid':4326},
            'features':[{'attributes':attributes,'geometry':{'x':-79.4,'y':43.7}}],'exceededTransferLimit':False}


def daily(choke=False,metrics=None):
    metrics=metrics or (list(portwatch.CHOKE_METRICS) if choke else list(portwatch.PORT_METRICS))
    attributes={'ObjectId':1,'date':'2024-01-01','portid':'chokepoint1' if choke else 'port1','portname':'SIMULATED activity'}
    if not choke:attributes.update(country='Canada',ISO3='CAN')
    attributes.update({metric:0 for metric in metrics});attributes[metrics[-1]]=None
    fields=[{'name':field,'type':'esriFieldTypeOID' if field=='ObjectId' else 'esriFieldTypeDateOnly' if field=='date' else 'esriFieldTypeInteger' if field in metrics else 'esriFieldTypeString'} for field in attributes]
    return {'fields':fields,'objectIdFieldName':'ObjectId','features':[{'attributes':attributes}],'exceededTransferLimit':False}


class PortWatchGlobalTests(unittest.TestCase):
    def fetch(self,params,raw,*,count=None):
        text=json.dumps(raw,indent=2)+'\n'
        replies=[text]+([json.dumps({'count':count})] if count is not None else [])
        with patch('quantlab.portwatch_global._request',side_effect=replies) as transport:
            result=portwatch.fetch(params)
        self.assertEqual(result['raw']['response_json'],text)
        self.assertTrue(result['provenance']['schema_validated'])
        for row in result['records']:
            self.assertIsNone(row['available_at'])
            self.assertEqual(row['retrieved_at'],result['fetched_at'])
        return result,transport

    def test_reference_discovery_has_actual_wgs84_points_nullable_metadata_and_no_daily_count_claim(self):
        result,transport=self.fetch({'mode':'ports','iso3':'CAN','limit':2},reference())
        row=result['records'][0]
        self.assertEqual(row['geometry'],{'type':'Point','coordinates':[-79.4,43.7]})
        self.assertEqual(row['vessel_count_total'],12.5)
        self.assertEqual(row['vessel_count_RoRo'],0)
        self.assertIsNone(row['share_country_maritime_import'])
        self.assertIsNone(row['event_time'])
        url,query=transport.call_args.args
        self.assertIn('/PortWatch_ports_database/FeatureServer/0/query',url)
        self.assertEqual(query['where'],"ISO3='CAN'")
        self.assertEqual(query['outSR'],4326)
        self.assertEqual(query['orderByFields'],'ObjectId ASC')
        self.assertTrue(transport.call_args.kwargs['text']);self.assertFalse(transport.call_args.kwargs['retry_429'])

    def test_chokepoint_discovery_allows_null_country_and_identifies_transit_reference(self):
        result,_=self.fetch({'mode':'chokepoints','chokepoint_ids':['CHOKEPOINT1']},reference(True))
        row=result['records'][0]
        self.assertEqual(row['record_type'],'chokepoint_reference');self.assertIsNone(row['ISO3'])
        self.assertIsNone(row['country']);self.assertEqual(row['portid'],'chokepoint1')

    def test_port_and_fso_namespaces_are_explicit_and_work_for_reference_and_activity(self):
        raw=reference();raw['features'][0]['attributes']['portid']='fso179'
        result,transport=self.fetch({'mode':'ports','port_ids':['FSO179']},raw)
        row=result['records'][0]
        self.assertEqual((row['portid'],row['identifier_namespace']),('fso179','fso'))
        self.assertEqual(transport.call_args.args[1]['where'],"portid IN ('fso179')")
        params={'mode':'port_activity','port_ids':['fso0'],'start':'2024-01-01','end':'2024-01-02','metrics':['portcalls']}
        raw=daily(metrics=['portcalls']);raw['features'][0]['attributes']['portid']='fso0'
        result,_=self.fetch(params,raw)
        self.assertEqual(result['records'][0]['identifier_namespace'],'fso')
        result,_=self.fetch({'mode':'ports'},reference())
        self.assertEqual(result['records'][0]['identifier_namespace'],'port')

    def test_port_activity_preserves_date_labels_per_class_units_and_nulls(self):
        params={'mode':'port_activity','port_ids':['port1'],'start':'2024-01-01','end':'2024-01-02','metrics':['portcalls_dry_bulk','import_dry_bulk']}
        result,transport=self.fetch(params,daily(metrics=params['metrics']))
        row=result['records'][0]
        self.assertEqual(row['event_time'],'2024-01-01');self.assertEqual(row['event_time_precision'],'date')
        self.assertEqual(row['portcalls_dry_bulk'],0);self.assertIsNone(row['import_dry_bulk'])
        self.assertEqual(row['metric_units'],{'portcalls_dry_bulk':'port_calls_per_UTC_day','import_dry_bulk':'estimated_metric_tonnes'})
        query=transport.call_args.args[1]
        self.assertEqual(query['where'],"portid IN ('port1') AND date >= DATE '2024-01-01' AND date <= DATE '2024-01-02'")
        self.assertEqual(query['returnGeometry'],'false');self.assertEqual(query['orderByFields'],'date ASC,ObjectId ASC')

    def test_chokepoint_activity_transits_and_estimated_tonnes_are_not_port_imports(self):
        params={'mode':'chokepoint_activity','chokepoint_ids':['chokepoint1'],'start':'2024-01-01','end':'2024-01-02','metrics':['n_total','capacity']}
        raw=daily(True,params['metrics']);raw['features'][0]['attributes']['capacity']=125
        result,_=self.fetch(params,raw)
        row=result['records'][0]
        self.assertEqual(row['n_total'],0);self.assertEqual(row['capacity'],125)
        self.assertEqual(row['metric_units']['n_total'],'transit_calls_per_UTC_day')
        self.assertIn('not measured cargo or nominal DWT alone',row['capacity_method'])
        self.assertIn('payload/utilization times deadweight',row['capacity_method'])
        self.assertEqual(result['provenance']['capacity_method'],row['capacity_method'])
        self.assertNotIn('import',row)

    def test_bbox_uses_native_envelope_filter_and_rejects_outside_geometry(self):
        params={'mode':'ports','bbox':[-80,43,-79,44]}
        result,transport=self.fetch(params,reference())
        query=transport.call_args.args[1]
        self.assertEqual(query['geometry'],'-80,43,-79,44');self.assertEqual(query['inSR'],4326)
        self.assertEqual(query['geometryType'],'esriGeometryEnvelope');self.assertEqual(query['spatialRel'],'esriSpatialRelIntersects')
        self.assertEqual(result['records'][0]['coordinate_source'],'provider_geometry_outSR4326')
        bad=reference();bad['features'][0]['geometry']['x']=-90
        with self.assertRaises(ConnectorError):self.fetch(params,bad)

    def test_missing_geometry_retains_reported_coordinate_fields_without_fabricated_shape(self):
        raw=reference();raw['features'][0]['geometry']=None
        result,_=self.fetch({'mode':'ports'},raw)
        self.assertIsNone(result['records'][0]['geometry']);self.assertEqual(result['records'][0]['longitude'],-79.4)
        self.assertEqual(result['records'][0]['coordinate_source'],'provider_lat_lon_fields')
        raw['features'][0]['attributes'].update(lat=None,lon=None)
        result,_=self.fetch({'mode':'ports'},raw)
        self.assertIsNone(result['records'][0]['latitude']);self.assertEqual(result['records'][0]['coordinate_source'],'unknown')

    def test_pagination_retains_transfer_limit_offset_and_nonatomic_separate_count(self):
        raw=reference();raw['exceededTransferLimit']=True
        result,transport=self.fetch({'mode':'ports','limit':1,'offset':3,'include_count':True},raw,count=2071)
        paging=result['provenance']['pagination']
        self.assertTrue(paging['has_more']);self.assertEqual(paging['next_offset'],4)
        self.assertEqual(paging['total_reported'],2071);self.assertIn('not an atomic',paging['count_scope'])
        self.assertEqual(transport.call_count,2)
        count_query=transport.call_args.args[1]
        self.assertEqual(count_query,{'where':'1=1','f':'json','returnCountOnly':'true'})
        self.assertEqual(json.loads(result['raw']['count_json']),{'count':2071})

    def test_empty_schema_valid_page_is_explicit_and_zero_not_filled(self):
        raw=reference();raw['features']=[]
        result,_=self.fetch({'mode':'ports'},raw)
        self.assertEqual(result['records'],[]);self.assertTrue(result['provenance']['validated_empty_response'])
        self.assertFalse(result['provenance']['pagination']['has_more'])

    def test_bad_inputs_credentials_and_arbitrary_query_paths_fail_before_transport(self):
        cases=[{'mode':[]},{'mode':'ports','where':'1=1'},{'mode':'ports','url':'https://evil.test'},
            {'mode':'ports','limit':True},{'mode':'ports','limit':1001},{'mode':'ports','offset':-1},
            {'mode':'ports','iso3':"CAN' OR 1=1"},{'mode':'ports','bbox':[0,0,float('nan'),1]},
            {'mode':'ports','bbox':[0,0,10**400,1]},
            {'mode':'ports','bbox':[170,0,-170,1]},{'mode':'ports','port_ids':['port1','PORT1']},
            {'mode':'ports','port_ids':['fso1','FSO1']},{'mode':'ports','port_ids':['fso0x']},
            {'mode':'ports','port_ids':['site1']},{'mode':'chokepoints','chokepoint_ids':['fso1']},
            {'mode':'port_activity','port_ids':['port1'],'start':'2024-01-01','end':'2025-01-01'},
            {'mode':'port_activity','port_ids':['port1'],'start':'2024-01-01','end':'2024-01-02','metrics':['capacity']},
            {'mode':'chokepoint_activity','chokepoint_ids':['port1'],'start':'2024-01-01','end':'2024-01-02'}]
        with patch('quantlab.portwatch_global._request',side_effect=AssertionError('No provider request')):
            for params in cases:
                with self.subTest(params=params),self.assertRaises(ConnectorError):portwatch.fetch(params)
            with self.assertRaises(ConnectorError):portwatch.fetch({'mode':'ports'},{'api_key':'do-not-forward'})

    def test_bad_page_schema_date_type_metric_geometry_identity_and_duplicates_reject(self):
        cases=[]
        def add(change,params=None,base=None):
            raw=deepcopy(base or reference());change(raw);cases.append((params or {'mode':'ports'},raw))
        add(lambda raw:raw['features'].append(deepcopy(raw['features'][0])))
        add(lambda raw:raw['features'][0]['attributes'].__setitem__('portid','chokepoint1'))
        add(lambda raw:raw['spatialReference'].__setitem__('wkid',3857))
        add(lambda raw:raw['features'][0]['geometry'].__setitem__('y',91))
        add(lambda raw:raw['fields'][0].__setitem__('type','esriFieldTypeInteger'))
        params={'mode':'port_activity','port_ids':['port1'],'start':'2024-01-01','end':'2024-01-02'}
        add(lambda raw:raw['features'][0]['attributes'].__setitem__('date',1704067200000),params,daily())
        add(lambda raw:raw['features'][0]['attributes'].__setitem__('portcalls',-.1),params,daily())
        for params,raw in cases:
            with self.subTest(params=params),self.assertRaises(ConnectorError):self.fetch(params,raw)

    def test_raw_duplicate_keys_nonfinite_provider_error_and_oversize_fail_safely(self):
        for text in ['{"features":[],"features":[]}','{"value":NaN}','{"error":{"code":403}}','x'*(8*1024*1024+1)]:
            with self.subTest(kind=text[:30]),patch('quantlab.portwatch_global._request',return_value=text),self.assertRaises(ConnectorError):
                portwatch.fetch({'mode':'ports'})

    def test_global_pages_do_not_pretend_to_be_an_atomic_complete_inventory(self):
        raw=reference();raw.pop('exceededTransferLimit')
        result,_=self.fetch({'mode':'ports','limit':1},raw)
        self.assertTrue(result['provenance']['pagination']['has_more'])
        self.assertEqual(result['provenance']['pagination']['has_more_basis'],'full_page_heuristic')
        self.assertFalse(result['provenance']['complete_archive'])
        self.assertTrue(any('not public raw AIS' in value for value in result['warnings']))
