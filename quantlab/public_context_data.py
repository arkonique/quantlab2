"""Bounded direct radiation, disaster, sanctions and humanitarian inputs."""
import base64
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
from urllib import error, parse, request

from .connectors import ConnectorError, MAX_BYTES, _date, _NoRedirect, _PublicHTTPSHandler, _request
from .free_geospatial_data import _redact
from .free_market_data import _rss
from .news_data import _plain

SOURCE_IDS = frozenset({"safecast", "gdacs", "ofac_sdn", "reliefweb"})
SAFECAST = "https://api.safecast.org/measurements.json"
GDACS = "https://www.gdacs.org/gdacsapi/api/Events/geteventlist/search"
OFAC = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV"
OFAC_HOST = "wc2h-sls-prod-public-published.s3.us-gov-west-1.amazonaws.com"
RELIEF_RSS = "https://reliefweb.int/updates/rss.xml"
RELIEF_API = "https://api.reliefweb.int/v2/reports"
UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def _keys(value, allowed):
    if not isinstance(value, dict) or set(value) - allowed:
        raise ConnectorError("Unsupported public-context request or credential fields")


def _integer(value, label, lower=1, upper=100):
    if type(value) is not int or not lower <= value <= upper:
        raise ConnectorError(label + " must be an integer from " + str(lower) + " to " + str(upper))
    return value


def _number(value, label, lower=None, upper=None, nullable=False):
    if nullable and value is None:
        return None
    if type(value) not in {int, float} or not math.isfinite(value) or lower is not None and value < lower or upper is not None and value > upper:
        raise ConnectorError("Invalid numeric " + label)
    return value


def _time(value, *, required=False):
    result = None
    if isinstance(value, str) and len(value) <= 100:
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if date.tzinfo is not None:
                result = date.astimezone(timezone.utc).isoformat()
        except (ValueError, OverflowError):
            pass
    if required and result is None:
        raise ConnectorError("Time filters require timezone-qualified ISO timestamps")
    return result


def _bbox(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 4:
        raise ConnectorError("bbox must contain west, south, east, north")
    west, south, east, north = value
    for number, name, low, high in [(west,"west",-180,180),(east,"east",-180,180),(south,"south",-90,90),(north,"north",-90,90)]:
        _number(number,name,low,high)
    if west >= east or south >= north:
        raise ConnectorError("bbox must have positive width/height without crossing the antimeridian")
    return value


def _inside(lon, lat, bbox):
    return bbox is None or bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]


def _receipt(source, url, params, records, raw, *, query=None, body=None, credentials=None, provenance=None, warnings=()):
    stamp = datetime.now(timezone.utc).isoformat()
    credentials = credentials or {}
    for row in records:
        row.update(source_id=source, retrieved_at=stamp, known_from=stamp, available_at=stamp,
                   availability_basis="observed_payload_at_retrieval")
        row.setdefault("event_time",None)
    return {"source_id":source,"fetched_at":stamp,"records":_redact(records,credentials),
            "request":{"url":url,"params":_redact(query if query is not None else params,credentials),"method":"POST" if body is not None else "GET","body":_redact(body,credentials)},
            "raw":json.dumps(_redact(raw,credentials),ensure_ascii=False,allow_nan=False),
            "warnings":["Current retained values are observed at retrieval. Provider event/report dates do not reconstruct older published payload versions.",*warnings],
            "provenance":{"schema_validated":True,"validated_empty_response":not records,"provider_origin_verified":True,
                "historical_publication_clock":"unknown","module_hashes":{name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in ("public_context_data.py","free_market_data.py","news_data.py")},**(provenance or {})}}


def _safecast(params):
    _keys(params,{"mode","latitude","longitude","radius_km","bbox","captured_after","captured_before","unit","device_id","page","limit"})
    if params.get("mode","measurements")!="measurements":
        raise ConnectorError("Safecast mode must be measurements")
    limit=_integer(params.get("limit",50),"limit")
    page=_integer(params.get("page",1),"page",upper=10000)
    bbox=_bbox(params.get("bbox"))
    if bbox is not None:
        if {"latitude","longitude","radius_km"}&set(params):
            raise ConnectorError("Select bbox or a radius around latitude/longitude")
        lon,lat=(bbox[0]+bbox[2])/2,(bbox[1]+bbox[3])/2
        def distance(x,y):
            a,b=math.radians(lat),math.radians(y)
            h=math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(math.radians(x-lon)/2)**2
            return 6371*2*math.asin(min(1,math.sqrt(h)))
        radius=max(distance(x,y) for x,y in [(bbox[0],bbox[1]),(bbox[0],bbox[3]),(bbox[2],bbox[1]),(bbox[2],bbox[3])])
        _number(radius,"bbox radius in km",0.001,500)
    else:
        lat=_number(params.get("latitude"),"latitude",-90,90)
        lon=_number(params.get("longitude"),"longitude",-180,180)
        radius=_number(params.get("radius_km",10),"radius_km",0.001,500)
    query={"latitude":lat,"longitude":lon,"distance":math.ceil(radius*1000),"per_page":limit,"page":page}
    for field in ("captured_after","captured_before"):
        if field in params:
            query[field]=_time(params[field],required=True)
    if "captured_after" in query and "captured_before" in query and query["captured_after"]>=query["captured_before"]:
        raise ConnectorError("captured_after must precede captured_before")
    if "unit" in params:
        if not isinstance(params["unit"],str) or not re.fullmatch(r"[A-Za-z0-9/µμ._-]{1,30}",params["unit"]):
            raise ConnectorError("Select a literal Safecast unit code")
        query["unit"]=params["unit"]
    if "device_id" in params:
        query["device_id"]=_integer(params["device_id"],"device_id",upper=2**63-1)
    raw=_request(SAFECAST,query,retry_429=False)
    if not isinstance(raw,list) or len(raw)>limit:
        raise ConnectorError("Safecast returned an invalid measurement page")
    records=[]
    for row in raw:
        if not isinstance(row,dict) or not isinstance(row.get("unit"),str) or len(row["unit"])>100:
            raise ConnectorError("Safecast measurement unit/schema is invalid")
        ident=_integer(row.get("id"),"measurement ID",upper=2**63-1)
        x=_number(row.get("longitude"),"measurement longitude",-180,180)
        y=_number(row.get("latitude"),"measurement latitude",-90,90)
        value=_number(row.get("value"),"radiation measurement",nullable=True)
        if not _inside(x,y,bbox):
            continue
        records.append({"record_type":"radiation_measurement","measurement_id":ident,"original_id":row.get("original_id"),
                        "value":value,"unit":row["unit"],"latitude":y,"longitude":x,
                        "event_time":_time(row.get("captured_at")),"captured_at_reported":row.get("captured_at"),
                        "device_id":row.get("device_id"),"height_reported":row.get("height"),"location_name":row.get("location_name"),
                        "measurement_attributes":row,"attribution":"Safecast"})
    return _receipt("safecast",SAFECAST,params,records,raw,query=query,
        provenance={"pagination":{"page":page,"page_size":limit,"returned_before_bbox":len(raw),"next_page_if_full":page+1 if len(raw)==limit else None},"bbox_postfilter":bbox},
        warnings=["Units and device attributes are retained as reported. CPM is not converted to dose; device calibration, coverage and representativeness require research review.",
                  "One explicit page is fetched. Bbox filtering applies only to that page of the enclosing radius; it is not a complete spatial census."])


def _gdacs(params):
    _keys(params,{"mode","event_types","alert_levels","from_date","to_date","country","bbox","page","limit"})
    if params.get("mode","search")!="search":
        raise ConnectorError("GDACS mode must be search")
    now=datetime.now(timezone.utc).date()
    start=_date(params.get("from_date",(now-timedelta(days=30)).isoformat()),"from_date")
    end=_date(params.get("to_date",now.isoformat()),"to_date")
    if start>end or (datetime.fromisoformat(end)-datetime.fromisoformat(start)).days>366*5:
        raise ConnectorError("Choose an ordered GDACS interval of at most five years")
    query={"fromDate":start,"toDate":end,"pageSize":_integer(params.get("limit",100),"limit"),"pageNumber":_integer(params.get("page",1),"page",upper=10000)}
    for field,target,allowed in [("event_types","eventlist",{"EQ","TC","FL","VO","DR","WF"}),("alert_levels","alertlevel",{"red","orange","green"})]:
        if field in params:
            values=params[field]
            if not isinstance(values,list) or not values or any(not isinstance(value,str) or value not in allowed for value in values) or len(set(values))!=len(values):
                raise ConnectorError("Select distinct documented GDACS "+field)
            query[target]=";".join(values)
    if "country" in params:
        if not isinstance(params["country"],str) or not re.fullmatch(r"[A-Z]{3}",params["country"]):
            raise ConnectorError("country must be an ISO-3 code")
        query["country"]=params["country"]
    bbox=_bbox(params.get("bbox"))
    raw=_request(GDACS,query,retry_429=False,allow_204=True)
    if raw is None:
        raw={"type":"FeatureCollection","features":[]}
    if not isinstance(raw,dict) or raw.get("type")!="FeatureCollection" or not isinstance(raw.get("features"),list) or len(raw["features"])>query["pageSize"]:
        raise ConnectorError("GDACS returned an invalid GeoJSON event page")
    records=[]
    for feature in raw["features"]:
        if not isinstance(feature,dict) or feature.get("type")!="Feature" or not isinstance(feature.get("properties"),dict) or not isinstance(feature.get("geometry"),dict):
            raise ConnectorError("GDACS event feature schema is invalid")
        props,geometry=feature["properties"],feature["geometry"]
        coords=geometry.get("coordinates")
        if geometry.get("type")!="Point" or not isinstance(coords,list) or not 2<=len(coords)<=3:
            raise ConnectorError("GDACS event page requires explicit Point geometry")
        lon=_number(coords[0],"event longitude",-180,180);lat=_number(coords[1],"event latitude",-90,90)
        ident=_integer(props.get("eventid"),"eventid",upper=2**63-1)
        if not _inside(lon,lat,bbox):
            continue
        severity=props.get("severitydata")
        if severity is not None and not isinstance(severity,dict):
            raise ConnectorError("GDACS severity schema is invalid")
        records.append({"record_type":"disaster_event","event_id":ident,"episode_id":props.get("episodeid"),"event_type":props.get("eventtype"),
            "name":props.get("name"),"description":props.get("description"),"country":props.get("country"),"iso3":props.get("iso3"),
            "latitude":lat,"longitude":lon,"geometry":geometry,"alert_level":props.get("alertlevel"),
            "severity":_number((severity or {}).get("severity"),"event severity",nullable=True),"severity_unit":(severity or {}).get("severityunit"),
            "severity_text":(severity or {}).get("severitytext"),"event_time":_time(props.get("fromdate")),
            "start_reported":props.get("fromdate"),"end_reported":props.get("todate"),"modified_reported":props.get("datemodified"),
            "event_properties":props,"attribution":"Global Disaster Awareness and Coordination System, GDACS"})
    return _receipt("gdacs",GDACS,params,records,raw,query=query,
        provenance={"pagination":{"page":query["pageNumber"],"page_size":query["pageSize"],"returned_before_bbox":len(raw["features"]),"next_page_if_full":query["pageNumber"]+1 if len(raw["features"])==query["pageSize"] else None},"bbox_postfilter":bbox},
        warnings=["One explicit search page is fetched; local bbox filtering does not search omitted pages.","Unqualified provider date strings remain reported text; a UTC timezone is not invented.","Severity units vary by disaster type and are not comparable without a declared method."])


def _read_bytes(response):
    length=response.headers.get("Content-Length")
    if length is not None and (not length.isascii() or not length.isdecimal() or int(length)>MAX_BYTES):
        raise ConnectorError("OFAC export exceeds the 8 MiB bound or has an invalid size")
    data=response.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:
        raise ConnectorError("OFAC export exceeds the 8 MiB bound")
    return data


def _ofac_download():
    opener=request.build_opener(request.ProxyHandler({}),_PublicHTTPSHandler(),_NoRedirect())
    headers={"User-Agent":"QuantLab2 research-client","Accept":"text/csv","Accept-Encoding":"identity"}
    info={"resolver_url":OFAC,"signed_query_retained":False,"transport":"official_direct"}
    try:
        try:
            with opener.open(request.Request(OFAC,headers=headers),timeout=20) as response:
                return _read_bytes(response),info
        except error.HTTPError as exc:
            location=exc.headers.get("Location","") if exc.code==302 else ""
            status=exc.code;exc.close()
            if not location:
                raise ConnectorError("OFAC export returned HTTP "+str(status)) from None
        url=parse.urlsplit(location)
        path=re.fullmatch(r"/Published/"+UUID+r"/([0-9]{4}-[0-9]{2}-[0-9]{2})/"+UUID+r"/SDN\.CSV",url.path)
        fields=parse.parse_qs(url.query,keep_blank_values=True)
        required={"X-Amz-Algorithm","X-Amz-Credential","X-Amz-Date","X-Amz-Expires","X-Amz-Signature","X-Amz-SignedHeaders"}
        allowed=required|{"X-Amz-Security-Token","response-content-disposition","response-content-type"}
        if (len(location)>16384 or url.scheme!="https" or url.hostname!=OFAC_HOST or url.port not in (None,443) or url.username or url.password or url.fragment or path is None
                or not required<=set(fields) or set(fields)-allowed or any(len(value)!=1 or not value[0] for value in fields.values())):
            raise ConnectorError("OFAC export redirect is not the verified official artifact path")
        info.update(transport="official_one_hop_signed_download",artifact_origin="https://"+OFAC_HOST,artifact_path=url.path,publication_path_date=path.group(1))
        # Public short-lived download parameters are used only in memory.
        with opener.open(request.Request(location,headers=headers),timeout=20) as response:
            return _read_bytes(response),info
    except error.HTTPError as exc:
        code=exc.code;exc.close()
        raise ConnectorError("OFAC artifact returned HTTP "+str(code)) from None
    except (error.URLError,OSError,TimeoutError,ValueError):
        raise ConnectorError("OFAC public export could not be retrieved or validated") from None


def _ofac(params):
    _keys(params,{"mode","limit","offset","name_contains","program"})
    if params.get("mode","sdn")!="sdn":
        raise ConnectorError("OFAC mode must be sdn")
    limit=_integer(params.get("limit",100),"limit",upper=1000)
    offset=_integer(params.get("offset",0),"offset",lower=0,upper=100000)
    for field in ("name_contains","program"):
        if field in params and (not isinstance(params[field],str) or not 1<=len(params[field])<=200 or any(ord(c)<32 for c in params[field])):
            raise ConnectorError("Sanctions filters require bounded literal text")
    data,download=_ofac_download()
    try:
        text=data.decode("utf-8-sig")
        # The official legacy CSV includes a terminal DOS end-of-file marker.
        # Remove only that framing marker for parsing; retained bytes stay exact.
        if text.rstrip("\r\n").endswith("\x1a"):
            text=text.rstrip("\r\n")[:-1]
        table=list(csv.reader(io.StringIO(text,newline=""),strict=True))
    except (UnicodeError,csv.Error):
        raise ConnectorError("OFAC export must match the documented UTF-8 SDN CSV schema") from None
    if not table or len(table)>100000:
        raise ConnectorError("OFAC CSV is empty or exceeds 100,000 entries")
    columns=["entry_id","name","sdn_type","program","title","call_sign","vessel_type","tonnage","gross_registered_tonnage","vessel_flag","vessel_owner","remarks"]
    records=[];seen=set();matched=0
    for values in table:
        if len(values)!=12 or not values[0].isdigit() or int(values[0])<=0 or values[0] in seen or any(len(cell)>65536 for cell in values):
            raise ConnectorError("OFAC CSV row schema or entry identity is invalid")
        seen.add(values[0]);row=dict(zip(columns,[None if value=="-0-" else value for value in values]))
        if ("name_contains" in params and params["name_contains"].casefold() not in (row["name"] or "").casefold()
                or "program" in params and params["program"].casefold() not in (row["program"] or "").casefold()):
            continue
        matched+=1
        if not offset<matched<=offset+limit:
            continue
        row.update(record_type="sanctions_list_entry",entry_id=int(row["entry_id"]),event_time=None,attribution="US Department of the Treasury, OFAC")
        records.append(row)
    return _receipt("ofac_sdn",OFAC,params,records,{"csv_base64":base64.b64encode(data).decode("ascii"),"csv_sha256":hashlib.sha256(data).hexdigest(),"columns":columns},
        provenance={"download":download,"pagination":{"total_entries":len(table),"matching_entries":matched,"offset":offset,"limit":limit,"next_offset":offset+limit if offset+limit<matched else None}},
        warnings=["This is the current SDN export, not a historical effective-dated sanctions master or automated entity-match/compliance decision.","The publication path date is provider artifact metadata, not the date each entry was listed. Original units/text and -0- missing markers are preserved as text/null."])


def _reliefweb(params, credentials):
    _keys(params,{"mode","query","country","from_date","to_date","limit","offset","include_body"})
    _keys(credentials,{"appname"})
    mode=params.get("mode","rss")
    limit=_integer(params.get("limit",20),"limit",upper=50)
    if mode=="rss":
        if set(params)-{"mode","query","limit"}:
            raise ConnectorError("ReliefWeb RSS supports limit and a local text query only; historical filters require an approved API appname")
        query=params.get("query","")
        if not isinstance(query,str) or len(query)>400:
            raise ConnectorError("RSS query must contain at most 400 characters")
        raw=_request(RELIEF_RSS,headers={"Accept":"application/rss+xml,application/xml"},text=True,retry_429=False)
        parsed=_rss(raw)
        records=[{"record_type":"humanitarian_report","title":_plain(item["title"],20000),"text":_plain(item["description"]),"url":item["url"],
                  "reported_id":item["feed_id"],"published_at":item["event_time"],"updated_at":item["updated_at"],"event_time":item["event_time"],
                  "content_scope":"publisher_supplied_feed_description","attribution":"ReliefWeb / UN OCHA and original report source"}
                 for item in parsed if not query or query.casefold() in (item["title"]+" "+item["description"]).casefold()]
        return _receipt("reliefweb",RELIEF_RSS,params,records[:limit],{"rss_xml":raw},
            provenance={"mode":"public_rss","parsed_entries":len(parsed),"matching_entries":len(records),"output_truncated":len(records)>limit},
            warnings=["Keyless current RSS window; historical search/body metadata requires an approved organization appname. No appname is borrowed and no linked report/file is fetched."])
    if mode!="reports":
        raise ConnectorError("ReliefWeb mode must be rss or reports")
    appname=credentials.get("appname")
    if not isinstance(appname,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,150}",appname):
        raise ConnectorError("Configure your own approved ReliefWeb organization appname for API reports")
    body={"limit":limit,"offset":_integer(params.get("offset",0),"offset",lower=0,upper=10000),"profile":"list","sort":["date.created:desc"],
          "fields":{"include":["title","url","date","country","primary_country","source","disaster","disaster_type","language","theme","file"]}}
    include=params.get("include_body",True)
    if type(include) is not bool:
        raise ConnectorError("include_body must be boolean")
    if include:
        body["fields"]["include"].append("body")
    if "query" in params:
        if not isinstance(params["query"],str) or not 1<=len(params["query"])<=400:
            raise ConnectorError("Report query must contain 1–400 characters")
        body["query"]={"value":params["query"],"operator":"AND"}
    conditions=[]
    if "country" in params:
        if not isinstance(params["country"],str) or not re.fullmatch(r"[A-Z]{3}",params["country"]):
            raise ConnectorError("country must be an ISO-3 code")
        conditions.append({"field":"primary_country.iso3","value":params["country"]})
    bounds={}
    for field,target,suffix in [("from_date","from","T00:00:00Z"),("to_date","to","T23:59:59Z")]:
        if field in params:
            bounds[target]=_date(params[field],field)+suffix
    if bounds.get("from","")>bounds.get("to","9999"):
        raise ConnectorError("from_date must not follow to_date")
    if bounds:
        conditions.append({"field":"date.created","value":bounds})
    if conditions:
        body["filter"]={"operator":"AND","conditions":conditions}
    raw=_request(RELIEF_API,{"appname":appname},body=body,retry_429=False)
    if not isinstance(raw,dict) or not isinstance(raw.get("data"),list) or len(raw["data"])>limit or raw.get("error"):
        raise ConnectorError("ReliefWeb returned an invalid report page")
    records=[]
    for item in raw["data"]:
        fields=item.get("fields") if isinstance(item,dict) else None
        if not isinstance(fields,dict) or not isinstance(fields.get("title"),str) or not isinstance(item.get("id"),(str,int)) or isinstance(item.get("id"),bool):
            raise ConnectorError("ReliefWeb report identity or fields are invalid")
        dates=fields.get("date",{})
        if not isinstance(dates,dict):
            raise ConnectorError("ReliefWeb report dates are invalid")
        if include and fields.get("body") is not None and (not isinstance(fields["body"],str) or len(fields["body"])>1024*1024):
            raise ConnectorError("ReliefWeb report body must be text of at most 1 MiB")
        records.append({"record_type":"humanitarian_report","report_id":item["id"],"title":fields["title"],"text":fields.get("body") if include else None,
                        "published_at":_time(dates.get("original")),"created_at_reported":_time(dates.get("created")),"changed_at_reported":_time(dates.get("changed")),
                        "event_time":_time(dates.get("original")),"report_fields":fields,"attribution":"ReliefWeb / UN OCHA and original report sources"})
    return _receipt("reliefweb",RELIEF_API,params,records,raw,query={},body=body,credentials=credentials,
        provenance={"mode":"approved_v2_reports","pagination":{"offset":body["offset"],"limit":limit,"total_reported":raw.get("totalCount"),"next_offset_if_full":body["offset"]+limit if len(records)==limit else None}},
        warnings=["Read access requires a pre-approved appname; current registration considers organization email addresses, not personal Gmail/Yahoo/Hotmail. Public RSS remains a separate keyless mode.","Report body and attachments retain original-source rights. No attachment URL is fetched. Historical queries return current report versions, not historical text vintages."])


def fetch(source_id, params=None, credentials=None):
    params={} if params is None else params
    credentials={} if credentials is None else credentials
    if source_id not in SOURCE_IDS or not isinstance(params,dict) or not isinstance(credentials,dict):
        raise ConnectorError("Choose a supported public-context source and object parameters/credentials")
    if source_id=="reliefweb":
        return _reliefweb(params,credentials)
    if credentials:
        raise ConnectorError("This public-context source does not accept or forward credentials")
    return {"safecast":_safecast,"gdacs":_gdacs,"ofac_sdn":_ofac}[source_id](params)
