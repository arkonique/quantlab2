"""Published Caltrans district closure and travel-time JSON snapshots."""
from datetime import date,datetime,time,timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError
from .free_geospatial_data import _bytes_request

SOURCE_IDS=frozenset({'caltrans'})
MODES=frozenset({'lane_closures','travel_times'})
BASE='https://cwwp2.dot.ca.gov/data/'
TRAVEL_URLS={3:BASE+'d3/tt/ttStatusD03.json',8:BASE+'d8/tt/ttStatusD08.json',
             11:BASE+'d11/tt/ttStatusD11.json',12:BASE+'d12/tt/ttStatusD12.json'}
MISSING=(None,'','Not Reported','N/A','null')
MAX_ROWS=20000
MAX_RESPONSE_BYTES=32*1024*1024


def _integer(value,label,low,high):
    if type(value) is not int or not low<=value<=high:raise ConnectorError(f'{label} must be an integer from {low} to {high}')
    return value


def _number(value,label,low,high,*,integer=False):
    if value in MISSING:return None
    if isinstance(value,str):
        if len(value)>64 or not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?',value):raise ConnectorError('Invalid Caltrans '+label)
        value=float(value) if '.' in value else int(value)
    try:valid=type(value) in (int,float) and math.isfinite(value) and low<=value<=high
    except OverflowError:valid=False
    if not valid or integer and value!=int(value):raise ConnectorError('Invalid Caltrans '+label)
    return int(value) if integer else value


def _text(value,label,*,required=False):
    if value in MISSING:
        if required:raise ConnectorError('Missing Caltrans '+label)
        return None
    if not isinstance(value,str) or len(value)>4000 or any(ord(character)<32 for character in value):
        raise ConnectorError('Invalid Caltrans '+label)
    return value


def _object(value,label):
    if not isinstance(value,dict):raise ConnectorError('Expected Caltrans '+label+' object')
    return value


def _boolean(value,label):
    if value in MISSING:return None
    if type(value) is bool:return value
    if value in ('true','false'):return value=='true'
    raise ConnectorError('Invalid Caltrans '+label)


def _clock(value,prefix):
    value=_object(value,prefix+' timestamp')
    epoch=value.get(prefix+'Epoch')
    instant=None
    if epoch not in MISSING:
        if isinstance(epoch,str) and re.fullmatch(r'[0-9]{1,19}',epoch):epoch=int(epoch)
        if type(epoch) is not int or not 0<=epoch<=9223372036854775807:
            raise ConnectorError('Invalid Caltrans '+prefix+' epoch seconds')
        try:instant=datetime.fromtimestamp(epoch,timezone.utc).isoformat().replace('+00:00','Z')
        except (ValueError,OverflowError,OSError):raise ConnectorError('Caltrans epoch is outside the supported date range') from None
    local_date=_text(value.get(prefix+'Date'),prefix+' local date')
    local_time=_text(value.get(prefix+'Time'),prefix+' local time')
    try:
        if local_date and (not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',local_date) or not date.fromisoformat(local_date)):raise ValueError()
        if local_time and (not re.fullmatch(r'[0-9]{2}:[0-9]{2}:[0-9]{2}',local_time) or not time.fromisoformat(local_time)):raise ValueError()
    except ValueError:raise ConnectorError('Invalid Caltrans local date/time') from None
    return {'utc':instant,'epoch_seconds':epoch if epoch not in MISSING else None,
            'local_date':local_date,'local_time':local_time,'local_timezone_basis':'Provider Pacific local time (PST/PDT); UTC derived only from explicit epoch seconds'}


def _point(value,prefix):
    value=_object(value,prefix+' location')
    lat=_number(value.get(prefix+'Latitude'),prefix+' latitude',-90,90)
    lon=_number(value.get(prefix+'Longitude'),prefix+' longitude',-180,180)
    if (lat is None)!=(lon is None):raise ConnectorError('Caltrans endpoint coordinates require a complete pair')
    point={'type':'Point','coordinates':[lon,lat]} if lat is not None else None
    district=_number(value.get(prefix+'District'),prefix+' district',1,12,integer=True)
    return {'geometry':point,'latitude':lat,'longitude':lon,'district':district,
            'name':_text(value.get(prefix+'LocationName'),prefix+' location name'),
            'description':_text(value.get(prefix+'FreeFormDescription'),prefix+' description'),
            'nearby_place':_text(value.get(prefix+'NearbyPlace'),prefix+' nearby place'),
            'county':_text(value.get(prefix+'County'),prefix+' county'),
            'route':_text(value.get(prefix+'Route'),prefix+' route'),
            'direction':_text(value.get(prefix+'Direction'),prefix+' direction')}


def _options(source_id,params,credentials):
    if source_id!='caltrans' or not isinstance(params,dict) or set(params)-{'mode','district','limit','offset','bbox'}:
        raise ConnectorError('Choose Caltrans mode, district, limit, offset and optional bbox only')
    if credentials is not None and (not isinstance(credentials,dict) or credentials):
        raise ConnectorError('Public Caltrans district feeds use no API credentials')
    mode=params.get('mode')
    if not isinstance(mode,str) or mode not in MODES:raise ConnectorError('Choose lane_closures or travel_times')
    district=_integer(params.get('district'),'district',1,12)
    if mode=='travel_times' and district not in TRAVEL_URLS:raise ConnectorError('Caltrans publishes travel-time JSON only for districts 3, 8, 11 and 12')
    limit=_integer(params.get('limit',100),'limit',1,1000);offset=_integer(params.get('offset',0),'offset',0,100000)
    bounds=params.get('bbox')
    if 'bbox' in params:
        if not isinstance(bounds,list) or len(bounds)!=4 or any(type(value) not in (int,float) for value in bounds):raise ConnectorError('bbox must be four numeric coordinates [west,south,east,north]')
        bounds=[_number(value,'bbox coordinate',-180 if index%2==0 else -90,180 if index%2==0 else 90) for index,value in enumerate(bounds)]
        if any(value is None for value in bounds) or not bounds[0]<bounds[2] or not bounds[1]<bounds[3]:raise ConnectorError('bbox must be ordered without antimeridian wrapping')
    url=(BASE+f'd{district}/lcs/lcsStatusD{district:02}.json') if mode=='lane_closures' else TRAVEL_URLS[district]
    return mode,district,limit,offset,bounds,url


def _decode(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('Duplicate JSON property')
            result[key]=value
        return result
    try:
        if not isinstance(raw,str) or len(raw.encode('utf-8'))>MAX_RESPONSE_BYTES:raise ValueError()
        value=json.loads(raw.lstrip('\ufeff'),object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        if not isinstance(value,dict) or set(value)!={'data'} or not isinstance(value['data'],list) or len(value['data'])>MAX_ROWS:raise ValueError()
        return value['data']
    except (ValueError,TypeError,UnicodeError,RecursionError):raise ConnectorError('Caltrans returned an invalid or oversized district JSON dataset') from None


def _closure(value):
    closure=_object(value,'closure');timestamps=_object(closure.get('closureTimestamp'),'closureTimestamp')
    requested=_clock(timestamps,'closureRequest');start=_clock(timestamps,'closureStart');end=_clock(timestamps,'closureEnd')
    indefinite=_boolean(timestamps.get('isClosureEndIndefinite'),'isClosureEndIndefinite')
    if end['epoch_seconds']==32503708740 and indefinite is not True:
        raise ConnectorError('Caltrans indefinite end sentinel lacks its explicit flag')
    if (not indefinite and start['epoch_seconds'] is not None and end['epoch_seconds'] is not None
            and end['epoch_seconds']<start['epoch_seconds']):raise ConnectorError('Caltrans planned closure end predates its start')
    status={}
    for code,label in [('code1097','actual_start'),('code1098','actual_end'),('code1022','cancelled')]:
        block=_object(closure.get(code,{}),code)
        status[label]={'reported':_boolean(block.get('is'+code[0].upper()+code[1:]),code+' flag'),
                       'timestamp':_clock(block.get(code+'Timestamp',{}),code)}
    return {'closure_id':_text(closure.get('closureID'),'closureID',required=True),
            'closure_log_number':_text(closure.get('logNumber'),'logNumber'),
            'facility':_text(closure.get('facility'),'facility'),'closure_type':_text(closure.get('typeOfClosure'),'typeOfClosure'),
            'work_type':_text(closure.get('typeOfWork'),'typeOfWork'),'duration_classification':_text(closure.get('durationOfClosure'),'durationOfClosure'),
            'planned_start':start['utc'],'planned_end':None if indefinite else end['utc'],
            'planned_end_indefinite':indefinite,'closure_request':requested,'planned_start_source_clock':start,'planned_end_source_clock':end,
            'status':status,'estimated_delay':_number(closure.get('estimatedDelay'),'estimatedDelay',0,999,integer=True),
            'estimated_delay_unit':None,'lanes_closed_descriptor':_text(closure.get('lanesClosed'),'lanesClosed'),
            'total_existing_lanes':_number(closure.get('totalExistingLanes'),'totalExistingLanes',0,10,integer=True),
            'chin_reportable':_boolean(closure.get('isCHINReportable'),'isCHINReportable')}


def _travel(value):
    value=_object(value,'traveltime')
    clock=_clock(value.get('traveltimeTimestamp'),'traveltime')
    fields=[name for name in ('calculatedTraveltime','routeTravelTime') if name in value]
    if not fields:raise ConnectorError('Caltrans travel time has no documented/current travel-time metric')
    reported=[_number(value[field],field,-2147483648,2147483647,integer=True) for field in fields]
    if len(set(reported))!=1:raise ConnectorError('Caltrans travel-time aliases disagree')
    reported_value=reported[0]
    # Some current district12 records report values outside the documented
    # 1..99-minute nominal range (including -1). No published source establishes
    # a seconds conversion or sentinel meaning; retain them without guessing.
    duration=reported_value if reported_value is not None and 1<=reported_value<=99 else None
    quality=('reported_missing' if reported_value is None else 'within_documented_nominal_range' if duration is not None
             else 'outside_documented_nominal_range')
    return {'travel_time_route_id':_number(value.get('traveltimeRouteID'),'traveltimeRouteID',0,4294967295,integer=True),
            'travel_time_minutes':duration,'travel_time_unit':'minutes','travel_time_source_fields':fields,
            'travel_time_quality':quality,'travel_time_reported_value':reported_value,
            'travel_time_reported_fields':{field:value[field] for field in fields},
            'travel_time_reported_unit':'minutes' if duration is not None else None,
            'travel_time_unit_basis':'Published CWWP2 field 1.1.4.3: nominal 1..99 minutes; no conversion for out-of-range current values',
            'travel_time_observed_at':clock['utc'],'travel_time_source_clock':clock,
            'update_frequency_minutes':_number(value.get('traveltimeUpdateFrequency'),'traveltimeUpdateFrequency',1,1440,integer=True),
            'accuracy_provider_scale_0_100':_number(value.get('traveltimeAccuracy'),'traveltimeAccuracy',0,100)}


def fetch(source_id,params,credentials=None):
    mode,district,limit,offset,bounds,url=_options(source_id,params,credentials)
    payload=_bytes_request(url,maximum=MAX_RESPONSE_BYTES,accept='application/json',image_redirects=False)
    try:
        if not isinstance(payload,bytes) or len(payload)>MAX_RESPONSE_BYTES:raise ValueError()
        raw=payload.decode('utf-8')
    except (ValueError,UnicodeError):raise ConnectorError('Caltrans returned unexpected UTF-8 JSON bytes') from None
    values=_decode(raw)
    stamp=datetime.now(timezone.utc);retrieved=stamp.isoformat();seen=set();rows=[];index_counts={}
    wrapper='lcs' if mode=='lane_closures' else 'tt'
    for item in values:
        if not isinstance(item,dict) or set(item)!={wrapper}:raise ConnectorError('Caltrans district row wrapper changed')
        value=_object(item[wrapper],wrapper)
        identifier=_text(value.get('index'),'record index',required=True)
        index_counts[identifier]=index_counts.get(identifier,0)+1
        identity=identifier if mode=='lane_closures' else 'tt:'+str(district)+':'+hashlib.sha256(
            json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')).hexdigest()
        if identity in seen:raise ConnectorError('Duplicate Caltrans record identity within district snapshot')
        seen.add(identity)
        clock=_clock(value.get('recordTimestamp'),'record')
        location=_object(value.get('location'),'location')
        begin=_point(location.get('begin'),'begin');end=_point(location.get('end'),'end')
        details=_closure(value.get('closure')) if mode=='lane_closures' else _travel(value.get('traveltime'))
        event=clock['utc'] if mode=='lane_closures' else details['travel_time_observed_at']
        age=(stamp-datetime.fromisoformat(event.replace('Z','+00:00'))).total_seconds() if event else None
        row={'source_id':source_id,'mode':mode,'district':district,'record_id':identity,'provider_index':identifier,
             'record_identity_basis':'provider_index' if mode=='lane_closures' else 'local_content_hash_of_exact_provider_record_and_district; not a permanent segment identifier',
             'event_time':event,
             'event_time_basis':'provider_record_creation' if mode=='lane_closures' else 'provider_travel_time_observation',
             'record_created_at':clock['utc'],'record_source_clock':clock,
             'available_at':None,'known_from':retrieved,'retrieved_at':retrieved,
             **({'record_created_age_seconds':age} if mode=='lane_closures' else
                {'source_observation_age_seconds':age,'source_observation_older_than_24h':age>86400 if age is not None else None}),
             'geometry':begin['geometry'],'end_geometry':end['geometry'],'latitude':begin['latitude'],'longitude':begin['longitude'],
             'geometry_role':'reported_begin_point; endpoints do not describe road alignment','begin':begin,'end':end,
             'direction':_text(location.get('travelFlowDirection' if mode=='lane_closures' else 'trafficFlowDirection'),'flow direction'),
             **details,'provider_record':value}
        rows.append(row)
    for row in rows:row['provider_index_unique_in_snapshot']=index_counts[row['provider_index']]==1
    total=len(rows)
    if bounds is not None:
        rows=[row for row in rows if any(point['longitude'] is not None and bounds[0]<=point['longitude']<=bounds[2]
                 and bounds[1]<=point['latitude']<=bounds[3] for point in (row['begin'],row['end']))]
    matched=len(rows);selected=rows[offset:offset+limit]
    stale=sum(row.get('source_observation_older_than_24h') is True for row in selected)
    warnings=['Current published district snapshot, not a historical archive; planned closures and reported actual status remain distinct.',
              'Provider timestamps do not establish historical publication; available_at remains unknown and known_from is local retrieval.',
              'Endpoint points are not road alignment. A bbox keeps records with either reported endpoint inside; crossing roads with both endpoints outside are not inferred.',
              'Paging selects from the retained full district response; separate requests may return a revised snapshot.']
    if mode=='lane_closures':
        warnings.append('Estimated delay has no unit stated in the field definition; no minutes or numeric closed-lane count is inferred from descriptors.')
        warnings.append('Record creation age does not measure feed freshness or show whether a planned closure is outdated; file publication time is unknown.')
    if stale:warnings.append(f'{stale} selected source observations are older than 24 hours; endpoint availability does not establish current traffic conditions.')
    out_of_range=sum(row.get('travel_time_quality')=='outside_documented_nominal_range' for row in selected)
    if out_of_range:
        warnings.append(f'{out_of_range} selected travel-time values fall outside the published 1..99-minute nominal range. Raw values are retained; normalized minutes are null, with no inferred seconds conversion or sentinel meaning.')
    duplicate_indexes=sum(row['provider_index_unique_in_snapshot'] is False for row in selected)
    if duplicate_indexes:
        warnings.append(f'{duplicate_indexes} selected records reuse a provider index. Local content hashes distinguish retained travel-time rows; neither provider index nor local hash establishes a permanent road-segment identity.')
    return {'source_id':source_id,'fetched_at':retrieved,'records':selected,'raw':raw,
            'request':{'url':url,'method':'GET','params':params},'warnings':warnings,
            'provenance':{'mode':mode,'schema_validated':True,'validated_empty_response':not selected,'provider_origin_verified':True,
                          'module_hashes':{'caltrans_data.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
                          'snapshot_sha256':hashlib.sha256(raw.encode('utf-8')).hexdigest(),'source_rows':total,'matched_rows':matched,
                          'maximum_response_bytes':MAX_RESPONSE_BYTES,'download_scope':'Full fixed district snapshot; limit/offset/bbox are local selection controls, not download narrowing',
                          'selected_rows_with_nonunique_provider_index':duplicate_indexes,
                          'pagination':{'mode':'local_retained_snapshot','limit':limit,'offset':offset,'returned':len(selected),
                                        'next_offset':offset+len(selected) if offset+len(selected)<matched else None},
                          'bbox_basis':'either_reported_endpoint_inside' if bounds is not None else 'not_requested',
                          **({'source_observations_older_than_24h':stale,'travel_time_values_outside_documented_nominal_range':out_of_range}
                             if mode=='travel_times' else {'file_publication_time':None}),
                          'publication_clock':'unknown; retrieval known_from only',
                          'documented_districts':list(range(1,13)) if mode=='lane_closures' else sorted(TRAVEL_URLS),
                          'attribution':'California Department of Transportation, Commercial Wholesale Web Portal',
                          'documentation_url':'https://cwwp2.dot.ca.gov/documentation/lcs/lcs.htm' if mode=='lane_closures' else 'https://cwwp2.dot.ca.gov/travel-times.html'}}
