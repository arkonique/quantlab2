"""Official reference observations. No inferred historical instrument identity."""
import csv
import io
import json
from pathlib import Path

from .resources import bundle_root
from .connectors import _request, _limit, ConnectorError
from .store import utcnow


def definitions():
    data = bundle_root()/"data"
    return [item for filename in ("additional_sources.json","ibkr_source.json","fundamental_sources.json","listing_sources.json","sharadar_sources.json","rate_sources.json","international_rate_sources.json","curve_sources.json","saron_corrections_source.json","atlantis_source.json") for item in json.loads((data/filename).read_text(encoding="utf-8"))]


def fetch_reference(source_id, params=None):
    params = params or {}
    now = utcnow()
    request_started_at = now
    warnings = []
    if source_id == "nyfed_rates":
        rate = params.get("rate","sofr")
        paths = {"sofr":"secured/sofr","effr":"unsecured/effr","obfr":"unsecured/obfr"}
        if rate not in paths:
            raise ValueError("rate must be sofr, effr or obfr")
        limit = _limit(params,30,1000)
        url = f"https://markets.newyorkfed.org/api/rates/{paths[rate]}/last/{limit}.json"
        raw = _request(url,text=True)
        body = json.loads(raw)
        records = []
        for item in body["refRates"]:
            records.append({**item,"series":rate.upper(),"event_time":item["effectiveDate"],"value":float(item["percentRate"])/100,"unit":"decimal overnight annualized rate","available_at":None,"retrieved_at":now,"known_from":now,"source_id":source_id})
        warnings.append("Effective date is not publication time. Rates may be revised; this snapshot is known only from its retrieval time and is not an OIS forward curve.")
        request = {"url":url,"method":"GET"}
    elif source_id == "nasdaq_symbols":
        raw, records = {}, []
        for filename in ("nasdaqlisted.txt","otherlisted.txt"):
            url = "https://www.nasdaqtrader.com/dynamic/SymDir/"+filename
            text = _request(url,headers={"Accept":"text/plain"},text=True)
            raw[filename] = text
            file_received_at = utcnow()
            file_generation_label = next((line for line in text.splitlines() if line.startswith("File Creation Time:")),None)
            lines = [line for line in text.splitlines() if line and not line.startswith("File Creation Time:")]
            for item in csv.DictReader(io.StringIO("\n".join(lines)),delimiter="|"):
                symbol = item.get("Symbol") or item.get("ACT Symbol")
                if not symbol:
                    continue
                venue = "NASDAQ" if filename == "nasdaqlisted.txt" else item.get("Exchange","OTHER")
                records.append({**item,"symbol":symbol,"listing_alias":venue+":"+symbol,"venue_code":venue,"security_name":item.get("Security Name"),"event_time":now,"available_at":now,"available_at_basis":"snapshot_first_observed","retrieved_at":now,"source_id":source_id,"identity_quality":"current listing alias; permanent issuer/security mapping unresolved","source_file":filename,"file_received_at":file_received_at,"file_generation_label":file_generation_label,"file_generation_timezone":None})
        request = {"urls":["https://www.nasdaqtrader.com/dynamic/SymDir/"+name for name in raw],"method":"GET"}
        warnings.append("Current listing reference, not historical membership or a delisted-security database. Snapshot timestamps describe observation of the directory, not IPO or delisting dates. Symbol reuse is unresolved.")
    else:
        raise ValueError("Unknown official reference source")
    if not records:
        raise ConnectorError("Reference source returned no records")
    now = utcnow()
    for row in records:
        row["retrieved_at"] = now
        if source_id == "nasdaq_symbols":
            row.update(event_time=now,available_at=now)
        else:
            row["known_from"] = now
    return {"source_id":source_id,"fetched_at":now,"records":records,"raw":raw,"request":request,"warnings":warnings,"provenance":{"request_started_at":request_started_at,"snapshot_completed_at":now,"asynchronous_source_files":source_id=="nasdaq_symbols"}}


def fetch(source_id, params=None, credentials=None):
    if source_id=="six_saron_corrections":
        from .saron_corrections import fetch as fetch_corrections
        return fetch_corrections(source_id,params)
    if source_id=="snb_saron":
        from .saron_data import fetch as fetch_saron
        return fetch_saron(source_id,params)
    from .curve_market_data import SOURCE_IDS as curve_ids,fetch as fetch_curve
    if source_id in curve_ids:return fetch_curve(source_id,params,credentials)
    from .international_rates_data import SOURCE_IDS, fetch as fetch_international_rates
    if source_id in SOURCE_IDS:
        return fetch_international_rates(source_id,params)
    if source_id in {"eris_sofr","nyfed_sofr_fixings","nyfed_sofr_index"}:
        from .rates_data import fetch as fetch_rates
        return fetch_rates(source_id,params,credentials)
    if source_id.startswith("sharadar_"):
        from .sharadar import fetch as fetch_sharadar
        return fetch_sharadar(source_id,params,credentials)
    if source_id == "alpha_listings":
        from .listings import fetch as fetch_listings
        return fetch_listings(source_id,params or {},credentials or {})
    if source_id == "sec_companyfacts":
        from .fundamentals import fetch as fetch_fundamentals
        return fetch_fundamentals(source_id,params or {},credentials or {})
    if source_id == "ibkr_gateway":
        from .ibkr import fetch as fetch_ibkr
        return fetch_ibkr(params or {},credentials or {})
    if source_id == "deribit_options":
        from .market_data import options_snapshot
        return options_snapshot(currency=(params or {}).get("currency","BTC"))
    return fetch_reference(source_id,params)
