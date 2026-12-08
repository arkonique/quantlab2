"""Global port series and bounded GFW aggregates; neither is a global live AIS feed."""
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from .connectors import ConnectorError, _request, _scrub


SOURCE_IDS = frozenset({"imf_portwatch", "global_fishing_watch"})
PORTWATCH_MODES = frozenset({"ports", "chokepoints", "port_activity", "chokepoint_activity"})
GFW_MODES = frozenset({"activity", "events", "event_stats"})
GFW_BASE = "https://gateway.api.globalfishingwatch.org/v3"
ACTIVITY_DATASETS = {"presence": "public-global-presence:v5.0",
                     "fishing": "public-global-fishing-effort:v5.0"}
EVENT_DATASETS = {"port_visit": "public-global-port-visits-events:v5.0",
                  "loitering": "public-global-loitering-events:v5.0",
                  "encounter": "public-global-encounters-events:v5.0",
                  "gap": "public-global-gaps-events:v5.0",
                  "fishing": "public-global-fishing-events:v5.0"}
VESSEL_TYPES = frozenset({"BUNKER", "CARGO", "CARRIER", "FISHING", "GEAR", "OTHER", "PASSENGER",
                          "SEISMIC_VESSEL", "SUPPORT", "NON_FISHING", "RESEARCH", "DISCREPANCY"})
MAX_ROWS = 100000


def _integer(value, label, low=0, high=MAX_ROWS):
    if type(value) is not int or not low <= value <= high:
        raise ConnectorError(f"{label} must be an integer from {low} to {high}")
    return value


def _number(value, label, low=0, high=None, *, nullable=False):
    if nullable and value is None:
        return None
    try:
        valid = type(value) in {int, float} and math.isfinite(value) and value >= low and (high is None or value <= high)
    except OverflowError:
        valid = False
    if not valid:
        raise ConnectorError("Invalid GFW " + label)
    return value


def _count(value, label):
    value = _number(value, label)
    if value != int(value):
        raise ConnectorError("Invalid GFW " + label)
    return int(value)


def _day(value, label):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError()
        return date.fromisoformat(value)
    except ValueError:
        raise ConnectorError(label + " must be YYYY-MM-DD") from None


def _instant(value, label):
    try:
        if not isinstance(value, str) or len(value) > 80:
            raise ValueError()
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ConnectorError("Invalid GFW " + label) from None


def _text(value, label, maximum=256, *, nullable=False):
    if nullable and value is None:
        return None
    if not isinstance(value, str) or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ConnectorError("Invalid GFW " + label)
    return value


def _bbox(value):
    if not isinstance(value, list) or len(value) != 4:
        raise ConnectorError("bbox must be [west, south, east, north]")
    w, s, e, n = [_number(v, "bbox coordinate", -180 if i % 2 == 0 else -90,
                            180 if i % 2 == 0 else 90) for i, v in enumerate(value)]
    if not w < e or not s < n or e-w > 10 or n-s > 10 or (e-w)*(n-s) > 25:
        raise ConnectorError("bbox must not cross the antimeridian and must cover at most 25 square degrees (10 degrees per axis)")
    return {"type": "Polygon", "coordinates": [[[w,s],[e,s],[e,n],[w,n],[w,s]]]}


def _options(params):
    mode = params.get("mode")
    common = {"mode", "start", "end", "bbox", "limit", "offset"}
    allowed = common | ({"dataset", "flags"} if mode == "activity" else {"event_type", "flags", "vessel_types"})
    if not isinstance(mode,str) or mode not in GFW_MODES or set(params)-allowed:
        raise ConnectorError("Unsupported GFW mode or parameter")
    start, end = _day(params.get("start"), "start"), _day(params.get("end"), "end")
    if not 1 <= (end-start).days <= (366 if mode == "event_stats" else 31):
        raise ConnectorError("Use an increasing end-exclusive range of at most 31 days (366 for event_stats)")
    limit = _integer(params.get("limit",100), "limit", 1, 1000)
    offset = _integer(params.get("offset",0), "offset")
    geometry = _bbox(params["bbox"]) if "bbox" in params else None
    if mode == "activity" and geometry is None:
        raise ConnectorError("activity requires a bounded bbox; event_stats supports worldwide aggregates")
    flags = params.get("flags", [])
    if not isinstance(flags, list) or len(flags) > 20 or any(not isinstance(f,str) or not re.fullmatch(r"[A-Z]{3}",f) for f in flags) or len(set(flags)) != len(flags):
        raise ConnectorError("flags must contain at most 20 distinct uppercase ISO3 values")
    if mode == "activity":
        selected = params.get("dataset", "presence")
        if not isinstance(selected, str) or selected not in ACTIVITY_DATASETS:
            raise ConnectorError("activity dataset must be presence or fishing")
        dataset = ACTIVITY_DATASETS[selected]
        query = {"spatial-resolution":"LOW", "temporal-resolution":"DAILY", "group-by":"FLAG",
                 "datasets[0]":dataset, "date-range":f"{start},{end}", "format":"JSON"}
        if flags:
            query["filters[0]"] = "flag IN (" + ",".join("'"+f+"'" for f in flags) + ")"
        return mode, dataset, GFW_BASE+"/4wings/report", query, {"geojson":geometry}, start, end, limit, offset
    event_type = params.get("event_type", "port_visit")
    if not isinstance(event_type, str) or event_type not in EVENT_DATASETS:
        raise ConnectorError("Unsupported GFW event_type")
    dataset = EVENT_DATASETS[event_type]
    body = {"datasets":[dataset], "startDate":str(start), "endDate":str(end)}
    if geometry is not None:
        body["geometry"] = geometry
    if flags:
        body["flags"] = flags
    vessel_types = params.get("vessel_types", [])
    if not isinstance(vessel_types,list) or len(vessel_types)>len(VESSEL_TYPES) or any(not isinstance(v,str) or v not in VESSEL_TYPES for v in vessel_types) or len(set(vessel_types)) != len(vessel_types):
        raise ConnectorError("vessel_types must contain distinct documented uppercase GFW vessel types")
    if vessel_types:
        body["vesselTypes"] = vessel_types
    if mode == "event_stats":
        body["timeseriesInterval"] = "DAY"
        return mode, dataset, GFW_BASE+"/events/stats", None, body, start, end, limit, offset
    return mode, dataset, GFW_BASE+"/events", {"offset":offset,"limit":limit}, body, start, end, limit, offset


def _decode(raw):
    def pairs(values):
        result = {}
        for k,v in values:
            if k in result:
                raise ValueError()
            result[k] = v
        return result
    try:
        if not isinstance(raw,str) or len(raw.encode("utf-8")) > 8*1024*1024:
            raise ValueError()
        result = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=pairs,
                            parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        if not isinstance(result,dict) or result.get("error") or result.get("errors"):
            raise ValueError()
        return result
    except (ValueError, UnicodeError, RecursionError):
        raise ConnectorError("GFW returned an error, duplicate JSON fields or an unexpected schema") from None


def _reject_secret(document, token):
    pending = [document]
    while pending:
        value = pending.pop()
        if isinstance(value,str) and token in value:
            raise ConnectorError("GFW echoed a credential; no response was retained")
        if isinstance(value,dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value,list):
            pending.extend(value)


def _activity(document, dataset, start, end):
    groups = document.get("entries")
    if not isinstance(groups,list) or len(groups)>1000:
        raise ConnectorError("Invalid GFW activity entries")
    rows, seen = [], set()
    for group in groups:
        if not isinstance(group,dict) or set(group) != {dataset} or not isinstance(group[dataset],list):
            raise ConnectorError("GFW activity response does not match the pinned requested dataset")
        if len(rows)+len(group[dataset]) > MAX_ROWS:
            raise ConnectorError("GFW activity exceeds the 100000-row cap; narrow the area/date range")
        for value in group[dataset]:
            if not isinstance(value,dict):
                raise ConnectorError("Invalid GFW activity row")
            day = _day(value.get("date"),"GFW activity date")
            if not start <= day < end:
                raise ConnectorError("GFW activity date outside the end-exclusive query range")
            flag = _text(value.get("flag"),"flag",80,nullable=True)
            lat,lon = _number(value.get("lat"),"latitude",-90,90), _number(value.get("lon"),"longitude",-180,180)
            key = (str(day),flag,lat,lon)
            if key in seen:
                raise ConnectorError("Duplicate GFW activity cell/date/flag")
            seen.add(key)
            rows.append({"record_id":hashlib.sha256(json.dumps(key,separators=(",",":")).encode()).hexdigest(),
                         "kind":"ais_presence" if dataset==ACTIVITY_DATASETS["presence"] else "apparent_fishing_effort",
                         "dataset":dataset,"event_time":str(day),"event_time_precision":"date",
                         "flag":flag or None,"latitude":lat,"longitude":lon,"location_role":"0.1_degree_grid_cell_center",
                         "hours":_number(value.get("hours"),"hours"),"hours_unit":"vessel_hours",
                         "vessel_count":_count(value["vesselIDs"],"vesselIDs") if value.get("vesselIDs") is not None else None,
                         "provider_record":value})
    return rows


def _events(document, dataset, event_type, start, end, limit, offset):
    entries = document.get("entries")
    if not isinstance(entries,list) or len(entries)>limit:
        raise ConnectorError("GFW returned too many events or an invalid event page")
    if document.get("limit") != limit or document.get("offset") != offset:
        raise ConnectorError("GFW event page does not match the requested offset/limit")
    total = _count(document.get("total"),"event total")
    metadata = document.get("metadata")
    if not isinstance(metadata,dict) or metadata.get("datasets") != [dataset] or metadata.get("dateRange") != {"from":str(start),"to":str(end)}:
        raise ConnectorError("GFW event response does not match the requested dataset/date range")
    next_offset = document.get("nextOffset")
    if next_offset is not None:
        _integer(next_offset,"provider nextOffset",0,2**53-1)
        if next_offset <= offset:
            raise ConnectorError("GFW event page does not advance")
    if entries and (total < offset+len(entries) or next_offset is not None and not offset+len(entries) <= next_offset <= total):
        raise ConnectorError("GFW event counts do not match the returned page")
    if not entries and next_offset is not None:
        raise ConnectorError("GFW returned an empty event page that claims to advance")
    rows, seen = [], set()
    query_start = datetime.combine(start,datetime.min.time(),timezone.utc)
    query_end = datetime.combine(end,datetime.min.time(),timezone.utc)
    for value in entries:
        if not isinstance(value,dict):
            raise ConnectorError("Invalid GFW event row")
        identifier = _text(value.get("id"),"event ID",256)
        if not identifier or identifier in seen or value.get("type") not in ({"gap","gap_start"} if event_type=="gap" else {event_type}):
            raise ConnectorError("Duplicate or unexpected GFW event identity/type")
        seen.add(identifier)
        first = _instant(value.get("start"),"event start")
        last = _instant(value["end"],"event end") if value.get("end") is not None else None
        if last is not None and last < first or first >= query_end or last is not None and last < query_start:
            raise ConnectorError("GFW event does not overlap the requested range")
        position = value.get("position")
        if position is None:
            lat = lon = None
        elif isinstance(position,dict):
            lat = _number(position.get("lat"),"event latitude",-90,90,nullable=True)
            lon = _number(position.get("lon"),"event longitude",-180,180,nullable=True)
            if (lat is None) != (lon is None):
                raise ConnectorError("Incomplete GFW event position")
        else:
            raise ConnectorError("Invalid GFW event position")
        rows.append({"record_id":identifier,"kind":"inferred_vessel_event","event_type":value["type"],
                     "dataset":dataset,"event_time":first.isoformat(),"event_time_precision":"timestamp",
                     "event_end":last.isoformat() if last else None,"latitude":lat,"longitude":lon,
                     "location_role":"provider_event_position","provider_record":value})
    return rows, {"provider_total":total,"provider_offset":offset,"provider_limit":limit,
                  "provider_next_offset":next_offset,"complete_query":offset==0 and next_offset is None and total==len(rows)}


def _stats(document, dataset, start, end):
    totals = {key:_count(document.get(key),key) for key in ("numEvents","numFlags","numVessels")}
    flags = document.get("flags")
    series = document.get("timeseries")
    if not isinstance(flags,list) or len(flags)>1000 or not isinstance(series,list) or len(series)>367:
        raise ConnectorError("Invalid GFW statistics flags/timeseries")
    flags = [_text(f,"statistics flag",80) for f in flags]
    # Provider totals and daily buckets are different reported statistics. Do not
    # force equality or turn overlapping/long events into daily arrival counts.
    rows = [{"record_id":"summary","kind":"event_interval_summary","dataset":dataset,
             "event_time":str(start),"event_time_precision":"date","interval_end_exclusive":str(end),
             "num_events":totals["numEvents"],"num_flags":totals["numFlags"],"num_vessels":totals["numVessels"],
             "flags":flags,"count_semantics":"provider_interval_summary_not_sum_of_daily_buckets"}]
    seen = set()
    for value in series:
        if not isinstance(value,dict):
            raise ConnectorError("Invalid GFW statistics bucket")
        stamp = _instant(value.get("date"),"statistics date")
        day = stamp.date()
        if not start <= day < end or stamp.time() != datetime.min.time() or day in seen:
            raise ConnectorError("GFW statistics date is duplicated or outside the daily UTC range")
        seen.add(day)
        rows.append({"record_id":"day:"+str(day),"kind":"event_daily_count","dataset":dataset,
                     "event_time":str(day),"event_time_precision":"date",
                     "value":_count(value.get("value"),"statistics count"),"unit":"provider_event_count",
                     "count_semantics":"provider_daily_bucket_not_verified_arrivals"})
    return rows


def fetch(source_id, params=None, credentials=None):
    if not isinstance(params,dict):
        raise ConnectorError("Global shipping parameters must be an object")
    if source_id == "imf_portwatch":
        from .portwatch_global import fetch as portwatch_fetch
        return portwatch_fetch(params,credentials)
    if source_id != "global_fishing_watch":
        raise ConnectorError("Unsupported global shipping source")
    mode,dataset,url,query,body,start,end,limit,offset = _options(params)
    if not isinstance(credentials,dict) or set(credentials) != {"api_key"}:
        raise ConnectorError("A GFW API access token is required")
    token = credentials["api_key"]
    if not isinstance(token,str) or not 3 <= len(token) <= 4096 or any(c.isspace() or ord(c)<32 for c in token):
        raise ConnectorError("Invalid GFW API access token")
    raw = _request(url,query,headers={"Authorization":"Bearer "+token},body=body,text=True,retry_429=False)
    if isinstance(raw,str) and token in raw:
        raise ConnectorError("GFW echoed a credential; no response was retained")
    document = _decode(raw)
    _reject_secret(document,token)
    stamp = datetime.now(timezone.utc).isoformat()
    selection = {"pagination":"local_over_retained_response","offset":offset,"limit":limit}
    if mode == "activity":
        rows = _activity(document,dataset,start,end)
    elif mode == "events":
        rows,paging = _events(document,dataset,params.get("event_type","port_visit"),start,end,limit,offset)
        selection = {"pagination":"provider_offset","offset":offset,"limit":limit,**paging}
    else:
        rows = _stats(document,dataset,start,end)
    provider_rows = len(rows)
    if mode != "events":
        rows = rows[offset:offset+limit]
        selection["next_offset"] = offset+len(rows) if offset+len(rows)<provider_rows else None
    selection.update(provider_rows=provider_rows,selected_rows=len(rows))
    for row in rows:
        row.update(source_id=source_id,retrieved_at=stamp,known_from=stamp,available_at=None)
    return {"source_id":source_id,"fetched_at":stamp,"records":_scrub(rows,credentials),"raw":raw,
            "request":{"url":url,"method":"POST","params":params},
            "warnings":["GFW's API licence is noncommercial (CC BY-NC 4.0); an access token does not grant commercial or trading rights.",
                        "AIS presence hours, inferred events and event statistics are not raw global vessel tracks, manifests or complete fleet coverage.",
                        "Overlapping inferred events may begin long before the query. Interval totals and daily buckets need not match and are not verified daily arrivals.",
                        "Observation dates are not publication dates; known_from is retrieval and available_at remains unknown."],
            "provenance":{"mode":mode,"module_hashes":{"global_shipping_data.py":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
                          "transport":"official_global_fishing_watch_api","schema_validated":True,"validated_empty_response":not rows,
                          "provider_download_verified":True,"dataset_requested":dataset,"dataset_version_policy":"explicit v5.0; no implicit latest alias",
                          "selection":selection,"complete_global_ais":False,"publication_clock":"unknown; retrieval known_from only",
                          "attribution":"Powered by Global Fishing Watch. https://globalfishingwatch.org/",
                          "licence":"CC BY-NC 4.0; noncommercial only; separate permission may be required for financial/trading use",
                          "authorization_header_retained":False}}
