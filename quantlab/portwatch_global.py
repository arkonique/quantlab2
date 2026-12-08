"""Public IMF port/chokepoint discovery and bounded daily aggregate pages."""
from datetime import date,datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError,_request

MODES=frozenset({'ports','chokepoints','port_activity','chokepoint_activity'})
BASE='https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/'
SERVICES={'ports':'PortWatch_ports_database','chokepoints':'PortWatch_chokepoints_database',
          'port_activity':'Daily_Ports_Data','chokepoint_activity':'Daily_Chokepoints_Data'}
CATEGORIES=('', '_cargo','_container','_dry_bulk','_general_cargo','_roro','_tanker')
PORT_METRICS=tuple(prefix+suffix for prefix in ('portcalls','import','export') for suffix in CATEGORIES)
CHOKE_METRICS=tuple(prefix+suffix for prefix in ('n','capacity') for suffix in CATEGORIES if prefix!='n' or suffix)+('n_total',)
COUNTS=('vessel_count_total','vessel_count_container','vessel_count_dry_bulk','vessel_count_general_cargo','vessel_count_RoRo','vessel_count_tanker')
REF_FIELDS=('portid','portname','country','ISO3','continent','fullname','lat','lon',*COUNTS,'industry_top1','industry_top2','industry_top3',
            'share_country_maritime_import','share_country_maritime_export','LOCODE','pageid','countrynoaccents','ObjectId')
CAPACITY_METHOD='AIS-modelled transit payload/utilization times deadweight tonnage; not measured cargo or nominal DWT alone'


def _integer(value,name,low=1,high=1000):
    if type(value) is not int or not low<=value<=high:raise ConnectorError(f'{name} must be an integer from {low} to {high}')
    return value


def _number(value,name,low=None,high=None):
    if value is None:return None
    try:valid=type(value) in (int,float) and math.isfinite(value)
    except OverflowError:valid=False
    if not valid or low is not None and value<low or high is not None and value>high:
        raise ConnectorError('Invalid PortWatch '+name)
    return value


def _day(value,name):
    try:
        if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):raise ValueError()
        date.fromisoformat(value)
        return value
    except ValueError:raise ConnectorError(name+' must be a valid YYYY-MM-DD UTC date') from None


def _text(value,name):
    if value is None:return None
    if not isinstance(value,str) or len(value)>4000 or '\x00' in value:raise ConnectorError('Invalid PortWatch '+name)
    return value


def _json(text):
    if not isinstance(text,str) or len(text.encode())>8*1024*1024:raise ConnectorError('PortWatch response exceeds its JSON byte limit')
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('Duplicate key')
            result[key]=value
        return result
    try:
        result=json.loads(text,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('Nonfinite JSON')))
    except (ValueError,TypeError,RecursionError):raise ConnectorError('PortWatch returned invalid finite JSON') from None
    if not isinstance(result,dict) or result.get('error'):raise ConnectorError('PortWatch returned an access/query error or unexpected response')
    return result


def _ids(value,choke):
    if not isinstance(value,list) or not 1<=len(value)<=20:raise ConnectorError('Select 1 to 20 explicit PortWatch IDs')
    pattern=r'chokepoint[0-9]{1,4}' if choke else r'(?:port|fso)[0-9]{1,8}'
    if any(not isinstance(item,str) or not re.fullmatch(pattern,item,re.I) for item in value):raise ConnectorError('Invalid PortWatch ID for this mode')
    result=[item.lower() for item in value]
    if len(set(result))!=len(result):raise ConnectorError('PortWatch IDs must be distinct')
    return result


def _query(params):
    mode=params.get('mode')
    if not isinstance(mode,str) or mode not in MODES:raise ConnectorError('Choose ports, chokepoints, port_activity or chokepoint_activity')
    reference=mode in {'ports','chokepoints'};choke=mode in {'chokepoints','chokepoint_activity'};id_field='chokepoint_ids' if choke else 'port_ids'
    allowed={'mode',id_field,'limit','offset','include_count'}|({'bbox'} if reference else {'start','end','metrics'})|({'iso3'} if mode=='ports' else set())
    if set(params)-allowed:raise ConnectorError('Unsupported PortWatch controls; URLs and arbitrary where clauses are not accepted')
    limit=_integer(params.get('limit',100),'limit');offset=_integer(params.get('offset',0),'offset',0,1000000)
    include_count=params.get('include_count',False)
    if type(include_count) is not bool:raise ConnectorError('include_count must be boolean')
    selected=_ids(params[id_field],choke) if id_field in params else None
    if not reference and selected is None:raise ConnectorError('Daily activity requires an explicit '+id_field+' list')
    where=['portid IN ('+','.join("'"+item+"'" for item in selected)+')'] if selected else []
    if 'iso3' in params:
        iso=params['iso3']
        if not isinstance(iso,str) or not re.fullmatch(r'[A-Z]{3}',iso):raise ConnectorError('iso3 must be one uppercase ISO-3 code')
        where.append("ISO3='"+iso+"'")
    metrics=None
    if not reference:
        start,end=_day(params.get('start'),'start'),_day(params.get('end'),'end')
        if not 0<=(date.fromisoformat(end)-date.fromisoformat(start)).days<=365:raise ConnectorError('Choose at most 366 inclusive ordered UTC dates')
        where.extend(["date >= DATE '"+start+"'","date <= DATE '"+end+"'"])
        valid=CHOKE_METRICS if choke else PORT_METRICS;metrics=params.get('metrics',list(valid))
        if not isinstance(metrics,list) or not 1<=len(metrics)<=len(valid) or any(not isinstance(item,str) or item not in valid for item in metrics) or len(set(metrics))!=len(metrics):
            raise ConnectorError('Choose distinct documented metrics for this activity mode')
    fields=list(REF_FIELDS) if reference else ['ObjectId','date','portid','portname',*(['country','ISO3'] if not choke else []),*metrics]
    query={'where':' AND '.join(where) or '1=1','outFields':','.join(fields),'returnGeometry':'true' if reference else 'false',
           'orderByFields':'ObjectId ASC' if reference else 'date ASC,ObjectId ASC','resultRecordCount':limit,'resultOffset':offset,'f':'json'}
    if reference:query['outSR']=4326
    if 'bbox' in params:
        bounds=params['bbox']
        if not isinstance(bounds,list) or len(bounds)!=4 or any(type(x) not in (int,float) for x in bounds):raise ConnectorError('bbox requires four finite WGS84 coordinates')
        for coordinate in bounds:_number(coordinate,'bbox coordinate')
        west,south,east,north=bounds
        if not -180<=west<east<=180 or not -90<=south<north<=90:raise ConnectorError('bbox must be ordered west,south,east,north without antimeridian wrapping')
        query.update(geometry=','.join(str(x) for x in bounds),geometryType='esriGeometryEnvelope',inSR=4326,spatialRel='esriSpatialRelIntersects')
    return mode,reference,choke,selected,metrics,fields,query,include_count


def _geometry(feature,attributes,bounds):
    lat=_number(attributes.get('lat'),'latitude',-90,90);lon=_number(attributes.get('lon'),'longitude',-180,180)
    if (lat is None)!=(lon is None):raise ConnectorError('PortWatch reference coordinates require both latitude and longitude')
    geometry=feature.get('geometry');point=None;basis='provider_lat_lon_fields' if lat is not None else 'unknown'
    if geometry is not None:
        if not isinstance(geometry,dict) or 'x' not in geometry or 'y' not in geometry:raise ConnectorError('Invalid PortWatch point geometry')
        x=_number(geometry['x'],'geometry longitude',-180,180);y=_number(geometry['y'],'geometry latitude',-90,90)
        if x is None or y is None:raise ConnectorError('PortWatch geometry coordinates cannot be null')
        if lat is not None and (abs(lon-x)>1e-5 or abs(lat-y)>1e-5):raise ConnectorError('PortWatch geometry and coordinate attributes disagree')
        lon,lat=x,y;point={'type':'Point','coordinates':[x,y]};basis='provider_geometry_outSR4326'
    if bounds is not None and (lon is None or not bounds[0]<=lon<=bounds[2] or not bounds[1]<=lat<=bounds[3]):raise ConnectorError('PortWatch returned a reference outside the requested bbox')
    return {'geometry':point,'latitude':lat,'longitude':lon,'coordinate_source':basis}


def fetch(params,credentials=None):
    if not isinstance(params,dict) or credentials is not None and (not isinstance(credentials,dict) or credentials):
        raise ConnectorError('Public PortWatch modes use object parameters and no API credentials')
    mode,reference,choke,selected,metrics,fields,query,include_count=_query(params)
    url=BASE+SERVICES[mode]+'/FeatureServer/0/query'
    raw_text=_request(url,query,text=True,retry_429=False);raw=_json(raw_text)
    features=raw.get('features');schema=raw.get('fields')
    if not isinstance(features,list) or len(features)>query['resultRecordCount'] or not isinstance(schema,list) or len(schema)>100:
        raise ConnectorError('PortWatch response does not contain a bounded feature page/schema')
    if any(not isinstance(item,dict) or not isinstance(item.get('name'),str) for item in schema):raise ConnectorError('Invalid PortWatch field definitions')
    field_types={item['name']:item.get('type') for item in schema}
    if len(field_types)!=len(schema) or set(fields)-set(field_types) or field_types.get('ObjectId')!='esriFieldTypeOID':raise ConnectorError('PortWatch response is missing the selected fields/ObjectId contract')
    if not reference and field_types.get('date')!='esriFieldTypeDateOnly':raise ConnectorError('PortWatch daily date must retain its date-only contract')
    numeric={'lat','lon',*COUNTS,'share_country_maritime_import','share_country_maritime_export',*(metrics or [])}
    number_types={'esriFieldTypeSmallInteger','esriFieldTypeInteger','esriFieldTypeBigInteger','esriFieldTypeSingle','esriFieldTypeDouble'}
    if any(field_types[field] not in number_types if field in numeric else field_types[field]!='esriFieldTypeString' for field in fields if field not in {'ObjectId','date'}):
        raise ConnectorError('PortWatch field types changed from the declared numeric/text contract')
    if reference:
        spatial=raw.get('spatialReference',{})
        if raw.get('geometryType')!='esriGeometryPoint' or not isinstance(spatial,dict) or spatial.get('latestWkid',spatial.get('wkid'))!=4326:
            raise ConnectorError('PortWatch reference geometry must be a declared WGS84 point response')
    rows=[];seen=set();daily_seen=set();reference_seen=set();previous=None
    for feature in features:
        attributes=feature.get('attributes') if isinstance(feature,dict) else None
        if not isinstance(attributes,dict) or set(fields)-set(attributes):raise ConnectorError('PortWatch feature attributes do not match selected fields')
        oid=_integer(attributes['ObjectId'],'ObjectId',low=0,high=9223372036854775807)
        if oid in seen:raise ConnectorError('Duplicate PortWatch ObjectId within page')
        seen.add(oid)
        identifier=_ids([attributes['portid']],choke)[0]
        if selected is not None and identifier not in selected:raise ConnectorError('PortWatch returned an unrequested port/chokepoint ID')
        row={field:_text(attributes[field],field) for field in fields if field not in {'ObjectId','date',*(metrics or []),*COUNTS,'lat','lon','share_country_maritime_import','share_country_maritime_export'}}
        row.update(object_id=oid,portid=attributes['portid'],record_type='port_reference' if mode=='ports' else 'chokepoint_reference' if reference else mode,
                   identifier_namespace=re.match(r'[a-z]+',identifier).group(),event_time=None,event_time_precision=None)
        if reference:
            if identifier in reference_seen:raise ConnectorError('Duplicate PortWatch reference identity within page')
            reference_seen.add(identifier)
            if mode=='ports' and 'iso3' in params and attributes.get('ISO3')!=params['iso3']:raise ConnectorError('PortWatch returned an unrequested country')
            for field in COUNTS:row[field]=_number(attributes[field],field,0)
            for field in ('share_country_maritime_import','share_country_maritime_export'):row[field]=_number(attributes[field],field,0)
            row.update(lat=_number(attributes['lat'],'latitude',-90,90),lon=_number(attributes['lon'],'longitude',-180,180),
                **_geometry(feature,attributes,params.get('bbox')),metric_units={field:'provider_reference_annual_average_vessels' for field in COUNTS},
                reference_scope='Current reference metadata; annual averages and trade shares are not current daily vessel counts. Share scale is retained without conversion.')
        else:
            day=_day(attributes['date'],'provider date')
            if not params['start']<=day<=params['end'] or (identifier,day) in daily_seen:raise ConnectorError('PortWatch daily dates are duplicated or outside the selected range')
            daily_seen.add((identifier,day));row.update(date=day,event_time=day,event_time_precision='date',event_time_label=day,geometry=None)
            units={}
            for metric in metrics:
                value=_number(attributes[metric],metric,0)
                if value is not None and value!=int(value):raise ConnectorError('Daily PortWatch metrics must retain their integer source contract')
                row[metric]=int(value) if value is not None else None
                units[metric]=('transit_calls_per_UTC_day' if choke else 'port_calls_per_UTC_day') if metric.startswith(('n_','portcalls')) else 'estimated_metric_tonnes'
            row['metric_units']=units
            row['capacity_method' if choke else 'trade_estimate_basis']=(CAPACITY_METHOD if choke
                else 'AIS-modelled port payload change times deadweight tonnage; not a measured customs manifest')
        ordering=(oid,) if reference else (day,oid)
        if previous is not None and ordering<=previous:raise ConnectorError('PortWatch page does not follow its requested deterministic ordering')
        previous=ordering
        rows.append(row)
    flag=raw.get('exceededTransferLimit')
    if flag is not None and type(flag) is not bool:raise ConnectorError('Invalid PortWatch transfer-limit flag')
    more=flag if flag is not None else len(rows)==query['resultRecordCount']
    count_text=None;total=None
    if include_count:
        count_query={key:value for key,value in query.items() if key in {'where','geometry','geometryType','inSR','spatialRel','f'}}
        count_query['returnCountOnly']='true';count_text=_request(url,count_query,text=True,retry_429=False);count=_json(count_text)
        total=_integer(count.get('count'),'total count',0,1000000000)
    stamp=datetime.now(timezone.utc).isoformat()
    for row in rows:row.update(source_id='imf_portwatch',mode=mode,retrieved_at=stamp,known_from=stamp,available_at=None)
    return {'source_id':'imf_portwatch','fetched_at':stamp,'records':rows,
        'raw':{'schema':'quantlab2.portwatch-response.v1','response_json':raw_text,'count_json':count_text},
        'request':{'url':url,'params':query,'method':'GET'},
        'warnings':['Global port/chokepoint coverage describes aggregate observations, not public raw AIS vessel tracks or verified cargo manifests.',
            'Daily dates are UTC day labels, not precise trade/transit/publication instants. Current revised values do not establish historical publication.',
            'Reference metadata and activity pages can change between requests. ObjectId is a page identity, not a permanent maritime identifier; use provider portid.',
            'Null metrics remain null; zero is retained only when reported. Missing days/locations are not filled.',
            'Source: UN Global Platform; IMF PortWatch (portwatch.imf.org). IMF terms apply.'],
        'provenance':{'mode':mode,'provider_origin_verified':True,'schema_validated':True,'validated_empty_response':not rows,
            **({'capacity_method':CAPACITY_METHOD} if mode=='chokepoint_activity' else {}),
            'publication_clock':'unknown; known_from records local retrieval','complete_archive':False,
            'pagination':{'limit':query['resultRecordCount'],'offset':query['resultOffset'],'returned':len(rows),'has_more':more,
                'next_offset':query['resultOffset']+len(rows) if more and rows else None,'total_reported':total,
                'has_more_basis':'provider_exceededTransferLimit' if flag is not None else 'full_page_heuristic',
                'count_scope':'Separate current count query; not an atomic inventory snapshot' if include_count else 'not_requested'},
            'module_hashes':{'portwatch_global.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
