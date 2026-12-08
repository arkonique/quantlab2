"""Official local-currency overnight observations with conservative receipts.

Daily fixing feeds are not term quotes or discount/projection curves. Original
publication vintages are not inferred from effective dates or schedules.
"""
from __future__ import annotations

import base64
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
from urllib import request as http_request,error as http_error
import xml.etree.ElementTree as ET
import zipfile

from .connectors import ConnectorError, _request, _PublicHTTPSHandler, _NoRedirect
from . import rate_conventions
from .store import utcnow

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
FIXING_SOURCE_IDS=frozenset({"boc_corra","ecb_estr","boe_sonia","boj_tona","snb_saron","six_saron_corrections","rba_aonia","rbnz_nziona","bis_nziona","dbnomics_aonia"})
SOURCE_IDS=FIXING_SOURCE_IDS|{"boc_corra_index"}
_BIS_UNIT_368={"agency":"BIS","codelist":"CL_BIS_UNIT","version":"1.0","code":"368","label":"Per cent per year",
    "reference":"https://stats.bis.org/api/v1/dataflow/BIS/WS_CBPOL/1.0?references=all",
    "metadata_sha256":"61988fb1192f6a5a204d4889265d5b4c1eb5ab8c4da723ace526672c3afd96b8",
    "metadata_received_at":"2026-12-06T22:04:57.307737+00:00"}
SPECS={
    "boc_corra":("CAD","CAD-CORRA","ACT/365F","Bank of Canada","AVG.INTWO"),
    "boc_corra_index":("CAD","CAD-CORRA-INDEX",None,"Bank of Canada","CORRA.COMPOUNDED.INDEX"),
    "ecb_estr":("EUR","EUR-ESTR","ACT/360","European Central Bank","EST.B.EU000A2X2A25.WT"),
    "boe_sonia":("GBP","GBP-SONIA","ACT/365F","Bank of England","IUDSOIA"),
    "boj_tona":("JPY","JPY-TONA","ACT/365F","Bank of Japan","FM01.STRDCLUCON"),
    "snb_saron":("CHF","CHF-SARON","ACT/360","SIX Swiss Exchange","SARON"),
    "six_saron_corrections":("CHF","CHF-SARON","ACT/360","SIX Index Ltd","Exfeed Message No. 11/2019 / SARON"),
    "rba_aonia":("AUD","AUD-AONIA","ACT/365F","Reserve Bank of Australia","FIRMMCRID"),
    "rbnz_nziona":("NZD","NZD-NZIONA","ACT/365F","Reserve Bank of New Zealand","INM.DP1.N"),
    "bis_nziona":("NZD","NZD-NZIONA","ACT/365F","Bank for International Settlements","WS_CBPOL.D.NZ"),
    "dbnomics_aonia":("AUD","AUD-AONIA","ACT/365F","DBnomics, republishing Reserve Bank of Australia","RBA/F1/FIRMMCRID"),
}


def _day(value,label="date"):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):raise ValueError(label+" must be YYYY-MM-DD")
    return date.fromisoformat(value)


def _instant(value):
    if not isinstance(value,str):raise ValueError("fetched_at must be timezone-bearing ISO time")
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    if result.tzinfo is None:raise ValueError("fetched_at must be timezone-bearing ISO time")
    return result.astimezone(timezone.utc)


def _number(value,label):
    if isinstance(value,bool):raise ValueError(label+" must be finite numeric data")
    try:result=float(value)
    except (TypeError,ValueError,OverflowError):raise ValueError(label+" must be finite numeric data") from None
    if not math.isfinite(result):raise ValueError(label+" must be finite numeric data")
    return result


def _range(params):
    if params is None:params={}
    if not isinstance(params,dict) or set(params)-{"start_date","end_date"}:raise ValueError("Official rates parameters: start_date and end_date")
    end=_day(params.get("end_date",datetime.now(timezone.utc).date().isoformat()),"end_date")
    start=_day(params.get("start_date",(end-timedelta(days=60)).isoformat()),"start_date")
    if start<date(1990,1,1) or end<start or (end-start).days>3660:raise ValueError("Choose an increasing range since 1990, no more than ten years")
    return start,end


def _raw_text(raw):
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>8*1024*1024:raise ValueError("Official response must be text within 8 MiB")
    return raw.lstrip("\ufeff")


def _dataset(source_id,raw,observations,*,fetched_at,request,metadata=None,warnings=None):
    if source_id not in SPECS:raise ValueError("Unknown international rates source")
    instant=_instant(fetched_at);currency,index,day_count,provider,series=SPECS[source_id]
    records=[];seen=set();is_index=source_id=="boc_corra_index"
    profile=rate_conventions.rate_profile(currency)
    guard_offset=max(0,profile["maximum_utc_offset_hours"])
    if not isinstance(observations,list) or len(observations)>100000:raise ValueError("Unbounded official observations")
    for item in observations:
        day=_day(item["date"])
        earliest=datetime.combine(day,datetime.min.time(),timezone.utc)-timedelta(hours=guard_offset)
        if instant<earliest:raise ValueError("Official observation effective date is after receipt's market-timezone boundary")
        if day.isoformat() in seen:raise ValueError("Repeated official observation dates")
        seen.add(day.isoformat())
        value=_number(item["value"],"overnight rate/index")
        if is_index:
            if value<=0:raise ValueError("CORRA compounded index must be positive")
        elif abs(value)>10:raise ValueError("Overnight decimal rate outside supported range")
        record={"source_id":source_id,"currency":currency,"record_type":"corra_index" if is_index else "fixing",
            "index":index,"fixing_date":day.isoformat(),"event_time":day.isoformat(),"value":value,
            "available_at":fetched_at,"available_at_basis":"conservative_snapshot_receipt","retrieved_at":fetched_at,
            "source_reference":request["url"],"source_verified":True,
            "verification_basis":"Official HTTPS series identity/schema and received snapshot; original publication vintage not established",
            "provider_series":series,"provider_fields":item.get("provider_fields",{}),
            "unit":"cumulative compounded index" if is_index else "decimal annualized "+day_count+" overnight rate"}
        if not is_index:record.update(tenor="ON",day_count=day_count)
        records.append(record)
    if not records:raise ConnectorError("Official source returned no eligible observations in the requested range")
    records.sort(key=lambda row:row["fixing_date"])
    return {"source_id":source_id,"records":records,"raw":raw,"fetched_at":fetched_at,"request":request,
        "warnings":["This is a received current historical snapshot, potentially revised; original publication times are not manufactured from effective dates.",
            "Observed overnight fixings and realized indices are not forward OIS, term-index or basis quotes."]+(warnings or []),
        "provenance":{"provider":provider,"currency":currency,"benchmark_index":index,"provider_series":series,
            "day_count":day_count,"adapter_sha256":_SOURCE_HASH,"original_vintage":False,
            "module_hashes":{"international_rates_data.py":_SOURCE_HASH,"rate_conventions.py":rate_conventions._SOURCE_HASH},
            "availability_basis":"actual received snapshot; conservative for any earlier publication",
            "effective_date_guard":{"market_timezone":profile["market_timezone"],"maximum_seasonal_utc_offset_hours":guard_offset,
                "basis":"Conservative local-date boundary only; does not establish actual publication time or a contemporaneous vintage",
                "convention_source_sha256":rate_conventions._SOURCE_HASH},
            "rate_conversion":"unscaled compounded index" if is_index else "provider percentage divided by 100",**(metadata or {})}}


def normalize_boc(raw,source_id="boc_corra",*,fetched_at,request):
    if source_id not in {"boc_corra","boc_corra_index"}:raise ValueError("Unknown CORRA source")
    body=json.loads(_raw_text(raw));series=SPECS[source_id][4]
    if not isinstance(body,dict) or not isinstance(body.get("observations"),list):raise ValueError("Unexpected Valet observation schema")
    detail=body.get("seriesDetail")
    if not isinstance(detail,dict) or series not in detail:raise ValueError("Valet response lacks the exact requested CORRA series")
    description=" ".join(str(detail[series].get(key,"")) for key in ("label","description"))
    if "corra" not in description.lower():raise ValueError("Valet metadata is not CORRA")
    rows=[]
    for item in body["observations"]:
        if not isinstance(item,dict) or "d" not in item:raise ValueError("Malformed Valet observation")
        entry=item.get(series)
        if entry is None:continue
        if not isinstance(entry,dict) or "v" not in entry:raise ValueError("Malformed Valet series value")
        if entry["v"] in (None,""):continue
        value=_number(entry["v"],"Valet observation")
        rows.append({"date":item["d"],"value":value if source_id=="boc_corra_index" else value/100,"provider_fields":item})
    return _dataset(source_id,raw,rows,fetched_at=fetched_at,request=request,
        metadata={"series_metadata":detail[series],"provider_terms":"https://www.bankofcanada.ca/terms/"})


def normalize_ecb(raw,*,fetched_at,request):
    reader=csv.DictReader(io.StringIO(_raw_text(raw)))
    if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not {"KEY","TIME_PERIOD","OBS_VALUE"}<=set(reader.fieldnames):raise ValueError("Unexpected ECB CSV schema")
    rows=[]
    for item in reader:
        if None in item or None in item.values():raise ValueError("Malformed ECB CSV row")
        if item.get("KEY")!="EST.B.EU000A2X2A25.WT":raise ValueError("ECB response is not the requested ESTR weighted-trimmed-mean series")
        if item.get("UNIT") not in (None,"","PCPA","PC"):raise ValueError("ECB ESTR unit is not percent")
        if item["OBS_VALUE"] in (None,""):continue
        rows.append({"date":item["TIME_PERIOD"],"value":_number(item["OBS_VALUE"],"ESTR rate")/100,"provider_fields":item})
    return _dataset("ecb_estr",raw,rows,fetched_at=fetched_at,request=request)


def normalize_boe(raw,*,fetched_at,request):
    lines=_raw_text(raw).splitlines()
    header=next((i for i,line in enumerate(lines) if next(csv.reader([line]),[])==["DATE","IUDSOIA"]),None)
    if header is None:raise ValueError("SONIA CSV lacks DATE/IUDSOIA header")
    reader=csv.DictReader(io.StringIO("\n".join(lines[header:])))
    if reader.fieldnames!=["DATE","IUDSOIA"]:raise ValueError("Bank of England response must contain the exact daily SONIA series only")
    rows=[]
    for item in reader:
        if None in item or None in item.values():raise ValueError("Malformed SONIA CSV row")
        if not item.get("DATE"):continue
        if item["IUDSOIA"] in (None,"","..","n/a"):continue
        day=None
        for pattern in ("%d %b %Y","%d %b %y","%d/%m/%Y","%Y-%m-%d"):
            try:day=datetime.strptime(item["DATE"].strip(),pattern).date();break
            except ValueError:pass
        if day is None:raise ValueError("Invalid SONIA effective date")
        rows.append({"date":day.isoformat(),"value":_number(item["IUDSOIA"],"SONIA rate")/100,"provider_fields":item})
    return _dataset("boe_sonia",raw,rows,fetched_at=fetched_at,request=request,warnings=[
        "The Bank of England free database delays SONIA until the business day after first publication; receipt time remains the eligibility cutoff."])


def normalize_boj(raw,*,fetched_at,request):
    body=json.loads(_raw_text(raw))
    if not isinstance(body,dict):raise ValueError("Unexpected BOJ time-series response")
    if str(body.get("STATUS"))!="200" or body.get("NEXTPOSITION") is not None:raise ValueError("BOJ request failed or was truncated; narrow the requested range")
    if not isinstance(body,dict) or not isinstance(body.get("RESULTSET"),list) or len(body["RESULTSET"])!=1:raise ValueError("Unexpected BOJ time-series response")
    series=body["RESULTSET"][0]
    if not isinstance(series,dict) or series.get("SERIES_CODE")!="STRDCLUCON" or series.get("FREQUENCY")!="DAILY":raise ValueError("BOJ response must be daily uncollateralized overnight average, not policy/monthly/high/low rates")
    if "percent" not in str(series.get("UNIT","")).lower():raise ValueError("BOJ daily rate unit must be percent")
    observations=series.get("VALUES")
    if not isinstance(observations,dict):raise ValueError("BOJ daily values require the documented nested VALUES object")
    values,days=observations.get("VALUES"),observations.get("SURVEY_DATES")
    if not isinstance(values,list) or not isinstance(days,list) or len(values)!=len(days):raise ValueError("Unaligned BOJ value/date arrays")
    rows=[]
    for day,value in zip(days,values):
        if value is None:continue
        day=str(day)
        if not re.fullmatch(r"\d{8}",day):raise ValueError("BOJ daily period must be YYYYMMDD")
        rows.append({"date":datetime.strptime(day,"%Y%m%d").date().isoformat(),"value":_number(value,"TONA rate")/100,"provider_fields":{"value":value,"period":day,"last_update":series.get("LAST_UPDATE")}})
    return _dataset("boj_tona",raw,rows,fetched_at=fetched_at,request=request)


def normalize_rba(raw,*,fetched_at,request):
    rows=list(csv.reader(io.StringIO(_raw_text(raw))))
    headers=[i for i,row in enumerate(rows) if row and row[0].strip().lower()=="series id"]
    if len(headers)!=1:raise ValueError("RBA table lacks a unique Series ID row")
    offset=headers[0];header=rows[offset]
    if header.count("FIRMMCRID")!=1:raise ValueError("RBA table lacks the actual interbank overnight cash rate; target rate is not a substitute")
    column=header.index("FIRMMCRID")
    unitrows=[row for row in rows[:offset] if row and row[0].strip().lower()=="units"]
    if len(unitrows)!=1 or len(unitrows[0])<=column or "per cent" not in unitrows[0][column].lower():raise ValueError("RBA cash-rate units must be per cent")
    observations=[]
    for item in rows[offset+1:]:
        if not item or not item[0].strip():continue
        if len(item)!=len(header):raise ValueError("Unaligned RBA daily table columns")
        if item[column] in ("","..","n/a"):continue
        try:day=datetime.strptime(item[0].strip(),"%d-%b-%Y").date()
        except ValueError:raise ValueError("Invalid RBA daily table date") from None
        observations.append({"date":day.isoformat(),"value":_number(item[column],"AONIA cash rate")/100,"provider_fields":{"provider_value":item[column],"provider_date":item[0],"series":"FIRMMCRID"}})
    return _dataset("rba_aonia",raw,observations,fetched_at=fetched_at,request=request)


def _request_xlsx(url):
    """Fixed official binary endpoint with the same public-host/redirect policy."""
    if url not in {"https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/series/b/b2/hb2-daily-close.xlsx",
                   "https://www.rba.gov.au/statistics/tables/xls/f01d.xlsx"}:raise ValueError("Unexpected official spreadsheet endpoint")
    req=http_request.Request(url,headers={"User-Agent":"QuantLab2 research-client","Accept":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","Accept-Encoding":"identity"})
    opener=http_request.build_opener(http_request.ProxyHandler({}),_PublicHTTPSHandler(),_NoRedirect())
    try:
        with opener.open(req,timeout=20) as response:
            length=response.headers.get("Content-Length")
            if length and int(length)>8*1024*1024:raise ConnectorError("Official spreadsheet exceeds 8 MiB")
            raw=response.read(8*1024*1024+1)
        if len(raw)>8*1024*1024:raise ConnectorError("Official spreadsheet exceeds 8 MiB")
        return raw
    except http_error.HTTPError as exc:
        code=exc.code;exc.close()
        raise ConnectorError(f"Official spreadsheet returned HTTP {code}; check source access") from None
    except (http_error.URLError,TimeoutError,OSError):raise ConnectorError("Official spreadsheet could not be reached; check network access") from None


def _xlsx_tables(binary):
    if not isinstance(binary,bytes) or len(binary)>8*1024*1024:raise ValueError("Official workbook must be bounded binary data")
    namespace={"s":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(binary)) as archive:
        entries=archive.infolist()
        if len(entries)>300 or sum(item.file_size for item in entries)>32*1024*1024:raise ValueError("Official workbook exceeds decompression bounds")
        if len({item.filename for item in entries})!=len(entries):raise ValueError("Duplicate workbook ZIP entries")
        def xml(name):
            content=archive.read(name)
            if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():raise ValueError("Unsupported workbook XML declarations")
            return ET.fromstring(content)
        strings=[]
        if "xl/sharedStrings.xml" in archive.namelist():
            strings=["".join(item.itertext()) for item in xml("xl/sharedStrings.xml").findall("s:si",namespace)]
        workbook=xml("xl/workbook.xml");properties=workbook.find("s:workbookPr",namespace)
        epoch=date(1904,1,1) if properties is not None and properties.get("date1904") in {"1","true"} else date(1899,12,30)
        sheets=sorted(name for name in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml",name))
        if not 1<=len(sheets)<=20:raise ValueError("Unsupported number of official data worksheets")
        for name in sheets:
            table=[]
            for row in xml(name).findall("s:sheetData/s:row",namespace):
                result={}
                for cell in row.findall("s:c",namespace):
                    coordinate=cell.get("r","");match=re.fullmatch(r"([A-Z]{1,3})\d+",coordinate)
                    if not match:raise ValueError("Invalid workbook cell coordinate")
                    column=0
                    for letter in match[1]:column=column*26+ord(letter)-64
                    column-=1
                    if column>200:raise ValueError("Official workbook has too many columns")
                    kind=cell.get("t");value=cell.findtext("s:v",default="",namespaces=namespace)
                    if kind=="s":
                        try:value=strings[int(value)]
                        except (ValueError,IndexError):raise ValueError("Invalid workbook shared string") from None
                    elif kind=="inlineStr":value="".join(cell.find("s:is",namespace).itertext())
                    elif kind in {"e","b"}:value=""
                    result[column]=value
                table.append(result)
                if len(table)>100000:raise ValueError("Official workbook has too many rows")
            yield name,table,epoch


def normalize_rbnz(binary,*,fetched_at,request):
    selected=[]
    for name,table,epoch in _xlsx_tables(binary):
        for row_number,row in enumerate(table):
            for column,value in row.items():
                if value.strip()=="INM.DP1.N":selected.append((name,table,epoch,row_number,column))
    if len(selected)!=1:raise ValueError("RBNZ workbook must contain one exact daily Official Cash Rate series INM.DP1.N")
    name,table,epoch,offset,column=selected[0]
    labels=" ".join(row.get(column,"") for row in table[:offset+1]).lower()
    if not ("official cash rate" in labels or "ocr" in labels):raise ValueError("RBNZ series metadata does not identify the Official Cash Rate")
    observations=[]
    for row in table[offset+1:]:
        rawday=row.get(0,"").strip();value=row.get(column,"").strip()
        if not rawday or value in {"","..","-","N/A","NA"}:continue
        day=None
        try:
            serial=float(rawday)
            if not math.isfinite(serial) or serial!=int(serial):raise ValueError()
            day=epoch+timedelta(days=int(serial))
        except (ValueError,OverflowError):
            for pattern in ("%Y-%m-%d","%d/%m/%Y","%d-%b-%Y","%d %b %Y"):
                try:day=datetime.strptime(rawday,pattern).date();break
                except ValueError:pass
        if day is None:continue  # non-data footer/header rows, never fabricate dates
        observations.append({"date":day.isoformat(),"value":_number(value,"NZIONA Official Cash Rate")/100,
            "provider_fields":{"provider_date":rawday,"provider_value":value,"series":"INM.DP1.N"}})
    raw={"format":"xlsx","base64":base64.b64encode(binary).decode("ascii")}
    return _dataset("rbnz_nziona",raw,observations,fetched_at=fetched_at,request=request,
        metadata={"workbook_sha256":hashlib.sha256(binary).hexdigest(),"worksheet":name,
            "benchmark_definition":"NZIONA is the RBNZ Official Cash Rate; not the separate transaction-based overnight interbank cash rate or realized NZONIA average."},
        warnings=["RBNZ B2 daily data is published with a one-business-day lag. NZIONA references the Official Cash Rate by contractual benchmark definition; no sparse meeting-history forward fill is performed."])


def normalize_rba_xlsx(binary,*,fetched_at,request):
    selected=[]
    for name,table,epoch in _xlsx_tables(binary):
        for offset,row in enumerate(table):
            if row.get(0,"").strip().lower()!="series id":continue
            for column,value in row.items():
                if value.strip()=="FIRMMCRID":selected.append((name,table,epoch,offset,column))
    if len(selected)!=1:raise ValueError("RBA workbook requires one exact Series ID FIRMMCRID for the actual overnight cash rate")
    name,table,epoch,offset,column=selected[0]
    units=[row.get(column,"") for row in table[:offset] if row.get(0,"").strip().lower()=="units"]
    if len(units)!=1 or "per cent" not in units[0].lower():raise ValueError("RBA workbook overnight cash rate units must be per cent")
    observations=[]
    for row in table[offset+1:]:
        rawday=row.get(0,"").strip();value=row.get(column,"").strip()
        if not rawday or value in {"","..","-","N/A","NA"}:continue
        day=None
        try:
            serial=float(rawday)
            if not math.isfinite(serial) or serial!=int(serial):raise ValueError()
            day=epoch+timedelta(days=int(serial))
        except (ValueError,OverflowError):
            for pattern in ("%Y-%m-%d","%d/%m/%Y","%d-%b-%Y","%d %b %Y"):
                try:day=datetime.strptime(rawday,pattern).date();break
                except ValueError:pass
        if day is None:continue
        observations.append({"date":day.isoformat(),"value":_number(value,"AONIA actual cash rate")/100,
            "provider_fields":{"provider_date":rawday,"provider_value":value,"series":"FIRMMCRID"}})
    raw={"format":"xlsx","base64":base64.b64encode(binary).decode("ascii")}
    return _dataset("rba_aonia",raw,observations,fetched_at=fetched_at,request=request,
        metadata={"workbook_sha256":hashlib.sha256(binary).hexdigest(),"worksheet":name,
            "official_format":"Current F1 daily workbook linked by the RBA Statistical Tables page; no automatic retry or substitution of the denied CSV endpoint"},
        warnings=["Only the RBA actual cash rate FIRMMCRID is normalized. The full private source workbook can contain separate third-party series; those are not exposed as benchmark fixings or redistributed in release evidence."])


def normalize_bis_nziona(raw,*,fetched_at,request):
    """BIS-republished RBNZ OCR, never a proxy for another currency's RFR."""
    text=_raw_text(raw);series_rows=[]
    if text.lstrip().startswith("<"):
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():raise ValueError("Unsupported BIS XML declarations")
        root=ET.fromstring(text)
        def local(element):return element.tag.rsplit("}",1)[-1]
        datasets=[element for element in root.iter() if local(element)=="DataSet"]
        if len(datasets)!=1:raise ValueError("BIS response must contain one daily-policy dataset")
        dataset_attributes={}
        for group in datasets[0]:
            if local(group)=="Attributes":
                for field in group:
                    if local(field)=="Value":dataset_attributes[field.get("id")]=field.get("value")
        for series in datasets[0].iter():
            if local(series)!="Series":continue
            metadata={**dataset_attributes,**series.attrib}
            for group in list(series):
                if local(group) in {"SeriesKey","Attributes"}:
                    for field in group:
                        if local(field)=="Value":metadata[field.get("id")]=field.get("value")
            observations=[]
            for observation in series:
                if local(observation)!="Obs":continue
                day=observation.get("TIME_PERIOD");value=observation.get("OBS_VALUE")
                fields=dict(observation.attrib)
                for field in observation:
                    tag=local(field)
                    if tag=="ObsDimension":day=field.get("value")
                    elif tag=="ObsValue":value=field.get("value")
                    elif tag=="Attributes":
                        for attr in field:
                            if local(attr)=="Value":fields[attr.get("id")]=attr.get("value")
                if day is None:raise ValueError("BIS daily observation lacks its ISO period")
                observations.append({"date":day,"value":value,"provider_fields":fields})
            series_rows.append((metadata,observations))
    else:
        reader=csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not {"FREQ","REF_AREA","TIME_PERIOD","OBS_VALUE"}<=set(reader.fieldnames):raise ValueError("Unexpected BIS daily policy-rate CSV schema")
        groups={}
        for row in reader:
            if None in row or None in row.values():raise ValueError("Malformed BIS daily policy-rate CSV row")
            metadata={key:row.get(key) for key in ("FREQ","REF_AREA","UNIT_MEASURE","UNIT_MULT")}
            key=tuple(metadata.values())
            groups.setdefault(key,(metadata,[]))[1].append({"date":row["TIME_PERIOD"],"value":row["OBS_VALUE"],"provider_fields":row})
        series_rows=list(groups.values())
    if len(series_rows)!=1:raise ValueError("BIS response must contain only the one requested daily New Zealand policy-rate series")
    metadata,observations=series_rows[0]
    if metadata.get("FREQ")!="D" or metadata.get("REF_AREA")!="NZ":raise ValueError("BIS input must be daily New Zealand OCR; other policy rates cannot substitute for benchmark fixings")
    unit=str(metadata.get("UNIT_MEASURE","")).strip().upper()
    if unit not in {"368","PC","PC_PA","PCT","PERCENT","PERCENT PER ANNUM"} or str(metadata.get("UNIT_MULT"))!="0":raise ValueError("BIS OCR must use unscaled percentage units")
    if metadata.get("SOURCE_REF") is not None and "reserve bank of new zealand" not in metadata["SOURCE_REF"].lower():raise ValueError("BIS New Zealand OCR must identify the RBNZ as original source")
    rows=[]
    for item in observations:
        if _day(item["date"])<date(1999,3,17):raise ValueError("BIS New Zealand series before 1999-03-17 is a different overnight rate, not the Official Cash Rate")
        if item.get("provider_fields",{}).get("OBS_STATUS")=="M":
            if item["value"] not in (None,"","NA","NaN"):raise ValueError("Missing-marked BIS observation contains a numeric quote")
            continue
        if item["value"] in (None,"","NA"):continue
        rows.append({**item,"value":_number(item["value"],"BIS-republished OCR")/100})
    return _dataset("bis_nziona",raw,rows,fetched_at=fetched_at,request=request,
        metadata={"original_publisher":"Reserve Bank of New Zealand","redistributor":"Bank for International Settlements",
            "original_series":"Official Cash Rate from 1999-03-17; BIS WS_CBPOL D.NZ",
            "series_documentation":"https://www.bis.org/pages/statistics/cbpol-doc.pdf",
            "unit_definition":dict(_BIS_UNIT_368) if unit=="368" else {"code":unit,"label":"Unscaled annualized percentage", "basis":"Explicit percentage unit in the response; no unknown numeric code is inferred"},
            "documentation_basis":"BIS documentation identifies the New Zealand policy series as RBNZ Official Cash Rate from 17 March 1999.",
            "publication_frequency":"Daily reference periods, released by BIS around mid-week; weekly publication lag is distinct from daily effective dates.",
            "calendar_basis":"Reported daily OCR values can include weekends. The dated instrument selects NZFMA business-day observations and their contractual weights; the adapter does not invent transactions or forward-fill sparse decisions.",
            "series_attributes":metadata},
        warnings=["This is the separately selected BIS secondary publication of RBNZ OCR, not a successful direct RBNZ fetch or a contemporaneous benchmark-distributor feed.",
            "BIS daily policy-rate observations are released around mid-week and may lag current decisions. Missing days remain missing; no last-known-rate fill is performed.",
            "NZIONA contractually references OCR. This exception does not permit substituting other central-bank policy targets for SOFR, CORRA, ESTR, SONIA, TONA, SARON or AONIA."])


def normalize_dbnomics_aonia(raw,*,fetched_at,request):
    body=json.loads(_raw_text(raw))
    series=body.get("series") if isinstance(body,dict) else None
    if not isinstance(series,dict) or not isinstance(series.get("docs"),list) or len(series["docs"])!=1 or series.get("num_found",1)!=1:
        raise ValueError("DBnomics response must contain the one exact requested RBA cash-rate series")
    item=series["docs"][0]
    if not isinstance(item,dict) or (item.get("provider_code"),item.get("dataset_code"),item.get("series_code"))!=("RBA","F1","FIRMMCRID"):
        raise ValueError("DBnomics provider/dataset/series identity must be RBA/F1/FIRMMCRID")
    if item.get("@frequency")!="daily":raise ValueError("DBnomics actual cash rate must use daily observations, not monthly summaries")
    dimensions=item.get("dimensions")
    if not isinstance(dimensions,dict) or str(dimensions.get("FREQ","")).lower() not in {"d","daily"}:
        raise ValueError("DBnomics RBA frequency metadata must identify daily observations")
    dataset=body.get("dataset",{})
    if not isinstance(dataset,dict):raise ValueError("Malformed DBnomics dataset metadata")
    labels=dataset.get("dimensions_values_labels",{})
    units=dimensions.get("units")
    if isinstance(labels,dict) and isinstance(labels.get("units"),dict):units=labels["units"].get(units,units)
    if re.sub(r"[^a-z]","",str(units).lower()) not in {"percent","percentperannum","percentage","percentageperannum"}:
        raise ValueError("DBnomics RBA actual cash-rate units must be percent")
    if "interbank overnight cash rate" not in str(item.get("series_name","")).lower():raise ValueError("DBnomics metadata must identify the actual interbank overnight cash rate")
    days,values=item.get("period"),item.get("value")
    if not isinstance(days,list) or not isinstance(values,list) or len(days)!=len(values):raise ValueError("DBnomics daily date/value arrays must align")
    if len(days)>100000:raise ValueError("DBnomics response has too many observations")
    if "original_period" in item and item["original_period"]!=days:raise ValueError("DBnomics daily periods differ from provider periods; transformed/resampled observations cannot be used as benchmark fixings")
    observations=[]
    for day,value in zip(days,values):
        if value in (None,"","NA"):continue
        observations.append({"date":day,"value":_number(value,"DBnomics-republished AONIA")/100,
            "provider_fields":{"period":day,"provider_value":value,"provider_series":"RBA/F1/FIRMMCRID"}})
    result=_dataset("dbnomics_aonia",raw,observations,fetched_at=fetched_at,request=request,
        metadata={"original_publisher":"Reserve Bank of Australia","redistributor":"DBnomics",
            "original_series":"RBA F1 FIRMMCRID Interbank Overnight Cash Rate",
            "redistributor_metadata":{key:item.get(key) for key in ("provider_code","dataset_code","series_code","series_name","@frequency","dimensions","updated_at","indexed_at","start_date","end_date")},
            "source_metadata_reference":"https://db.nomics.world/RBA/F1/FIRMMCRID",
            "primary_methodology":"https://www.rba.gov.au/mkt-operations/resources/cash-rate-methodology/",
            "primary_terms":"https://www.rba.gov.au/copyright/",
            "availability_basis":"Actual local receipt of the separately selected redistributor snapshot; DBnomics retrieval/index times do not establish original benchmark publication or current freshness"},
        warnings=["This is a separately selected public DBnomics redistribution of RBA's actual overnight cash rate, not a successful direct RBA fetch or an automatically chosen fallback.",
            "Redistributor snapshots can lag the RBA and contain missing observations; no target-rate substitution, resampling or forward filling is performed. Assess the returned final observation date before use.",
            "Source: Reserve Bank of Australia, via DBnomics. Percentage values are divided by 100; original provider and redistribution terms continue to apply."])
    for row in result["records"]:
        row.update(source_role="redistributor",original_publisher="Reserve Bank of Australia",
            verification_basis="Public redistributor HTTPS exact-series, daily-frequency and percentage-unit metadata; the direct RBA response was not independently verified by this fetch")
    return result


def fetch(source_id,params=None):
    if source_id=="six_saron_corrections":
        from .saron_corrections import fetch as fetch_corrections
        return fetch_corrections(source_id,params)
    if source_id not in SOURCE_IDS:raise ValueError("Unknown international rates source")
    start,end=_range(params);query={};headers={"Accept":"text/csv, application/json;q=0.9"}
    if source_id in {"boc_corra","boc_corra_index"}:
        url="https://www.bankofcanada.ca/valet/observations/"+SPECS[source_id][4]+"/json"
        query={"start_date":start.isoformat(),"end_date":end.isoformat()}
    elif source_id=="ecb_estr":
        url="https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT"
        query={"startPeriod":start.isoformat(),"endPeriod":end.isoformat(),"format":"csvdata"}
    elif source_id=="boe_sonia":
        url="https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
        query={"csv.x":"yes","Datefrom":start.strftime("%d/%b/%Y"),"Dateto":end.strftime("%d/%b/%Y"),"SeriesCodes":"IUDSOIA","CSVF":"TN","UsingCodes":"Y","VPD":"Y","VFD":"N"}
    elif source_id=="boj_tona":
        url="https://www.stat-search.boj.or.jp/api/v1/getDataCode"
        query={"format":"json","lang":"en","db":"FM01","code":"STRDCLUCON","startDate":start.strftime("%Y%m"),"endDate":end.strftime("%Y%m")}
    elif source_id=="rba_aonia":url="https://www.rba.gov.au/statistics/tables/xls/f01d.xlsx"
    elif source_id=="rbnz_nziona":url="https://www.rbnz.govt.nz/-/media/project/sites/rbnz/files/statistics/series/b/b2/hb2-daily-close.xlsx"
    elif source_id=="bis_nziona":
        if start<date(1999,3,17):raise ValueError("BIS-republished NZIONA/OCR data starts on1999-03-17")
        url="https://stats.bis.org/api/v1/data/WS_CBPOL/D.NZ/all"
        query={"startPeriod":start.isoformat(),"endPeriod":end.isoformat()}
        headers={"Accept":"application/vnd.sdmx.genericdata+xml;version=2.1"}
    elif source_id=="dbnomics_aonia":
        url="https://api.db.nomics.world/v22/series/RBA/F1/FIRMMCRID"
        query={"observations":1}
        headers={"Accept":"application/json"}
    else:raise ConnectorError("Official "+source_id+" endpoint integration is not yet enabled; import an authorized typed fixing source explicitly")
    request={"url":url,"params":query,"method":"GET","requested_start":start.isoformat(),"requested_end":end.isoformat()}
    if source_id in {"rbnz_nziona","rba_aonia"}:
        normalizer=normalize_rbnz if source_id=="rbnz_nziona" else normalize_rba_xlsx
        result=normalizer(_request_xlsx(url),fetched_at=utcnow(),request=request)
    else:
        raw=_request(url,query,headers=headers,text=True)
        if source_id.startswith("boc_"):result=normalize_boc(raw,source_id,fetched_at=utcnow(),request=request)
        else:result={"ecb_estr":normalize_ecb,"boe_sonia":normalize_boe,"boj_tona":normalize_boj,"rba_aonia":normalize_rba,"bis_nziona":normalize_bis_nziona,"dbnomics_aonia":normalize_dbnomics_aonia}[source_id](raw,fetched_at=utcnow(),request=request)
    result["records"]=[row for row in result["records"] if start.isoformat()<=row["fixing_date"]<=end.isoformat()]
    if not result["records"]:raise ConnectorError("Official source returned no observations within the requested range")
    return result
