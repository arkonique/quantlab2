"""Opt-in live provider validation with immutable evidence, never embedded keys."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
import time
import uuid

from .connectors import catalog, fetch
from .data_engineering import inspect_records
from .store import Store, digest, utcnow


def validate_sources(home=None, source_ids=None, workers=4, on_progress=None):
    store = Store(home)
    from .reference_data import definitions as reference_definitions, fetch as fetch_reference
    references = reference_definitions()
    reference_ids = {item["id"] for item in references}
    sources = catalog() + references
    if source_ids:
        unknown = set(source_ids) - {source["id"] for source in sources}
        if unknown:
            raise ValueError("Unknown providers: " + ", ".join(sorted(unknown)))
        sources = [source for source in sources if source["id"] in source_ids]
    connected = {item["source_id"]:item for item in store.connections()}
    result = {"id":uuid.uuid4().hex,"started_at":utcnow(),"kind":"live-provider-validation","sources":[]}

    def check(source):
        started = time.monotonic()
        item = {"source_id":source["id"],"docs_url":source.get("docs_url"),"terms_url":source.get("terms_url"),"checked_at":utcnow()}
        if source["id"] == "ibkr_gateway" and store.setting("ibkr_enabled", True) is False:
            return {**item,"status":"disabled","reason":"IBKR is off; no Gateway or sign-in request was made."}
        if source["status"] == "configurable":
            return {**item,"status":"blocked_configuration","reason":"Generic REST adapter is implemented; configure an authorized endpoint, credentials and response mapping before a provider-specific check."}
        if source["status"] != "implemented":
            return {**item,"status":"not_implemented","reason":source.get("limitations",source["status"])}
        if source["id"] == "ibkr_gateway" and source["id"] not in connected:
            return {**item,"status":"blocked_setup","reason":"Start and log in to the local IBKR Gateway, then configure port and certificate trust in connection setup."}
        credentials = store.credentials(source["id"]) if source["id"] in connected else {}
        missing = [field["name"] for field in source["credential_fields"] if field.get("required") and not credentials.get(field["name"])]
        if missing:
            return {**item,"status":"blocked_credentials","missing_fields":missing,"reason":"Configure your own free/paid key or identity in local setup; no placeholder credential was sent."}
        if source["id"] in connected and not all(connected[source["id"]].get("entitlement",{}).get(key) for key in ("personal_use","storage","display")):
            return {**item,"status":"blocked_entitlement","reason":"Configured provider rights do not permit this stored validation request."}
        try:
            fetched = (fetch_reference if source["id"] in reference_ids else fetch)(source["id"], source.get("sample_params",{}), credentials)
            import hashlib
            from .store import ROOT
            modules = ["connectors.py"]
            if source["id"] in reference_ids:
                modules += ["reference_data.py"]
            modules += {
                "deribit_options":["market_data.py"],
                "ibkr_gateway":["ibkr.py"],
                "sec_companyfacts":["fundamentals.py"],
                "alpha_listings":["listings.py"],
                "eris_sofr":["rates_data.py"],
                "nyfed_sofr_fixings":["rates_data.py"],
                "nyfed_sofr_index":["rates_data.py"],
                "snb_saron":["saron_data.py","windows_http.py"],
                "six_saron_corrections":["saron_corrections.py"],
                "atlantis_cad_ois":["curve_market_data.py","atlantis_curve_data.py"],
                "eurex_curves":["curve_market_data.py"],
                "boe_ois_curve":["curve_market_data.py"],
                "bluegamma_curves":["curve_market_data.py"],
            }.get(source["id"],[])
            if source["id"].startswith("sharadar_"):modules += ["sharadar.py"]
            hashes={name:hashlib.sha256((ROOT/"quantlab"/name).read_bytes()).hexdigest() for name in modules}
            hashes.update(fetched.get("provenance",{}).get("module_hashes",{}))
            fetched["provenance"] = {**fetched.get("provenance",{}),"validation_only":True,"docs_url":source.get("docs_url"),"terms_url":source.get("terms_url"),"module_hashes":hashes,"request_authority":"User-requested API research validation; commercial redistribution rights are not asserted."}
            valid_empty = source["id"]=="alpha_listings" and fetched.get("provenance",{}).get("validated_empty_response") is True and fetched.get("provenance",{}).get("schema_validated") is True
            quarantine_only=source["id"]=="alpha_listings" and fetched.get("provenance",{}).get("schema_validated") is True and bool(fetched.get("quarantined_records"))
            if not fetched["records"] and not (valid_empty or quarantine_only):
                raw_hash = store.blob(fetched.get("raw"))
                item.update(status="empty_response",raw_hash=raw_hash,reason="Provider was reachable but query returned no observations.")
            else:
                snapshot = store.save_dataset(fetched, "Live validation · " + source["name"],allow_empty=source["id"]=="alpha_listings")
                from .source_status import record_ingestion
                record_ingestion(store, snapshot)
                quality = inspect_records(fetched["records"])
                item.update(status="quarantined_response" if quarantine_only and not fetched["records"] else "passed",dataset_id=snapshot["id"],count=snapshot["count"],raw_hash=snapshot["raw_hash"],records_hash=snapshot["records_hash"],quality=quality,warnings=snapshot["warnings"])
        except Exception as exc:
            # Adapter errors deliberately omit response bodies and credential-bearing URLs.
            item.update(status="failed",error=type(exc).__name__,reason="The explicit validation request failed; this result does not establish a provider outage.")
        item["request_started_at"] = item["checked_at"]
        item["checked_at"] = utcnow()
        item["elapsed_seconds"] = round(time.monotonic()-started,3)
        return item

    with ThreadPoolExecutor(max_workers=max(1,min(int(workers),4))) as pool:
        for future in as_completed([pool.submit(check,source) for source in sources]):
            item = future.result()
            result["sources"].append(item)
            if on_progress:
                on_progress({key:item[key] for key in ("source_id","status","count","error","reason") if key in item})
    result["sources"].sort(key=lambda row:row["source_id"])
    result["finished_at"] = utcnow()
    result["summary"] = {status:sum(item["status"]==status for item in result["sources"]) for status in sorted({item["status"] for item in result["sources"]})}
    result["accepted"] = bool(result["sources"]) and all(item["status"] == "passed" for item in result["sources"])
    result["receipt_hash"] = digest(result)
    folder = store.home/"evidence"/result["id"]
    folder.mkdir(parents=True)
    path = folder/"live-sources.json"
    path.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    store.set_setting("latest_live_validation",{"id":result["id"],"summary":result["summary"],"finished_at":result["finished_at"],"path":str(path)})
    latest = store.setting("source_validation_checks", {})
    for item in result["sources"]:
        latest[item["source_id"]] = {**item,"validation_id":result["id"]}
    store.set_setting("source_validation_checks", latest)
    store.audit("validation.live_sources",{"id":result["id"],"summary":result["summary"]})
    return result
