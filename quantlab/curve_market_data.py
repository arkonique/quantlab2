"""Received published OIS discount/projection curves, distinct from par quotes.

Eurex records retain exact maturity dates and original S/Z values. Bank of
England spot-curve horizons are retained as published year coordinates; short
and whole fitted segments are separate curves. No government curve, fixing,
instantaneous forward or IBOR curve is silently substituted for OIS discounting.
"""
from __future__ import annotations

import base64
import csv
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
import gzip
import hashlib
from html.parser import HTMLParser
import io
import json
import math
from pathlib import Path
import re
from urllib import request as http_request,error as http_error
from urllib.parse import urljoin
import zipfile

from .connectors import ConnectorError,_request,_PublicHTTPSHandler,_NoRedirect
from . import international_rates_data
from .store import utcnow

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
SOURCE_IDS=frozenset({"eurex_curves","boe_ois_curve","bluegamma_curves","atlantis_cad_ois"})
EUREX_PAGE="https://www.eurex.com/ec-en/clear/eurex-otc-clear/settlement-prices"
EUREX_DOCS=EUREX_PAGE
EUREX_TERMS="https://www.eurex.com/ec-en/disclaimer"
BOE_PAGE="https://www.bankofengland.co.uk/statistics/yield-curves"
BOE_LATEST="https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/latest-yield-curve-data.zip"
BOE_METHOD="https://www.bankofengland.co.uk/statistics/yield-curves/terminology-and-concepts"
BLUEGAMMA_URL="https://api.bluegamma.io/v1/discount_curve"
BLUEGAMMA_DOCS="https://www.bluegamma.io/documentation/integrations/api/api-reference#discount-curve"
MAX_EUREX_BYTES=72*1024*1024
MAX_BINARY_BYTES=8*1024*1024
_EUREX_FILE=re.compile(r"^https://www\.eurex\.com/resource/blob/\d+/[A-Za-z0-9]+/data/settlement-prices_(\d{8})\.csv$")

# These identities were observed in the administrator's published CSV. The
# ESTR/SARON/SONIA/TONAR mapping is explicit, and IBOR pseudo-discounts retain a
# separate projection role. Other report entries include inflation and FX data.
EUREX_CURVES={
    "USD.SOFR.1D":("USD","USD-SOFR","discount",360),
    "EUR.ESTR.1D":("EUR","EUR-ESTR","discount",360),
    "GBP.SONIA.1D":("GBP","GBP-SONIA","discount",365),
    "JPY.TONAR.1D":("JPY","JPY-TONA","discount",365),
    "CHF.SARON.1D":("CHF","CHF-SARON","discount",360),
    "EUR.EURIBOR.1M":("EUR","EUR-EURIBOR-1M","projection",360),
    "EUR.EURIBOR.3M":("EUR","EUR-EURIBOR-3M","projection",360),
    "EUR.EURIBOR.6M":("EUR","EUR-EURIBOR-6M","projection",360),
    "EUR.EURIBOR.1Y":("EUR","EUR-EURIBOR-12M","projection",360),
}
EUREX_DISCOUNT={spec[0]:identifier for identifier,spec in EUREX_CURVES.items() if spec[2]=="discount"}
EUREX_ZERO_FREQUENCIES={"EUR.EURIBOR.1M":12,"EUR.EURIBOR.3M":4,"EUR.EURIBOR.6M":2,"EUR.EURIBOR.1Y":1}
BLUEGAMMA_INDICES={"SOFR":("USD","USD-SOFR"),"ESTR":("EUR","EUR-ESTR"),
    "SONIA":("GBP","GBP-SONIA"),"TONAR":("JPY","JPY-TONA"),"SARON":("CHF","CHF-SARON"),
    "CORRA":("CAD","CAD-CORRA"),"AONIA":("AUD","AUD-AONIA"),
    # OCR is the contractual NZIONA benchmark. Realised NZONIA remains distinct.
    "OCR":("NZD","NZD-NZIONA"),"NZONIA":("NZD","NZD-NZONIA")}
BLUEGAMMA_DEFAULT={currency:name for name,(currency,_) in BLUEGAMMA_INDICES.items() if name!="NZONIA"}


def _day(value,label="date"):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):raise ValueError(label+" must be YYYY-MM-DD")
    return date.fromisoformat(value)


def _instant(value):
    if not isinstance(value,str):raise ValueError("fetched_at must be a timezone-bearing ISO instant")
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    if result.tzinfo is None:raise ValueError("fetched_at requires a timezone")
    return result.astimezone(timezone.utc)


def _number(value,label):
    if isinstance(value,bool):raise ValueError(label+" must be finite numeric data")
    try:result=float(value)
    except (ValueError,TypeError,OverflowError):raise ValueError(label+" must be finite numeric data") from None
    if not math.isfinite(result):raise ValueError(label+" must be finite numeric data")
    return result


def _quantum(value):
    try:result=Decimal(str(value))
    except InvalidOperation:raise ValueError("Invalid published numeric precision") from None
    if not result.is_finite():raise ValueError("Invalid published numeric precision")
    return float(Decimal(10)**result.as_tuple().exponent)/2


def _eurex_identity(currency,curve_id):
    if not isinstance(currency,str) or currency not in EUREX_DISCOUNT:raise ValueError("The public Eurex report has supported OIS curves only for USD, EUR, GBP, JPY and CHF; CAD/AUD/NZD are not substituted")
    curve_id=EUREX_DISCOUNT[currency] if curve_id is None else curve_id
    if not isinstance(curve_id,str) or curve_id not in EUREX_CURVES or EUREX_CURVES[curve_id][0]!=currency:raise ValueError("Select an explicitly supported same-currency Eurex curve identity")
    return curve_id,EUREX_CURVES[curve_id]


def _provenance():
    return {"module_hashes":{"curve_market_data.py":_SOURCE_HASH,
        "international_rates_data.py":international_rates_data._SOURCE_HASH},
        "adapter_sha256":_SOURCE_HASH,"original_publication_vintage_verified":False,
        "availability_basis":"actual completed snapshot receipt, not inferred source evaluation time",
        "native_time_basis":"ACT/365F","native_interpolation":"explicit log-linear discount factors; no claim to administrator's unpublished continuous interpolation"}


def normalize_eurex(raw_csv,*,currency="EUR",curve_id=None,fetched_at,request,evaluation_date=None,landing_page=None):
    curve_id,(currency,index,role,basis)=_eurex_identity(currency,curve_id)
    frequency=EUREX_ZERO_FREQUENCIES.get(curve_id)
    instant=_instant(fetched_at)
    if isinstance(raw_csv,bytes):
        if len(raw_csv)>MAX_EUREX_BYTES:raise ValueError("Eurex report exceeds the bounded 72 MiB limit")
        try:text=raw_csv.decode("utf-8-sig")
        except UnicodeError:raise ValueError("Eurex CSV must be UTF-8") from None
        original=raw_csv
    elif isinstance(raw_csv,str):
        original=raw_csv.encode("utf-8")
        if len(original)>MAX_EUREX_BYTES:raise ValueError("Eurex report exceeds the bounded 72 MiB limit")
        text=raw_csv.lstrip("\ufeff")
    else:raise ValueError("Eurex CSV must be bounded text or original bytes")
    reader=csv.DictReader(io.StringIO(text,newline=""))
    required={"Value DateTime","Curve ID","Maturity Offset","Maturity Date","Value Type","Value"}
    if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not required<=set(reader.fieldnames):raise ValueError("Unexpected Eurex curve report schema")
    nodes={};timestamps=set();row_count=0
    for row in reader:
        row_count+=1
        if row_count>1000000:raise ValueError("Eurex report exceeds the bounded row limit")
        if None in row or None in row.values():raise ValueError("Malformed Eurex CSV row")
        if row["Curve ID"]!=curve_id:continue
        try:
            source_time=datetime.strptime(row["Value DateTime"],"%Y-%m-%d %H:%M:%S")
            maturity=datetime.strptime(row["Maturity Date"],"%Y-%m-%d %H:%M:%S")
        except ValueError:raise ValueError("Invalid Eurex valuation/maturity timestamp") from None
        if maturity.time()!=datetime.min.time():raise ValueError("Eurex maturity time must be midnight")
        source_day=source_time.date()
        # All supported report currencies are at most UTC+9; this is only a
        # conservative effective-date bound, not an asserted publication time.
        if source_day>(instant+timedelta(hours=9)).date():raise ValueError("Eurex evaluation date is after received market-date boundary")
        timestamps.add(row["Value DateTime"])
        if not re.fullmatch(r"\d+",row["Maturity Offset"]):raise ValueError("Eurex maturity offset must be nonnegative integer days")
        offset=int(row["Maturity Offset"])
        if offset!=(maturity.date()-source_day).days or offset>200*366:raise ValueError("Eurex maturity offset disagrees with exact dates or exceeds horizon")
        kind=row["Value Type"]
        if kind not in {"S","Z"}:raise ValueError("Unsupported value type in selected Eurex rate curve")
        node=nodes.setdefault(offset,{"node_date":maturity.date().isoformat(),"source_time":row["Value DateTime"]})
        if kind in node:raise ValueError("Duplicate Eurex curve/value-type/maturity observation")
        node[kind]=_number(row["Value"],"published Eurex "+kind);node[kind+"_text"]=row["Value"]
        node[kind+"_fact_time"]=row.get("Fact DateTime")
    if len(timestamps)!=1 or not nodes or len(nodes)>50000:raise ValueError("Require one complete bounded Eurex curve snapshot")
    source_stamp=next(iter(timestamps));curve_date=source_stamp[:10]
    if evaluation_date is not None and _day(evaluation_date).isoformat()!=curve_date:raise ValueError("Requested Eurex file date disagrees with source snapshot")
    records=[]
    for offset,node in sorted(nodes.items()):
        if set(node)&{"S","Z"}!={"S","Z"}:raise ValueError("Eurex discount and zero observations must pair at every selected maturity")
        df,z=node["S"],node["Z"]
        if not 0<df<1e100 or abs(z)>10:raise ValueError("Invalid Eurex discount factor or decimal zero rate")
        tau=offset/basis
        def source_discount(rate):
            return math.exp(-frequency*math.log1p(rate/frequency)*tau) if frequency else math.exp(-rate*tau)
        try:low=source_discount(z+_quantum(node["Z_text"]));high=source_discount(z-_quantum(node["Z_text"]))
        except (ValueError,OverflowError):raise ValueError("Eurex zero/discount pair exceeds numerical bounds") from None
        allowance=_quantum(node["S_text"])+64*math.ulp(max(1.,df,low,high))
        if frequency:
            # A producer may evaluate pow(1+z/f, -f*t), whose rounded base
            # amplifies at long horizons. Bound that one-addition error rather
            # than applying an unrelated flat market-fit tolerance.
            base=1+z/frequency
            allowance+=2*math.ulp(base)*frequency*tau*max(df,low,high)/base
        if not low-allowance<=df<=high+allowance:raise ValueError("Eurex published discount/zero pair fails its exact date/day-count/precision identity")
        if offset==0 and abs(df-1)>allowance:raise ValueError("Eurex zero-time discount factor must be one")
        native_time=offset/365
        records.append({"record_type":"curve_node","source_id":"eurex_curves","source_reference":request["url"],
            "currency":currency,"index":index,"curve_id":curve_id,"curve_role":role,"curve_date":curve_date,
            "source_curve_timestamp":source_stamp,"source_curve_timezone":None,"node_date":node["node_date"],
            "node_time_years":native_time,"native_time_basis":"ACT/365F","discount_factor":df,
            "zero_rate":-math.log(df)/native_time if native_time else None,"rate_compounding":"continuous",
            "source_zero_rate":z,"source_zero_day_count":"ACT/"+str(basis),"source_maturity_offset_days":offset,
            "source_zero_compounding":"periodic" if frequency else "continuous","source_zero_compounding_frequency":frequency,
            "source_precision":{"discount_text":node["S_text"],"zero_text":node["Z_text"]},
            "source_fact_timestamps":{"S":node["S_fact_time"],"Z":node["Z_fact_time"]},
            "quality_scope":"clearing_settlement_curve","event_time":curve_date,"available_at":fetched_at,"retrieved_at":fetched_at})
    raw={"format":"gzip+base64","media_type":"text/csv","uncompressed_bytes":len(original),
         "uncompressed_sha256":hashlib.sha256(original).hexdigest(),"payload":base64.b64encode(gzip.compress(original,compresslevel=6,mtime=0)).decode("ascii")}
    if landing_page is not None:raw["landing_page"]=landing_page
    return {"source_id":"eurex_curves","records":records,"raw":raw,"request":request,"fetched_at":fetched_at,
        "provenance":{**_provenance(),"provider":"Eurex Clearing","currency":currency,"index":index,"curve_id":curve_id,"curve_role":role,
            "curve_date":curve_date,"source_curve_timestamp":source_stamp,"source_curve_timezone":None,
            "source_family":"clearing_settlement_discount_factors" if role=="discount" else "clearing_settlement_projection_pseudo_discounts",
            "quality_scope":"clearing_settlement_curve","original_csv_sha256":raw["uncompressed_sha256"],
            "source_row_count":row_count,"source_zero_day_count":"ACT/"+str(basis),"paired_zero_discount_identity_verified":True,
            "source_zero_compounding":"periodic" if frequency else "continuous","source_zero_compounding_frequency":frequency,
            "collateral_currency":"not separately encoded in the public report; administrator curve identity retained",
            "source_methodology":EUREX_DOCS,"terms_url":EUREX_TERMS,"rights_scope":"Public website permits a personal non-commercial informational copy subject to its terms; no commercial redistribution permission is asserted."},
        "warnings":["Published clearing settlement curve nodes are derived administrator outputs, not independent executable bid/ask par quotes.",
            "No collateral currency is guessed from a currency label. The source curve ID, role and administrator context remain explicit.",
            "The source timestamp lacks a declared timezone; it is retained as a label and never substituted for actual receipt availability.",
            "Native continuous ACT/365F zeros are derived from the exact published discount factors; source zeros retain their own basis.",
            "Use beyond personal non-commercial research or redistribution may require additional source permission; source tables stay local."]}


def normalize_boe(binary,*,fetched_at,request,segment="whole",evaluation_date=None):
    instant=_instant(fetched_at)
    if not isinstance(segment,str) or segment not in {"whole","short"}:raise ValueError("BoE OIS segment must be whole or short; distinct fitted segments are not merged")
    if not isinstance(binary,bytes) or len(binary)>MAX_BINARY_BYTES:raise ValueError("BoE current ZIP exceeds the bounded 8 MiB limit")
    with zipfile.ZipFile(io.BytesIO(binary)) as archive:
        entries=archive.infolist()
        if len(entries)>50 or sum(e.file_size for e in entries)>32*1024*1024 or len({e.filename for e in entries})!=len(entries):raise ValueError("BoE ZIP exceeds bounded archive constraints")
        names=[e.filename for e in entries if e.filename=="OIS daily data current month.xlsx"]
        if len(names)!=1:raise ValueError("BoE ZIP must contain the exact OIS current-month workbook; gilt or inflation files are not substitutes")
        workbook=archive.read(names[0])
    title="UK OIS spot curve"+(", short end" if segment=="short" else "")
    selected=[]
    for name,table,epoch in international_rates_data._xlsx_tables(workbook):
        if any(row.get(1,"").strip()==title for row in table):selected.append((name,table,epoch))
    if len(selected)!=1:raise ValueError("BoE workbook lacks one exact selected OIS spot worksheet; instantaneous forwards are not spot yields")
    name,table,epoch=selected[0]
    year_headers=[row for row in table if row.get(0,"").strip()=="years:"]
    if len(year_headers)!=1:raise ValueError("BoE spot worksheet requires a unique published year-horizon row")
    columns={column:_number(value,"published BoE year horizon") for column,value in year_headers[0].items() if column and value.strip()}
    if not columns or any(not 0<t<=200 for t in columns.values()) or len(set(columns.values()))!=len(columns):raise ValueError("Invalid or repeated BoE horizon coordinates")
    available={}
    for row in table:
        rawday=row.get(0,"").strip()
        if not re.fullmatch(r"\d{1,6}",rawday):continue
        day=epoch+timedelta(days=int(rawday))
        if day>(instant+timedelta(hours=1)).date():raise ValueError("BoE curve date is after receipt's conservative London date boundary")
        if day.isoformat() in available:raise ValueError("Duplicate BoE curve valuation date")
        available[day.isoformat()]=row
    if not available:raise ValueError("BoE selected worksheet contains no dated curves")
    curve_date=_day(evaluation_date).isoformat() if evaluation_date is not None else max(available)
    if curve_date not in available:raise ValueError("Requested date is absent from the exact BoE current workbook; no different date is substituted")
    row=available[curve_date];curve_id="GBP.SONIA.BOE."+segment.upper();records=[]
    for column,horizon in sorted(columns.items(),key=lambda pair:pair[1]):
        value=row.get(column,"").strip()
        if value in {"","..","NA","N/A"}:continue
        rate=_number(value,"BoE continuous annual percentage zero")/100
        if abs(rate)>10:raise ValueError("BoE zero rate exceeds supported decimal bounds")
        try:df=math.exp(-rate*horizon)
        except OverflowError:raise ValueError("BoE rate/horizon exceeds numerical bounds") from None
        if not 0<df<1e100:raise ValueError("BoE discount factor exceeds supported bounds")
        records.append({"record_type":"curve_node","source_id":"boe_ois_curve","source_reference":request["url"],"currency":"GBP",
            "index":"GBP-SONIA","curve_id":curve_id,"curve_role":"discount","curve_date":curve_date,"node_date":None,
            "node_time_years":horizon,"native_time_basis":"ACT/365F","discount_factor":df,"zero_rate":rate,"rate_compounding":"continuous",
            "source_zero_rate_percent":_number(value,"published BoE rate"),"source_precision":{"zero_rate_percent_text":value,"year_horizon_text":year_headers[0][column]},
            "source_segment":segment,"quality_scope":"official_fitted_ois_curve","event_time":curve_date,"available_at":fetched_at,"retrieved_at":fetched_at})
    if not records or len(records)>500:raise ValueError("BoE selected curve has no bounded observed spot nodes")
    raw={"format":"zip+base64","payload":base64.b64encode(binary).decode("ascii"),"uncompressed_sha256":hashlib.sha256(binary).hexdigest()}
    return {"source_id":"boe_ois_curve","records":records,"raw":raw,"request":request,"fetched_at":fetched_at,
        "provenance":{**_provenance(),"provider":"Bank of England","currency":"GBP","index":"GBP-SONIA","curve_id":curve_id,"curve_role":"discount",
            "curve_date":curve_date,"source_segment":segment,"source_family":"official_fitted_sonia_ois_zero_curve","quality_scope":"official_fitted_ois_curve",
            "workbook_member":names[0],"workbook_sha256":hashlib.sha256(workbook).hexdigest(),"worksheet":name,"available_curve_dates":sorted(available),
            "source_zero_day_count":"ACT/365","source_rate_units":"annual percent, continuously compounded","source_methodology":BOE_METHOD,
            "node_coordinate_basis":"Source year-horizon coordinates retained exactly; no integer-day or calendar-maturity date is invented."},
        "warnings":["This is the Bank's estimated SONIA OIS spot curve, not executable par quotes or a government-bond yield curve.",
            "Short and whole fitted segments can differ at overlapping horizons. They remain separate selectable curves and are never silently stitched.",
            "Published year coordinates are retained. A fractional-year node has no invented contractual maturity date.",
            "Original source instruments and fitting decisions are not publicly disclosed; local interpolation and receipt-date rebasing are explicit model assumptions.",
            "The current-month bundle can contain earlier business dates and revisions; absence of an exact requested date fails instead of falling back."]}


class _Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":self.links.extend(value for key,value in attrs if key=="href" and isinstance(value,str))


def _bluegamma_identity(currency,index):
    if not isinstance(currency,str) or currency not in BLUEGAMMA_DEFAULT:raise ValueError("Unsupported BlueGamma curve currency")
    index=BLUEGAMMA_DEFAULT[currency] if index is None else index
    if not isinstance(index,str) or index not in BLUEGAMMA_INDICES or BLUEGAMMA_INDICES[index][0]!=currency:raise ValueError("BlueGamma source index must match the exact selected currency and overnight benchmark")
    return index,BLUEGAMMA_INDICES[index][1]


def _provider_utc(value,label):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})?",value):raise ValueError(label+" must be an ISO timestamp")
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    # This interpretation is declared by the API, rather than inferred from
    # the user's machine timezone. Original timestamp text remains in raw data.
    if result.tzinfo is None:result=result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _json_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("Repeated JSON field in provider response")
        result[key]=value
    return result


def normalize_bluegamma(raw_text,*,currency="CAD",index=None,fetched_at,request,evaluation_date=None):
    source_index,index=_bluegamma_identity(currency,index);instant=_instant(fetched_at)
    if not isinstance(raw_text,str) or len(raw_text.encode("utf-8"))>MAX_BINARY_BYTES:raise ValueError("BlueGamma JSON exceeds bounded text constraints")
    try:
        data=json.loads(raw_text,object_pairs_hook=_json_pairs,parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite provider JSON number")))
        precision=json.loads(raw_text,parse_float=str,parse_int=str)
    except (json.JSONDecodeError,RecursionError):raise ValueError("Invalid BlueGamma discount-curve JSON") from None
    if not isinstance(data,dict) or data.get("index")!=source_index or ("currency" in data and data["currency"]!=currency):raise ValueError("BlueGamma response benchmark/currency disagrees with the exact requested identity")
    calculation=_provider_utc(data.get("valuation_time"),"BlueGamma valuation_time")
    if calculation>instant+timedelta(minutes=1):raise ValueError("BlueGamma valuation timestamp is after actual receipt beyond clock tolerance")
    curve_date=calculation.date().isoformat()
    if evaluation_date is not None and _day(evaluation_date).isoformat()!=curve_date:raise ValueError("BlueGamma did not return the exact requested valuation date")
    source_market=data.get("timestamp")
    if source_market is not None and _provider_utc(source_market,"BlueGamma timestamp")>calculation+timedelta(minutes=1):raise ValueError("BlueGamma underlying market timestamp is after calculation time")
    start=_day(data.get("start_date"),"BlueGamma start_date");end=_day(data.get("end_date"),"BlueGamma end_date")
    if start.isoformat()!=curve_date or end<=start or (end-start).days>200*366:raise ValueError("BlueGamma curve must be anchored at valuation date with a bounded future end date")
    query=request.get("params",{})
    if not isinstance(query,dict):raise ValueError("BlueGamma request metadata must retain an object of safe query parameters")
    if query.get("index",source_index)!=source_index:raise ValueError("BlueGamma request metadata has a different benchmark")
    if query.get("start_date","0D") not in {"0D",curve_date}:raise ValueError("BlueGamma request start must be 0D or the exact valuation date")
    if query.get("is_end_of_month",False) is not False or data.get("is_end_of_month") is not False:raise ValueError("BlueGamma adapter requires explicit unadjusted end-of-month=false scheduling")
    frequency=data.get("frequency")
    if not isinstance(frequency,str) or not re.fullmatch(r"[1-9]\d{0,3}[DWMY]",frequency) or query.get("frequency",frequency)!=frequency:raise ValueError("BlueGamma frequency echo disagrees with the requested schedule")
    requested_end=query.get("end_date")
    if isinstance(requested_end,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",requested_end) and _day(requested_end)!=end:raise ValueError("BlueGamma end date echo disagrees with the absolute requested date")
    requested_valuation=query.get("valuation_time")
    if requested_valuation is not None:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}",requested_valuation):
            if requested_valuation!=curve_date:raise ValueError("BlueGamma response has a different requested valuation date")
        elif _provider_utc(requested_valuation,"requested valuation_time")!=calculation:raise ValueError("BlueGamma response has a different requested valuation instant")
    nodes=data.get("curve")
    if not isinstance(nodes,list) or not 2<=len(nodes)<=50000:raise ValueError("BlueGamma curve requires a bounded schedule with an explicit zero-time anchor")
    records=[];previous=None
    for item,raw_item in zip(nodes,precision["curve"]):
        if not isinstance(item,dict) or set(item)!={"date","discount_factor"}:raise ValueError("Unexpected BlueGamma discount-factor point schema")
        node_day=_day(item["date"],"BlueGamma point date")
        if not start<=node_day<=end or (previous is not None and node_day<=previous):raise ValueError("BlueGamma point dates must be strictly increasing within exact declared bounds")
        df=_number(item["discount_factor"],"BlueGamma discount_factor")
        if not 0<df<1e100:raise ValueError("BlueGamma discount factors must be positive and bounded")
        offset=(node_day-start).days;horizon=offset/365
        if not offset and abs(df-1)>1e-12:raise ValueError("BlueGamma valuation-date discount factor must equal one")
        records.append({"record_type":"curve_node","source_id":"bluegamma_curves","source_reference":request["url"],
            "currency":currency,"index":index,"source_index":source_index,"curve_id":"BLUEGAMMA."+currency+"."+source_index,
            "curve_role":"discount","curve_date":curve_date,"source_curve_timestamp":data["valuation_time"],"source_curve_timezone":"UTC (declared by provider)",
            "source_market_timestamp":source_market,"node_date":node_day.isoformat(),"node_time_years":horizon,"native_time_basis":"ACT/365F",
            "discount_factor":df,"zero_rate":-math.log(df)/horizon if horizon else None,"rate_compounding":"continuous",
            "source_precision":{"discount_factor_text":str(raw_item["discount_factor"])},"quality_scope":"vendor_derived_discount_curve",
            "event_time":curve_date,"available_at":fetched_at,"retrieved_at":fetched_at})
        previous=node_day
    if records[0]["node_date"]!=start.isoformat() or records[-1]["node_date"]!=end.isoformat():raise ValueError("BlueGamma point schedule does not include both exact declared endpoints")
    raw_hash=hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    return {"source_id":"bluegamma_curves","records":records,"raw":raw_text,"request":request,"fetched_at":fetched_at,
        "provenance":{**_provenance(),"provider":"BlueGamma","currency":currency,"index":index,"source_index":source_index,
            "curve_id":"BLUEGAMMA."+currency+"."+source_index,"curve_role":"discount","curve_date":curve_date,
            "source_family":"vendor_derived_overnight_discount_curve","quality_scope":"vendor_derived_discount_curve",
            "source_curve_timestamp":data["valuation_time"],"source_market_timestamp":source_market,
            "source_timestamp_timezone_basis":"UTC explicitly declared by provider documentation, including naive example timestamps",
            "frequency":frequency,"is_end_of_month":False,"original_json_sha256":raw_hash,"source_methodology":BLUEGAMMA_DOCS,
            "collateral_currency":"not separately encoded in response; exact provider overnight index retained",
            "access_scope":"API key required; a 14-day trial is time-limited, not permanent free access"},
        "warnings":["Provider-derived discount-factor schedule, not independent executable bid/ask calibration instruments.",
            "Actual snapshot receipt controls information availability; vendor valuation and market timestamps remain separate declarations.",
            "Provider schedule is retained exactly. Its undisclosed interpolation and source-instrument coverage are not independently verified.",
            "OCR is the NZIONA contractual benchmark; separately selected NZONIA is not relabelled OCR or admitted to an OCR profile.",
            "BlueGamma API access needs an entitled key; the free trial expires after 14 days. Commercial use and redistribution depend on provider terms."]}


def _download(url,maximum):
    if url!=BOE_LATEST and not _EUREX_FILE.fullmatch(url):raise ValueError("Unexpected published-curve download endpoint")
    req=http_request.Request(url,headers={"User-Agent":"QuantLab2 public-research-client","Accept":"application/octet-stream","Accept-Encoding":"identity"})
    opener=http_request.build_opener(http_request.ProxyHandler({}),_PublicHTTPSHandler(),_NoRedirect())
    try:
        with opener.open(req,timeout=30) as response:
            size=response.headers.get("Content-Length")
            if size and int(size)>maximum:raise ConnectorError("Published curve response exceeds bounded download limit")
            payload=response.read(maximum+1)
        if len(payload)>maximum:raise ConnectorError("Published curve response exceeds bounded download limit")
        return payload
    except http_error.HTTPError as exc:
        status=exc.code;exc.close();raise ConnectorError(f"Published curve source returned HTTP {status}; check source access") from None
    except (http_error.URLError,TimeoutError,OSError):raise ConnectorError("Published curve source could not be reached") from None


def fetch(source_id,params=None,credentials=None):
    if not isinstance(source_id,str) or source_id not in SOURCE_IDS:raise ValueError("Unknown published curve source")
    if source_id=="atlantis_cad_ois":
        from .atlantis_curve_data import fetch as fetch_atlantis
        return fetch_atlantis(source_id,params,credentials)
    if params is None:params={}
    if not isinstance(params,dict):raise ValueError("Published curve parameters must be an object")
    if credentials is None:credentials={}
    if not isinstance(credentials,dict):raise ValueError("Published curve credentials must be an object")
    requested=params.get("date")
    if requested is not None:_day(requested)
    if source_id=="bluegamma_curves":
        if set(params)-{"date","currency","index","start_date","end_date","frequency","valuation_time","is_end_of_month"}:raise ValueError("Unsupported BlueGamma curve parameter")
        if requested is not None and "valuation_time" in params:raise ValueError("Select either date or valuation_time, not both")
        currency=params.get("currency","CAD");source_index,_=_bluegamma_identity(currency,params.get("index"))
        token=credentials.get("api_key")
        if not isinstance(token,str) or not token.strip() or len(token)>4096 or any(ord(c)<33 or ord(c)>126 for c in token):raise ConnectorError("Add your BlueGamma API key in masked Connections setup; a time-limited trial or entitled plan is required")
        if params.get("start_date","0D")!="0D" or params.get("is_end_of_month",False) is not False:raise ValueError("BlueGamma source requires start_date=0D and is_end_of_month=false")
        end=params.get("end_date","30Y");frequency=params.get("frequency","1M")
        if not isinstance(end,str) or not (re.fullmatch(r"[1-9]\d{0,2}[DWMY]",end) or re.fullmatch(r"\d{4}-\d{2}-\d{2}",end)):raise ValueError("BlueGamma end_date must be a bounded positive tenor or exact date")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}",end):_day(end)
        if not isinstance(frequency,str) or not re.fullmatch(r"[1-9]\d{0,2}[DWMY]",frequency):raise ValueError("BlueGamma frequency must be a positive bounded tenor")
        query={"index":source_index,"start_date":"0D","end_date":end,"frequency":frequency,"is_end_of_month":False}
        valuation=params.get("valuation_time",requested)
        if valuation is not None:
            if isinstance(valuation,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",valuation):_day(valuation)
            else:_provider_utc(valuation,"requested valuation_time")
            query["valuation_time"]=valuation
        started=utcnow()
        # Request metadata and raw archives never contain request headers. The
        # key stays in the HTTPS header, never a query string, log or dataset.
        raw=_request(BLUEGAMMA_URL,query={key:("false" if value is False else value) for key,value in query.items()},headers={"x-api-key":token},text=True)
        if token in raw:raise ConnectorError("Provider response unexpectedly contained credential material; no data were retained")
        result=normalize_bluegamma(raw,currency=currency,index=source_index,fetched_at=utcnow(),
            request={"url":BLUEGAMMA_URL,"method":"GET","params":query},evaluation_date=requested)
        result["provenance"]["request_started_at"]=started;return result
    if source_id=="boe_ois_curve":
        if set(params)-{"date","segment","currency"} or params.get("currency","GBP")!="GBP":raise ValueError("BoE OIS parameters: date, whole/short segment and GBP currency")
        segment=params.get("segment","whole")
        if not isinstance(segment,str) or segment not in {"whole","short"}:raise ValueError("BoE OIS segment must be whole or short")
        started=utcnow();payload=_download(BOE_LATEST,MAX_BINARY_BYTES)
        result=normalize_boe(payload,fetched_at=utcnow(),request={"url":BOE_LATEST,"method":"GET","requested_date":requested,"segment":segment},segment=segment,evaluation_date=requested)
        result["provenance"]["request_started_at"]=started;return result
    if set(params)-{"date","currency","curve_id"}:raise ValueError("Eurex curve parameters: date, currency and optional exact curve_id")
    currency=params.get("currency","EUR");curve_id,_=_eurex_identity(currency,params.get("curve_id"))
    started=utcnow();page=_request(EUREX_PAGE,headers={"Accept":"text/html"},text=True)
    parser=_Links();parser.feed(page);links={}
    for link in parser.links:
        target=urljoin(EUREX_PAGE,link);match=_EUREX_FILE.fullmatch(target)
        if match:
            day=datetime.strptime(match.group(1),"%Y%m%d").date().isoformat();links.setdefault(day,set()).add(target)
    day=requested or (max(links) if links else None)
    if day is None or day not in links or len(links[day])!=1:raise ConnectorError("No unique observed Eurex download for the exact requested date; no URL or alternative date was invented")
    url=next(iter(links[day]));payload=_download(url,MAX_EUREX_BYTES)
    result=normalize_eurex(payload,currency=currency,curve_id=curve_id,fetched_at=utcnow(),
        request={"url":url,"landing_page":EUREX_PAGE,"method":"GET","requested_date":requested,"selected_date":day},evaluation_date=day,landing_page=page)
    result["provenance"]["request_started_at"]=started
    return result
