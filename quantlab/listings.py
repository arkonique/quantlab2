"""Validated Alpha Vantage listing episodes, not a permanent security master.

A historical query is a retrospective provider answer received now. Its dates
must never be represented as the original publication/knowledge timestamps.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re

from .connectors import ConnectorError, _request, _scrub
from .store import digest, utcnow

SOURCE_ID="alpha_listings"
URL="https://www.alphavantage.co/query"
HEADERS=("symbol","name","exchange","assetType","ipoDate","delistingDate","status")
MAX_BYTES=8*1024*1024
MAX_RECORDS=200000
# Identity of the source loaded by this process, not whichever revision may
# happen to be present on disk when a long-running service finishes a request.
_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()


class ListingValidationError(ConnectorError):
    """Unaccepted response with bounded, previously redacted replay evidence."""
    def __init__(self,message,*,raw_response,request,fetched_at,raw_omitted_reason=None):
        super().__init__(message)
        self.raw_response=raw_response
        self.request=request
        self.fetched_at=fetched_at
        self.source_id=SOURCE_ID
        self.raw_omitted_reason=raw_omitted_reason
        self.adapter_sha256=_SOURCE_HASH


def _redact_response(raw,credentials):
    raw=_scrub(raw,credentials)
    if isinstance(raw,str) and raw.lstrip("\ufeff \t\r\n").startswith(("{","[")):
        try:payload=json.loads(raw.lstrip("\ufeff"))
        except (ValueError,RecursionError):return raw
        # JSON escapes can encode a secret invisibly to literal text replacement.
        # Decode provider error objects, recursively scrub values AND keys, then
        # retain their complete redacted content as normalized JSON text.
        def scrub(node):
            if isinstance(node,str):return _scrub(node,credentials)
            if isinstance(node,list):return [scrub(value) for value in node]
            if isinstance(node,dict):return {scrub(key):scrub(value) for key,value in node.items()}
            return node
        return json.dumps(scrub(payload),ensure_ascii=False)
    return raw


def _date(value,label):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ConnectorError(label+" must be YYYY-MM-DD")
    try:return date.fromisoformat(value)
    except ValueError:raise ConnectorError("Invalid "+label) from None


def _text(value,label,maximum):
    if not isinstance(value,str) or not value.strip() or len(value)>maximum or any(ord(c)<32 for c in value):
        raise ConnectorError("Listing "+label+" is missing or invalid")
    return value.strip()


def _controls(params,observed_day):
    params={} if params is None else params
    if not isinstance(params,dict) or set(params)-{"state","date"}:
        raise ConnectorError("Listing parameters are state and optional historical date; partial-list filters are not supported")
    state=params.get("state","active")
    if not isinstance(state,str) or state not in {"active","delisted"}:raise ConnectorError("Listing state must be active or delisted")
    requested=params.get("date")
    query={"function":"LISTING_STATUS","state":state}
    if "date" in params:
        day=_date(requested,"requested date")
        if not date(2010,1,1)<day<=observed_day:
            raise ConnectorError("Requested listing date must be after 2010-01-01 and no later than the receipt/current UTC date")
        query["date"]=requested
    return state,requested,query


def _normalize(raw_text,state,requested_date,receipt):
    if not isinstance(raw_text,str) or len(raw_text.encode("utf-8"))>MAX_BYTES:
        raise ConnectorError("Listing response exceeds the 8 MiB limit or is not text")
    cleaned=raw_text.lstrip("\ufeff")
    if cleaned.lstrip().startswith(("{","[")):
        # Alpha Vantage can return HTTP 200 for quota, entitlement and key errors.
        # Do not include provider messages that might echo credentials.
        try:payload=json.loads(cleaned)
        except ValueError:raise ConnectorError("Listing response is JSON instead of the required CSV") from None
        labels=[key for key in ("Error Message","Note","Information") if isinstance(payload,dict) and key in payload]
        raise ConnectorError("Alpha Vantage returned "+("/".join(labels) if labels else "JSON")+" instead of listings; check your own key, endpoint entitlement and request allowance")
    try:
        reader=csv.reader(io.StringIO(cleaned,newline=""),strict=True)
        header=next(reader,None)
        if header is None or len(header)!=len(HEADERS) or len(set(header))!=len(HEADERS) or set(header)!=set(HEADERS):
            raise ConnectorError("Listing CSV must contain exactly the seven expected, unique schema columns")
        records=[];episodes={};groups={};quarantine=[];raw_count=0
        receipt_day=datetime.fromisoformat(receipt.replace("Z","+00:00")).astimezone(timezone.utc).date()
        anchor=_date(requested_date,"requested date") if requested_date else receipt_day
        for row in reader:
            raw_count+=1
            if raw_count>MAX_RECORDS:raise ConnectorError("Listing response exceeds 200,000 rows; no partial universe was accepted")
            if len(row)!=len(header):raise ConnectorError("Listing CSV has a missing or extra field; no partial universe was accepted")
            original=dict(zip(header,row))
            try:
                symbol=_text(original["symbol"],"symbol",100)
                name=_text(original["name"],"name",1000)
                exchange=_text(original["exchange"],"exchange",100)
                asset_type=original["assetType"]
                provider_status=original["status"]
                if asset_type not in {"Stock","ETF"}:raise ConnectorError("Unknown listing asset type; expected Stock or ETF")
                if provider_status not in {"Active","Delisted"}:raise ConnectorError("Unknown provider listing status")
                ipo=_date(original["ipoDate"],"listing IPO date")
                delisting=None if original["delistingDate"] in {"null",""} else _date(original["delistingDate"],"listing delisting date")
                if state=="delisted" and delisting is None:raise ConnectorError("Delisted row lacks a delisting date")
            except ConnectorError as exc:
                reason=str(exc)
                quarantine.append({"source_id":SOURCE_ID,"row_number":raw_count,"original_fields":original,"reason":reason,
                                   "quarantine_id":digest({"source_id":SOURCE_ID,"original_fields":original,"reason":reason}),
                                   "retrieved_at":receipt,"known_from":receipt,"available_at":receipt,
                                   "available_at_basis":"snapshot_first_observed"})
                continue
            status=provider_status.lower()
            if status!=state:raise ConnectorError("Provider row status conflicts with the requested listing state")
            if ipo>anchor:raise ConnectorError("Listing IPO date lies after the requested/current observation date")
            if delisting is not None and ipo>delisting:raise ConnectorError("Listing delisting date precedes its IPO date")
            if state=="delisted" and (delisting is None or delisting>anchor):
                raise ConnectorError("Delisted row lacks a delisting date on or before the requested/current observation date")
            if state=="active" and delisting is not None and delisting<=anchor:
                raise ConnectorError("Active row is already delisted on the requested/current observation date")
            episode={"source_id":SOURCE_ID,"symbol":symbol,"exchange":exchange,"asset_type":asset_type,"ipo_date":ipo.isoformat()}
            listing_id=digest(episode)
            economic={**episode,"name":name,"delisting_date":delisting.isoformat() if delisting else None,"status":status}
            fact_id=digest(economic)
            candidate={**economic,"provider_status":provider_status,"listing_id":listing_id,"fact_id":fact_id,
                            "security_id":None,"issuer_id":None,"requested_date":requested_date,
                            "event_time":requested_date or receipt,
                            "event_time_basis":"provider_query_date" if requested_date else "current_snapshot_first_observed",
                            "available_at":receipt,"available_at_basis":"snapshot_first_observed",
                            "retrieved_at":receipt,"known_from":receipt,
                            "source_row_number":raw_count,
                            "asof_basis":"provider_retrospective_not_original_vintage","original_fields":original}
            episodes.setdefault(listing_id,[]).append(candidate)
        # Resolve lifetime ambiguity across every candidate episode, including
        # episodes already carrying conflicting facts. Using the greatest
        # reported end is conservative when an episode has competing dates.
        for listing_id,members in episodes.items():
            first=members[0]
            ends=[_date(record["delisting_date"],"delisting date") if record["delisting_date"] else date.max for record in members]
            groups.setdefault((first["symbol"],first["exchange"],first["asset_type"]),[]).append(
                (_date(first["ipo_date"],"IPO date"),max(ends),listing_id))
        overlapping=set();lifetime_conflict_groups=[]
        for key,intervals in groups.items():
            intervals.sort()
            greatest_previous_end=date.min;involved=[]
            for index,(start,end,listing_id) in enumerate(intervals):
                # Prefix maximum catches a long episode overlapping several
                # later episodes even when adjacent short episodes are disjoint.
                touches_previous=index>0 and greatest_previous_end>=start
                touches_next=index+1<len(intervals) and end>=intervals[index+1][0]
                if touches_previous or touches_next:
                    overlapping.add(listing_id);involved.append(listing_id)
                greatest_previous_end=max(greatest_previous_end,end)
            if involved:lifetime_conflict_groups.append({"symbol":key[0],"exchange":key[1],"asset_type":key[2],"listing_ids":involved})
        duplicates_removed=0;duplicate_episodes=[];conflicting_episodes=0
        for listing_id,members in episodes.items():
            conflicting=len({record["fact_id"] for record in members})>1
            if conflicting or listing_id in overlapping:
                # All competing facts are unresolved. Never privilege whichever
                # issuer name or status happened to be first in the CSV.
                conflicting_episodes+=int(conflicting)
                reasons=[]
                if conflicting:reasons.append("Conflicting economic facts share a source listing episode")
                if listing_id in overlapping:reasons.append("Overlapping or same-day touching different-IPO episodes share the symbol/exchange/asset type")
                reason="; ".join(reasons)+"; every involved source row was quarantined"
                for record in members:
                    original=record["original_fields"]
                    quarantine.append({"source_id":SOURCE_ID,"row_number":record["source_row_number"],"original_fields":original,
                                       "reason":reason,"listing_id":listing_id,"fact_id":record["fact_id"],
                                       "quarantine_id":digest({"source_id":SOURCE_ID,"original_fields":original,"reason":reason}),
                                       "retrieved_at":receipt,"known_from":receipt,"available_at":receipt,
                                       "available_at_basis":"snapshot_first_observed"})
                continue
            record=members[0]
            records.append(record)
            if len(members)>1:
                duplicates_removed+=len(members)-1
                duplicate_episodes.append({"listing_id":listing_id,"fact_id":record["fact_id"],"retained_row_number":record["source_row_number"],
                                           "removed_row_numbers":[member["source_row_number"] for member in members[1:]],"removed_count":len(members)-1})
        future_delistings=sum(record["delisting_date"] is not None and _date(record["delisting_date"],"delisting date")>anchor for record in records)
        if raw_count!=len(records)+len(quarantine)+duplicates_removed:
            raise ConnectorError("Listing row accounting failed; no partial response was accepted")
        quarantine.sort(key=lambda record:record["row_number"])
        return records,header,future_delistings,quarantine,raw_count,duplicates_removed,duplicate_episodes,conflicting_episodes,overlapping,lifetime_conflict_groups
    except csv.Error:
        raise ConnectorError("Malformed listing CSV; no partial universe was accepted") from None


def fetch(source_id,params=None,credentials=None):
    if source_id!=SOURCE_ID:raise ConnectorError("Unknown listing source")
    params={} if params is None else params
    credentials={} if credentials is None else credentials
    state,requested,query=_controls(params,datetime.now(timezone.utc).date())
    if not isinstance(credentials,dict) or set(credentials)-{"api_key"}:
        raise ConnectorError("Listing setup accepts only your Alpha Vantage API key")
    key=credentials.get("api_key")
    if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,256}",key) or key.lower() in {"demo","your_api_key","your_api_key_here","replace_me","changeme","your_key"}:
        raise ConnectorError("Configure your own Alpha Vantage API key in setup; no demo or placeholder credential is sent")
    raw=_request(URL,{**query,"apikey":key},headers={"Accept":"*/*"},text=True,retry_429=False)
    # Redact once before normalization, so neither preserved fields nor provider
    # error text can cause the supplied secret to enter a stored snapshot.
    raw=_redact_response(raw,{"api_key":key})
    return normalize_listing_csv(raw,params,fetched_at=utcnow())


def normalize_listing_csv(raw,params=None,*,fetched_at):
    """Replay a previously redacted CSV with its original trusted receipt time.

    No network or credential access occurs. The caller supplies archival text
    already redacted at ingestion and the retained receipt timestamp; a new
    historical date never manufactures an original publication vintage.
    """
    if not isinstance(fetched_at,str):raise ConnectorError("fetched_at must be a timezone-aware receipt timestamp")
    try:observed=datetime.fromisoformat(fetched_at.replace("Z","+00:00"))
    except ValueError:raise ConnectorError("Invalid fetched_at receipt timestamp") from None
    if observed.tzinfo is None:raise ConnectorError("fetched_at requires a timezone")
    receipt=fetched_at
    state,requested,query=_controls(params,observed.astimezone(timezone.utc).date())
    safe_request={"url":URL,"method":"GET","params":query}
    if not isinstance(raw,str):
        raise ListingValidationError("Listing response must be text",raw_response=None,request=safe_request,fetched_at=receipt,raw_omitted_reason="not_text")
    try:raw_bytes=len(raw.encode("utf-8"))
    except UnicodeError:
        raise ListingValidationError("Listing response is not valid UTF-8 text",raw_response=None,request=safe_request,fetched_at=receipt,raw_omitted_reason="invalid_text") from None
    if raw_bytes>MAX_BYTES:
        # The HTTPS transport already enforces this cap. Apply it again to the
        # public offline-replay path without attaching an unbounded error body.
        raise ListingValidationError("Listing response exceeds the 8 MiB limit",raw_response=None,request=safe_request,fetched_at=receipt,raw_omitted_reason="response_size_cap")
    try:records,header,future,quarantine,raw_count,duplicates_removed,duplicate_episodes,conflicting_episodes,overlapping,lifetime_conflict_groups=_normalize(raw,state,requested,receipt)
    except ConnectorError as exc:
        raise ListingValidationError(str(exc),raw_response=raw,request=safe_request,fetched_at=receipt) from None
    warnings=["Historical query dates are retrospective provider answers, not original publication vintages. available_at and known_from describe receipt now, never the historical request date.",
              "listing_id is a source-specific symbol/exchange/type/IPO episode key, not a permanent security or issuer identifier; symbol changes, reuse and migrations require independent reconciliation.",
              "Some historical results back-project current ticker aliases (observed META in a 2019 response); the provider's historical query does not certify original historical ticker names.",
              "Provider coverage, corrections, corporate actions, delisting proceeds and index membership are not certified by this listing response.",
              "Default Alpha Vantage terms cover private individual noncommercial use; commercial use or redistribution requires appropriate written rights. Free request allowance is shared with other endpoints."]
    if future:warnings.append(str(future)+" active-at-query records retain later delisting facts; these are retrospective future information and must not be treated as known on the query date.")
    if duplicates_removed:warnings.append(str(duplicates_removed)+" exact economic duplicate rows were explicitly removed; raw CSV and duplicate episode/row counts are retained.")
    if overlapping:warnings.append(str(len(overlapping))+" source episodes were quarantined for overlapping or same-day touching lifetimes; all involved rows were retained as unresolved rather than merging different IPO episodes.")
    if quarantine:warnings.append(str(len(quarantine))+" rows were explicitly quarantined for missing/unknown fields/dates, conflicting episode facts or overlapping lifetimes. The accepted subset is not a complete listing universe; retain the quarantine artifact and reconcile before membership research.")
    if raw_count==0:warnings.append("Schema-valid CSV contains zero rows. The empty query result is retained explicitly; it does not independently certify complete market coverage.")
    empty=raw_count==0
    return {"source_id":SOURCE_ID,"fetched_at":receipt,"records":records,"raw":raw,
            "quarantined_records":quarantine,
            "validated_empty_response":empty,"request":safe_request,"warnings":warnings,
            "provenance":{"adapter":"Alpha Vantage LISTING_STATUS CSV","adapter_sha256":_SOURCE_HASH,
                          "module_hashes":{"listings.py":_SOURCE_HASH},"schema_version":1,"schema_validated":True,
                          "csv_columns":header,"validated_empty_response":empty,"requested_state":state,"requested_date":requested,
                          "record_count":len(records),"raw_row_count":raw_count,"quarantine_count":len(quarantine),
                          "duplicate_rows_removed":duplicates_removed,"duplicate_episodes":duplicate_episodes,"conflicting_episode_count":conflicting_episodes,
                          "overlapping_episode_count":len(overlapping),"lifetime_conflict_group_count":len(lifetime_conflict_groups),"lifetime_conflict_groups":lifetime_conflict_groups,
                          "snapshot_complete":not quarantine,"retrospective_future_delisting_rows":future,
                          "snapshot_complete_basis":"all response economic facts normalized without quarantine, with explicit exact-duplicate accounting; not market coverage certification",
                          "coverage_certified":False,
                          "asof_basis":"provider_retrospective_not_original_vintage","snapshot_first_observed_at":receipt,
                          "permanent_security_identity":False,"raw_response_policy":"complete response text with supplied credential redacted; no row truncation"}}
