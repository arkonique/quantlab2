"""Official fixing receipts and public Eris SOFR curve/cashflow bundles.

Publication dates never substitute for observed availability. Eris curve quotes,
model cashflows and discount factors remain distinct record types.
"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, timedelta
import hashlib
from html.parser import HTMLParser
import io
import json
import math
from pathlib import Path
import re
from urllib.parse import urljoin

from .connectors import ConnectorError, _request
from .store import utcnow

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
ERIS_BASE="https://files.erisfutures.com/ftp/"
NYFED_BASE="https://markets.newyorkfed.org/api/rates/secured/"
ERIS_KINDS=("ParCouponCurve_SOFR","CurveSwapLegAnalysis_SOFR","DiscountFactors_SOFR","Holidays")


def _day(value, label="date"):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError(label+" must be YYYY-MM-DD")
    return date.fromisoformat(value)


def _us_day(value):
    try:return datetime.strptime(value,"%m/%d/%Y").date().isoformat()
    except (TypeError,ValueError):raise ValueError("Invalid provider date") from None


def _number(value,label):
    if isinstance(value,bool):raise ValueError(label+" must be finite numeric data")
    try:value=float(value)
    except (ValueError,TypeError,OverflowError):raise ValueError(label+" must be finite numeric data") from None
    if not math.isfinite(value):raise ValueError(label+" must be finite numeric data")
    return value


def _half_quantum(text):
    try:value=Decimal(str(text))
    except InvalidOperation:raise ValueError("Invalid provider precision") from None
    if not value.is_finite():raise ValueError("Invalid provider precision")
    return float(Decimal(10)**value.as_tuple().exponent)/2


def _close_reported(actual,reported,tolerance,label):
    if abs(actual-reported)>tolerance+2e-13*max(1,abs(actual),abs(reported)):
        raise ValueError("Inconsistent provider "+label)


def _vendor_modified_following(day,holidays):
    original=_day(day);adjusted=original
    business=lambda value:value.weekday()<5 and value.isoformat() not in holidays
    for _ in range(370):
        if business(adjusted):break
        adjusted+=timedelta(days=1)
    else:raise ValueError("Vendor calendar cannot adjust an accrual date")
    if adjusted.month!=original.month:
        adjusted=original
        for _ in range(370):
            if business(adjusted):break
            adjusted-=timedelta(days=1)
        else:raise ValueError("Vendor calendar cannot adjust an accrual date")
    return adjusted.isoformat()


def _rows(raw,required):
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>8*1024*1024:
        raise ValueError("Provider CSV exceeds the bounded input limit")
    reader=csv.DictReader(io.StringIO(raw.lstrip("\ufeff")))
    if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not set(required)<=set(reader.fieldnames):
        raise ValueError("Unexpected provider CSV schema")
    rows=list(reader)
    if not rows or len(rows)>100000 or any(None in row or None in row.values() for row in rows):
        raise ValueError("Empty, malformed or excessive provider CSV rows")
    return rows


class _Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            self.links.extend(value for key,value in attrs if key=="href" and isinstance(value,str))


def normalize_eris(raw_files,evaluation_date,*,fetched_at,requests=None):
    evaluation_date=_day(evaluation_date).isoformat()
    if not isinstance(raw_files,dict) or set(raw_files)!=set(ERIS_KINDS):
        raise ValueError("Eris curve bundle requires all four documented CSV files")
    holidays=_rows(raw_files["Holidays"],{"Calendar","Date"})
    eris_holidays={_us_day(row["Date"]) for row in holidays if row["Calendar"]=="ERIS"}
    if not eris_holidays:raise ValueError("Eris bundle lacks its declared coupon calendar")
    base={"source_id":"eris_sofr","event_time":evaluation_date,"available_at":fetched_at,
          "available_at_basis":"snapshot_first_observed","retrieved_at":fetched_at,"currency":"USD"}
    records=[]
    quotes=_rows(raw_files["ParCouponCurve_SOFR"],{"Symbol","EvaluationDate","EffectiveDate","CashFlowAlignmentDate","MaturityDate","FairCoupon (%)","Coupon (%)","Nominal","Index"})
    symbols=set();contracts={}
    for row in quotes:
        symbol=row["Symbol"]
        if not re.fullmatch(r"SOFR\d+[DWMY]",symbol) or symbol in symbols or _us_day(row["EvaluationDate"])!=evaluation_date:
            raise ValueError("Eris par quotes have invalid identities or conflicting evaluation dates")
        symbols.add(symbol)
        rate=_number(row["FairCoupon (%)"],"par rate")/100
        if _number(row["Coupon (%)"],"fixed contract coupon")!=_number(row["FairCoupon (%)"],"fair coupon"):
            raise ValueError("Expected zero-NPV par coupon contracts, not off-market fixed coupons")
        nominal=_number(row["Nominal"],"nominal")
        start,alignment,payment=(_us_day(row[key]) for key in ("EffectiveDate","CashFlowAlignmentDate","MaturityDate"))
        end=_vendor_modified_following(alignment,eris_holidays)
        if not evaluation_date<=start<end<=payment or abs(rate)>10 or nominal<=0 or row["Index"]!="SOFRON Actual/360":
            raise ValueError("Unsupported Eris SOFR quote dates, index or numeric bounds")
        records.append({**base,"record_type":"par_quote","symbol":symbol,"start_date":start,"accrual_end_date":end,
                        "payment_date":payment,"par_rate":rate,"nominal":nominal,"index":"USD-SOFR",
                        "source_unadjusted_alignment_date":alignment,"accrual_end_adjustment":"modified_following_vendor_ERIS_calendar",
                        "source_index":row["Index"],"source_file_kind":"ParCouponCurve_SOFR"})
        contracts[symbol]={"nominal":nominal,"rate":rate,"rate_quantum":_half_quantum(row["FairCoupon (%)"])/100,
                           "start":start,"end":end,"payment":payment}
    cashflows=_rows(raw_files["CurveSwapLegAnalysis_SOFR"],{"Symbol","Fixed/Floating/Overnight","PaymentDate","Amount","Nominal","AccrualStartDate","AccrualEndDate","DayCounter","AccrualPeriod (Years)","Coupon (Decimal)","DiscountFactor","PVCF","Index","FixingDays","Spread (Bps)"})
    seen=set();legs={symbol:set() for symbol in symbols};periods={};flow_links=[]
    for row in cashflows:
        symbol,kind=row["Symbol"],row["Fixed/Floating/Overnight"]
        start,end,payment=(_us_day(row[key]) for key in ("AccrualStartDate","AccrualEndDate","PaymentDate"))
        key=(symbol,kind,start,end,payment)
        if symbol not in symbols or kind not in {"FIXED","OVERNIGHT"} or key in seen or not start<end<=payment or row["DayCounter"]!="Actual/360":
            raise ValueError("Unsupported or conflicting Eris cashflow identity/conventions")
        seen.add(key);legs[symbol].add(kind)
        df=_number(row["DiscountFactor"],"cashflow discount")
        nominal=_number(row["Nominal"],"cashflow nominal")
        if not 0<df<1e100 or nominal<=0:raise ValueError("Invalid Eris cashflow discount/nominal")
        contract=contracts[symbol]
        if nominal!=contract["nominal"]:raise ValueError("Cashflow nominal differs from its par-quote contract")
        if kind=="OVERNIGHT" and (row["Index"]!="SOFRON Actual/360" or _number(row["FixingDays"],"fixing days")!=0 or _number(row["Spread (Bps)"],"spread")!=0):
            raise ValueError("Unsupported overnight index, fixing offset or spread in the Eris bundle")
        accrual=(date.fromisoformat(end)-date.fromisoformat(start)).days/360
        rate=_number(row["Coupon (Decimal)"],"model coupon");amount=_number(row["Amount"],"model amount");pv=_number(row["PVCF"],"model present value")
        _close_reported(accrual,_number(row["AccrualPeriod (Years)"],"accrual"),_half_quantum(row["AccrualPeriod (Years)"]),"accrual fraction")
        if kind=="FIXED":
            _close_reported(rate,contract["rate"],_half_quantum(row["Coupon (Decimal)"])+contract["rate_quantum"],"fixed coupon rate")
            _close_reported(amount,nominal*contract["rate"]*accrual,_half_quantum(row["Amount"])+nominal*accrual*contract["rate_quantum"],"fixed coupon amount")
        else:
            _close_reported(amount,nominal*rate*accrual,_half_quantum(row["Amount"])+nominal*accrual*_half_quantum(row["Coupon (Decimal)"]),"overnight rate/amount")
        _close_reported(pv,(1 if kind=="FIXED" else -1)*amount*df,
                        _half_quantum(row["PVCF"])+abs(df)*_half_quantum(row["Amount"])+abs(amount)*_half_quantum(row["DiscountFactor"]),"signed cashflow PV")
        periods.setdefault((symbol,kind),[]).append((start,end,payment))
        flow_links.append((payment,df,_half_quantum(row["DiscountFactor"])))
        records.append({**base,"record_type":"cashflow","symbol":symbol,"leg_kind":kind.lower(),"start_date":start,
            "end_date":end,"payment_date":payment,"nominal":nominal,"reported_accrual":_number(row["AccrualPeriod (Years)"],"accrual"),
            "accrual":(date.fromisoformat(end)-date.fromisoformat(start)).days/360,"day_count":"ACT/360",
            "model_amount":_number(row["Amount"],"model amount"),"model_coupon_rate":_number(row["Coupon (Decimal)"],"model coupon"),
            "discount_factor":df,"model_present_value":_number(row["PVCF"],"model present value"),
            "source_index":row["Index"],"fixing_days":_number(row["FixingDays"],"fixing days") if row["FixingDays"] else None,
            "spread_bps":_number(row["Spread (Bps)"],"spread") if row["Spread (Bps)"] else None,
            "source_file_kind":"CurveSwapLegAnalysis_SOFR"})
    if any(value!={"FIXED","OVERNIGHT"} for value in legs.values()):raise ValueError("Eris quotes lack a complete pair of cashflow legs")
    for (symbol,kind),rows in periods.items():
        rows.sort();contract=contracts[symbol]
        if rows[0][0]!=contract["start"] or rows[-1][1]!=contract["end"] or rows[-1][2]!=contract["payment"] or any(a[1]!=b[0] or a[2]>=b[2] for a,b in zip(rows,rows[1:])):
            raise ValueError("Cashflow coverage/payment dates do not match the par-quote contract")
    discounts=_rows(raw_files["DiscountFactors_SOFR"],{"Date","DiscountFactor"})
    dates=set();discount_values={}
    for row in discounts:
        day=_us_day(row["Date"]);df=_number(row["DiscountFactor"],"discount factor")
        if day in dates or day<evaluation_date or not 0<df<1e100:raise ValueError("Invalid or repeated Eris daily discount factor")
        dates.add(day)
        discount_values[day]=(df,_half_quantum(row["DiscountFactor"]))
        records.append({**base,"record_type":"discount_factor","date":day,"discount_factor":df,"source_file_kind":"DiscountFactors_SOFR"})
    if not any(row["record_type"]=="discount_factor" and row["date"]==evaluation_date and row["discount_factor"]==1 for row in records):
        raise ValueError("Eris discount curve lacks its exact unit evaluation-date anchor")
    for payment,df,quantum in flow_links:
        if payment not in discount_values:raise ValueError("No daily discount factor for a provider cashflow payment")
        expected,precision=discount_values[payment]
        _close_reported(df,expected,precision+quantum,"cashflow/daily discount factor")
    known_calendars={"ERIS","FED","JOINT_FED_UK","SIFMA","UK"};holiday_keys=set()
    for row in holidays:
        day=_us_day(row["Date"]);key=(row["Calendar"],day)
        if row["Calendar"] not in known_calendars or key in holiday_keys:raise ValueError("Invalid or repeated Eris holiday")
        holiday_keys.add(key)
        records.append({**base,"record_type":"holiday","calendar_id":row["Calendar"],"date":day,"source_file_kind":"Holidays"})
    return {"source_id":"eris_sofr","records":records,"raw":raw_files,"fetched_at":fetched_at,"request":requests or {},
        "warnings":["Eris par quotes, forecast cashflows and model discount factors are vendor-derived, not executable quotes or independent observations of every daily forward.",
                    "Receipt time is availability; filename/evaluation date is not an original-publication or revision-vintage guarantee.",
                    "Vendor future holidays are projected contractual inputs, not independently confirmed future market closures."],
        "provenance":{"provider":"Eris public SOFR end-of-day files","evaluation_date":evaluation_date,"currency":"USD",
            "quote_unit":"decimal annualized par coupon","coupon_day_count":"ACT/360","floating_index":"USD-SOFR",
            "quote_count":len(quotes),"cashflow_count":len(cashflows),"discount_count":len(discounts),"holiday_count":len(holidays),
            "file_sha256":{key:hashlib.sha256(value.encode("utf-8")).hexdigest() for key,value in raw_files.items()},
            "adapter_sha256":_SOURCE_HASH,"historical_original_vintage":False}}


def fetch_eris(params):
    if not isinstance(params,dict) or set(params)-{"date"}:raise ValueError("Eris parameters: optional exact date")
    requested=params.get("date")
    started=utcnow()
    if requested is None:
        page=_request(ERIS_BASE,text=True);links=_Links();links.feed(page)
        dates=sorted({match.group(1) for link in links.links if (match:=re.search(r"(?:^|/)Eris_(\d{8})_EOD_ParCouponCurve_SOFR\.csv$",link))})
        if not dates:raise ConnectorError("No Eris SOFR daily bundles found in the public directory")
        stamp=dates[-1];day=datetime.strptime(stamp,"%Y%m%d").date().isoformat()
    else:
        day=_day(requested).isoformat();stamp=day.replace("-","")
    raw={};requests=[]
    for kind in ERIS_KINDS:
        url=urljoin(ERIS_BASE,f"Eris_{stamp}_EOD_{kind}.csv")
        raw[kind]=_request(url,text=True);requests.append({"url":url,"method":"GET"})
    result=normalize_eris(raw,day,fetched_at=utcnow(),requests={"files":requests})
    result["provenance"]["request_started_at"]=started
    return result


def normalize_nyfed(raw,source_id,*,fetched_at,request):
    if source_id not in {"nyfed_sofr_fixings","nyfed_sofr_index"}:raise ValueError("Unknown official SOFR source")
    body=json.loads(raw)
    if not isinstance(body,dict) or not isinstance(body.get("refRates"),list) or not 1<=len(body["refRates"])<=5000:
        raise ValueError("Unexpected official SOFR response schema")
    rows=[];dates=set();is_fixing=source_id=="nyfed_sofr_fixings"
    for item in body["refRates"]:
        day=_day(item.get("effectiveDate")).isoformat()
        if day in dates or item.get("type")!=("SOFR" if is_fixing else "SOFRAI"):raise ValueError("Repeated or unsupported official SOFR observations")
        dates.add(day)
        row={"source_id":source_id,"record_type":"fixing" if is_fixing else "sofr_index","fixing_date":day,
             "event_time":day,"available_at":fetched_at,"available_at_basis":"conservative_snapshot_receipt",
             "retrieved_at":fetched_at,"source_reference":request["url"],"source_verified":True,
             "verification_basis":"official HTTPS response schema and receipt; original publication vintage not established",
             "revision_indicator":item.get("revisionIndicator"),"provider_fields":item}
        if is_fixing:
            value=_number(item.get("percentRate"),"SOFR rate")/100
            if abs(value)>10:raise ValueError("SOFR rate outside supported range")
            row.update(index="USD-SOFR",tenor="ON",value=value,unit="decimal annualized ACT/360 overnight rate")
        else:
            value=_number(item.get("index"),"SOFR index")
            if value<=0:raise ValueError("SOFR index must be positive")
            row.update(index="USD-SOFR-INDEX",value=value,unit="cumulative compounded index")
            for field in ("average30day","average90day","average180day"):
                row[field]=_number(item.get(field),field)/100
        rows.append(row)
    return {"source_id":source_id,"records":rows,"raw":raw,"fetched_at":fetched_at,"request":request,
        "warnings":["Current historical API responses can include revisions. Effective dates and scheduled 08:00 ET publication are not evidence of actual original availability.",
                    "Only this observed receipt is asserted available. Earlier historical as-of valuation requires a retained contemporaneous vintage.",
                    "Realized SOFR fixings/indices are not OIS term quotes or a projection curve."],
        "provenance":{"provider":"Federal Reserve Bank of New York","adapter_sha256":_SOURCE_HASH,"original_vintage":False,
                      "availability_basis":"first observed snapshot receipt","rate_conversion":"percent/100" if is_fixing else "index unscaled; average percentages/100"}}


def fetch_nyfed(source_id,params):
    if source_id not in {"nyfed_sofr_fixings","nyfed_sofr_index"}:raise ValueError("Unknown official SOFR source")
    if not isinstance(params,dict) or set(params)-{"start_date","end_date"}:raise ValueError("SOFR parameters: start_date and end_date")
    end=_day(params.get("end_date",date.today().isoformat()),"end_date")
    start=_day(params.get("start_date",(end-timedelta(days=365)).isoformat()),"start_date")
    if start<date(2018,4,2) or end<start or (end-start).days>3660:raise ValueError("Choose an increasing SOFR range from 2018-04-02, at most ten years")
    kind="sofr" if source_id=="nyfed_sofr_fixings" else "sofrai"
    url=NYFED_BASE+kind+"/search.json";query={"startDate":start.isoformat(),"endDate":end.isoformat()}
    raw=_request(url,query,text=True)
    result=normalize_nyfed(raw,source_id,fetched_at=utcnow(),request={"url":url,"params":query,"method":"GET"})
    if any(not start.isoformat()<=row["fixing_date"]<=end.isoformat() for row in result["records"]):
        raise ValueError("Official SOFR response returned observations outside the requested range")
    return result


def fetch(source_id,params=None):
    if source_id=="eris_sofr":return fetch_eris(params or {})
    if source_id in {"nyfed_sofr_fixings","nyfed_sofr_index"}:return fetch_nyfed(source_id,params or {})
    raise ValueError("Unknown rates provider")
