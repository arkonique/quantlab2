"""Official US work-zone feeds and selected state roadway cameras/events.

Registry membership is never interpreted as complete traffic or camera coverage.
"""
from datetime import datetime, timezone
import base64
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from urllib import error, request

from .resources import bundle_root
from .connectors import ConnectorError, _request, _scrub
from .free_geospatial_data import _bbox, _bytes_request, _instant, _numeric, _receipt, _redact

REGISTRY_PATH=bundle_root()/'data'/'us_traffic_registry.json'
STATE_REGISTRY_PATH=REGISTRY_PATH.with_name('us_state_511_registry.json')
STATE_PROVIDERS={row['source_id']:row for row in json.loads(STATE_REGISTRY_PATH.read_text(encoding='utf-8'))['providers']}
SOURCE_IDS=frozenset(('us_wzdx','caltrans','iowa_511','wsdot','wisconsin_511','new_york_511','oregon_tripcheck','austin_traffic','colorado_traffic','penndot_traffic','minnesota_511'))|frozenset(STATE_PROVIDERS)
REGISTRY_URL='https://data.transportation.gov/resource/69qe-yiui.json'
ARCGIS={
    'iowa_511':{'cameras':'https://services.arcgis.com/8lRhdTsQyJpO52F1/arcgis/rest/services/Traffic_Cameras_View/FeatureServer/0',
                'events':'https://services.arcgis.com/8lRhdTsQyJpO52F1/arcgis/rest/services/CARS511_Iowa_View/FeatureServer/0'},
    'wsdot':{'cameras':'https://data.wsdot.wa.gov/arcgis/rest/services/TravelInformation/TravelInfoCamerasWeather/FeatureServer/0'},
    'oregon_tripcheck':{'cameras':'https://services.arcgis.com/uUvqNMGPm7axC2dD/ArcGIS/rest/services/TripCheck_Cameras/FeatureServer/0'},
}
COLORADO_BASE='https://api-511x-co.carsprogram.org'
COLORADO_CLASSES=('roadReports','roadClosures','roadWork','winterDriving','chainLaws','restrictions')
CARS_PUBLIC={'colorado_traffic':{'base':COLORADO_BASE,'classifications':COLORADO_CLASSES,'default_classification':'roadReports'},
             'new_york_511':{'base':'https://api-511x-nysdot.carsprogram.org','classifications':('incidents','closures','winterDriving','construction','wazeReports'),'default_classification':'incidents'}}
PENNDOT_ENDPOINTS={'events':'https://eventsdata.dot.pa.gov/liveEvents','planned_events':'https://eventsdata.dot.pa.gov/plannedEvents'}
BASIC_SOURCES=frozenset(('penndot_traffic','minnesota_511'))
MAX_BYTES=8*1024*1024
AUSTIN_URL='https://data.austintexas.gov/api/views/d9mm-cjw9/files/082ef286-f5cc-4d9f-989a-7863539819da?filename=wzdx_atx.geojson'


class _AustinRedirect(request.HTTPRedirectHandler):
    max_redirections=1
    max_repeats=0

    def redirect_request(self,req,fp,code,msg,headers,newurl):
        parsed=urlsplit(newurl)
        if (req.full_url!=AUSTIN_URL or parsed.scheme!='https' or parsed.port not in (None,443) or parsed.username or parsed.password
                or parsed.hostname!='sa-core-blob-storage-us-east-1-fedramp-prod.s3-fips.us-east-1.amazonaws.com'
                or not re.fullmatch(r'/files/_[0-9a-f-]{36}/blob',parsed.path) or parsed.fragment):
            raise ConnectorError('Austin public file redirect is outside its approved official storage origin')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def _austin_payload():
    from .connectors import _PublicHTTPSHandler
    opener=request.build_opener(request.ProxyHandler({}),_PublicHTTPSHandler(),_AustinRedirect())
    try:
        with opener.open(request.Request(AUSTIN_URL,headers={'User-Agent':'QuantLab2-public-data','Accept':'application/json','Accept-Encoding':'identity'}),timeout=20) as response:
            length=response.headers.get('Content-Length')
            if length is not None and (not length.isascii() or not length.isdigit() or int(length)>MAX_BYTES):raise ConnectorError('Austin public file exceeds its byte bound')
            payload=response.read(MAX_BYTES+1)
        if len(payload)>MAX_BYTES:raise ConnectorError('Austin public file exceeds its byte bound')
        return payload
    except error.HTTPError as exc:
        code=exc.code;exc.close();raise ConnectorError('Austin public file returned HTTP '+str(code)) from None
    except (error.URLError,OSError,TimeoutError):
        raise ConnectorError('Austin public file could not be reached') from None


def _registry():
    return json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))


def _integer(value,name,minimum=0,maximum=1000000):
    if type(value) is not int or not minimum<=value<=maximum:
        raise ConnectorError(name+' must be an integer within its documented bounds')
    return value


def _identifier(value,name='identity'):
    if type(value) is int and value>=0:value=str(value)
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}',value):
        raise ConnectorError('Invalid '+name)
    return value


def _record_identifier(value):
    if type(value) is int:value=str(value)
    if not isinstance(value,str) or not 1<=len(value)<=300 or any(ord(c)<32 for c in value):raise ConnectorError('Invalid provider record identity')
    return value


def _basic(credentials):
    if ':' in credentials['username']:raise ConnectorError('Invalid issued data-feed username')
    token=base64.b64encode((credentials['username']+':'+credentials['password']).encode('utf-8')).decode('ascii')
    return {**credentials,'derived_basic':token},{'Authorization':'Basic '+token,'Accept':'application/json'}


def _json(url,query=None,credentials=None,headers=None):
    if headers is not None:payload=_request(url,query,headers=headers,text=True,retry_429=False).encode('utf-8')
    else:payload=_austin_payload() if url==AUSTIN_URL else _bytes_request(url,query,maximum=MAX_BYTES)
    try:
        text=payload.decode('utf-8-sig');document=json.loads(text,parse_constant=_reject_constant)
    except (UnicodeError,ValueError,RecursionError):
        raise ConnectorError('Official roadway provider returned invalid JSON; raw observations were not inferred') from None
    # A few official feeds publish a JSON string containing their JSON document.
    wrapped=isinstance(document,str)
    if wrapped:
        try:document=json.loads(document,parse_constant=_reject_constant)
        except (ValueError,RecursionError):
            raise ConnectorError('Official roadway JSON wrapper contains an invalid document') from None
    redacted=False
    scrubbed=_redact(document,credentials or {})
    if scrubbed!=document:
        payload=json.dumps(scrubbed,ensure_ascii=False,allow_nan=False).encode('utf-8');redacted=True
    for secret in (credentials or {}).values():
        if secret and secret.encode('utf-8') in payload:
            payload=_scrub(text,credentials).encode('utf-8');redacted=True;break
    return document,{'provider_payload_base64':base64.b64encode(payload).decode('ascii'),
                     'provider_payload_media_type':'application/json','provider_payload_sha256':hashlib.sha256(payload).hexdigest(),
                     'raw_redacted':redacted,'json_string_wrapper':wrapped,'provider_payload_exact_bytes':headers is None and not redacted,
                     'transport_text_decoded_utf8':headers is not None}


def _reject_constant(value):
    raise ValueError('Nonfinite JSON constant')


def _clock(value):
    if value in (None,''):return None
    try:return _instant(value,'provider roadway clock')
    except ConnectorError:return None


def _unix(value,scale=1):
    if value is None:return None
    if type(value) is not int or not 0<=value<=253402300799*scale:raise ConnectorError('Provider clock does not match its documented Unix units')
    try:return datetime.fromtimestamp(value/scale,timezone.utc).isoformat()
    except (OSError,OverflowError,ValueError):raise ConnectorError('Invalid provider Unix clock') from None


def _geometry(geometry):
    if geometry is None:return None,[]
    if not isinstance(geometry,dict) or geometry.get('type') not in ('Point','MultiPoint','LineString','MultiLineString','Polygon','MultiPolygon'):
        raise ConnectorError('Unsupported roadway geometry')
    points=[]
    def walk(value,depth):
        if not isinstance(value,list) or not value or len(points)>100000:
            raise ConnectorError('Invalid or oversized roadway coordinates')
        if depth==0:
            if len(value) not in (2,3):raise ConnectorError('Roadway position must contain two or three coordinates')
            points.append([_numeric(value[0],'longitude',-180,180),_numeric(value[1],'latitude',-90,90)])
            if len(value)==3:_numeric(value[2],'elevation',-20000,100000)
        else:
            for child in value:walk(child,depth-1)
    depth={'Point':0,'MultiPoint':1,'LineString':1,'MultiLineString':2,'Polygon':2,'MultiPolygon':3}[geometry['type']]
    walk(geometry.get('coordinates'),depth)
    if geometry['type']=='LineString' and len(points)<2:raise ConnectorError('Roadway line needs at least two positions')
    coordinates=geometry['coordinates']
    if geometry['type']=='MultiLineString' and any(len(line)<2 for line in coordinates):raise ConnectorError('Each roadway line needs at least two positions')
    polygons=[coordinates] if geometry['type']=='Polygon' else coordinates if geometry['type']=='MultiPolygon' else []
    if any(len(ring)<4 or ring[0]!=ring[-1] for polygon in polygons for ring in polygon):raise ConnectorError('Roadway polygon rings need four positions and explicit closure')
    return geometry,points


def _inside(row,bbox):
    if bbox is None:return True
    _,points=_geometry(row.get('geometry'))
    if not points:return False
    return min(x[0] for x in points)<=bbox[2] and max(x[0] for x in points)>=bbox[0] and min(x[1] for x in points)<=bbox[3] and max(x[1] for x in points)>=bbox[1]


def _wzdx(document,feed):
    if not isinstance(document,dict) or document.get('type')!='FeatureCollection' or not isinstance(document.get('features'),list) or len(document['features'])>10000:
        raise ConnectorError('Work-zone feed does not match a bounded WZDx/CWZ FeatureCollection')
    rows=[]
    for feature in document['features']:
        if not isinstance(feature,dict) or feature.get('type')!='Feature' or not isinstance(feature.get('properties'),dict):
            raise ConnectorError('Invalid work-zone feature')
        props=feature['properties'];core=props.get('core_details')
        if not isinstance(core,dict):raise ConnectorError('Work-zone core_details are missing')
        identifier=next((value for value in (feature.get('id'),props.get('road_event_id'),props.get('id')) if value is not None),None)
        identifier=_record_identifier(identifier)
        geometry,_=_geometry(feature.get('geometry'))
        rows.append({'record_type':'us_work_zone','event_id':identifier,'feed_id':feed['feed_id'],'states':feed['states'],
                     'event_time':_clock(props.get('start_date')),'end_time':_clock(props.get('end_date')),
                     'provider_updated_at':_clock(core.get('update_date')),'provider_start_date':props.get('start_date'),
                     'provider_end_date':props.get('end_date'),'event_type':core.get('event_type'),
                     'road_names':core.get('road_names'),'direction':core.get('direction'),'description':core.get('description'),
                     'vehicle_impact':props.get('vehicle_impact'),'geometry':geometry,'provider_properties':props,
                     'feature_sha256':hashlib.sha256(json.dumps(feature,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()})
    counts={}
    for row in rows:counts[row['event_id']]=counts.get(row['event_id'],0)+1
    for row in rows:row['provider_event_id_repeated']=counts[row['event_id']]>1
    return rows


def _image_url(source,url,district=None):
    if not isinstance(url,str) or len(url)>2000:return None
    try:
        parsed=urlsplit(url);path=unquote(parsed.path)
        if parsed.scheme!='https' or parsed.port not in (None,443) or parsed.username or parsed.password or parsed.query or parsed.fragment or '..' in path.split('/'):
            return None
        if source=='caltrans':
            approved=parsed.hostname=='cwwp2.dot.ca.gov' and bool(re.fullmatch(r'/data/d'+str(district)+r'/cctv/image/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.jpg',path))
        elif source=='iowa_511':
            approved=parsed.hostname=='atmsqf.iowadot.gov' and path.startswith('/SNAPSHOTS/PUBLIC/') and bool(re.fullmatch(r'[A-Za-z0-9_./ -]+\.(?:jpg|jpeg|png)',path))
        elif source=='wsdot':
            approved=parsed.hostname=='images.wsdot.wa.gov' and bool(re.fullmatch(r'/[A-Za-z0-9_./ -]+\.(?:jpg|jpeg|png)',path))
        elif source=='oregon_tripcheck':
            approved=parsed.hostname in ('tripcheck.com','www.tripcheck.com') and bool(re.fullmatch(r'/RoadCams/cams/[A-Za-z0-9_. -]+\.(?:jpg|jpeg|png)',path,re.I))
        elif source=='colorado_traffic':
            approved=parsed.hostname=='cocam.carsprogram.org' and bool(re.fullmatch(r'/(?:Snapshots|Cellular)/[A-Za-z0-9_.-]+\.(?:png|jpg|jpeg)',path,re.I))
        elif source=='new_york_511':
            approved=(parsed.hostname=='nyctmc.org' and bool(re.fullmatch(r'/api/cameras/[0-9a-f-]{36}/image',path,re.I))
                      or parsed.hostname=='public.carsprogram.org' and bool(re.fullmatch(r'/cameras/NYSDOT/[A-Za-z0-9_./ -]+\.(?:png|jpg|jpeg)',path,re.I)))
        elif source in STATE_PROVIDERS:
            approved=parsed.hostname in STATE_PROVIDERS[source]['image_hosts'] and bool(re.fullmatch(r'/map/Cctv/[A-Za-z0-9_-]+',path))
        else:
            approved=False
        return urlunsplit(('https',parsed.netloc,quote(path,safe='/._-'),'','')) if approved else None
    except ValueError:return None


def _camera(identifier,name,longitude,latitude,url,properties,source,district=None):
    if isinstance(longitude,str) and len(longitude)<=40 and re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?',longitude):longitude=float(longitude)
    if isinstance(latitude,str) and len(latitude)<=40 and re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?',latitude):latitude=float(latitude)
    try:lon,lat=_numeric(longitude,'camera longitude',-180,180),_numeric(latitude,'camera latitude',-90,90)
    except ConnectorError:lon=lat=None
    return {'record_type':'us_roadway_camera','camera_id':_identifier(identifier,'camera identity'),'name':name,
            'longitude':lon,'latitude':lat,'geometry':{'type':'Point','coordinates':[lon,lat]} if lon is not None else None,
            'coordinate_status':'provider_coordinates_validated' if lon is not None else 'provider_coordinates_invalid_or_missing',
            'image_url':url,'supported_image_url':_image_url(source,url,district),'capture_time':None,
            'provider_properties':properties,'event_time':None}


def _cameras(source,document,district=None):
    rows=[]
    if source=='caltrans':
        values=document.get('data') if isinstance(document,dict) else None
        if not isinstance(values,list) or len(values)>10000:raise ConnectorError('Invalid Caltrans camera document')
        for value in values:
            camera=value.get('cctv') if isinstance(value,dict) else None
            if not isinstance(camera,dict):raise ConnectorError('Invalid Caltrans camera record')
            location=camera.get('location') or {};images=camera.get('imageData') or {}
            if not isinstance(location,dict) or not isinstance(images,dict):raise ConnectorError('Invalid Caltrans location/image metadata')
            image=images.get('static') or {}
            if not isinstance(image,dict):raise ConnectorError('Invalid Caltrans static image metadata')
            row=_camera('d'+str(district)+':'+_identifier(camera.get('index')),location.get('locationName'),location.get('longitude'),location.get('latitude'),image.get('currentImageURL'),camera,source,district)
            row['in_service']=camera.get('inService')=='true';row['identity_scope']='current provider district/index; not a permanent camera master'
            rows.append(row)
    elif source in CARS_PUBLIC:
        values=document.get('features') if isinstance(document,dict) else None
        if not isinstance(values,list) or len(values)>10000:raise ConnectorError('Invalid public CARS camera-feature response')
        for feature in values:
            if not isinstance(feature,dict):raise ConnectorError('Invalid public CARS camera feature')
            props=feature.get('properties',{});geometry=feature.get('geometry',{})
            if not isinstance(props,dict) or not isinstance(geometry,dict) or geometry.get('type')!='Point' or not isinstance(props.get('views'),list) or len(props['views'])>64:raise ConnectorError('Invalid public CARS camera/views')
            position=geometry.get('coordinates',[])
            if len(position)!=2:raise ConnectorError('Invalid Colorado camera position')
            views=[]
            for view in props['views']:
                if not isinstance(view,dict):raise ConnectorError('Invalid Colorado camera view')
                image=view.get('videoPreviewUrl') or (view.get('url') if view.get('type')=='STILL_IMAGE' else None);url=_image_url(source,image)
                identity={key:view.get(key) for key in ('name','type','url','videoPreviewUrl')}
                identifier=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
                views.append({'view_id':identifier,'identity_scope':'derived current-view content fingerprint, not provider permanent ID',
                              'image_url':image,'supported_image_url':url,'enabled':props.get('public') is True and view.get('broken') is not True,
                              'provider_image_updated_at':_unix(view.get('imageTimestamp'),1000),'description':view.get('name')})
            usable=[view for view in views if view['enabled'] and view['supported_image_url']];chosen=usable[0] if len(usable)==1 else None
            row=_camera(props.get('id'),props.get('name'),position[0],position[1],chosen['image_url'] if chosen else None,props,source)
            row.update(views=views,selected_view_id=chosen['view_id'] if chosen else None,in_service=bool(usable),provider_metadata_updated_at=_unix(props.get('lastUpdated'),1000));rows.append(row)
    elif source in ARCGIS:
        values=document.get('features') if isinstance(document,dict) else None
        if not isinstance(values,list) or len(values)>1000:raise ConnectorError('Invalid bounded camera feature response')
        for feature in values:
            if not isinstance(feature,dict):raise ConnectorError('Invalid camera feature')
            props=feature.get('attributes',{});geometry=feature.get('geometry') or {}
            if not isinstance(props,dict) or not isinstance(geometry,dict):raise ConnectorError('Invalid camera attributes/geometry')
            fields={'iowa_511':('FID','Desc_','ImageURL'),'wsdot':('OBJECTID','CameraTitle','ImageURL'),
                    'oregon_tripcheck':('ObjectId','attributes_title','attributes_filename')}[source]
            row=_camera(props.get(fields[0]),props.get(fields[1]),geometry.get('x'),geometry.get('y'),props.get(fields[2]),props,source)
            if source=='iowa_511':row.update(provider_device_id=props.get('device_id'),identity_scope='official ArcGIS FID; underlying device_id may have multiple records/views')
            rows.append(row)
    elif source in STATE_PROVIDERS:
        if not isinstance(document,list) or len(document)>10000:raise ConnectorError('Invalid state511 v2 camera array')
        for props in document:
            if not isinstance(props,dict) or not isinstance(props.get('Views'),list) or len(props['Views'])>64:raise ConnectorError('Invalid state511 v2 camera/views')
            views=[]
            for view in props['Views']:
                if not isinstance(view,dict):raise ConnectorError('Invalid state511 view')
                identifier=_identifier(view.get('Id'),'view_id');url=_image_url(source,view.get('Url'))
                if url and urlsplit(url).path.rsplit('/',1)[1]!=identifier:raise ConnectorError('State511 image URL and view identity disagree')
                views.append({'view_id':identifier,'image_url':view.get('Url'),'supported_image_url':url,'enabled':view.get('Status')=='Enabled','description':view.get('Description')})
            if len({view['view_id'] for view in views})!=len(views):raise ConnectorError('State511 view identities are duplicated')
            usable=[view for view in views if view['enabled'] and view['supported_image_url']]
            selected=usable[0] if len(usable)==1 else None
            row=_camera(props.get('Id'),props.get('Location'),props.get('Longitude'),props.get('Latitude'),selected['image_url'] if selected else None,props,source)
            row.update(views=views,selected_view_id=selected['view_id'] if selected else None,in_service=bool(usable));rows.append(row)
    else:raise ConnectorError('Unsupported current roadway camera schema')
    if len({row['camera_id'] for row in rows})!=len(rows):raise ConnectorError('Camera identities are duplicated')
    return rows


def _events(source,document):
    values=document.get('features') if source=='iowa_511' and isinstance(document,dict) else document
    if not isinstance(values,list) or len(values)>10000:raise ConnectorError('Invalid roadway event array')
    rows=[]
    for item in values:
        if not isinstance(item,dict):raise ConnectorError('Invalid roadway event record')
        props=item.get('attributes',{}) if source=='iowa_511' else item
        if not isinstance(props,dict):raise ConnectorError('Invalid roadway event')
        identifier=_identifier(props.get('ID'),'roadway event identity')
        coordinates=item.get('geometry') if source=='iowa_511' else {'x':props.get('Longitude'),'y':props.get('Latitude')}
        if coordinates is None:coordinates={}
        if not isinstance(coordinates,dict):raise ConnectorError('Invalid roadway event location')
        geometry=None
        if coordinates.get('x') is not None and coordinates.get('y') is not None:
            geometry,_=_geometry({'type':'Point','coordinates':[coordinates['x'],coordinates['y']]})
        row={'record_type':'us_roadway_event','event_id':identifier,'provider_object_id':props.get('OBJECTID'),'event_time':None,'geometry':geometry,
                     'road_name':props.get('Route',props.get('RoadwayName')),'description':props.get('headline',props.get('Description')),
                     'provider_properties':props,'clock_scope':'provider local/date strings retained without inventing UTC/publication'}
        if source in STATE_PROVIDERS:
            for field,target in [('StartDate','event_time'),('PlannedEndDate','end_time'),('Reported','provider_reported_at'),('LastUpdated','provider_updated_at')]:
                row[target]=_unix(props.get(field))
            row['clock_scope']='documented provider Unix seconds; reported/update clocks are not verified first-publication times'
        rows.append(row)
    counts={}
    for row in rows:counts[row['event_id']]=counts.get(row['event_id'],0)+1
    for row in rows:row['provider_event_id_repeated']=counts[row['event_id']]>1
    return rows


def coverage():
    registry=_registry();rows=[]
    for state,name in sorted(registry['states'].items()):
        feeds=[feed for feed in registry['feeds'] if state in feed['states']]
        state_providers=[row for row in STATE_PROVIDERS.values() if state in row['state_codes']]
        camera={'CA':'caltrans','IA':'iowa_511','WA':'wsdot','OR':'oregon_tripcheck','CO':'colorado_traffic','WI':'wisconsin_511','NY':'new_york_511'}.get(state)
        if camera is None:camera=next((row['source_id'] for row in state_providers if 'cameras' in row['endpoints']),None)
        rows.append({'record_type':'us_roadway_coverage','state':state,'state_name':name,'registry_snapshot_date':registry['snapshot_date'],
                     'work_zone_feeds':[{'feed_id':f['feed_id'],'organization':f['organization'],'requires_key':f['requires_key'],
                                        'adapter_endpoint_approved':bool(f['endpoint']),'scope':f['scope'],'live_validation':f.get('live_validation')} for f in feeds],
                     'camera_source_id':camera,'camera_credentials_required':camera in STATE_PROVIDERS if camera else None,
                     'registered_state_event_source_ids':[row['source_id'] for row in state_providers if 'events' in row['endpoints']],
                     'approved_current_feed_access_request':'https://511ny.org/help/24' if state=='NY' else None,
                     'regional_event_source_ids':['austin_traffic'] if state=='TX' else [],
                     'additional_agency_event_source_ids':['colorado_traffic'] if state=='CO' else ['new_york_511'] if state=='NY' else ['iowa_511'] if state=='IA' else ['penndot_traffic'] if state=='PA' else ['minnesota_511'] if state=='MN' else [],
                     'camera_coverage':'selected official agency network' if camera else 'no camera adapter implemented; availability not inferred',
                     'complete_traffic_or_camera_coverage':False,'event_time':None})
    return rows


def fetch(source_id,params=None,credentials=None):
    params={} if params is None else params;credentials={} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params,dict) or not isinstance(credentials,dict):raise ConnectorError('Invalid US roadway source or request')
    allowed_credentials={'username','password'} if source_id in BASIC_SOURCES else {'api_key'} if source_id in STATE_PROVIDERS else set()
    if set(credentials)-allowed_credentials or any(not isinstance(v,str) or len(v)>4096 or any(ord(c)<(32 if source_id in BASIC_SOURCES else 33) or ord(c)==127 or (ord(c)>126 and source_id not in BASIC_SOURCES) for c in v) for v in credentials.values()):
        raise ConnectorError('Invalid or incorrectly scoped roadway credentials')
    if allowed_credentials and any(not credentials.get(field) for field in allowed_credentials):raise ConnectorError('Configure this provider\'s own required credentials; another state credentials are not used')
    if set(params)-{'mode','limit','offset','bbox','feed_id','district','camera_id','view_id','status','event_classification','event_classifications','route_designator'}:raise ConnectorError('Unsupported US roadway parameters')
    default_events=source_id in ('us_wzdx','austin_traffic') or source_id in BASIC_SOURCES or source_id in STATE_PROVIDERS and 'cameras' not in STATE_PROVIDERS[source_id]['endpoints']
    mode=params.get('mode','events' if default_events else 'cameras')
    limit=_integer(params.get('limit',100),'limit',1,1000);offset=_integer(params.get('offset',0),'offset')
    bbox=_bbox(params['bbox']) if 'bbox' in params else None
    district=_integer(params.get('district',3),'district',1,12) if source_id=='caltrans' else None
    camera_id=_identifier(params.get('camera_id'),'camera_id') if mode=='camera_image' else None
    query={};info={};rows=[]
    if source_id=='us_wzdx':
        if mode=='coverage':url=REGISTRY_URL;raw={'approved_registry_snapshot':_registry()};rows=coverage()
        elif mode=='registry':
            url=REGISTRY_URL;query={'$limit':1000};document,raw=_json(url,query)
            if not isinstance(document,list) or len(document)>1000:raise ConnectorError('Invalid USDOT registry response')
            rows=[{'record_type':'us_work_zone_registry','provider_metadata':row,'event_time':None} for row in document]
        elif mode=='events':
            feed=next((f for f in _registry()['feeds'] if f['feed_id']==params.get('feed_id','idot')),None)
            if feed is None or not feed['endpoint'] or feed['requires_key']:raise ConnectorError('Choose an approved no-key registry feed; this feed needs separate provider setup or transport review')
            url=feed['endpoint'];document,raw=_json(url);rows=_wzdx(document,feed)
            info={'feed_id':feed['feed_id'],'agency_scope':feed['scope'],'feed_metadata':document.get('road_event_feed_info',document.get('feed_info'))}
        else:raise ConnectorError('US work-zone modes are events, registry and coverage')
    elif source_id=='caltrans':
        if mode not in ('cameras','camera_image'):raise ConnectorError('Caltrans modes are cameras and camera_image')
        url='https://cwwp2.dot.ca.gov/data/d'+str(district)+'/cctv/cctvStatusD'+str(district).zfill(2)+'.json'
        document,raw=_json(url);rows=_cameras(source_id,document,district)
    elif source_id in ARCGIS:
        category='cameras' if mode=='camera_image' else mode
        if category not in ARCGIS[source_id]:raise ConnectorError('Unsupported state ArcGIS roadway mode')
        url=ARCGIS[source_id][category]+'/query'
        field='FID' if source_id=='iowa_511' else 'ObjectId' if source_id=='oregon_tripcheck' else 'OBJECTID'
        if camera_id is not None and not re.fullmatch(r'[0-9]{1,18}',camera_id):raise ConnectorError('This provider camera_id must be numeric')
        query={'f':'json','where':field+'='+camera_id if camera_id else '1=1','outFields':'*','outSR':4326,'resultRecordCount':1 if camera_id else limit,'resultOffset':offset}
        if bbox:query.update(geometry=','.join(str(value) for value in bbox),geometryType='esriGeometryEnvelope',inSR=4326,spatialRel='esriSpatialRelIntersects')
        query['orderByFields']='FID' if source_id=='iowa_511' and category=='cameras' else 'ObjectId' if source_id=='oregon_tripcheck' else 'OBJECTID'
        document,raw=_json(url,query)
        if not isinstance(document,dict) or document.get('error'):raise ConnectorError('Official ArcGIS roadway query failed')
        info={'provider_page_has_more':document.get('exceededTransferLimit') is True,'offset':offset,'next_offset':offset+limit if document.get('exceededTransferLimit') is True else None}
        rows=_cameras(source_id,document) if category=='cameras' else _events(source_id,document)
    elif source_id in CARS_PUBLIC:
        category='cameras' if mode=='camera_image' else mode
        if category not in ('cameras','events'):raise ConnectorError('Colorado modes are cameras, camera_image and events')
        url=CARS_PUBLIC[source_id]['base']+'/'+category+'/map-features'
        if category=='events':
            classification=params.get('event_classification',CARS_PUBLIC[source_id]['default_classification'])
            if classification not in CARS_PUBLIC[source_id]['classifications']:raise ConnectorError('Choose a documented provider event classification')
            query={'eventClassifications':classification}
        document,raw=_json(url,query)
        if category=='cameras':rows=_cameras(source_id,document)
        else:
            values=document.get('features') if isinstance(document,dict) else None
            if not isinstance(values,list) or len(values)>10000:raise ConnectorError('Invalid Colorado event-feature response')
            for feature in values:
                if not isinstance(feature,dict) or not isinstance(feature.get('properties'),dict):raise ConnectorError('Invalid Colorado event feature')
                props=feature['properties'];geometry,_=_geometry(feature.get('geometry'));start=props.get('startTime')
                rows.append({'record_type':'us_roadway_event','event_id':_record_identifier(props.get('id')),'description':props.get('title'),
                             'event_time':_unix(start.get('time'),1000) if isinstance(start,dict) else None,
                             'provider_updated_at':_unix(props.get('updated'),1000),'geometry':geometry,'provider_properties':props,
                             'event_classification':classification,'clock_scope':'provider Unix milliseconds; not verified publication'})
        info={'provider_returned_subset_only':True,'provider_total_and_paging_not_documented':True}
    elif source_id=='austin_traffic':
        if mode!='events':raise ConnectorError('Austin regional incidents support events mode only')
        status=params.get('status','ACTIVE')
        if status not in ('ACTIVE','ARCHIVED','ALL'):raise ConnectorError('Austin status must be ACTIVE, ARCHIVED or ALL')
        url='https://data.austintexas.gov/resource/dx9v-zd7x.json'
        query={'$limit':limit,'$offset':offset,'$order':'published_date DESC,traffic_report_id'}
        clauses=[] if status=='ALL' else ["traffic_report_status='"+status+"'"]
        if bbox:clauses.append('within_box(location,'+','.join(str(x) for x in (bbox[3],bbox[0],bbox[1],bbox[2]))+')')
        if clauses:query['$where']=' AND '.join(clauses)
        document,raw=_json(url,query)
        if not isinstance(document,list) or len(document)>1000:raise ConnectorError('Invalid Austin incident array')
        for props in document:
            if not isinstance(props,dict):raise ConnectorError('Invalid Austin incident record')
            if status!='ALL' and props.get('traffic_report_status')!=status:continue
            geometry=None
            try:
                lon=_numeric(float(props.get('longitude')),'incident longitude',-180,180);lat=_numeric(float(props.get('latitude')),'incident latitude',-90,90)
                geometry={'type':'Point','coordinates':[lon,lat]}
            except (TypeError,ValueError,ConnectorError):pass
            rows.append({'record_type':'us_regional_roadway_incident','event_id':_identifier(props.get('traffic_report_id')),
                         'event_time':_clock(props.get('published_date')),'provider_published_date':props.get('published_date'),
                         'status':props.get('traffic_report_status'),'description':props.get('issue_reported'),'geometry':geometry,
                         'provider_properties':props,'geographic_scope':'City of Austin regional reports; not statewide Texas'})
        info={'provider_page_may_have_more':len(document)==limit,'offset':offset,'status_selection':status}
    elif source_id=='penndot_traffic':
        if mode not in PENNDOT_ENDPOINTS:raise ConnectorError('PennDOT supports events and planned_events; video requires separate licensed access')
        credentials,headers=_basic(credentials);url=PENNDOT_ENDPOINTS[mode]
        document,raw=_json(url,credentials=credentials,headers=headers)
        values=document.get('Values') if isinstance(document,dict) else None
        if not isinstance(values,list) or len(values)>10000:raise ConnectorError('PennDOT response does not match its documented Values event array')
        for props in values:
            if not isinstance(props,dict):raise ConnectorError('Invalid PennDOT event record')
            positions={}
            for key in ('FromLocLatLong','ToLocLatLong','IncidentLocLatLong'):
                value=props.get(key)
                if not isinstance(value,str) or not value:continue
                parts=value.split(',')
                if len(parts)!=2:continue
                try:positions[key]=[_numeric(float(parts[1]),'longitude',-180,180),_numeric(float(parts[0]),'latitude',-90,90)]
                except (ValueError,ConnectorError):pass
            geometry=None
            if 'IncidentLocLatLong' in positions:geometry={'type':'Point','coordinates':positions['IncidentLocLatLong']}
            elif 'FromLocLatLong' in positions and 'ToLocLatLong' in positions:geometry={'type':'LineString','coordinates':[positions['FromLocLatLong'],positions['ToLocLatLong']]}
            elif 'FromLocLatLong' in positions:geometry={'type':'Point','coordinates':positions['FromLocLatLong']}
            rows.append({'record_type':'us_roadway_event','event_id':_identifier(props.get('EventID')),'event_time':None,'geometry':geometry,
                         'road_name':props.get('Facility'),'description':props.get('Description'),'provider_properties':props,
                         'clock_scope':'timezone-unspecified provider date/time strings retained; no UTC/publication inferred',
                         'geometry_scope':'provider incident/start/end coordinates; not a reconstructed road alignment'})
        info={'access_contract':'Free approved RCRS events account over HTTPS Basic; cameras excluded','provider_payload_transport':'bounded UTF-8 text; original encoding/BOM not claimed',
              'cleared_events_may_remain_minutes':30,'provider_limits_not_published':True}
    elif source_id=='minnesota_511':
        if mode!='events':raise ConnectorError('Minnesota documented JSON adapter supports events only; no camera contract is inferred')
        query={'limit':limit,'offset':offset}
        classifications=params.get('event_classifications');route=params.get('route_designator')
        if classifications is not None:
            if not isinstance(classifications,str) or len(classifications)>200 or not re.fullmatch(r'[A-Za-z0-9_-]+(?:,[A-Za-z0-9_-]+)*',classifications):raise ConnectorError('Invalid documented CARS event-classification filter')
            query['eventClassifications']=classifications
        if route is not None:
            if not isinstance(route,str) or not 1<=len(route)<=100 or any(ord(c)<32 for c in route):raise ConnectorError('Invalid documented CARS route-designator filter')
            query['routeDesignator']=route
        url='https://mn.carsprogram.org/carsapi_v1/api/events';credentials,headers=_basic(credentials)
        document,raw=_json(url,query,credentials,headers)
        if not isinstance(document,list) or len(document)>1000:raise ConnectorError('Minnesota response does not match a bounded CARSEvent array')
        for props in document:
            if not isinstance(props,dict):raise ConnectorError('Invalid Minnesota CARSEvent')
            geometry,_=_geometry(props.get('geometry'));texts=props.get('full-report-texts',[])
            description=next((value.get('description') for value in texts if isinstance(value,dict)),None) if isinstance(texts,list) else None
            rows.append({'record_type':'us_roadway_event','event_id':_record_identifier(props.get('event-id')),'event_time':None,
                         'geometry':geometry,'description':description,'provider_update_clock':props.get('update-time'),
                         'provider_properties':props,'clock_scope':'ZonedDateTime units are unspecified by published API; no seconds/milliseconds/UTC availability guessed'})
        info={'server_paging_applied':True,'requested_limit':limit,'offset':offset,'page_completion_unknown':True,
              'scope_note':'Published paging response headers are not retained by this text transport; row count is not proof of final page'}
    elif source_id in STATE_PROVIDERS:
        category='cameras' if mode=='camera_image' else mode
        if category not in STATE_PROVIDERS[source_id]['endpoints']:raise ConnectorError('This state provider does not document that mode')
        url=STATE_PROVIDERS[source_id]['endpoints'][category]
        query={'key':credentials['api_key'],'format':'json'};document,raw=_json(url,query,credentials)
        rows=_events(source_id,document) if category=='events' else _cameras(source_id,document)
    else:raise ConnectorError('Unsupported current roadway data contract')
    rows=[row for row in rows if _inside(row,bbox)]
    warnings=['Selected official agency feeds are not complete US traffic, speed or camera coverage. Work-zone activity is not traffic volume.',
              'Provider planned/event/update clocks are retained separately. Capture/publication time is unknown; camera coordinates are not image georeferencing.',
              'Observe source terms, low-volume limits and retention rules. No private CCTV, authentication workaround or historic image archive is provided.']
    count=len(rows)
    if mode=='camera_image':
        selected=next((row for row in rows if row['camera_id']==camera_id),None)
        if selected is not None and 'view_id' in params and 'views' in selected:
            view_id=_identifier(params['view_id'],'view_id')
            view=next((view for view in selected['views'] if view['view_id']==view_id and view['enabled'] and view['supported_image_url']),None)
            selected={**selected,'image_url':view['image_url'],'supported_image_url':view['supported_image_url'],'selected_view_id':view_id} if view else None
        if selected is None or selected.get('in_service') is False or not selected['supported_image_url']:raise ConnectorError('Select a current enabled camera with an approved public image URL')
        image=_bytes_request(selected['supported_image_url'],maximum=2*1024*1024,accept='image/jpeg,image/png')
        media='image/jpeg' if image[:3]==b'\xff\xd8\xff' and image[-2:]==b'\xff\xd9' else 'image/png' if image[:8]==b'\x89PNG\r\n\x1a\n' else None
        if media is None:raise ConnectorError('Camera did not return a public JPEG/PNG still; no browser/login restriction was bypassed')
        rows=[{**selected,'record_type':'us_roadway_camera_image','image_sha256':hashlib.sha256(image).hexdigest(),'bytes':len(image),'media_type':media}]
        raw={'image_base64':base64.b64encode(image).decode('ascii'),'metadata_response':raw};info['metadata_api_url']=url;url=selected['supported_image_url']
    elif source_id not in ARCGIS and source_id not in ('austin_traffic','minnesota_511'):rows=rows[offset:offset+limit]
    stamp=datetime.now(timezone.utc).isoformat()
    result=_receipt(source_id,url,{'mode':mode,'selection':_scrub(params,credentials),'provider_query':_scrub(query,credentials)},rows,raw,stamp,
                    credentials=credentials,scope='bounded selected official US roadway feed',warnings=warnings)
    result['provenance'].update(info,matching_records_in_response=count,truncated=count>len(rows),module_hashes={
        'us_traffic_data.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'us_traffic_registry.json':hashlib.sha256(REGISTRY_PATH.read_bytes()).hexdigest(),
        'free_geospatial_data.py':hashlib.sha256(Path(__file__).with_name('free_geospatial_data.py').read_bytes()).hexdigest()})
    result['provenance']['module_hashes']['us_state_511_registry.json']=hashlib.sha256(STATE_REGISTRY_PATH.read_bytes()).hexdigest()
    if source_id=='us_wzdx' and mode=='coverage':
        result['request']['method']='LOCAL_REFERENCE'
        result['provenance'].update(provider_origin_verified=False,coverage_basis='bundled approved registry snapshot and explicitly implemented state adapters; not a fresh nationwide survey')
    return result
