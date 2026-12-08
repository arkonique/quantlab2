"""Narrow GET-only market-data adapter to a user-authenticated local IBKR gateway.

The transport always connects to numeric 127.0.0.1, with TLS identity localhost.
It never logs in, initializes a brokerage session, accesses accounts or orders,
follows redirects, sends cookies, or requests a paid regulatory snapshot.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import http.client
import json
import math
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlencode

from .connectors import ConnectorError

SOURCE_ID="ibkr_gateway"
MAX_BYTES=8*1024*1024
_PATHS={"contracts":"/v1/api/trsrv/stocks","snapshot":"/v1/api/iserver/marketdata/snapshot", "history":"/v1/api/iserver/marketdata/history"}
_FIELDS=("31","55","58","70","71","84","85","86","87","88","6004","6008","6070","6509","7059")
_history_lock=threading.Lock()
_pace_lock=threading.Lock()
_next_request=0.
_next_history=0.


def _port(value):
    if isinstance(value,str) and re.fullmatch(r"[0-9]{1,5}",value):value=int(value)
    if type(value) is not int or not 1<=value<=65535:
        raise ConnectorError("Gateway port must be an integer in [1,65535]")
    return value


def _credentials(credentials):
    if not isinstance(credentials,dict) or set(credentials)-{"port","tls_certificate_sha256"}:
        raise ConnectorError("IBKR setup accepts only port and an optional TLS certificate SHA256; log in through IBKR locally")
    port=_port(credentials.get("port",5000))
    pin=credentials.get("tls_certificate_sha256","")
    if not isinstance(pin,str) or (pin and not re.fullmatch(r"[0-9a-fA-F]{64}",pin)):
        raise ConnectorError("tls_certificate_sha256 must be 64 hexadecimal characters")
    return port,pin.lower()


class _LoopbackConnection(http.client.HTTPSConnection):
    def __init__(self,port,pin="",observe_only=False):
        self._certificate_pin=pin
        self._observe_only=observe_only
        if pin or observe_only:
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.check_hostname=False
            context.verify_mode=ssl.CERT_NONE
        else:
            context=ssl.create_default_context()
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        super().__init__("localhost",port=port,timeout=15,context=context)

    def connect(self):
        # No DNS lookup, proxy, tunnel, environment URL or configurable host.
        plain=socket.create_connection(("127.0.0.1",self.port),timeout=self.timeout)
        try:
            self.sock=self._context.wrap_socket(plain,server_hostname="localhost")
            self.certificate_sha256=hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
            if self._certificate_pin and not hmac.compare_digest(self.certificate_sha256,self._certificate_pin):
                raise ConnectorError("Local gateway TLS certificate pin changed; no HTTP request was sent")
        except Exception:
            plain.close()
            if self.sock:self.sock.close()
            raise

    def request(self,*args,**kwargs):
        if self._observe_only:
            raise ConnectorError("Certificate inspection cannot send HTTP requests")
        return super().request(*args,**kwargs)


def inspect_certificate(port=5000):
    """Observe a loopback certificate fingerprint without trusting or saving it.

    This sends no HTTP request. Independently verify the fingerprint against the
    intended local gateway certificate before explicitly saving it in setup.
    """
    connection=_LoopbackConnection(_port(port),observe_only=True)
    try:
        connection.connect()
        return {"port":connection.port,"tls_certificate_sha256":connection.certificate_sha256,
                "trusted":False,"saved":False,"http_request_sent":False,
                "instruction":"Verify against the intended gateway certificate before saving this pin in setup"}
    except (OSError,ssl.SSLError) as exc:
        raise ConnectorError("Cannot inspect local IBKR gateway certificate; start the local gateway first") from exc
    finally:connection.close()


def _pace(history=False):
    global _next_request,_next_history
    with _pace_lock:
        now=time.monotonic()
        ready=max(_next_request,_next_history if history else now)
        if ready>now:time.sleep(ready-now)
        now=time.monotonic();_next_request=now+.2
        if history:_next_history=now+1.5


def _request_json(path,query,port,pin,history=False):
    if path not in _PATHS.values():raise ConnectorError("IBKR endpoint is not in the market-data allowlist")
    _pace(history)
    connection=_LoopbackConnection(port,pin)
    try:
        connection.connect()  # complete strict verification/pin check before GET
        connection.request("GET",path+"?"+urlencode(query),headers={"Accept":"application/json","User-Agent":"QuantLab2-read-only/0.3"})
        response=connection.getresponse()
        if 300<=response.status<400:raise ConnectorError("IBKR gateway redirects are refused")
        if response.status in (401,403):raise ConnectorError("IBKR gateway requires local interactive login/session initialization or market-data entitlement; QuantLab2 does not authenticate or query accounts")
        if response.status==429:raise ConnectorError("IBKR pacing limit reached; no automatic retry was sent")
        if response.status!=200:raise ConnectorError("IBKR gateway returned HTTP "+str(response.status))
        declared=response.getheader("Content-Length")
        if declared and (not declared.isdigit() or int(declared)>MAX_BYTES):raise ConnectorError("IBKR response exceeds the 8 MiB cap or has an invalid length")
        raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ConnectorError("IBKR response exceeds the 8 MiB cap")
        try:
            text=raw.decode("utf-8-sig")
            def finite_float(value):
                converted=float(value)
                if not math.isfinite(converted):raise ValueError("Nonfinite JSON")
                return converted
            payload=json.loads(text,parse_float=finite_float,
                               parse_constant=lambda value:(_ for _ in ()).throw(ValueError("Nonfinite JSON")))
        except (UnicodeError,ValueError):raise ConnectorError("IBKR gateway did not return finite JSON") from None
        if isinstance(payload,dict) and payload.get("error"):raise ConnectorError("IBKR gateway reported a request/session error; inspect its local interface")
        return payload,text,connection.certificate_sha256
    except ssl.SSLCertVerificationError as exc:
        raise ConnectorError("IBKR TLS verification failed; install a trusted localhost certificate or explicitly verify and save its SHA256 pin") from exc
    except (OSError,http.client.HTTPException) as exc:
        raise ConnectorError("Local IBKR gateway is unavailable; start it and complete local interactive login") from exc
    finally:connection.close()


def _conid(value):
    if type(value) is not int or not 0<value<=2**63-1:raise ConnectorError("conid must be a positive integer contract identifier")
    return value


def _number(value):
    if isinstance(value,bool):return None
    if isinstance(value,str):
        if not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",value):return None
        value=value.replace(",","")
    try:result=float(value)
    except (TypeError,ValueError,OverflowError):return None
    return result if math.isfinite(result) else None


def _timestamp(value):
    if type(value) is not int or value<=0:return None
    try:return datetime.fromtimestamp(value/1000,timezone.utc).isoformat()
    except (ValueError,OverflowError,OSError):return None


def fetch(params=None,credentials=None):
    params={} if params is None else params
    credentials={} if credentials is None else credentials
    if not isinstance(params,dict):raise ConnectorError("IBKR parameters must be an object")
    port,pin=_credentials(credentials)
    mode=params.get("mode","contracts")
    fields={"contracts":{"mode","symbols"},"snapshot":{"mode","conids"},
            "history":{"mode","conid","period","bar","outside_rth"}}
    if not isinstance(mode,str) or mode not in fields or set(params)-fields[mode]:raise ConnectorError("Unsupported IBKR mode or parameter; only contracts, snapshot and history are supported")
    if mode=="contracts":
        symbols=params.get("symbols",[])
        if not isinstance(symbols,list) or not 1<=len(symbols)<=20 or any(not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9. -]{0,19}",s) for s in symbols):
            raise ConnectorError("symbols must contain 1 to 20 explicit uppercase stock symbols")
        query={"symbols":",".join(symbols)}
    elif mode=="snapshot":
        conids=params.get("conids",[])
        if not isinstance(conids,list) or not 1<=len(conids)<=20:raise ConnectorError("conids must contain 1 to 20 contract identifiers")
        conids=[_conid(c) for c in conids]
        query={"conids":",".join(str(c) for c in conids),"fields":",".join(_FIELDS),"regsnapshot":"false"}
    else:
        period,bar=params.get("period","1m"),params.get("bar","1d")
        if not isinstance(period,str) or not re.fullmatch(r"[1-9][0-9]{0,2}(?:min|h|d|w|m|y)",period):raise ConnectorError("Invalid historical period")
        if bar not in {"1min","5min","15min","30min","1h","1d","1w","1m"}:raise ConnectorError("Unsupported historical bar width")
        outside=params.get("outside_rth",False)
        if type(outside) is not bool:raise ConnectorError("outside_rth must be boolean")
        query={"conid":_conid(params.get("conid")),"period":period,"bar":bar,"outsideRth":str(outside).lower(),"source":"Last"}
    acquired=mode!="history" or _history_lock.acquire(blocking=False)
    if not acquired:raise ConnectorError("Only one IBKR history request may run at a time")
    try:
        raw,raw_text,certificate=_request_json(_PATHS[mode],query,port,pin,history=mode=="history")
    finally:
        if mode=="history":_history_lock.release()
    now=datetime.now(timezone.utc).isoformat();records=[]
    warnings=["IBKR permissions and data subscriptions determine coverage; no new subscription or paid regulatory snapshot is requested.",
              "Historical publication/availability times are unknown; retrieval time is recorded separately and is not backfilled as release time."]
    if mode=="contracts":
        if not isinstance(raw,dict):raise ConnectorError("IBKR stock search response must be an object")
        for symbol in symbols:
            if not isinstance(raw.get(symbol,[]),list):raise ConnectorError("Invalid IBKR stock search result")
            for security in raw.get(symbol,[]):
                if not isinstance(security,dict) or not isinstance(security.get("contracts",[]),list):raise ConnectorError("Invalid IBKR security definition")
                for contract in security.get("contracts",[]):
                    if not isinstance(contract,dict):raise ConnectorError("Invalid IBKR contract definition")
                    records.append({"symbol":symbol,"name":security.get("name"),"asset_class":security.get("assetClass"),
                                    "conid":_conid(contract.get("conid")),"exchange":contract.get("exchange"),
                                    "is_us":contract.get("isUS"),"event_time":now,"available_at":None,
                                    "identity_quality":"current broker contract lookup; no historical symbol mapping inferred"})
        warnings.append("Choose the correct exchange/conid explicitly; symbol search can return multiple listings.")
    elif mode=="snapshot":
        if not isinstance(raw,list):raise ConnectorError("IBKR snapshot response must be a list")
        for item in raw:
            if item is None:continue
            if not isinstance(item,dict):raise ConnectorError("Invalid IBKR snapshot row")
            conid=_conid(item.get("conid",item.get("6008")))
            if conid not in conids:raise ConnectorError("IBKR returned an unrequested contract identifier")
            availability=str(item.get("6509",""));code=availability[:1]
            quote_time=_timestamp(item.get("_updated"))
            values={field:item[field] for field in _FIELDS if field in item}
            record={"conid":conid,"symbol":item.get("55"),"event_time":quote_time,"quote_timestamp_ms":item.get("_updated"),
                    "available_at":None,"market_data_availability":availability,"delayed":code in {"D","Y"},
                    "frozen":code in {"Z","Y"},"realtime_reported":code=="R","timestamp_missing":quote_time is None,
                    "last_price":_number(item.get("31")),"bid":_number(item.get("84")),"ask":_number(item.get("86")),
                    "bid_size":_number(item.get("88")),"ask_size":_number(item.get("85")),"quote_fields":values}
            record["incomplete"]=quote_time is None or not any(record[k] is not None for k in ("last_price","bid","ask"))
            records.append(record)
        if not records or any(r["incomplete"] for r in records):warnings.append("Snapshot may be pre-flight/incomplete: initialize the session in IBKR and request again later; missing timestamps or prices were not fabricated.")
        if any(r["delayed"] or r["frozen"] for r in records):warnings.append("Provider marks one or more quotes delayed or frozen; do not treat them as current executable prices.")
        if any(not r["market_data_availability"] for r in records):warnings.append("Market-data availability metadata is missing; real-time entitlement is unverified.")
        if set(conids)-{r["conid"] for r in records}:warnings.append("Some requested contract identifiers were not returned; no substitute quote was created.")
    else:
        if not isinstance(raw,dict) or not isinstance(raw.get("data"),list):raise ConnectorError("IBKR history response must contain data bars")
        if len(raw["data"])>10000:raise ConnectorError("IBKR history exceeds 10,000 bars; narrow the request")
        for bar in raw["data"]:
            if not isinstance(bar,dict):raise ConnectorError("Invalid IBKR history row")
            timestamp=_timestamp(bar.get("t"))
            ohlc={key:_number(bar.get(field)) for key,field in (("open","o"),("high","h"),("low","l"),("close","c"))}
            if timestamp is None or any(value is None for value in ohlc.values()):raise ConnectorError("IBKR history has missing/invalid timestamp or OHLC values")
            if ohlc["high"]<max(ohlc["open"],ohlc["low"],ohlc["close"]) or ohlc["low"]>min(ohlc["open"],ohlc["high"],ohlc["close"]):raise ConnectorError("IBKR OHLC range is inconsistent")
            records.append({"conid":query["conid"],"symbol":raw.get("symbol"),"event_time":timestamp,"bar_timestamp_ms":bar["t"],
                            "available_at":None,**ohlc,"volume_raw":bar.get("v"),"volume_factor":raw.get("volumeFactor"),
                            "market_data_delay_raw":raw.get("mktDataDelay"),"market_data_availability":raw.get("mdAvailability"),
                            "bar_length_seconds":raw.get("barLength"),"outside_regular_hours":raw.get("outsideRth")})
        warnings.append("Bar timestamp and volume are retained in provider units; bar finalization/publication time and corporate-action adjustment basis are not inferred.")
        if _number(raw.get("mktDataDelay")) not in (None,0):warnings.append("Provider reports a nonzero market-data delay; its raw delay metadata is retained.")
    for record in records:record.update(source_id=SOURCE_ID,retrieved_at=now,known_from=now)
    return {"source_id":SOURCE_ID,"fetched_at":now,"records":records,"raw":raw_text,"warnings":warnings,
            "request":{"url":f"https://localhost:{port}"+_PATHS[mode],"method":"GET","params":query},
            "provenance":{"adapter":"local IBKR Client Portal Gateway GET-only allowlist","tls_mode":"explicit_certificate_pin" if pin else "system_trust",
                          "peer_certificate_sha256":certificate,"numeric_peer":"127.0.0.1","mode":mode,
                          "manual_login_required":True,"live_account_validation":"not established by adapter code or fixtures"}}
