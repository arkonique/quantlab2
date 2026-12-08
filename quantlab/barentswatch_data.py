"""Bounded Norwegian open AIS snapshots/history with memory-only OAuth tokens."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from urllib import error, parse, request

from .connectors import ConnectorError, _NoRedirect, _PublicHTTPSHandler, _request, _scrub


SOURCE_IDS = frozenset({"barentswatch_ais"})
TOKEN_URL = "https://id.barentswatch.no/connect/token"
LIVE = "https://live.ais.barentswatch.no/live"
HISTORIC = "https://historic.ais.barentswatch.no/open"
MAX_ROWS = 100000


def _now():
    return datetime.now(timezone.utc)


def _integer(value, label, low=1, high=10000):
    if type(value) is not int or not low <= value <= high:
        raise ConnectorError(f"{label} must be an integer from {low} to {high}")
    return value


def _number(value, label, low, high):
    try:
        valid = type(value) in {int, float} and math.isfinite(value) and low <= value <= high
    except OverflowError:
        valid = False
    if not valid:
        raise ConnectorError("Invalid BarentsWatch " + label)
    return value


def _mmsi(value):
    if type(value) is int and 0 < value <= 999999999:
        return f"{value:09d}"
    if isinstance(value, str) and re.fullmatch(r"[0-9]{9}", value) and int(value) > 0:
        return value
    raise ConnectorError("MMSI must be a nonzero nine-digit identifier or its integer representation")


def _time(value, label, *, optional=False):
    try:
        if not isinstance(value, str) or len(value) > 100:
            raise ValueError()
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.year < 1970:
            raise ValueError()
        return stamp.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        if optional:
            return None
        raise ConnectorError(label + " must be a timezone-qualified ISO timestamp") from None


def _bbox(value, max_area):
    if not isinstance(value, list) or len(value) != 4:
        raise ConnectorError("bbox must contain west, south, east, north")
    west, south, east, north = value
    for number, label, low, high in ((west,"west",-180,180),(east,"east",-180,180),(south,"south",-90,90),(north,"north",-90,90)):
        _number(number, label, low, high)
    if not west < east or not south < north or east - west > 5 or north - south > 5:
        raise ConnectorError("Use a small ordered bbox without crossing the antimeridian (at most5 degrees per side)")
    closest_equator = 0 if south <= 0 <= north else min(abs(south), abs(north))
    # Width at the latitude nearest the equator times meridional height is a conservative rectangle bound.
    area = 6371.0088**2 * math.radians(east-west) * math.radians(north-south) * math.cos(math.radians(closest_equator))
    if area > max_area:
        raise ConnectorError(f"bbox exceeds the {max_area:g} square-kilometre request bound")
    polygon = {"type":"Polygon","coordinates":[[[west,south],[east,south],[east,north],[west,north],[west,south]]]}
    return polygon, area


def _credentials(value):
    if not isinstance(value, dict) or set(value) != {"client_id", "client_secret"}:
        raise ConnectorError("Configure your own BarentsWatch AIS client_id and client_secret")
    for field, maximum in (("client_id",1024),("client_secret",4096)):
        item = value[field]
        if not isinstance(item,str) or not 3 <= len(item) <= maximum or not item.strip() or any(ord(c)<32 or ord(c)==127 for c in item):
            raise ConnectorError("Configure a valid BarentsWatch AIS " + field)
    return value


def _token(credentials):
    body = parse.urlencode({"grant_type":"client_credentials","scope":"ais",**credentials}).encode("ascii")
    opener = request.build_opener(request.ProxyHandler({}),_PublicHTTPSHandler(),_NoRedirect())
    req = request.Request(TOKEN_URL,data=body,headers={"Content-Type":"application/x-www-form-urlencoded",
        "Accept":"application/json","Accept-Encoding":"identity","User-Agent":"QuantLab2 research-client"})
    try:
        with opener.open(req,timeout=20) as response:
            content = response.read(65537)
        if len(content)>65536:
            raise ConnectorError("BarentsWatch token response exceeded its bound")
        document = json.loads(content)
    except error.HTTPError as exc:
        code=exc.code
        exc.close()
        raise ConnectorError(f"BarentsWatch authentication returned HTTP {code}; check the AIS client pair and scope") from None
    except (error.URLError,OSError,TimeoutError,UnicodeError,ValueError,RecursionError):
        raise ConnectorError("BarentsWatch authentication failed or returned an invalid response") from None
    token = document.get("access_token") if isinstance(document,dict) else None
    if (not isinstance(token,str) or not 3 <= len(token) <= 16384 or any(ord(c)<33 or ord(c)>126 for c in token)
            or not isinstance(document.get("token_type"),str) or document["token_type"].lower()!="bearer"
            or type(document.get("expires_in")) is not int or not 1 <= document["expires_in"] <= 86400):
        raise ConnectorError("BarentsWatch returned an invalid bearer-token response")
    return token


def _plan(params, now):
    mode=params.get("mode","latest")
    if not isinstance(mode,str) or mode not in {"latest","search","track_24h","tracks","area_mmsis","open_area"}:
        raise ConnectorError("Select a supported bounded BarentsWatch mode")
    allowed={"mode","limit","offset"}
    query,body,context={},None,{"mode":mode}
    if mode=="latest":
        allowed|={"bbox","mmsis","since"}
        if ("bbox" in params)==("mmsis" in params):
            raise ConnectorError("Latest AIS requires one small bbox or an explicit MMSI list")
        body={"modelType":"Full","modelFormat":"Json"}
        if "bbox" in params:
            body["geometry"],context["bbox_area_upper_bound_km2"]=_bbox(params["bbox"],2500)
        else:
            values=params["mmsis"]
            if not isinstance(values,list) or not 1<=len(values)<=100:
                raise ConnectorError("Select1..100 MMSIs")
            normalized=[_mmsi(value) for value in values]
            if len(set(normalized))!=len(normalized):
                raise ConnectorError("MMSIs must be distinct")
            body["mmsi"]=[int(value) for value in normalized]
            context["mmsis"]=normalized
        if "since" in params:
            since=_time(params["since"],"since")
            if not now-timedelta(hours=24)<=since<=now:
                raise ConnectorError("Latest since must be within the past24 hours")
            body["since"]=since.isoformat()
        url=LIVE+"/v1/latest/combined"
    elif mode=="search":
        allowed.add("query")
        value=params.get("query")
        if not isinstance(value,str) or not 1<=len(value)<=100 or not value.strip() or any(ord(c)<32 for c in value):
            raise ConnectorError("Vessel search query must contain1..100 characters")
        query={"q":value}
        url=HISTORIC+"/v2/historic/search"
    elif mode=="open_area":
        url=LIVE+"/v1/openaisarea"
    else:
        if mode=="area_mmsis":
            allowed|={"bbox","start","end"}
            polygon,context["bbox_area_upper_bound_km2"]=_bbox(params.get("bbox"),500)
        else:
            allowed.add("mmsi")
            context["mmsi"]=_mmsi(params.get("mmsi"))
        if mode=="track_24h":
            url=HISTORIC+"/v1/historic/trackslast24hours/"+str(int(context["mmsi"]))
            query={"modelFormat":"Json"}
        else:
            allowed|={"start","end"}
            start,end=_time(params.get("start"),"start"),_time(params.get("end"),"end")
            max_days=7 if mode=="area_mmsis" else 14
            if not now-timedelta(days=14)<=start<end<=now or end-start>timedelta(days=max_days):
                raise ConnectorError(f"Select an ordered interval within the past14 days, at most{max_days} days long")
            context.update(start=start.isoformat(),end=end.isoformat())
            if mode=="area_mmsis":
                url=HISTORIC+"/v1/historic/mmsiinarea"
                body={"polygon":polygon,"msgTimeFrom":start.isoformat(),"msgTimeTo":end.isoformat()}
            else:
                allowed.add("filter_satellite_positions")
                filtered=params.get("filter_satellite_positions",True)
                if type(filtered) is not bool:
                    raise ConnectorError("filter_satellite_positions must be boolean")
                url=HISTORIC+"/v1/historic/tracks/"+str(int(context["mmsi"]))+"/"+parse.quote(start.isoformat(),safe="")+"/"+parse.quote(end.isoformat(),safe="")
                query={"modelFormat":"Json","filterSatellitePositions":"true" if filtered else "false"}
    if set(params)-allowed:
        raise ConnectorError("Unsupported fields for this BarentsWatch mode")
    return mode,url,query,body,context


def _decode(raw):
    try:
        def pairs(items):
            result={}
            for key,value in items:
                if key in result:
                    raise ValueError()
                result[key]=value
            return result
        def nonfinite(_):
            raise ValueError()
        value=json.loads(raw,object_pairs_hook=pairs,parse_constant=nonfinite)
        json.dumps(value,allow_nan=False)
        return value
    except (TypeError,ValueError,UnicodeError,RecursionError):
        raise ConnectorError("BarentsWatch returned invalid, duplicate-field or non-finite JSON") from None


def _position(row,mode,context):
    if not isinstance(row,dict) or not row or len(row)>100:
        raise ConnectorError("BarentsWatch returned an invalid vessel record")
    mmsi=_mmsi(row.get("mmsi"))
    if "mmsi" in context and mmsi!=context["mmsi"] or "mmsis" in context and mmsi not in context["mmsis"]:
        raise ConnectorError("BarentsWatch returned an unrequested MMSI")
    reported=row.get("timeStamp") if mode=="search" else row.get("msgtime")
    event=_time(reported,"provider message time",optional=mode=="search")
    if event is not None and "start" in context and not _time(context["start"],"start")<=event<=_time(context["end"],"end"):
        raise ConnectorError("BarentsWatch track contains a message outside the requested interval")
    static=_time(row.get("msgtimeStatic"),"static message time",optional=True)
    lat,lon=row.get("latitude"),row.get("longitude")
    if lat is not None:
        lat=None if lat==91 and type(lat) in {int,float} else _number(lat,"latitude",-90,90)
    if lon is not None:
        lon=None if lon==181 and type(lon) in {int,float} else _number(lon,"longitude",-180,180)
    speed=row.get("speedOverGround")
    if speed is not None:
        _number(speed,"reported speed-over-ground domain",0,1023)
    imo=row.get("imoNumber")
    if imo is not None:
        _integer(imo,"provider imoNumber",0,9999999)
    imo_text=str(imo) if imo else None
    imo_valid=bool(imo_text and len(imo_text)==7 and sum(int(imo_text[index])*(7-index) for index in range(6))%10==int(imo_text[-1]))
    draught=row.get("draught")
    if draught is not None:
        _integer(draught,"provider draught",0,255)
    return {"record_type":"ais_vessel_search" if mode=="search" else "ais_position","mmsi":mmsi,
            "imo_number":imo_text if imo_valid else None,"imo_checksum_valid":imo_valid if imo_text else None,
            "name":row.get("name"),"latitude":lat,"longitude":lon,
            "position_available":lat is not None and lon is not None,
            "event_time":event.isoformat() if event else None,"static_message_time":static.isoformat() if static else None,
            "speed_over_ground_reported":speed,"speed_over_ground_unit":"not specified by current API schema; unconverted",
            "draught_reported_tenths_m":draught,"draught_m":draught/10 if draught not in (None,0,255) else None,
            "draught_lower_bound_m":25.5 if draught==255 else None,"draught_censored_high":draught==255,
            "provider_record":row}


def fetch(source_id,params=None,credentials=None):
    params={} if params is None else params
    if source_id not in SOURCE_IDS or not isinstance(params,dict):
        raise ConnectorError("Choose BarentsWatch AIS with object parameters")
    credentials=_credentials(credentials)
    now=_now()
    mode,url,query,body,context=_plan(params,now)
    limit=_integer(params.get("limit",1000),"limit")
    offset=_integer(params.get("offset",0),"offset",0,MAX_ROWS)
    token=_token(credentials)
    secrets={**credentials,"access_token":token}
    try:
        raw=_request(url,query or None,headers={"Authorization":"Bearer "+token},body=body,text=True,retry_429=False)
    except ConnectorError as exc:
        raise ConnectorError(_scrub(str(exc),secrets)) from None
    received=raw
    raw=_scrub(raw,secrets)
    document=_decode(raw)
    cleaned=_scrub(document,secrets)
    decoded_echo_redacted=cleaned!=document
    credential_echo_redacted=raw!=received or decoded_echo_redacted
    if decoded_echo_redacted:
        document=cleaned
        raw=json.dumps(cleaned,ensure_ascii=False,allow_nan=False)
    if mode=="open_area":
        if not isinstance(document,dict) or document.get("type")!="MultiPolygon" or not isinstance(document.get("coordinates"),list):
            raise ConnectorError("BarentsWatch open AIS area must be a GeoJSON MultiPolygon")
        points=0
        if not document["coordinates"]:
            raise ConnectorError("BarentsWatch open AIS area has no polygons")
        for polygon in document["coordinates"]:
            if not isinstance(polygon,list) or not polygon:
                raise ConnectorError("BarentsWatch coverage polygon is invalid")
            for ring in polygon:
                if not isinstance(ring,list) or len(ring)<4:
                    raise ConnectorError("BarentsWatch coverage ring is invalid")
                for point in ring:
                    if not isinstance(point,list) or len(point) not in (2,3):
                        raise ConnectorError("BarentsWatch coverage coordinate is invalid")
                    _number(point[0],"coverage longitude",-180,180)
                    _number(point[1],"coverage latitude",-90,90)
                    if len(point)==3:
                        _number(point[2],"coverage coordinate elevation",-1e7,1e7)
                    points+=1
                    if points>100000:
                        raise ConnectorError("BarentsWatch coverage exceeds100,000 coordinates")
                if ring[0]!=ring[-1]:
                    raise ConnectorError("BarentsWatch coverage rings must be closed")
        rows=[{"record_type":"ais_open_coverage_reference","geometry":document,"event_time":None}]
    else:
        if not isinstance(document,list) or len(document)>MAX_ROWS or mode=="search" and len(document)>30:
            raise ConnectorError("BarentsWatch returned an invalid or oversized bounded list")
        if mode=="area_mmsis":
            values=[_mmsi(value) for value in document]
            if len(set(values))!=len(values):
                raise ConnectorError("BarentsWatch area response contains duplicate MMSIs")
            rows=[{"record_type":"ais_area_presence","mmsi":value,"event_time":None,
                   "interval_start":context["start"],"interval_end":context["end"]} for value in values]
        else:
            rows=[_position(row,mode,context) for row in document]
            if mode in {"latest","search"} and len({row["mmsi"] for row in rows})!=len(rows):
                raise ConnectorError("BarentsWatch latest/search response contains duplicate MMSIs")
    stamp=_now().isoformat()
    selected=[{**row,"provider_row_index":index,"source_id":source_id,"retrieved_at":stamp,"known_from":stamp,"available_at":None}
              for index,row in enumerate(rows[offset:offset+limit],offset)]
    return {"source_id":source_id,"fetched_at":stamp,"records":selected,"raw":raw,
        "request":{"url":url,"params":query,"body":body,"method":"POST" if body is not None else "GET"},
        "warnings":["Regional open AIS only: Norwegian EEZ, Svalbard/Jan Mayen zones; fishing vessels under15m and leisure/sailing vessels under45m excluded. Not a global fleet or cargo manifest.",
                    "Message time, static-message time and retrieval are distinct. No certified historical first-publication clock or older-than14-day archive is supplied.",
                    "AIS identity, destination, dimensions and draught can be self-reported, missing or stale. IMO validation does not establish ownership or issuer exposure.",
                    "Speed stays reported/unconverted because the current API schema does not specify its scale. Draught255 means25.5m or greater, not an exact25.5m value.",
                    "limit/offset select locally from one bounded response; no streaming, automatic polling or undocumented server pagination."],
        "provenance":{"schema_validated":True,"validated_empty_response":not rows,"provider_origin_verified":True,
            "authentication":"client_credentials scope=ais; token and credential fields omitted","token_retained":False,
            "credential_echo_redacted":credential_echo_redacted,
            "mode":mode,"scope":context,"attribution":"Kystverket / BarentsWatch, Norwegian open AIS; NLOD",
            "publication_clock":"unknown; available_at not inferred from msgtime/msgtimeStatic",
            "selection":{"provider_rows":len(rows),"offset":offset,"limit":limit,"returned_rows":len(selected),
                         "next_offset":offset+limit if offset+limit<len(rows) else None,"local_selection":True,"complete_fleet_coverage_verified":False},
            "module_hashes":{"barentswatch_data.py":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
