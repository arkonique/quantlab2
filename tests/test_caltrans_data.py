"""Synthetic versions of the published Caltrans nested JSON contracts."""
from copy import deepcopy
from datetime import datetime,timezone
import json
import unittest
from unittest.mock import patch

from quantlab import caltrans_data as data
from quantlab.connectors import ConnectorError


def clock(prefix,epoch=1576521162):
    return {prefix+'Date':'2019-12-16',prefix+'Time':'10:32:42',prefix+'Epoch':str(epoch)}


def endpoint(prefix,lat='38.5',lon='-121.5'):
    return {prefix+'District':'3',prefix+'Latitude':lat,prefix+'Longitude':lon,
            prefix+'LocationName':'SIMULATED endpoint',prefix+'Route':'I-5',prefix+'County':'Sacramento'}


def fixture(mode='lane_closures',identifier='SIMULATED-1'):
    row={'index':identifier,'recordTimestamp':clock('record'),
         'location':{'begin':endpoint('begin'),'end':endpoint('end','38.6','-121.4')}}
    if mode=='lane_closures':
        row['location']['travelFlowDirection']='North'
        stamps={**clock('closureRequest',1576521100),**clock('closureStart',1576521200),
                **clock('closureEnd',1576524800),'isClosureEndIndefinite':'false'}
        row['closure']={'closureID':'SIM1','logNumber':'1','closureTimestamp':stamps,'facility':'Mainline',
                        'typeOfClosure':'Lane','typeOfWork':'Utility Work','durationOfClosure':'Standard',
                        'estimatedDelay':'Not Reported','lanesClosed':'2, RShoulder','totalExistingLanes':'3',
                        'isCHINReportable':'false','code1097':{'isCode1097':'true','code1097Timestamp':clock('code1097',1576521250)},
                        'code1098':{'isCode1098':'false','code1098Timestamp':clock('code1098','')},
                        'code1022':{'isCode1022':'false','code1022Timestamp':clock('code1022','')}}
    else:
        row['location']['trafficFlowDirection']='South'
        row['traveltime']={'traveltimeRouteID':'235','traveltimeTimestamp':clock('traveltime'),
                           'calculatedTraveltime':'21','traveltimeUpdateFrequency':'1','traveltimeAccuracy':'83.1'}
    return {'data':[{'lcs' if mode=='lane_closures' else 'tt':row}]}


class CaltransTests(unittest.TestCase):
    def fetch(self,params,document=None):
        raw=json.dumps(document if document is not None else fixture(params['mode']),indent=2)+'\n'
        with patch.object(data,'_bytes_request',return_value=raw.encode('utf-8')) as request:
            result=data.fetch('caltrans',params)
        self.assertEqual(result['raw'],raw)
        self.assertTrue(result['provenance']['schema_validated'])
        for row in result['records']:
            self.assertIsNone(row['available_at']);self.assertEqual(row['known_from'],result['fetched_at'])
        return result,request

    def test_closures_fixed_official_origin_preserve_planned_actual_record_and_retrieval_clocks(self):
        result,request=self.fetch({'mode':'lane_closures','district':3})
        self.assertEqual(request.call_args.args,('https://cwwp2.dot.ca.gov/data/d3/lcs/lcsStatusD03.json',))
        self.assertEqual(request.call_args.kwargs,{'maximum':32*1024*1024,'accept':'application/json','image_redirects':False})
        row=result['records'][0]
        self.assertEqual(row['event_time'],datetime.fromtimestamp(1576521162,timezone.utc).isoformat().replace('+00:00','Z'))
        self.assertEqual(row['event_time_basis'],'provider_record_creation')
        self.assertNotEqual(row['event_time'],row['planned_start'])
        self.assertTrue(row['status']['actual_start']['reported'])
        self.assertEqual(row['status']['actual_start']['timestamp']['epoch_seconds'],1576521250)
        self.assertEqual(row['record_source_clock']['local_time'],'10:32:42')
        self.assertIn('PST/PDT',row['record_source_clock']['local_timezone_basis'])
        self.assertIn('record_created_age_seconds',row)
        self.assertNotIn('source_observation_older_than_24h',row)
        self.assertFalse(any('selected source observations are older' in text for text in result['warnings']))

    def test_lane_descriptors_and_undocumented_delay_units_are_not_invented(self):
        result,_=self.fetch({'mode':'lane_closures','district':12})
        row=result['records'][0]
        self.assertIsNone(row['estimated_delay']);self.assertIsNone(row['estimated_delay_unit'])
        self.assertEqual(row['lanes_closed_descriptor'],'2, RShoulder')
        self.assertEqual(row['total_existing_lanes'],3)
        raw=fixture();raw['data'][0]['lcs']['closure']['estimatedDelay']='0'
        result,_=self.fetch({'mode':'lane_closures','district':1},raw)
        self.assertEqual(result['records'][0]['estimated_delay'],0)

    def test_indefinite_end_is_not_a_real_year_2999_closure_prediction(self):
        raw=fixture();stamps=raw['data'][0]['lcs']['closure']['closureTimestamp']
        stamps.update(closureEndEpoch='32503708740',closureEndDate='2999-12-31',closureEndTime='23:59:00',isClosureEndIndefinite='true')
        result,_=self.fetch({'mode':'lane_closures','district':3},raw)
        row=result['records'][0]
        self.assertTrue(row['planned_end_indefinite']);self.assertIsNone(row['planned_end'])
        self.assertEqual(row['planned_end_source_clock']['epoch_seconds'],32503708740)
        stamps['isClosureEndIndefinite']='false'
        with self.assertRaisesRegex(ConnectorError,'sentinel'):self.fetch({'mode':'lane_closures','district':3},raw)

    def test_travel_time_minutes_and_observation_age_do_not_claim_current_traffic(self):
        result,request=self.fetch({'mode':'travel_times','district':3})
        row=result['records'][0]
        self.assertEqual(request.call_args.args[0],data.TRAVEL_URLS[3])
        self.assertEqual((row['travel_time_minutes'],row['travel_time_unit'],row['update_frequency_minutes']),(21,'minutes',1))
        self.assertEqual(row['accuracy_provider_scale_0_100'],83.1)
        self.assertEqual(row['event_time'],row['travel_time_observed_at'])
        self.assertTrue(row['source_observation_older_than_24h'])
        self.assertTrue(any('does not establish current traffic' in text for text in result['warnings']))
        self.assertNotIn('speed',row);self.assertNotIn('distance',row)

    def test_documented_travel_alias_is_supported_conflicts_reject_and_out_of_nominal_values_keep_raw(self):
        raw=fixture('travel_times');row=raw['data'][0]['tt']['traveltime']
        row['routeTravelTime']=row.pop('calculatedTraveltime')
        result,_=self.fetch({'mode':'travel_times','district':8},raw)
        self.assertEqual(result['records'][0]['travel_time_minutes'],21)
        row['calculatedTraveltime']='22'
        with self.assertRaisesRegex(ConnectorError,'aliases'):self.fetch({'mode':'travel_times','district':8},raw)
        row.pop('routeTravelTime');row['calculatedTraveltime']='0'
        result,_=self.fetch({'mode':'travel_times','district':8},raw)
        self.assertIsNone(result['records'][0]['travel_time_minutes'])
        self.assertEqual(result['records'][0]['travel_time_reported_value'],0)
        self.assertEqual(result['records'][0]['travel_time_quality'],'outside_documented_nominal_range')
        row['calculatedTraveltime']='Not Reported'
        result,_=self.fetch({'mode':'travel_times','district':8},raw)
        self.assertIsNone(result['records'][0]['travel_time_minutes'])
        self.assertEqual(result['records'][0]['travel_time_quality'],'reported_missing')

    def test_district12_observed_shape_preserves_large_values_and_unverified_negative_sentinels(self):
        raw={'data':[]}
        for index,reported in enumerate(('965','1495','121','-1')):
            entry=fixture('travel_times','SIMULATED-D12-'+str(index))['data'][0]
            entry['tt']['traveltime']['calculatedTraveltime']=reported;raw['data'].append(entry)
        result,_=self.fetch({'mode':'travel_times','district':12},raw)
        self.assertEqual([row['travel_time_reported_value'] for row in result['records']],[965,1495,121,-1])
        self.assertTrue(all(row['travel_time_minutes'] is None and row['travel_time_reported_unit'] is None for row in result['records']))
        self.assertTrue(all(row['travel_time_quality']=='outside_documented_nominal_range' for row in result['records']))
        self.assertEqual(result['records'][-1]['travel_time_reported_fields'],{'calculatedTraveltime':'-1'})
        self.assertEqual(result['provenance']['travel_time_values_outside_documented_nominal_range'],4)
        self.assertTrue(any('no inferred seconds conversion or sentinel meaning' in text for text in result['warnings']))

    def test_district12_duplicate_placeholder_indexes_keep_distinct_rows_without_fake_segment_ids(self):
        first=fixture('travel_times','XX')['data'][0]
        second=deepcopy(first);second['tt']['location']['end']['endLongitude']='-121.3'
        result,_=self.fetch({'mode':'travel_times','district':12},{'data':[first,second]})
        self.assertEqual([row['provider_index'] for row in result['records']],['XX','XX'])
        self.assertEqual(len({row['record_id'] for row in result['records']}),2)
        self.assertTrue(all(not row['provider_index_unique_in_snapshot'] for row in result['records']))
        self.assertTrue(all('not a permanent segment identifier' in row['record_identity_basis'] for row in result['records']))
        self.assertEqual(result['provenance']['selected_rows_with_nonunique_provider_index'],2)
        repeated,_=self.fetch({'mode':'travel_times','district':12},{'data':[first,second]})
        self.assertEqual([row['record_id'] for row in repeated['records']],[row['record_id'] for row in result['records']])
        with self.assertRaisesRegex(ConnectorError,'Duplicate'):
            self.fetch({'mode':'travel_times','district':12},{'data':[first,deepcopy(first)]})

    def test_bbox_uses_either_endpoint_not_a_fabricated_road_alignment(self):
        result,_=self.fetch({'mode':'lane_closures','district':3,'bbox':[-121.45,38.55,-121.35,38.65]})
        self.assertEqual(len(result['records']),1)
        row=result['records'][0]
        self.assertEqual(row['geometry'],{'type':'Point','coordinates':[-121.5,38.5]})
        self.assertEqual(row['end_geometry'],{'type':'Point','coordinates':[-121.4,38.6]})
        self.assertEqual(result['provenance']['bbox_basis'],'either_reported_endpoint_inside')
        result,_=self.fetch({'mode':'lane_closures','district':3,'bbox':[-121.47,38.53,-121.43,38.57]})
        self.assertEqual(result['records'],[]);self.assertTrue(result['provenance']['validated_empty_response'])

    def test_missing_coordinate_pair_stays_unknown_and_does_not_turn_into_zero(self):
        raw=fixture();begin=raw['data'][0]['lcs']['location']['begin']
        begin.update(beginLatitude='Not Reported',beginLongitude='Not Reported')
        result,_=self.fetch({'mode':'lane_closures','district':3},raw)
        self.assertIsNone(result['records'][0]['geometry']);self.assertIsNone(result['records'][0]['latitude'])
        begin['beginLongitude']='-121.5'
        with self.assertRaisesRegex(ConnectorError,'complete pair'):self.fetch({'mode':'lane_closures','district':3},raw)

    def test_local_paging_keeps_full_raw_and_source_order_without_atomic_history_claim(self):
        raw={'data':[fixture(identifier='SIMULATED-'+str(index))['data'][0] for index in range(5)]}
        result,_=self.fetch({'mode':'lane_closures','district':3,'limit':2,'offset':2},raw)
        self.assertEqual([row['record_id'] for row in result['records']],['SIMULATED-2','SIMULATED-3'])
        self.assertEqual(result['provenance']['source_rows'],5)
        self.assertEqual(result['provenance']['pagination']['next_offset'],4)
        self.assertEqual(len(json.loads(result['raw'])['data']),5)
        self.assertTrue(any('separate requests may return a revised snapshot' in text for text in result['warnings']))

    def test_empty_valid_dataset_is_distinct_from_wrong_wrapper_or_provider_error(self):
        result,_=self.fetch({'mode':'travel_times','district':11},{'data':[]})
        self.assertEqual(result['records'],[]);self.assertTrue(result['provenance']['validated_empty_response'])
        for raw in ({'error':'no'},{'data':[{'wrong':{}}]},{'data':{}},{}):
            with self.subTest(raw=raw),self.assertRaises(ConnectorError):self.fetch({'mode':'travel_times','district':11},raw)

    def test_all_parameter_and_credentials_failures_precede_network(self):
        good={'mode':'lane_closures','district':3}
        invalid=[None,{}, {**good,'mode':[]},{**good,'district':True},{**good,'district':0},{**good,'district':'3'},
                 {**good,'limit':True},{**good,'limit':1001},{**good,'offset':-1},{**good,'offset':100001},
                 {**good,'bbox':[0,0,10**400,1]},{**good,'bbox':[0,0,float('nan'),1]},
                 {**good,'bbox':['0',0,1,1]},{**good,'bbox':[170,0,-170,1]},
                 {**good,'url':'https://untrusted.test'},{'mode':'travel_times','district':4}]
        with patch.object(data,'_bytes_request') as request:
            for params in invalid:
                with self.subTest(params=params),self.assertRaises(ConnectorError):data.fetch('caltrans',params)
            for credentials in ({'api_key':'never-forward'},'x'):
                with self.assertRaises(ConnectorError):data.fetch('caltrans',good,credentials)
            with self.assertRaises(ConnectorError):data.fetch('other',good)
            request.assert_not_called()

    def test_duplicate_identity_bad_epochs_and_wrong_numeric_types_reject(self):
        cases=[]
        raw=fixture();raw['data']*=2;cases.append(raw)
        for change in [lambda row:row['recordTimestamp'].__setitem__('recordEpoch','9'*19),
                       lambda row:row['recordTimestamp'].__setitem__('recordEpoch',True),
                       lambda row:row['recordTimestamp'].__setitem__('recordTime','25:00:00'),
                       lambda row:row['location']['begin'].__setitem__('beginLatitude','100'),
                       lambda row:row['closure'].__setitem__('totalExistingLanes',True),
                       lambda row:row['closure']['closureTimestamp'].__setitem__('closureEndEpoch','1')]:
            raw=fixture();change(raw['data'][0]['lcs']);cases.append(raw)
        for raw in cases:
            with self.subTest(raw=raw),self.assertRaises(ConnectorError):self.fetch({'mode':'lane_closures','district':3},raw)

    def test_invalid_duplicate_nonfinite_and_oversize_json_reject(self):
        for raw in (b'{"data":[],"data":[]}',b'{"data":NaN}',None,b'\xff',b'x'*(32*1024*1024+1)):
            with self.subTest(raw_type=type(raw).__name__),patch.object(data,'_bytes_request',return_value=raw),self.assertRaises(ConnectorError):
                data.fetch('caltrans',{'mode':'lane_closures','district':3})

    def test_source_specific_transport_accepts_above8mib_without_changing_the_shared_limit(self):
        from quantlab import connectors
        raw=b'{"data":[]}'+b' '*(8*1024*1024)
        with patch.object(data,'_bytes_request',return_value=raw) as request:
            result=data.fetch('caltrans',{'mode':'lane_closures','district':7,'limit':1})
        self.assertEqual(result['raw'].encode('utf-8'),raw)
        self.assertEqual(request.call_args.args[0],'https://cwwp2.dot.ca.gov/data/d7/lcs/lcsStatusD07.json')
        self.assertEqual(request.call_args.kwargs['maximum'],32*1024*1024)
        self.assertIs(request.call_args.kwargs['image_redirects'],False)
        self.assertEqual(connectors.MAX_BYTES,8*1024*1024)
        self.assertEqual(result['provenance']['maximum_response_bytes'],32*1024*1024)
        self.assertIn('not download narrowing',result['provenance']['download_scope'])


if __name__=='__main__':unittest.main()
