"""World Monitor's anonymous bootstrap interfaces and retained public payloads."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from .connectors import ConnectorError, _request
from .free_geospatial_data import _instant, _numeric, _receipt

URL = "https://www.worldmonitor.app/api/bootstrap"


def _weather(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id != "world_monitor" or not isinstance(params, dict) or params.get("mode") != "public_weather":
        raise ConnectorError("This World Monitor mode is public_weather only; country risk and imports remain separate")
    if set(params) - {"mode", "limit", "country_code"}:
        raise ConnectorError("Public weather accepts mode, limit and optional country_code only")
    if not isinstance(credentials, dict) or set(credentials) - {"api_key"}:
        raise ConnectorError("World Monitor setup accepts its existing optional api_key only")
    limit = params.get("limit", 100)
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ConnectorError("Public weather limit must be an integer between 1 and 1000")
    country = params.get("country_code")
    if country is not None and (not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country)):
        raise ConnectorError("country_code must contain two uppercase letters")
    query = {"keys": "weatherAlerts", "public": 1}
    # This documented anonymous exception never receives a key, cookie or bearer.
    raw = _request(URL, query, retry_429=False)
    if (not isinstance(raw, dict) or raw.get("sandbox") is True or raw.get("error")
            or not isinstance(raw.get("data"), dict) or not isinstance(raw.get("missing", []), list)
            or "weatherAlerts" in raw.get("missing", [])):
        raise ConnectorError("World Monitor public weather is unavailable or synthetic; no observation was inferred")
    weather = raw["data"].get("weatherAlerts")
    alerts = weather.get("alerts") if isinstance(weather, dict) else None
    if not isinstance(alerts, list) or len(alerts) > 10000:
        raise ConnectorError("World Monitor returned an invalid or oversized weather-alert array")
    records, seen = [], set()
    for item in alerts:
        if not isinstance(item, dict):
            raise ConnectorError("Public weather alert must be an object")
        identifier = item.get("id")
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 300 or identifier in seen:
            raise ConnectorError("Public weather alert identities are missing or duplicated")
        seen.add(identifier)
        code = item.get("countryCode")
        if code is not None and (not isinstance(code, str) or not re.fullmatch(r"[A-Z]{2}", code)):
            raise ConnectorError("Public weather contains an invalid country code")
        onset = _instant(item.get("onset") or None, "weather onset")
        expires = _instant(item.get("expires") or None, "weather expiry")
        centroid = item.get("centroid")
        location = None
        if centroid is not None:
            if not isinstance(centroid, list) or len(centroid) != 2:
                raise ConnectorError("Weather centroid must contain longitude and latitude")
            location = [_numeric(centroid[0], "centroid longitude", -180, 180), _numeric(centroid[1], "centroid latitude", -90, 90)]
        if country is not None and code != country:
            continue
        records.append({"record_type": "world_monitor_weather_alert", "alert_id": identifier,
                        "event_time": onset, "expires_at": expires, "event": item.get("event"),
                        "severity": item.get("severity"), "urgency": item.get("urgency"), "certainty": item.get("certainty"),
                        "headline": item.get("headline"), "area_description": item.get("areaDesc"),
                        "country_code": code, "centroid_lon_lat": location, "geometry_precision": item.get("geometryPrecision"),
                        "upstream_source": item.get("source"), "authority": item.get("authority")})
    result = _receipt("world_monitor", URL, query, records[:limit], raw, datetime.now(timezone.utc).isoformat(),
                      credentials=credentials, scope="documented anonymous weather-alert bootstrap only", warnings=[
                          "This public weather subset is separate from hosted country-risk/CII API access, which needs its own entitlement.",
                          "Alerts are secondary cached records. Onset/expiry are not publication times; a country-precision centroid is not a local event footprint.",
                          "Normal edge/provider access controls and upstream terms still apply; no browser-session or bot-gate workaround is used."])
    result["request"]["selection"] = {"country_code": country, "limit": limit}
    result["provenance"].update(matching_alerts=len(records), truncated=len(records) > limit,
        contract_url="https://www.worldmonitor.app/docs/usage-auth", module_hashes={
            "world_monitor_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "free_geospatial_data.py": hashlib.sha256(Path(__file__).with_name("free_geospatial_data.py").read_bytes()).hexdigest()})
    return result


def public_catalog():
    path = Path(__file__).resolve().parents[1] / 'data/world_monitor_public.json'
    return json.loads(path.read_text(encoding='utf-8'))


def _collections(value, path=(), depth=0):
    if isinstance(value, list):
        return [{'path':list(path), 'rows':len(value)}]
    if isinstance(value, dict) and depth < 5:
        return [item for key, child in value.items() for item in _collections(child, (*path, key), depth+1)][:256]
    return []


def _snapshot(params, credentials):
    if set(params) - {'mode','key','limit','collection_path'}:
        raise ConnectorError('Public snapshots accept key, limit and an optional exact collection_path')
    catalog = public_catalog()
    definitions = {item['key']:item for item in catalog['datasets']}
    key = params.get('key')
    if not isinstance(key, str) or key not in definitions:
        raise ConnectorError('Choose an exact key from the public World Monitor dataset catalog')
    limit = params.get('limit', 1000)
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ConnectorError('Public snapshot limit must be an integer from 1 to 10000')
    path = params.get('collection_path', [])
    if (not isinstance(path, list) or len(path)>8
            or any(not isinstance(part,str) or not 1<=len(part)<=200 or any(ord(c)<32 for c in part) for part in path)):
        raise ConnectorError('collection_path must be an array of at most eight exact object keys')
    tier = definitions[key]['tier']
    query = {'keys':key,'public':1} if tier=='on-demand' or key=='weatherAlerts' else {'tier':tier,'public':1}
    # These request shapes are explicitly public. Never attach saved credentials
    # or manufacture a dashboard session to reach gated RPC endpoints.
    raw = _request(URL, query, retry_429=False)
    if (not isinstance(raw,dict) or raw.get('sandbox') is True or raw.get('error')
            or not isinstance(raw.get('data'),dict) or not isinstance(raw.get('missing',[]),list)
            or key in raw.get('missing',[]) or key not in raw['data'] or raw['data'][key] is None):
        raise ConnectorError('The requested public World Monitor snapshot is unavailable; no substitute was used')
    payload = raw['data'][key]
    selected = payload
    for part in path:
        if not isinstance(selected,dict) or part not in selected:
            raise ConnectorError('The selected collection path is absent from this public snapshot')
        selected = selected[part]
    values = selected if isinstance(selected,list) else [selected]
    if len(values)>200000:
        raise ConnectorError('Public collection exceeds the local 200000 row bound')
    records = []
    for item in values[:limit]:
        row = dict(item) if isinstance(item,dict) else {'value':item}
        record_type = 'world_monitor_public_collection_row' if isinstance(selected,list) else 'world_monitor_public_snapshot'
        records.append({**row,'event_time':None,'record_type':record_type,'world_monitor_key':key,
                        'provider_record':item})
    empty = not records
    warnings = ['Public cached secondary data; source timestamps, stale flags, missing values and heuristic scores remain provider assertions.',
                'This anonymous snapshot does not grant paid REST access or a complete historical archive. Historical publication availability remains unknown.']
    if empty:warnings.append('The selected public collection is valid but empty; zero observations are retained.')
    if len(values)>limit:warnings.append('The normalized table is limited; the complete bounded public response is retained unchanged.')
    if isinstance(payload,dict) and (payload.get('upstreamUnavailable') is True or payload.get('status') in {'unavailable','error','stale'}):
        warnings.append('The provider marks this group unavailable or stale. Its payload is retained as evidence, not a healthy live observation.')
    result = _receipt('world_monitor',URL,query,records,raw,datetime.now(timezone.utc).isoformat(),
                      credentials=credentials,scope='Explicit public bootstrap group: '+key,warnings=warnings)
    result['request']['selection']={'key':key,'collection_path':path,'limit':limit}
    result['provenance'].update(public_key=key,public_tier=tier,collection_path=path,
        matching_rows=len(values),normalized_rows=len(values[:limit]),empty_collection=empty,
        schema_validated=True,validated_empty_response=empty,
        table_kind='collection' if isinstance(selected,list) else 'snapshot_object',
        truncated=len(values)>limit,collections=_collections(payload),
        authentication='anonymous_no_cookies_or_keys',interface_source_commit=catalog['source_commit'],
        module_hashes={'world_monitor_data.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      'free_geospatial_data.py':hashlib.sha256(Path(__file__).with_name('free_geospatial_data.py').read_bytes()).hexdigest(),
                      'world_monitor_public.json':hashlib.sha256((Path(__file__).resolve().parents[1]/'data/world_monitor_public.json').read_bytes()).hexdigest()})
    return result


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if source_id!='world_monitor' or not isinstance(params,dict) or not isinstance(credentials,dict) or set(credentials)-{'api_key'}:
        raise ConnectorError('Use the World Monitor public snapshot/weather contract and optional saved api_key only')
    if params.get('mode')=='public_weather':return _weather(source_id,params,credentials)
    if params.get('mode')=='public_snapshot':return _snapshot(params,credentials)
    raise ConnectorError('Choose public_snapshot or public_weather; paid REST and imports remain separate')
