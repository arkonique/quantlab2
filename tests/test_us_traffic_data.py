import base64
import copy
import hashlib
import json
import unittest
from unittest.mock import patch

from quantlab import us_traffic_data as traffic
from quantlab.connectors import ConnectorError

JPEG=b'\xff\xd8\xffroadway-test-image\xff\xd9'
ZONE={'type':'FeatureCollection','road_event_feed_info':{'version':'4.2','update_date':'2026-12-08T01:00:00Z'},'features':[
    {'id':'event/segment-1','type':'Feature','properties':{'core_details':{'event_type':'work-zone','road_names':['I-80'],'update_date':'2026-12-07T23:00:00Z'},
     'start_date':'2026-12-09T12:00:00Z','end_date':'2026-12-10T12:00:00Z','restrictions':[{'type':'reduced-width','value':300,'unit':'centimeters'}]},
     'geometry':{'type':'MultiPoint','coordinates':[[-93,41],[-92,42]]}}]}
CALTRANS={'data':[{'cctv':{'index':'1','location':{'locationName':'Public roadway','longitude':'-121.5','latitude':'38.4'},'inService':'true',
    'recordTimestamp':{'recordEpoch':'1789771342'},'imageData':{'static':{'currentImageURL':'https://cwwp2.dot.ca.gov/data/d3/cctv/image/test/test.jpg'}}}}]}
IOWA={'features':[{'attributes':{'device_id':123,'FID':1,'Desc_':'Public highway','ImageURL':'https://atmsqf.iowadot.gov/SNAPSHOTS/PUBLIC/Metro/test.jpeg'},'geometry':{'x':-93.5,'y':41.5}}],
      'exceededTransferLimit':True}
WASHINGTON={'features':[{'attributes':{'OBJECTID':42,'CameraTitle':'Public highway','ImageURL':'https://images.wsdot.wa.gov/nw/test.jpg'},'geometry':{'x':-122,'y':47}}]}
CLASSIC=[{'ID':'123','Name':'Public highway','Longitude':-89,'Latitude':43,'Url':'https://511wi.gov/map/Cctv/123','Disabled':False,'Blocked':False}]


def encode(value):return json.dumps(value,separators=(',',':')).encode('utf-8')


class USTrafficTests(unittest.TestCase):
    def test_work_zone_retains_exact_payload_geometry_units_and_separate_clocks(self):
        payload=b' \n'+encode(ZONE)+b'\n'
        with patch.object(traffic,'_bytes_request',return_value=payload):result=traffic.fetch('us_wzdx',{'feed_id':'idot','limit':1})
        row=result['records'][0]
        self.assertEqual(row['event_time'],'2026-12-09T12:00:00+00:00');self.assertIsNone(row['available_at'])
        self.assertEqual(row['provider_updated_at'],'2026-12-07T23:00:00+00:00')
        self.assertEqual(row['provider_properties']['restrictions'][0]['unit'],'centimeters')
        self.assertEqual(row['geometry'],ZONE['features'][0]['geometry'])
        raw=json.loads(result['raw']);self.assertEqual(base64.b64decode(raw['provider_payload_base64']),payload)
        self.assertEqual(raw['provider_payload_sha256'],hashlib.sha256(payload).hexdigest())

    def test_repeated_provider_ids_keep_each_segment_with_quality_flag(self):
        document=copy.deepcopy(ZONE);document['features'].append(copy.deepcopy(document['features'][0]))
        document['features'][1]['geometry']['coordinates'][1]=[-91,43]
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('us_wzdx',{'feed_id':'idot'})
        rows=result['records'];self.assertEqual(len(rows),2)
        self.assertTrue(all(row['provider_event_id_repeated'] for row in rows))
        self.assertNotEqual(rows[0]['feature_sha256'],rows[1]['feature_sha256'])

    def test_provider_json_string_wrapper_is_explicit_and_original_bytes_survive(self):
        payload=encode(json.dumps(ZONE))
        with patch.object(traffic,'_bytes_request',return_value=payload):result=traffic.fetch('us_wzdx',{'feed_id':'njdot'})
        raw=json.loads(result['raw']);self.assertTrue(raw['json_string_wrapper']);self.assertEqual(base64.b64decode(raw['provider_payload_base64']),payload)

    def test_unsupported_geometry_out_of_range_and_nonfinite_positions_reject(self):
        for geometry in ({'type':'GeometryCollection','geometries':[]},{'type':'Point','coordinates':[181,0]},{'type':'Point','coordinates':[0,float('nan')]},{'type':'Point','coordinates':[]},{'type':'Point','coordinates':[[1,2]]},
                         {'type':'MultiLineString','coordinates':[[[1,2]]]}, {'type':'Polygon','coordinates':[[[1,2],[2,3],[1,2]]]},
                         {'type':'Polygon','coordinates':[[[1,2],[2,3],[3,2],[1,3]]]}):
            document=copy.deepcopy(ZONE);document['features'][0]['geometry']=geometry
            with self.subTest(geometry=geometry),patch.object(traffic,'_bytes_request',return_value=encode(document)),self.assertRaises(ConnectorError):traffic.fetch('us_wzdx',{'feed_id':'idot'})

    def test_no_timezone_in_provider_clock_is_not_invented_as_utc(self):
        document=copy.deepcopy(ZONE);document['features'][0]['properties']['start_date']='2026-12-08T12:00:00'
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('us_wzdx',{'feed_id':'idot'})
        self.assertIsNone(result['records'][0]['event_time']);self.assertEqual(result['records'][0]['provider_start_date'],'2026-12-08T12:00:00')

    def test_all_51_jurisdictions_report_limits_without_fake_national_camera_claim(self):
        with patch.object(traffic,'_bytes_request') as request:result=traffic.fetch('us_wzdx',{'mode':'coverage','limit':100})
        request.assert_not_called();rows=result['records']
        self.assertEqual(len(rows),51);self.assertEqual(len({row['state'] for row in rows}),51)
        self.assertIn('DC',{row['state'] for row in rows});self.assertIn('AK',{row['state'] for row in rows})
        self.assertFalse(any(row['complete_traffic_or_camera_coverage'] for row in rows))
        self.assertEqual(next(row for row in rows if row['state']=='WI')['camera_source_id'],'wisconsin_511')

    def test_keyed_feeds_arbitrary_url_wrong_provider_keys_and_invalid_limits_make_no_request(self):
        cases=[('us_wzdx',{'feed_id':'cdot'},{}),('us_wzdx',{'url':'https://127.0.0.1'},{}),('us_wzdx',{'limit':True},{}),
               ('us_wzdx',{}, {'api_key':'other-provider-secret'}),('caltrans',{'district':13},{}),('wisconsin_511',{},{}),
               ('iowa_511',{'mode':'camera_image','camera_id':'1 OR 1=1'},{}),('caltrans',{'mode':'camera_image'}, {})]
        with patch.object(traffic,'_bytes_request') as request:
            for source,params,credentials in cases:
                with self.subTest(source=source,params=params),self.assertRaises(ConnectorError):traffic.fetch(source,params,credentials)
        request.assert_not_called()

    def test_caltrans_decimal_strings_and_metadata_timestamp_do_not_become_image_capture(self):
        with patch.object(traffic,'_bytes_request',return_value=encode(CALTRANS)):result=traffic.fetch('caltrans',{'district':3})
        row=result['records'][0];self.assertEqual(row['camera_id'],'d3:1');self.assertEqual(row['latitude'],38.4)
        self.assertIsNone(row['capture_time']);self.assertIsNone(row['event_time']);self.assertIsNone(row['available_at'])
        self.assertEqual(row['provider_properties']['recordTimestamp']['recordEpoch'],'1789771342')

    def test_caltrans_image_retains_bytes_and_fixed_origin(self):
        with patch.object(traffic,'_bytes_request',side_effect=[encode(CALTRANS),JPEG]) as request:
            result=traffic.fetch('caltrans',{'mode':'camera_image','district':3,'camera_id':'d3:1'})
        self.assertEqual(request.call_args.args,('https://cwwp2.dot.ca.gov/data/d3/cctv/image/test/test.jpg',))
        self.assertEqual(result['records'][0]['image_sha256'],hashlib.sha256(JPEG).hexdigest())
        self.assertEqual(base64.b64decode(json.loads(result['raw'])['image_base64']),JPEG)

    def test_iowa_official_query_pages_are_bounded_and_report_remaining_records(self):
        with patch.object(traffic,'_bytes_request',return_value=encode(IOWA)) as request:result=traffic.fetch('iowa_511',{'limit':2,'offset':10,'bbox':[-94,41,-93,42]})
        query=request.call_args.args[1];self.assertEqual(query['outSR'],4326);self.assertEqual(query['resultOffset'],10)
        self.assertEqual(query['resultRecordCount'],2);self.assertEqual(query['orderByFields'],'FID')
        self.assertEqual(query['geometryType'],'esriGeometryEnvelope');self.assertEqual(query['inSR'],4326)
        self.assertEqual(result['provenance']['next_offset'],12);self.assertTrue(result['provenance']['provider_page_has_more'])

    def test_iowa_image_selects_numeric_camera_without_sql_or_secret_forwarding(self):
        with patch.object(traffic,'_bytes_request',side_effect=[encode(IOWA),JPEG]) as request:
            result=traffic.fetch('iowa_511',{'mode':'camera_image','camera_id':1})
        self.assertEqual(request.call_args_list[0].args[1]['where'],'FID=1')
        self.assertEqual(request.call_args_list[0].args[1]['resultRecordCount'],1)
        self.assertEqual(len(request.call_args.args),1);self.assertEqual(result['records'][0]['bytes'],len(JPEG))

    def test_iowa_distinct_features_views_survive_repeated_provider_ids(self):
        document=copy.deepcopy(IOWA);document['features'].append(copy.deepcopy(document['features'][0]));document['features'][1]['attributes']['FID']=2
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('iowa_511',{})
        self.assertEqual([row['camera_id'] for row in result['records']],['1','2'])
        self.assertEqual([row['provider_device_id'] for row in result['records']],[123,123])
        events={'features':[{'attributes':{'ID':'same-event','OBJECTID':1},'geometry':{'x':-93,'y':41}},
                           {'attributes':{'ID':'same-event','OBJECTID':2},'geometry':{'x':-92,'y':42}}]}
        with patch.object(traffic,'_bytes_request',return_value=encode(events)):result=traffic.fetch('iowa_511',{'mode':'events'})
        self.assertEqual([row['provider_object_id'] for row in result['records']],[1,2]);self.assertTrue(all(row['provider_event_id_repeated'] for row in result['records']))

    def test_invalid_camera_coordinates_remain_unknown_and_bbox_excludes_them(self):
        document=copy.deepcopy(CALTRANS);document['data'][0]['cctv']['location']['latitude']='355.123'
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('caltrans',{})
        row=result['records'][0];self.assertIsNone(row['geometry']);self.assertIsNone(row['latitude']);self.assertEqual(row['coordinate_status'],'provider_coordinates_invalid_or_missing')
        with patch.object(traffic,'_bytes_request',side_effect=[encode(document),JPEG]):result=traffic.fetch('caltrans',{'mode':'camera_image','camera_id':'d3:1'})
        self.assertIsNone(result['records'][0]['geometry']);self.assertEqual(result['records'][0]['bytes'],len(JPEG))
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('caltrans',{'bbox':[-125,30,-115,40]})
        self.assertEqual(result['records'],[])

    def test_austin_public_redirect_allows_only_fixed_fedramp_storage_and_keeps_signature_ephemeral(self):
        req=traffic.request.Request(traffic.AUSTIN_URL)
        good='https://sa-core-blob-storage-us-east-1-fedramp-prod.s3-fips.us-east-1.amazonaws.com/files/_d4d040fb-7e74-44cc-af2e-c140a22066a8/blob?X-Amz-Signature=temporary'
        redirected=traffic._AustinRedirect().redirect_request(req,None,303,'',{},good)
        self.assertEqual(redirected.full_url,good);self.assertNotIn('Authorization',redirected.headers)
        for url in ('http://'+good.split('://')[1],'https://127.0.0.1/files/_d4d040fb-7e74-44cc-af2e-c140a22066a8/blob',good.replace('/files/','/private/')):
            with self.subTest(url=url),self.assertRaises(ConnectorError):traffic._AustinRedirect().redirect_request(req,None,303,'',{},url)

    def test_washington_source_does_not_download_foreign_or_active_query_image_urls(self):
        for url in ('https://127.0.0.1/image.jpg','https://images.wsdot.wa.gov/../private.jpg','https://images.wsdot.wa.gov/nw/image.jpg?key=x','https://www.tripcheck.com/RoadCams/test.jpg'):
            document=copy.deepcopy(WASHINGTON);document['features'][0]['attributes']['ImageURL']=url
            with self.subTest(url=url),patch.object(traffic,'_bytes_request',return_value=encode(document)) as request,self.assertRaises(ConnectorError):traffic.fetch('wsdot',{'mode':'camera_image','camera_id':42})
            self.assertEqual(request.call_count,1)

    def test_state_api_key_is_only_sent_to_that_provider_and_raw_echo_is_redacted(self):
        key='example-private-wisconsin-key';document=[{'Id':123,'Location':'Public highway','Longitude':-89,'Latitude':43,'note':key,
                 'Views':[{'Id':123,'Url':'https://511wi.gov/map/Cctv/123','Status':'Enabled'}]}]
        with patch.object(traffic,'_bytes_request',side_effect=[encode(document),JPEG]) as request:
            result=traffic.fetch('wisconsin_511',{'mode':'camera_image','camera_id':'123'},{'api_key':key})
        self.assertEqual(request.call_args_list[0].args[0],'https://511wi.gov/api/v2/get/cameras')
        self.assertEqual(request.call_args_list[0].args[1],{'key':key,'format':'json'})
        self.assertNotIn(key,str(request.call_args));self.assertNotIn(key,json.dumps(result))
        raw=json.loads(result['raw']);metadata=raw['metadata_response']
        self.assertTrue(metadata['raw_redacted']);self.assertNotIn(key,base64.b64decode(metadata['provider_payload_base64']).decode())

    def test_iowa_events_keep_local_date_strings_as_unverified_provider_fields(self):
        document={'features':[{'attributes':{'ID':'road-1','IssueDate':'20261208','IssueTime':'111152','headline':'Road closed'},'geometry':{'x':-93,'y':41}}]}
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('iowa_511',{'mode':'events'})
        row=result['records'][0];self.assertIsNone(row['event_time']);self.assertIsNone(row['available_at']);self.assertEqual(row['provider_properties']['IssueDate'],'20261208')

    def test_bad_provider_json_html_or_wrong_collection_is_not_fabricated_as_empty_data(self):
        for payload in (b'<html>Sign in</html>',b'{"features":',b'{}'):
            with self.subTest(payload=payload),patch.object(traffic,'_bytes_request',return_value=payload),self.assertRaises(ConnectorError):traffic.fetch('us_wzdx',{'feed_id':'idot'})

    def test_oregon_mirror_preserves_camera_metadata_and_quotes_public_image_spaces(self):
        document={'features':[{'attributes':{'ObjectId':973,'attributes_cameraId':451,'attributes_publishedImageId':1980,
                  'attributes_title':'Public roadway','attributes_filename':'https://tripcheck.com/RoadCams/cams/Test Camera_pid1980.JPG'},'geometry':{'x':-123,'y':42}}]}
        with patch.object(traffic,'_bytes_request',side_effect=[encode(document),JPEG]) as request:
            result=traffic.fetch('oregon_tripcheck',{'mode':'camera_image','camera_id':973})
        self.assertEqual(request.call_args.args[0],'https://tripcheck.com/RoadCams/cams/Test%20Camera_pid1980.JPG')
        self.assertEqual(result['records'][0]['provider_properties']['attributes_publishedImageId'],1980)

    def test_austin_incidents_keep_archived_status_and_floating_clocks_explicit(self):
        document=[{'traffic_report_id':'austin-1','traffic_report_status':'ARCHIVED','published_date':'2026-12-08T12:00:00',
                   'latitude':'30.2','longitude':'-97.7','issue_reported':'Road incident'}]
        with patch.object(traffic,'_bytes_request',return_value=encode(document)) as request:
            result=traffic.fetch('austin_traffic',{'mode':'events','status':'ALL','offset':10})
        self.assertNotIn('$where',request.call_args.args[1]);self.assertEqual(request.call_args.args[1]['$offset'],10)
        self.assertEqual(result['records'][0]['status'],'ARCHIVED');self.assertIsNone(result['records'][0]['event_time'])
        with patch.object(traffic,'_bytes_request',return_value=encode(document)) as request:
            result=traffic.fetch('austin_traffic',{'mode':'events','status':'ACTIVE'})
        self.assertEqual(request.call_args.args[1]['$where'],"traffic_report_status='ACTIVE'");self.assertEqual(result['records'],[])

    def test_each_registered_state_routes_its_own_key_and_parses_documented_unix_events(self):
        document=[{'ID':42,'Latitude':40,'Longitude':-100,'StartDate':1796688000,'PlannedEndDate':None,'Reported':1796688010,'LastUpdated':1796688020}]
        for source,provider in traffic.STATE_PROVIDERS.items():
            key='private-key-for-'+source
            with self.subTest(source=source),patch.object(traffic,'_bytes_request',return_value=encode(document)) as request:
                result=traffic.fetch(source,{'mode':'events'},{'api_key':key})
            self.assertEqual(request.call_args.args[0],provider['endpoints']['events']);self.assertEqual(request.call_args.args[1]['key'],key)
            row=result['records'][0];self.assertEqual(row['event_time'],'2026-12-08T00:00:00+00:00');self.assertIsNone(row['available_at'])
            self.assertNotEqual(row['provider_reported_at'],row['provider_updated_at']);self.assertNotIn(key,json.dumps(result))

    def test_registered_state_multiview_selection_is_explicit_and_staging_urls_are_blocked(self):
        source='arizona_511';document=[{'Id':7,'Latitude':35,'Longitude':-114,'Location':'Public highway','Views':[
            {'Id':1,'Url':'https://az511.com/map/Cctv/1','Status':'Enabled'},
            {'Id':2,'Url':'https://az511.com/map/Cctv/2','Status':'Enabled'}]}]
        with patch.object(traffic,'_bytes_request',return_value=encode(document)) as request,self.assertRaises(ConnectorError):
            traffic.fetch(source,{'mode':'camera_image','camera_id':7},{'api_key':'private-az-key'})
        self.assertEqual(request.call_count,1)
        with patch.object(traffic,'_bytes_request',side_effect=[encode(document),JPEG]) as request:
            result=traffic.fetch(source,{'mode':'camera_image','camera_id':7,'view_id':2},{'api_key':'private-az-key'})
        self.assertEqual(request.call_args.args,('https://az511.com/map/Cctv/2',));self.assertEqual(result['records'][0]['selected_view_id'],'2')
        self.assertEqual(result['records'][0]['image_url'],'https://az511.com/map/Cctv/2')
        self.assertIsNone(traffic._image_url('nevada_511','https://nv.stage.traveliq.co/map/Cctv/1'))
        with patch.object(traffic,'_bytes_request') as request,self.assertRaises(ConnectorError):traffic.fetch('connecticut_roads',{'mode':'cameras'},{'api_key':'private-ct-key'})
        request.assert_not_called()

    def test_colorado_public_camera_subset_has_separate_update_clock_and_real_still(self):
        document={'features':[{'geometry':{'type':'Point','coordinates':[-105,40]},'properties':{'id':7,'name':'Public camera','public':True,
                  'lastUpdated':1796688000000,'views':[{'name':'North','type':'WMP','url':'https://publicstreamer1.cotrip.org/stream/playlist.m3u8',
                  'videoPreviewUrl':'https://cocam.carsprogram.org/Snapshots/7.flv.png','imageTimestamp':1796688000000,'broken':False}]}}]}
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):result=traffic.fetch('colorado_traffic',{})
        row=result['records'][0];self.assertEqual(row['provider_metadata_updated_at'],'2026-12-08T00:00:00+00:00');self.assertIsNone(row['capture_time'])
        view_id=row['views'][0]['view_id'];document['features'][0]['properties']['views'][0]['imageTimestamp']+=1000
        with patch.object(traffic,'_bytes_request',return_value=encode(document)):refreshed=traffic.fetch('colorado_traffic',{})
        self.assertEqual(refreshed['records'][0]['views'][0]['view_id'],view_id)
        self.assertTrue(result['provenance']['provider_total_and_paging_not_documented'])
        with patch.object(traffic,'_bytes_request',side_effect=[encode(document),JPEG]) as request:result=traffic.fetch('colorado_traffic',{'mode':'camera_image','camera_id':7})
        self.assertEqual(request.call_args.args,('https://cocam.carsprogram.org/Snapshots/7.flv.png',));self.assertEqual(result['records'][0]['bytes'],len(JPEG))
        document['features'][0]['properties']['public']=False
        with patch.object(traffic,'_bytes_request',return_value=encode(document)) as request,self.assertRaises(ConnectorError):traffic.fetch('colorado_traffic',{'mode':'camera_image','camera_id':7})
        self.assertEqual(request.call_count,1)

    def test_colorado_events_use_explicit_classification_and_millisecond_contract(self):
        document={'features':[{'geometry':{'type':'LineString','coordinates':[[-105,40],[-104,41]]},'properties':{'id':12,'title':'Road event',
                  'description':'<b>Provider detail</b>','updated':1796688010000,'startTime':{'time':1796688000000,'timeZoneId':'America/Denver','utcOffset':-25200000}}}]}
        with patch.object(traffic,'_bytes_request',return_value=encode(document)) as request:result=traffic.fetch('colorado_traffic',{'mode':'events','event_classification':'roadReports'})
        self.assertEqual(request.call_args.args[1],{'eventClassifications':'roadReports'})
        self.assertEqual(result['records'][0]['event_time'],'2026-12-08T00:00:00+00:00');self.assertIsNone(result['records'][0]['available_at'])
        self.assertEqual(result['records'][0]['provider_properties']['description'],'<b>Provider detail</b>')
        with patch.object(traffic,'_bytes_request') as request,self.assertRaises(ConnectorError):traffic.fetch('colorado_traffic',{'mode':'events','event_classification':'private?token=x'})
        request.assert_not_called()

    def test_current_new_york_public_contract_needs_no_key_and_does_not_invent_frame_clock(self):
        image='https://nyctmc.org/api/cameras/8a6bc417-4877-4ebe-8052-88c1b261baf1/image'
        document={'features':[{'geometry':{'type':'Point','coordinates':[-74,40.7]},'properties':{'id':42,'name':'Public camera','public':True,
                  'lastUpdated':1796688000000,'views':[{'name':'Roadway','type':'STILL_IMAGE','url':image,'broken':False}]}}]}
        with patch.object(traffic,'_bytes_request',side_effect=[encode(document),JPEG]) as request:
            result=traffic.fetch('new_york_511',{'mode':'camera_image','camera_id':42})
        self.assertEqual(request.call_args_list[0].args[0],'https://api-511x-nysdot.carsprogram.org/cameras/map-features')
        self.assertEqual(request.call_args.args,(image,))
        row=result['records'][0];self.assertIsNone(row['capture_time']);self.assertIsNone(row['views'][0]['provider_image_updated_at'])
        self.assertEqual(row['provider_metadata_updated_at'],'2026-12-08T00:00:00+00:00')
        with patch.object(traffic,'_bytes_request') as request,self.assertRaises(ConnectorError):traffic.fetch('new_york_511',{}, {'api_key':'obsolete-classic-key'})
        request.assert_not_called()

    def test_penndot_basic_credentials_never_enter_url_or_receipt_and_coords_are_lat_lon(self):
        document={'Values':[{'EventID':276684,'Facility':'I-80','Description':'Road work','FromLocLatLong':'41.05,-76.21','ToLocLatLong':'41.06,-76.22',
                            'CreateTime':'2026-12-08 12:00:00','LastUpdate':'2026-12-08 13:00:00','BridgeClosed':'F'}]}
        credentials={'username':'issued-user','password':'private-password'}
        with patch.object(traffic,'_request',return_value=json.dumps(document)) as request:
            result=traffic.fetch('penndot_traffic',{'mode':'planned_events'},credentials)
        self.assertEqual(request.call_args.args[0],'https://eventsdata.dot.pa.gov/plannedEvents')
        self.assertTrue(request.call_args.kwargs['headers']['Authorization'].startswith('Basic '))
        for value in credentials.values():self.assertNotIn(value,json.dumps(result))
        row=result['records'][0];self.assertEqual(row['geometry']['coordinates'],[[-76.21,41.05],[-76.22,41.06]])
        self.assertIsNone(row['event_time']);self.assertIsNone(row['available_at']);self.assertEqual(row['provider_properties']['BridgeClosed'],'F')
        self.assertTrue(json.loads(result['raw'])['transport_text_decoded_utf8'])

    def test_penndot_rejects_missing_or_wrong_credentials_and_redacts_escaped_unicode_echo(self):
        with patch.object(traffic,'_request') as request:
            for credentials in ({},{'api_key':'wrong-kind'},{'username':'issued-user'},{'username':'bad:username','password':'secret-password'}):
                with self.subTest(credentials=list(credentials)),self.assertRaises(ConnectorError):traffic.fetch('penndot_traffic',{},credentials)
        request.assert_not_called()
        secret='privat\u00e9-password';document={'Values':[{'EventID':1,'Description':secret,secret:'credential echo in field name'}]}
        with patch.object(traffic,'_request',return_value=json.dumps(document,ensure_ascii=True)):
            result=traffic.fetch('penndot_traffic',{}, {'username':'issued-user','password':secret})
        raw=json.loads(result['raw']);self.assertTrue(raw['raw_redacted'])
        decoded=base64.b64decode(raw['provider_payload_base64']).decode();self.assertNotIn(secret,decoded);self.assertNotIn('privat\\u00e9-password',decoded)

    def test_malformed_nested_provider_records_raise_schema_errors(self):
        bad_caltrans=copy.deepcopy(CALTRANS);bad_caltrans['data'][0]['cctv']['location']=['wrong']
        bad_cars={'features':[{'properties':{'views':[]},'geometry':None}]}
        cases=[('caltrans',{},bad_caltrans),('colorado_traffic',{},bad_cars),('iowa_511',{}, {'features':[None]}),
               ('iowa_511',{'mode':'events'},{'features':[{'attributes':{'ID':'x'},'geometry':[]} ]})]
        for source,params,document in cases:
            with self.subTest(source=source,params=params),patch.object(traffic,'_bytes_request',return_value=encode(document)),self.assertRaises(ConnectorError):traffic.fetch(source,params)

    def test_minnesota_documented_json_events_keep_unspecified_clock_units_and_server_page(self):
        document=[{'event-id':'MN event/segment1','headline':{'category':'CURRENT','code':'roadReports'},
                   'update-time':{'time':1796688000000,'utcOffset':-21600000,'timeZoneId':'America/Chicago'},
                   'geometry':{'type':'LineString','coordinates':[[-94,44],[-93,45]]},'full-report-texts':[{'description':'Provider road report'}],
                   'details':[{'start-time':{'time':1796688000000}}]}]
        credentials={'username':'issued-mn-user','password':'private-mn-password'}
        with patch.object(traffic,'_request',return_value=json.dumps(document)) as request:
            result=traffic.fetch('minnesota_511',{'mode':'events','limit':5,'offset':17,'event_classifications':'roadReports,winterDriving','route_designator':'I-35'},credentials)
        self.assertEqual(request.call_args.args[0],'https://mn.carsprogram.org/carsapi_v1/api/events')
        self.assertEqual(request.call_args.args[1],{'limit':5,'offset':17,'eventClassifications':'roadReports,winterDriving','routeDesignator':'I-35'})
        self.assertEqual(len(result['records']),1);row=result['records'][0]
        self.assertIsNone(row['event_time']);self.assertIsNone(row['available_at']);self.assertEqual(row['provider_update_clock'],document[0]['update-time'])
        self.assertEqual(row['geometry'],document[0]['geometry']);self.assertTrue(result['provenance']['page_completion_unknown'])
        for value in credentials.values():self.assertNotIn(value,json.dumps(result))

    def test_minnesota_does_not_infer_another_state_camera_route_or_wrong_auth_fields(self):
        with patch.object(traffic,'_request') as request:
            for params,credentials in [({}, {'api_key':'wrong-kind'}),({'mode':'cameras'},{'username':'issued','password':'secret'}),
                                       ({'mode':'events','event_classifications':'x?api_key=secret'},{'username':'issued','password':'secret'})]:
                with self.subTest(params=params),self.assertRaises(ConnectorError):traffic.fetch('minnesota_511',params,credentials)
        request.assert_not_called()


if __name__=='__main__':unittest.main()
