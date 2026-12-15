"""Hash-verified administrator SARON corrections, distinct from SNB raw data.

The public 2019 notice supplies fourteen historical observations omitted by the
received SNB history. A reviewed transcription is bound to the exact PDF bytes;
this adapter does not claim to parse arbitrary PDF tables at runtime. Availability
is the actual document receipt, not the fixing date or the notice's date.
"""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from urllib import error as http_error, request as http_request

from .resources import bundle_root
from .connectors import ConnectorError, _PublicHTTPSHandler, _NoRedirect
from .international_rates_data import _dataset, _instant
from .store import canonical, utcnow

SOURCE_ID = "six_saron_corrections"
SOURCE_IDS = FIXING_SOURCE_IDS = frozenset({SOURCE_ID})
DOCUMENT_URL = "https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf"
DOCUMENT_SHA256 = "af95fb70aa3ff0eff385f4e6d87f23c9705490e404d3ab6b1cf9a2adb617f524"
DOCUMENT_BYTES = 161382
MAX_BYTES = 1024*1024
_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
_MANIFEST_BYTES = (bundle_root()/"data"/"saron_corrections.json").read_bytes()
_MANIFEST_HASH = hashlib.sha256(_MANIFEST_BYTES).hexdigest()
_PERCENT = re.compile(r"[+-]?\d+(?:\.\d{1,6})?\Z")
_DATES = (
    "1999-07-06", "1999-07-08", "1999-07-09", "1999-07-16", "1999-07-22", "1999-07-30",
    "1999-09-09", "1999-09-14", "1999-09-22", "1999-12-31", "2000-01-03", "2001-12-31",
    "2011-09-27", "2012-10-31",
)
_EXPECTED_TABLE_SHA256 = "b9a5146900aec4497002e1835e84519328b2c20f8eda2f76ea1ac09f96965b44"


def _verify_manifest(manifest):
    if (not isinstance(manifest, dict) or manifest.get("source_id") != SOURCE_ID
            or manifest.get("document_url") != DOCUMENT_URL
            or manifest.get("document_sha256") != DOCUMENT_SHA256
            or manifest.get("document_bytes") != DOCUMENT_BYTES
            or manifest.get("document_publication_date") != "2019-07-19"
            or manifest.get("document_publication_time_known") is not False
            or manifest.get("benchmark_isin") != "CH0049613687"
            or manifest.get("benchmark_index") != "CHF-SARON"
            or manifest.get("benchmark_symbol") != "SARON"
            or manifest.get("benchmark_fixing") != "SRFXON3 final 18:00 Europe/Zurich close"
            or manifest.get("provider_unit") != "percent annualized ACT/360"):
        raise ValueError("SARON correction manifest has a different source, document, fixing or unit identity")
    rows=manifest.get("corrections")
    if not isinstance(rows,list) or len(rows)!=14:
        raise ValueError("SARON correction manifest must retain all fourteen administrator observations")
    if tuple(row.get("fixing_date") if isinstance(row,dict) else None for row in rows) != _DATES:
        raise ValueError("SARON correction dates must be the fourteen unique ordered administrator dates")
    for row in rows:
        if set(row)!={"fixing_date","value_percent"} or not isinstance(row["value_percent"],str) or not _PERCENT.fullmatch(row["value_percent"]):
            raise ValueError("SARON correction percentage must retain at most six decimal places without rounding")
        if abs(Decimal(row["value_percent"]))>1000:
            raise ValueError("SARON correction percentage exceeds the supported scale")
    if hashlib.sha256(canonical(rows)).hexdigest()!=_EXPECTED_TABLE_SHA256:
        raise ValueError("Reviewed SARON correction table integrity failure")
    return manifest


_MANIFEST = _verify_manifest(json.loads(_MANIFEST_BYTES))
_TABLE_HASH = hashlib.sha256(canonical(_MANIFEST["corrections"])).hexdigest()


def _download_document():
    """Fetch one fixed public PDF with validated public DNS/TLS and no redirects."""
    req=http_request.Request(DOCUMENT_URL,headers={"User-Agent":"QuantLab2 public-data research",
        "Accept":"application/pdf","Accept-Encoding":"identity"})
    opener=http_request.build_opener(http_request.ProxyHandler({}),_PublicHTTPSHandler(),_NoRedirect())
    try:
        with opener.open(req,timeout=25) as response:
            length=response.headers.get("Content-Length")
            if length and int(length)>MAX_BYTES:
                raise ConnectorError("SIX correction notice exceeds the 1 MiB source bound")
            binary=response.read(MAX_BYTES+1)
        if len(binary)>MAX_BYTES:
            raise ConnectorError("SIX correction notice exceeds the 1 MiB source bound")
        return binary
    except http_error.HTTPError as error:
        code=error.code; error.close()
        raise ConnectorError("SIX public correction notice returned HTTP "+str(code)+"; no redirect or access bypass was attempted") from None
    except ConnectorError:
        raise
    except (http_error.URLError,OSError,TimeoutError,ValueError):
        raise ConnectorError("SIX public correction notice download failed with certificate verification enabled") from None


def normalize_pdf(binary, *, fetched_at, request):
    """Bind the reviewed numeric table to exact received administrator bytes."""
    if not isinstance(binary,bytes) or not 1<=len(binary)<=MAX_BYTES or not binary.startswith(b"%PDF-"):
        raise ValueError("SIX correction input must be a bounded original PDF")
    document_hash=hashlib.sha256(binary).hexdigest()
    if document_hash!=DOCUMENT_SHA256 or len(binary)!=DOCUMENT_BYTES:
        raise ValueError("SIX correction PDF identity changed; reverify the administrator table before using it")
    if not isinstance(request,dict) or request.get("url")!=DOCUMENT_URL or request.get("method")!="GET":
        raise ValueError("Use the fixed administrator correction document source")
    receipt=_instant(fetched_at)
    if receipt<datetime(2019,7,19,tzinfo=timezone.utc):
        raise ValueError("SIX correction receipt predates the dated public notice")
    manifest=_verify_manifest(deepcopy(_MANIFEST))
    table_hash=hashlib.sha256(canonical(manifest["corrections"])).hexdigest()
    if table_hash!=_TABLE_HASH:
        raise ValueError("Reviewed SARON correction table integrity failure")
    observations=[{"date":row["fixing_date"],"value":float(Decimal(row["value_percent"])/Decimal(100)),
        "provider_fields":{"provider_value_percent":row["value_percent"],"administrator_notice_date":"2019-07-19",
            "table_column":"SARON","document_sha256":document_hash}} for row in manifest["corrections"]]
    raw={"document_format":"application/pdf","document_base64":base64.b64encode(binary).decode("ascii"),
        "document_sha256":document_hash,"curated_table":deepcopy(manifest["corrections"]),
        "curated_table_sha256":table_hash,"manifest_sha256":_MANIFEST_HASH,
        "mapping_basis":manifest["table_mapping"]}
    result=_dataset(SOURCE_ID,raw,observations,fetched_at=fetched_at,request=request,
        metadata={"original_publisher":"SIX Index Ltd","administrator_notice":manifest["document_title"],
            "notice_publication_date":"2019-07-19","notice_publication_time_known":False,
            "original_vintage":False,"document_url":DOCUMENT_URL,"document_sha256":document_hash,
            "document_bytes":len(binary),"benchmark_isin":"CH0049613687",
            "benchmark_fixing":"SARON final 18:00 Europe/Zurich closing fixing (SRFXON3)",
            "source_precision":"Original percentages up to six decimal places, divided by 100 without rounding",
            "table_mapping_basis":manifest["table_mapping"],"curated_table_sha256":table_hash,
            "table_location":manifest["table_location"],"manifest_sha256":_MANIFEST_HASH,
            "coverage":{"observation_count":14,"first_observation":_DATES[0],"last_observation":_DATES[-1],
                "complete_history_asserted":False,"role":"Fourteen administrator-published historical gap corrections only"}},
        warnings=["Fourteen actual administrator-published corrections, not a full or current SARON feed.",
            "The numeric table is a reviewed transcription bound to the exact received PDF hash, not a runtime PDF-table parser.",
            "This is a separate correction source; SNB raw observations are retained unchanged. Select both sources explicitly when required.",
            "Public delayed access and published numeric facts do not establish every permitted financial or derived-data use; SIX conditions still apply."])
    result["provenance"]["module_hashes"].update({"saron_corrections.py":_SOURCE_HASH,
        "saron_corrections.json":_MANIFEST_HASH})
    for row in result["records"]:
        row.update(source_role="official_primary_administrator_correction",benchmark_isin="CH0049613687",
            benchmark_fixing="SRFXON3",original_publisher="SIX Index Ltd",
            verification_basis="Exact administrator correction PDF hash plus reviewed SARON-column transcription; actual receipt availability")
    return result


def fetch(source_id,params=None):
    if source_id!=SOURCE_ID:
        raise ValueError("Unknown SARON correction source")
    if params is None:params={}
    if not isinstance(params,dict) or set(params)-{"start_date","end_date"}:
        raise ValueError("SARON correction parameters: optional start_date and end_date only")
    start=params.get("start_date",_DATES[0]); end=params.get("end_date",_DATES[-1])
    for day in (start,end):
        if not isinstance(day,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",day):
            raise ValueError("SARON correction dates require YYYY-MM-DD")
        date.fromisoformat(day)
    if start>end or start<"1999-06-30":
        raise ValueError("Choose an increasing SARON correction range since 1999-06-30")
    if not any(start<=day<=end for day in _DATES):
        raise ConnectorError("Requested range contains none of the fourteen administrator SARON corrections")
    request={"url":DOCUMENT_URL,"method":"GET","requested_start":start,"requested_end":end,
        "benchmark_isin":"CH0049613687","series_selector":"SARON administrator correction column"}
    binary=_download_document()
    result=normalize_pdf(binary,fetched_at=utcnow(),request=request)
    result["records"]=[row for row in result["records"] if start<=row["fixing_date"]<=end]
    result["provenance"]["requested_range"]={"start_date":start,"end_date":end}
    result["provenance"]["transport"]="Fixed public HTTPS PDF; validated public DNS and TLS, proxies and redirects disabled"
    return result
