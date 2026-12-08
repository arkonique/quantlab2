"""Direct public datasets discovered while auditing intelligence dashboards."""
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError, _request
from .free_geospatial_data import _bbox, _bytes_request, _receipt

SOURCE_IDS = {'openaq','celestrak','noaa_space_weather','cisa_kev','openstreetmap'}
SPACE_PRODUCTS = {
    'kp_1m':'json/planetary_k_index_1m.json',
    'kp_3h':'products/noaa-planetary-k-index.json',
    'kp_forecast':'products/noaa-planetary-k-index-forecast.json',
    'alerts':'products/alerts.json',
    'xray_flares':'json/goes/primary/xray-flares-latest.json',
    'xray_flux':'json/goes/primary/xrays-1-day.json',
    'solar_wind_plasma':'json/rtsw/rtsw_wind_1m.json',
    'solar_wind_magnetic':'json/rtsw/rtsw_mag_1m.json',
}


def _keys(params, allowed):
    if set(params)-set(allowed):raise ConnectorError('Unsupported direct-source parameter')


def _int(value, label, maximum=1000):
    if type(value) is not int or not 1<=value<=maximum:raise ConnectorError(label+' must be a positive bounded integer')
    return value


def _number(value, label):
    if type(value) not in (int,float) or abs(value)>1e100 or not math.isfinite(value):raise ConnectorError(label+' must be finite numeric data')
    return value


def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ConnectorError('Dates must use YYYY-MM-DD')
    try:return date.fromisoformat(value).isoformat()
    except ValueError:raise ConnectorError('Invalid date') from None


def _clock(value, *, utc_without_offset=False):
    if value is None:return None
    if not isinstance(value,str) or len(value)>64:raise ConnectorError('Provider returned an invalid timestamp')
    try:
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None:
            if not utc_without_offset:raise ValueError('offset')
            parsed=parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError,OverflowError):raise ConnectorError('Provider returned an invalid timestamp') from None


def _result(source,url,query,records,raw,credentials,scope,warnings=(),**provenance):
    empty=not records
    result=_receipt(source,url,query,records,raw,datetime.now(timezone.utc).isoformat(),credentials=credentials,
        scope=scope,warnings=[*warnings,*(['The provider returned a valid empty result. No observations were invented.'] if empty else [])])
    result['provenance'].update(empty_result=empty,schema_validated=True,validated_empty_response=empty,**provenance)
    result['provenance']['module_hashes']['upstream_data.py']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return result


def _openaq(params,credentials):
    _keys(params,{'mode','limit','page','bbox','country','parameter_id','provider_id','location_id','sensor_id','start','end'})
    if not isinstance(credentials.get('api_key'),str) or not 3<=len(credentials['api_key'])<=4096:
        raise ConnectorError('Add your OpenAQ v3 API key in setup')
    mode=params.get('mode','locations')
    query={'limit':_int(params.get('limit',100),'limit',1000),'page':_int(params.get('page',1),'page',1000)}
    base='https://api.openaq.org/v3'
    if mode=='locations':
        url=base+'/locations'
        if 'bbox' in params:query['bbox']=','.join(map(str,_bbox(params['bbox'])))
        if 'country' in params:
            if not isinstance(params['country'],str) or not re.fullmatch('[A-Z]{2}',params['country']):raise ConnectorError('country requires an uppercase ISO country code')
            query['iso']=params['country']
        for option,name in [('parameter_id','parameters_id'),('provider_id','providers_id')]:
            if option in params:query[name]=_int(params[option],option,10000000)
        if set(params)&{'location_id','sensor_id','start','end'}:raise ConnectorError('Location search does not accept sensor/history controls')
    elif mode in {'latest','measurements','sensors'}:
        required='sensor_id' if mode=='measurements' else 'location_id'
        identifier=_int(params.get(required),required,1000000000)
        url=base+('/sensors/'+str(identifier)+'/measurements' if mode=='measurements' else '/locations/'+str(identifier)+'/'+mode)
        if set(params)&{'bbox','country','parameter_id','provider_id'}:raise ConnectorError('Use location search for geographic/provider filters')
        if ('location_id' if required=='sensor_id' else 'sensor_id') in params:raise ConnectorError('Choose the ID required by this mode')
        if mode=='measurements':
            if ('start' in params)!=('end' in params):raise ConnectorError('Measurements need both start and end or neither')
            if 'start' in params:
                start,end=_day(params['start']),_day(params['end'])
                if not 0<=(date.fromisoformat(end)-date.fromisoformat(start)).days<=366:raise ConnectorError('Measurements require an increasing range up to 367 days')
                query.update(date_from=start,date_to=end)
        elif set(params)&{'start','end'}:raise ConnectorError('History date filters apply to measurements only')
    elif mode in {'parameters','countries','providers','licenses'}:
        if set(params)-{'mode','limit','page'}:raise ConnectorError('Reference lists accept mode, limit and page only')
        url=base+'/'+mode
    else:raise ConnectorError('Choose locations, sensors, latest, measurements or a reference-list mode')
    raw=_request(url,query,{'X-API-Key':credentials['api_key']},retry_429=False)
    if not isinstance(raw,dict) or not isinstance(raw.get('results'),list) or len(raw['results'])>1000:
        raise ConnectorError('OpenAQ returned an unexpected bounded v3 response')
    records=[]
    for item in raw['results']:
        if not isinstance(item,dict):raise ConnectorError('OpenAQ results must be objects')
        coordinate=item.get('coordinates') or {}
        parameter=item.get('parameter') or {}
        period=item.get('period') or {}
        time=item.get('datetime') or period.get('datetimeFrom') or {}
        event=_clock(time.get('utc')) if isinstance(time,dict) and time.get('utc') else None
        row={**item,'record_type':'openaq_'+mode,'provider_record':item,'event_time':event}
        if isinstance(coordinate,dict):
            for field,bound in [('latitude',90),('longitude',180)]:
                if coordinate.get(field) is not None:
                    value=_number(coordinate[field],field)
                    if abs(value)>bound:raise ConnectorError('OpenAQ returned invalid coordinates')
                    row[field]=value
        if item.get('value') is not None:row['value']=_number(item['value'],'value')
        if isinstance(parameter,dict):row.update(parameter_name=parameter.get('name'),unit=parameter.get('units'))
        records.append(row)
    return _result('openaq',url,query,records,raw,credentials,'One explicit OpenAQ v3 response page',
        warnings=['Measurement times are not publication/revision clocks. Sensors, units, provider licences and coverage remain explicit; no cross-sensor representativeness or fill is inferred.'],
        mode=mode,pagination=raw.get('meta'),complete_history=False)


def _celestrak(params):
    _keys(params,{'group','norad_id','limit'})
    if ('group' in params)==('norad_id' in params):raise ConnectorError('Choose exactly one current CelesTrak group or NORAD ID')
    limit=_int(params.get('limit',100),'limit',10000)
    query={'FORMAT':'JSON'}
    if 'group' in params:
        group=params['group']
        if not isinstance(group,str) or not re.fullmatch('[a-z0-9-]{1,60}',group):raise ConnectorError('Use an exact documented CelesTrak group name')
        query['GROUP']=group
    else:query['CATNR']=_int(params['norad_id'],'norad_id',999999999)
    url='https://celestrak.org/NORAD/elements/gp.php'
    raw=_request(url,query,retry_429=False)
    if not isinstance(raw,list) or len(raw)>100000:raise ConnectorError('CelesTrak returned an invalid GP/OMM JSON list')
    records=[]
    for item in raw[:limit]:
        required={'OBJECT_NAME','NORAD_CAT_ID','EPOCH','MEAN_MOTION','ECCENTRICITY','INCLINATION','RA_OF_ASC_NODE','ARG_OF_PERICENTER','MEAN_ANOMALY'}
        if not isinstance(item,dict) or not required<=set(item) or not isinstance(item['OBJECT_NAME'],str) or item.get('TIME_SYSTEM','UTC')!='UTC':raise ConnectorError('CelesTrak GP identity, epoch or required elements are missing')
        identifier=item.get('NORAD_CAT_ID')
        if type(identifier) is str and identifier.isascii() and identifier.isdecimal():identifier=int(identifier)
        _int(identifier,'provider NORAD ID',999999999)
        row={**item,'record_type':'orbital_elements','norad_id':identifier,'object_name':item['OBJECT_NAME'],
             'event_time':_clock(item.get('EPOCH'),utc_without_offset=True),'provider_record':item}
        for key in ('MEAN_MOTION','ECCENTRICITY','INCLINATION','RA_OF_ASC_NODE','ARG_OF_PERICENTER','MEAN_ANOMALY','BSTAR','MEAN_MOTION_DOT','MEAN_MOTION_DDOT'):
            if key in item:
                try:value=float(item[key])
                except (ValueError,TypeError,OverflowError):raise ConnectorError('Invalid CelesTrak orbital element') from None
                if not math.isfinite(value):raise ConnectorError('Nonfinite CelesTrak orbital element')
                row[key]=value
        if (row['MEAN_MOTION']<=0 or not 0<=row['ECCENTRICITY']<1 or not 0<=row['INCLINATION']<=180
                or any(not 0<=row[key]<=360 for key in ('RA_OF_ASC_NODE','ARG_OF_PERICENTER','MEAN_ANOMALY'))):
            raise ConnectorError('CelesTrak orbital elements are outside their physical ranges')
        records.append(row)
    return _result('celestrak',url,query,records,raw,{},'Current public GP orbital elements, not observed satellite positions',
        warnings=['GP epoch is an orbital-element reference time in UTC, not a historical release clock. No SGP4 propagation or mission classification is inferred. Large groups can exceed bounded transport; select a documented smaller group or a NORAD ID.'],
        matching_objects=len(raw),truncated=len(raw)>limit)


def _space(params):
    _keys(params,{'product','limit'})
    product=params.get('product','kp_1m')
    if not isinstance(product,str) or product not in SPACE_PRODUCTS:raise ConnectorError('Choose an explicit NOAA SWPC product')
    limit=_int(params.get('limit',100),'limit',10000)
    url='https://services.swpc.noaa.gov/'+SPACE_PRODUCTS[product]
    raw=_request(url,retry_429=False)
    if not isinstance(raw,list) or len(raw)>200000:raise ConnectorError('SWPC returned an unexpected bounded product list')
    values=raw
    if raw and isinstance(raw[0],list):
        header=raw[0]
        if not header or len(header)>100 or len(set(header))!=len(header) or any(not isinstance(key,str) for key in header):raise ConnectorError('SWPC table header is invalid')
        if any(not isinstance(row,list) or len(row)!=len(header) for row in raw[1:]):raise ConnectorError('SWPC product rows differ from their header')
        values=[dict(zip(header,row)) for row in raw[1:]]
    records=[]
    for item in values[-limit:]:
        if not isinstance(item,dict):raise ConnectorError('SWPC observations must be objects')
        clock=item.get('time_tag') or item.get('issue_datetime') or item.get('time')
        row={**item,'record_type':'space_weather_'+product,'event_time':_clock(clock,utc_without_offset=True),'provider_record':item}
        for key in ('kp_index','Kp','speed','density','temperature','bt','bx_gsm','by_gsm','bz_gsm','flux','observed_flux'):
            if key not in item or item[key] is None:continue
            try:value=float(item[key])
            except (ValueError,TypeError,OverflowError):raise ConnectorError('Invalid numeric SWPC measurement') from None
            if not math.isfinite(value):raise ConnectorError('Nonfinite SWPC measurement')
            row[key]=None if value in {-9999.,-99999.} else value
        records.append(row)
    return _result('noaa_space_weather',url,{},records,raw,{},'Explicit NOAA SWPC '+product+' product',
        warnings=['Observation/forecast/issuance fields are distinct. Forecast Kp values are forecasts, not realized observations. Returned raw columns retain provider units/status. Missing sentinels remain missing.'],
        product=product,matching_rows=len(values),selection='last rows in provider order',truncated=len(values)>limit)


def _kev(params):
    _keys(params,{'limit','vendor','product','start','end'})
    limit=_int(params.get('limit',100),'limit',10000)
    for key in ('vendor','product'):
        if key in params and (not isinstance(params[key],str) or not 1<=len(params[key])<=100):raise ConnectorError('Use a bounded vendor or product substring')
    for key in ('start','end'):
        if key in params:_day(params[key])
    if params.get('start','0000')>params.get('end','9999'):raise ConnectorError('Choose increasing addition dates')
    url='https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json'
    raw=_request(url,retry_429=False)
    if not isinstance(raw,dict) or not isinstance(raw.get('vulnerabilities'),list) or len(raw['vulnerabilities'])>100000:raise ConnectorError('CISA returned an invalid KEV catalog')
    records=[]
    for item in raw['vulnerabilities']:
        if not isinstance(item,dict) or not re.fullmatch(r'CVE-\d{4}-\d{4,}',str(item.get('cveID',''))):raise ConnectorError('CISA returned an invalid CVE identity')
        day=_day(item.get('dateAdded'))
        if any(params.get(key,'').casefold() not in str(item.get(field,'')).casefold() for key,field in [('vendor','vendorProject'),('product','product')]):continue
        if day<params.get('start','0000') or day>params.get('end','9999'):continue
        records.append({**item,'record_type':'known_exploited_vulnerability','event_time':None,
                        'date_added':day,'event_time_label':day,'event_time_precision':'date','provider_record':item})
    return _result('cisa_kev',url,{},records[:limit],raw,{},'CISA maintained known-exploited vulnerability catalog',
        warnings=['Catalog inclusion is contextual risk evidence, not a scan or proof an issuer/product installation is affected. Daily addition dates are not exact publication timestamps.'],
        matching_rows=len(records),truncated=len(records)>limit,filter=params,catalog_version=raw.get('catalogVersion'))


def _osm(params):
    _keys(params,{'bbox','tags','limit','instance'})
    west,south,east,north=_bbox(params.get('bbox'))
    if (east-west)*(north-south)>.25:raise ConnectorError('Choose a local OSM box up to 0.25 square degrees')
    tags=params.get('tags')
    if not isinstance(tags,dict) or not 1<=len(tags)<=4:raise ConnectorError('Choose 1 to 4 explicit OSM tag equality filters')
    allowed={'brand','name','shop','amenity','industrial','power','man_made','landuse','operator','harbour'}
    if any(key not in allowed or not isinstance(value,str) or not 1<=len(value)<=100 or any(ord(c)<32 for c in value) for key,value in tags.items()):raise ConnectorError('Use supported tag names and bounded literal values')
    instances={'private_coffee':'https://overpass.private.coffee/api/interpreter',
               'north_america':'https://ovp.dresel.systems/api-na/interpreter',
               'europe':'https://ovp.dresel.systems/api/interpreter',
               'central_america':'https://ovp.dresel.systems/api-ca/interpreter',
               'south_america':'https://ovp.dresel.systems/api-sa/interpreter',
               'asia':'https://ovp.dresel.systems/api-as/interpreter',
               'africa':'https://ovp.dresel.systems/api-af/interpreter',
               'oceania':'https://ovp.dresel.systems/api-oc/interpreter'}
    instance=params.get('instance','private_coffee')
    if instance not in instances:raise ConnectorError('Choose private_coffee global data or a documented continental instance')
    limit=_int(params.get('limit',100),'limit',1000)
    selectors=''.join('['+json.dumps(key)+ '='+json.dumps(value,ensure_ascii=False)+']' for key,value in sorted(tags.items()))
    query='[out:json][timeout:15][maxsize:16777216];nwr'+selectors+'('+','.join(map(str,(south,west,north,east)))+');out body center '+str(limit)+';'
    data=_bytes_request(instances[instance],form={'data':query},maximum=8*1024*1024,accept='application/json')
    try:raw=json.loads(data)
    except (ValueError,UnicodeError):raise ConnectorError('Overpass returned invalid JSON') from None
    if not isinstance(raw,dict) or raw.get('remark') or not isinstance(raw.get('elements'),list) or len(raw['elements'])>limit:
        raise ConnectorError('Overpass query failed or exceeded its declared local result bound')
    records=[]
    for item in raw['elements']:
        if not isinstance(item,dict) or item.get('type') not in {'node','way','relation'} or type(item.get('id')) is not int:raise ConnectorError('OSM element identity is invalid')
        center=item if item['type']=='node' else item.get('center',{})
        if not isinstance(center,dict) or not isinstance(item.get('tags',{}),dict):raise ConnectorError('OSM center/tags schema is invalid')
        row={'record_type':'mapped_place','osm_type':item['type'],'osm_id':item['id'],'tags':item.get('tags',{}),
             'event_time':None,'provider_record':item}
        for src,field,bound in [('lat','latitude',90),('lon','longitude',180)]:
            if center.get(src) is not None:
                value=_number(center[src],field)
                if abs(value)>bound:raise ConnectorError('OSM center coordinates are invalid')
                row[field]=value
        records.append(row)
    result=_result('openstreetmap',instances[instance],{},records,raw,{},'Local OpenStreetMap tagged place inventory',
        warnings=['© OpenStreetMap contributors, ODbL. Places/tags are community-mapped, potentially incomplete or outdated. A way/relation center is not a verified building outline or issuer ownership. Historical availability is unknown.'],
        bbox=[west,south,east,north],tag_filters=tags,instance=instance,potentially_truncated=len(records)==limit)
    result['request'].update(method='POST',body={'data':query})
    return result


def fetch(source_id,params=None,credentials=None):
    params={} if params is None else params
    credentials={} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params,dict) or not isinstance(credentials,dict):raise ConnectorError('Invalid direct upstream source request')
    if set(credentials)-({'api_key'} if source_id=='openaq' else set()):raise ConnectorError('Unsupported credential fields for this source')
    if source_id=='openaq':return _openaq(params,credentials)
    if source_id=='celestrak':return _celestrak(params)
    if source_id=='noaa_space_weather':return _space(params)
    if source_id=='cisa_kev':return _kev(params)
    return _osm(params)
