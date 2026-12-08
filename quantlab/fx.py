"""Frozen paper-account reporting with indicative Bank of Canada FX observations.

This workflow selects and verifies identities, dates and source receipts. All
currency cross-rates, consolidation and P&L arithmetic are computed in C++.
It never converts an account's cash, places trades or fetches data implicitly.
"""
from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
import hashlib
import json
import math
from pathlib import Path
import re

from . import native, paper, store as store_module
from .store import canonical, digest, utcnow

_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
SOURCE_ID = "bank_of_canada"
SERIES = {currency: "FX" + currency + "CAD" for currency in
          ("USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD")}
CURRENCIES = ("CAD", *SERIES)
UNITS = {"USD": "Canadian dollars per US dollar", "EUR": "Canadian dollars per euro",
         "GBP": "Canadian dollars per UK pound sterling", "JPY": "Canadian dollars per Japanese yen",
         "CHF": "Canadian dollars per Swiss franc", "AUD": "Canadian dollars per Australian dollar",
         "NZD": "Canadian dollars per New Zealand dollar"}
METHODS = frozenset({"currency_consolidation", "fx_attribution", "fx_ledger_attribution"})
_DEPENDENCIES = {"fx.py": _SOURCE_HASH, "paper.py": paper._SOURCE_HASH,
                 "native.py": hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
                 "store.py": hashlib.sha256(Path(store_module.__file__).read_bytes()).hexdigest()}
_COMMON = {"reporting_currency", "as_of", "max_age_days", "max_account_age_days", "latest_saved"}
_CONSOLIDATION = _COMMON | {"account_ids", "receipt_ids", "dataset_ids", "fx_date", "scenarios"}
_ATTRIBUTION = _COMMON | {"start_receipt_ids", "end_receipt_ids", "start_dataset_ids", "end_dataset_ids",
                         "start_fx_date", "end_fx_date"}
_WARNINGS = [
    "Bank of Canada daily average rates are indicative reporting inputs, not executable FX quotes or conversion instructions.",
    "Paper marks, account valuations and daily FX observations can be asynchronous; this does not claim synchronized market prices.",
    "Actual source receipt times establish availability when original publication timestamps are unknown; original historical vintages are not reconstructed.",
]


def _instant(value, label="as_of"):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError(label + " requires an ISO timestamp with timezone")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(label + " requires an ISO timestamp with timezone") from None
    if result.tzinfo is None:
        raise ValueError(label + " requires a timezone")
    return result.astimezone(timezone.utc)


def _day(value, label="FX date"):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(label + " requires YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid " + label) from None


def _observed(value, label):
    if isinstance(value, str) and len(value) == 10:
        return datetime.combine(_day(value, label), datetime.min.time(), timezone.utc)
    return _instant(value, label)


def _number(value, label, *, positive=False):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0 or (positive and value == 0):
        raise ValueError(label + " must be finite " + ("positive" if positive else "nonnegative") + " numeric data")
    return value


def _ids(values, label, maximum=100):
    if not isinstance(values, list) or not 1 <= len(values) <= maximum:
        raise ValueError(label + " requires 1 to " + str(maximum) + " explicit IDs")
    for value in values:
        paper._id(value, label)
    if len(set(values)) != len(values):
        raise ValueError(label + " cannot contain duplicate IDs")
    return values


def _age(value, label):
    if type(value) is not int or not 0 <= value <= 3660:
        raise ValueError(label + " must be an integer in [0,3660]")
    return value


def _scenario_currencies(values):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("scenarios must contain at most 100 explicit hypothetical shocks")
    currencies = set(); seen = set()
    for scenario in values:
        if not isinstance(scenario, dict) or set(scenario) != {"id", "shocks"}:
            raise ValueError("Each FX scenario requires id and shocks")
        identifier = paper._id(scenario["id"], "FX scenario ID")
        if identifier in seen:
            raise ValueError("Duplicate FX scenario ID")
        seen.add(identifier); shocks = scenario["shocks"]
        if not isinstance(shocks, dict) or len(shocks) > 8:
            raise ValueError("Scenario shocks must be a supported currency map")
        for currency, value in shocks.items():
            if currency not in CURRENCIES:
                raise ValueError("Unsupported FX scenario currency")
            if type(value) not in (float, int) or not math.isfinite(value) or not -1 < value <= 10:
                raise ValueError("FX scenario shocks must lie in (-1,10]")
            currencies.add(currency)
    return currencies


def _series(metadata):
    """The generic connector retains the exact request URL, not params.series."""
    request = metadata.get("request", {})
    match = re.fullmatch(r"https://www\.bankofcanada\.ca/valet/observations/([A-Z0-9]+)/json", request.get("url", ""))
    result = match.group(1) if match else None
    declared = request.get("series") or request.get("params", {}).get("series")
    if declared is not None and declared != result:
        raise ValueError("Bank of Canada request series conflicts with its fixed source URL")
    return result


def _source_identity(metadata):
    return {key: metadata[key] for key in ("id", "source_id", "raw_hash", "records_hash", "fetched_at")} | {
        "provenance_hash": digest(metadata.get("provenance", {})),
        "request_hash": digest(metadata.get("request", {})),
        "simulated": bool(metadata.get("simulated", False))}


def observations(store, identifier):
    """Pure schema/parity checks apart from verified immutable snapshot reads.

    The fixed known series identifies CAD per one foreign unit. No inverse or
    cross-rate arithmetic is performed here. Null source observations stay absent.
    """
    snapshot = store.dataset(identifier); metadata = snapshot["dataset"]
    if metadata["source_id"] != SOURCE_ID or metadata.get("simulated"):
        raise ValueError("FX inputs require actual saved Bank of Canada snapshots")
    series = _series(metadata)
    currency = next((key for key, value in SERIES.items() if value == series), None)
    if currency is None:
        raise ValueError("Unsupported Bank of Canada FX series; choose the seven declared CAD quote series")
    fetched = _instant(metadata["fetched_at"], "FX snapshot receipt")
    raw = store.read_blob(metadata["raw_hash"])
    if not isinstance(raw, (str, dict)) or len(canonical(raw)) > 16 * 1024 * 1024:
        raise ValueError("Bank of Canada raw response must be bounded saved JSON")
    try:
        body = json.loads(raw.lstrip("\ufeff")) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        raise ValueError("Malformed Bank of Canada raw JSON") from None
    details = body.get("seriesDetail") if isinstance(body, dict) else None
    if not isinstance(details, dict) or set(details) != {series} or not isinstance(details[series], dict):
        raise ValueError("Bank of Canada raw response lacks the exact requested series metadata")
    if details[series].get("label") != currency + "/CAD":
        raise ValueError("Bank of Canada raw series label does not verify the expected foreign/CAD direction")
    semantics = details[series].get("metadata")
    if not isinstance(semantics, dict) or semantics.get("unit") != UNITS[currency]:
        raise ValueError("Bank of Canada raw FX unit is not Canadian dollars per one declared foreign unit")
    if details[series].get("dateFormat") != "daily" or semantics.get("frequency") != "Business daily":
        raise ValueError("Bank of Canada FX source must have daily dates and business-daily frequency")
    raw_rows = body.get("observations")
    if not isinstance(raw_rows, list) or not 1 <= len(raw_rows) <= 200000:
        raise ValueError("Bank of Canada FX observations must be a bounded nonempty list")
    source_rows = {}
    for item in raw_rows:
        if not isinstance(item, dict):
            raise ValueError("Malformed Bank of Canada raw observation")
        day = _day(item.get("d"), "FX observation date").isoformat()
        if day in source_rows:
            raise ValueError("Duplicate raw FX observation dates")
        if _observed(day, "FX date") > fetched:
            raise ValueError("FX observation occurs after its actual snapshot receipt")
        cell = item.get(series)
        if cell is not None and (not isinstance(cell, dict) or "v" not in cell):
            raise ValueError("Malformed Bank of Canada raw FX value")
        text = cell.get("v") if cell else None
        if text in (None, ""):
            value = None
        else:
            if isinstance(text, bool):
                raise ValueError("Invalid raw FX rate")
            try:
                value = float(text)
            except (ValueError, TypeError, OverflowError):
                raise ValueError("Invalid raw FX rate") from None
            _number(value, "raw FX rate", positive=True)
        source_rows[day] = {"value": value, "raw_hash": digest(item)}
    records = snapshot["records"]
    if not isinstance(records, list) or not 1 <= len(records) <= 200000 or digest(records) != metadata["records_hash"]:
        raise RuntimeError("FX normalized records identity failure")
    identity = _source_identity(metadata); result = []; seen = set()
    for row in records:
        if not isinstance(row, dict) or row.get("series") != series:
            raise ValueError("Normalized FX row does not match the exact source series")
        day = _day(row.get("event_time"), "normalized FX date").isoformat()
        if day not in source_rows or day in seen:
            raise ValueError("Normalized/raw FX observation dates differ or repeat")
        seen.add(day); expected = source_rows[day]["value"]; value = row.get("value")
        if expected is None:
            if value is not None:
                raise ValueError("A missing raw FX value cannot become a normalized rate")
            continue
        _number(value, "normalized FX rate", positive=True)
        if value != expected:
            raise ValueError("Normalized FX rate differs from its original raw source value")
        if row.get("source_id", SOURCE_ID) != SOURCE_ID:
            raise ValueError("Normalized FX source identity conflicts with its snapshot")
        available_text = row.get("available_at") or metadata["fetched_at"]
        available = _instant(available_text, "FX availability")
        observed = _observed(day, "FX observation")
        if available < observed or available > fetched:
            raise ValueError("FX availability conflicts with its observation or actual receipt")
        if row.get("retrieved_at") and _instant(row["retrieved_at"], "FX retrieval") != fetched:
            raise ValueError("Normalized FX retrieval differs from actual snapshot receipt")
        result.append({"currency": currency, "series": series, "date": day, "value": value,
                       "available_at": available_text, "fetched_at": metadata["fetched_at"],
                       "availability_basis": "retained source assertion" if row.get("available_at") else
                                             "actual completed snapshot receipt; original publication time unknown",
                       "dataset_id": identifier, "row_hash": digest(row),
                       "raw_observation_hash": source_rows[day]["raw_hash"], "source": identity})
    if seen != set(source_rows):
        raise ValueError("Normalized FX rows do not preserve every original observation date")
    if not result:
        raise ValueError("No positive observed FX rates in the saved snapshot")
    return result


def _archive(store):
    result = []
    for name, expected in _DEPENDENCIES.items():
        _, actual = store.archive_engine(Path(__file__).parent / name)
        if actual != expected:
            raise RuntimeError("FX or paper dependency changed after startup; restart before preparing FX reporting")
        result.append({"module": name, "sha256": actual})
    return result


def _paper_receipts(service, selection, *, ids_key, account_ids=False, as_of, max_age, warnings):
    manager = paper.Paper(service.store)
    identifiers = _ids(selection.get(ids_key), ids_key)
    if account_ids:
        identifiers = [manager.get(identifier)["latest_receipt_id"] for identifier in identifiers]
    result = []; seen = set()
    for identifier in identifiers:
        receipt = manager.receipt(identifier)
        if receipt["kind"] == "rebalance_preview" or receipt.get("unchanged"):
            raise ValueError("FX reporting requires retained account valuation receipts, not previews or no-op requests")
        account = receipt["account"]; account_id = receipt["account_id"]
        if account_id in seen:
            raise ValueError("Select exactly one valuation receipt per account")
        seen.add(account_id)
        if account.get("base_currency") not in CURRENCIES:
            raise ValueError("Paper account has an unsupported base currency")
        valuation = _instant(receipt["as_of"], "paper valuation")
        if valuation > as_of or _instant(receipt["created_at"], "paper receipt creation") > as_of:
            raise ValueError("Paper valuation or receipt was unavailable at the reporting cutoff")
        if (as_of - valuation).total_seconds() > max_age * 86400:
            raise ValueError("Paper valuation is stale under max_account_age_days")
        replay = manager.replay(receipt_id=identifier)
        if not replay["matches"]:
            raise RuntimeError("Frozen paper account receipt failed exact native replay")
        _number(receipt["state"]["cash"], "paper cash")
        for position in receipt["state"]["positions"]:
            key = position["symbol"]; _number(position["quantity"], "paper holding")
            _number(position["market_value"], "paper market value")
            quote = receipt.get("quotes", {}).get(key)
            if quote is None:
                raise ValueError("A held paper instrument lacks its frozen source quote")
            observed = _observed(quote["event_time"], "paper mark observation")
            available = _instant(quote["available_at"], "paper mark availability")
            if observed > as_of or available > as_of:
                raise ValueError("Paper mark is unavailable at the reporting cutoff")
            if (as_of - observed).total_seconds() > max_age * 86400:
                raise ValueError("A held paper quote is stale under max_account_age_days")
            if quote.get("manual"):
                warnings.append("Account " + account_id + " includes explicitly declared manual paper marks.")
            if "not independently encoded" in quote.get("currency_basis", ""):
                warnings.append("Account " + account_id + " includes a source-currency assertion not independently encoded by its price provider.")
        result.append(receipt)
    return sorted(result, key=lambda item: item["account_id"])


def _account_identity(receipt):
    return {"account_id": receipt["account_id"], "receipt_id": receipt["id"], "receipt_hash": receipt["receipt_hash"],
            "revision": receipt["revision"], "as_of": receipt["as_of"], "created_at": receipt["created_at"],
            "base_currency": receipt["account"]["base_currency"], "head_hash": receipt["head_hash"],
            "state_hash": digest(receipt["state"]), "quotes_hash": digest(receipt.get("quotes", {}))}


def _fx_inputs(service, selection, currencies, *, ids_key, date_key, as_of, max_age):
    currencies = set(currencies) - {"CAD"}
    latest = selection.get("latest_saved") is True
    if latest:
        if ids_key in selection:
            raise ValueError("Select exact FX dataset IDs or latest_saved=true, not both")
        metadata = [item for item in service.store.datasets() if item["source_id"] == SOURCE_ID]
        if len(metadata) > 1000:
            raise ValueError("Automatic FX selection exceeds 1000 saved source snapshots; select exact dataset IDs")
        identifiers = []
        for item in metadata:
            if _instant(item["fetched_at"], "FX receipt") > as_of:
                continue
            series = _series(item)
            if series in {SERIES[key] for key in currencies}:
                identifiers.append(item["id"])
    else:
        identifiers = _ids(selection.get(ids_key), ids_key, 1000)
    # Keep the newest received eligible observation for each exact series/day.
    # Same-time conflicts are rejected only when that day is actually selected.
    by_currency = {key: {} for key in currencies}
    for identifier in sorted(identifiers):
        rows = observations(service.store, identifier)
        if _instant(rows[0]["fetched_at"]) > as_of:
            raise ValueError("FX snapshot was received after the reporting cutoff")
        for row in rows:
            currency = row["currency"]
            if currency not in by_currency:
                continue
            available = _instant(row["available_at"]); observed = _observed(row["date"], "FX date")
            if available > as_of or observed > as_of:
                continue
            stamp = (available, _instant(row["fetched_at"]))
            old = by_currency[currency].get(row["date"])
            if old is None or stamp > old["stamp"]:
                by_currency[currency][row["date"]] = {"stamp": stamp, "row": row, "conflict": False}
            elif stamp == old["stamp"]:
                old["conflict"] |= row["value"] != old["row"]["value"]
                if digest(row) < digest(old["row"]):
                    old["row"] = row
    if date_key in selection and selection[date_key] not in (None, ""):
        chosen = _day(selection[date_key], date_key).isoformat()
    elif currencies:
        common = set.intersection(*(set(by_currency[key]) for key in sorted(currencies)))
        if not common:
            raise ValueError("No common observed FX date for every account and reporting currency; no filling is allowed")
        chosen = max(common)
    else:
        chosen = as_of.date().isoformat()
    observed = _observed(chosen, "selected FX date")
    if observed > as_of or (as_of - observed).total_seconds() > max_age * 86400:
        raise ValueError("Selected FX date is future or stale under max_age_days")
    selected = []; rates = {"CAD": 1}; sources = {}
    for currency in sorted(currencies):
        candidate = by_currency[currency].get(chosen)
        if candidate is None:
            raise ValueError("Missing " + currency + " FX rate on the exact common reporting date")
        if candidate["conflict"]:
            raise ValueError("Conflicting same-time FX snapshots; reconcile the selected source evidence")
        row = candidate["row"]
        selected.append({key: value for key, value in row.items() if key != "source"})
        sources[row["source"]["id"]] = row["source"]; rates[currency] = row["value"]
    return rates, {"date": chosen, "quote_currency": "CAD", "rates_cad_per_unit": rates,
                   "selected_rows": selected, "sources": [sources[key] for key in sorted(sources)],
                   "alignment": "exact common daily observation date; no fill",
                   "availability_policy": "explicit row availability when retained, otherwise actual completed snapshot receipt"}


def prepare(service, method, selection, params):
    if method == "fx_ledger_attribution":
        from . import fx_ledger
        return fx_ledger.prepare(service, selection, params)
    if method not in METHODS:
        raise ValueError("FX reporting method must be currency_consolidation or fx_attribution")
    if not isinstance(params, dict) or params:
        raise ValueError("Bound FX reporting prepares all native parameters; params must be empty")
    allowed = _CONSOLIDATION if method == "currency_consolidation" else _ATTRIBUTION
    if not isinstance(selection, dict) or set(selection) - allowed:
        raise ValueError("Unknown FX selection controls")
    selection = dict(selection)
    if "latest_saved" in selection and type(selection["latest_saved"]) is not bool:
        raise ValueError("latest_saved must be boolean")
    as_of = _instant(selection.get("as_of") or utcnow())
    if as_of > datetime.now(timezone.utc) + timedelta(seconds=60):
        raise ValueError("FX reporting cutoff cannot be in the future")
    reporting = selection.get("reporting_currency", "CAD")
    if reporting not in CURRENCIES:
        raise ValueError("Choose one of the eight supported reporting currencies")
    max_age = _age(selection.get("max_age_days", 7), "max_age_days")
    max_account_age = _age(selection.get("max_account_age_days", 7), "max_account_age_days")
    warnings = list(_WARNINGS)
    binding = {"kind": "cross_currency_portfolio", "method": method, "reporting_currency": reporting,
               "as_of": as_of.isoformat(), "selection": {**selection, "as_of": as_of.isoformat()},
               "dependencies": _archive(service.store)}
    if method == "currency_consolidation":
        if ("account_ids" in selection) == ("receipt_ids" in selection):
            raise ValueError("Select exactly account_ids or receipt_ids")
        books = _paper_receipts(service, selection, ids_key="account_ids" if "account_ids" in selection else "receipt_ids",
                                account_ids="account_ids" in selection, as_of=as_of, max_age=max_account_age, warnings=warnings)
        currencies = {reporting, *(book["account"]["base_currency"] for book in books)}
        currencies.update(_scenario_currencies(selection.get("scenarios", [])))
        rates, fx = _fx_inputs(service, selection, currencies, ids_key="dataset_ids", date_key="fx_date", as_of=as_of, max_age=max_age)
        accounts = [{"id": book["account_id"], "currency": book["account"]["base_currency"], "cash": book["state"]["cash"],
                     "positions": [{"instrument_id": position["symbol"], "market_value": position["market_value"]}
                                   for position in book["state"]["positions"]]} for book in books]
        prepared = {"reporting_currency": reporting, "quote_currency": "CAD", "fx_rates": rates,
                    "accounts": accounts, "scenarios": selection.get("scenarios", [])}
        binding.update(accounts=[_account_identity(book) for book in books], fx=fx)
        warnings.append("Consolidation reports account NAV including deposited principal; it is not an investment return or a combined trading account.")
    else:
        if not selection.get("latest_saved") and not ("start_dataset_ids" in selection and "end_dataset_ids" in selection):
            raise ValueError("Attribution requires both start/end FX dataset lists or latest_saved=true")
        start = _paper_receipts(service, selection, ids_key="start_receipt_ids", as_of=as_of, max_age=max_account_age, warnings=warnings)
        end = _paper_receipts(service, selection, ids_key="end_receipt_ids", as_of=as_of, max_age=max_account_age, warnings=warnings)
        if [book["account_id"] for book in start] != [book["account_id"] for book in end]:
            raise ValueError("Attribution endpoints must contain exactly the same account set")
        holdings = []
        for first, last in zip(start, end):
            if first["revision"] > last["revision"] or _instant(first["as_of"]) > _instant(last["as_of"]):
                raise ValueError("Attribution paper endpoints must be chronological")
            events = last["params"]["events"]; prefix = first["params"]["events"]
            if events[:len(prefix)] != prefix or any(event["type"] != "mark" for event in events[len(prefix):]):
                raise ValueError("Attribution interval must contain only valuation marks; trades, flows, income, fees and splits are excluded")
            currency = first["account"]["base_currency"]
            if currency != last["account"]["base_currency"] or first["state"]["cash"] != last["state"]["cash"]:
                raise ValueError("Attribution requires unchanged account currency and cash")
            p0 = {row["symbol"]: row["quantity"] for row in first["state"]["positions"]}
            p1 = {row["symbol"]: row["quantity"] for row in last["state"]["positions"]}
            if p0 != p1:
                raise ValueError("Attribution requires identical instrument quantities at both endpoints")
            account_id = first["account_id"]
            holdings.append({"id": account_id + ":cash", "currency": currency, "quantity": first["state"]["cash"], "price_start": 1, "price_end": 1})
            for instrument in sorted(p0):
                holdings.append({"id": account_id + ":position:" + instrument, "currency": currency, "quantity": p0[instrument],
                                 "price_start": first["quotes"][instrument]["price"], "price_end": last["quotes"][instrument]["price"]})
        currencies = {reporting, *(book["account"]["base_currency"] for book in start)}
        rates0, fx0 = _fx_inputs(service, selection, currencies, ids_key="start_dataset_ids", date_key="start_fx_date", as_of=as_of, max_age=max_age)
        rates1, fx1 = _fx_inputs(service, selection, currencies, ids_key="end_dataset_ids", date_key="end_fx_date", as_of=as_of, max_age=max_age)
        if fx0["date"] > fx1["date"]:
            raise ValueError("Attribution FX endpoint dates must be chronological")
        prepared = {"reporting_currency": reporting, "quote_currency": "CAD", "fx_start": rates0, "fx_end": rates1, "holdings": holdings}
        binding.update(start_accounts=[_account_identity(book) for book in start], end_accounts=[_account_identity(book) for book in end], start_fx=fx0, end_fx=fx1)
        warnings.append("FX attribution covers fixed holdings and cash across mark-only intervals; it does not attribute trading, funding or corporate actions.")
    binding["native_params_hash"] = digest(prepared)
    return prepared, binding, digest(binding), list(dict.fromkeys(warnings))


def verify_binding(store, binding):
    if binding.get("kind") == "fx_ledger_attribution":
        from . import fx_ledger
        return fx_ledger.verify_binding(store, binding)
    if binding.get("kind") != "cross_currency_portfolio" or binding.get("method") not in METHODS:
        raise ValueError("Invalid cross-currency reporting binding")
    for dependency in binding["dependencies"]:
        if dependency["module"] not in _DEPENDENCIES:
            raise RuntimeError("Unknown archived FX dependency identity")
        path = store.home / "engines" / (dependency["sha256"] + ".py")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != dependency["sha256"]:
            raise RuntimeError("Archived FX reporting dependency integrity failure")
    if {item["module"] for item in binding["dependencies"]} != set(_DEPENDENCIES):
        raise RuntimeError("Incomplete archived FX reporting dependencies")
    manager = paper.Paper(store)
    for role in ("accounts", "start_accounts", "end_accounts"):
        for expected in binding.get(role, []):
            receipt = manager.receipt(expected["receipt_id"])
            if _account_identity(receipt) != expected:
                raise RuntimeError("Frozen FX paper receipt identity changed")
            if not manager.replay(receipt_id=expected["receipt_id"])["matches"]:
                raise RuntimeError("Frozen FX paper receipt no longer reproduces")
    for role in ("fx", "start_fx", "end_fx"):
        item = binding.get(role)
        if item is None:
            continue
        snapshots = {}
        for expected in item["sources"]:
            snapshot = store.dataset(expected["id"]); metadata = snapshot["dataset"]
            store.read_blob(expected["raw_hash"])
            if _source_identity(metadata) != expected or digest(snapshot["records"]) != expected["records_hash"]:
                raise RuntimeError("Frozen FX source metadata identity changed")
            snapshots[expected["id"]] = {digest(row) for row in snapshot["records"]}
        for row in item["selected_rows"]:
            if row["row_hash"] not in snapshots.get(row["dataset_id"], set()):
                raise RuntimeError("Frozen selected FX observation identity changed")
    return True


def refresh(service, body):
    if not isinstance(body, dict) or set(body) - {"action", "limit"}:
        raise ValueError("FX refresh accepts only limit")
    limit = body.get("limit", 60)
    if type(limit) is not int or not 2 <= limit <= 1000:
        raise ValueError("FX refresh limit must be an integer in [2,1000]")
    connection = next((row for row in service.store.connections() if row["source_id"] == SOURCE_ID), None)
    if connection is None or not all(connection.get("entitlement", {}).get(key) for key in ("personal_use", "storage", "display")):
        raise ValueError("Configure Bank of Canada research, storage and display entitlement before refreshing; no API key is required")
    result = {"source_id": SOURCE_ID, "requested_series": list(SERIES.values()), "datasets": [], "dataset_ids": [], "errors": []}
    for currency, series in SERIES.items():
        try:
            metadata = service.fetch({"source_id": SOURCE_ID, "params": {"series": series, "limit": limit}, "name": "Bank of Canada " + currency + "/CAD daily"})
            result["datasets"].append({key: metadata[key] for key in ("id", "fetched_at", "count", "raw_hash", "records_hash")} | {"series": series, "currency": currency})
            result["dataset_ids"].append(metadata["id"])
        except (ValueError, RuntimeError, OSError) as exc:
            result["errors"].append({"series": series, "currency": currency, "error": str(exc)})
    result.update(complete=not result["errors"], finished_at=utcnow())
    return result


def status(service):
    datasets = []
    for metadata in service.store.datasets():
        if metadata["source_id"] != SOURCE_ID:
            continue
        try:
            series = _series(metadata)
        except ValueError:
            continue
        currency = next((key for key, value in SERIES.items() if value == series), None)
        if currency is not None:
            datasets.append({key: metadata[key] for key in ("id", "fetched_at", "count", "raw_hash", "records_hash")} | {"series": series, "currency": currency})
    with service.store.connect() as db:
        recent = db.execute("SELECT id FROM experiments WHERE json_extract(receipt,'$.method') IN ('currency_consolidation','fx_attribution','fx_ledger_attribution') ORDER BY rowid DESC LIMIT 20").fetchall()
    runs = []
    for row in recent:
        receipt = service.store.experiment(row["id"]); binding = receipt.get("data_binding") or {}
        runs.append({key: receipt[key] for key in ("id", "method", "created_at", "as_of", "receipt_hash")} | {
            "reporting_currency": receipt["params"].get("reporting_currency", "CAD"),
            "bound_accounts": len(binding.get("accounts", binding.get("start_accounts", []))),
            "result": {key: receipt["result"][key] for key in ("equity", "cash", "position_value", "equity_start", "equity_end", "total_pnl", "asset_pnl", "fx_pnl", "interaction_pnl", "accepted") if key in receipt["result"]}})
    return {"currencies": list(CURRENCIES), "source": {"id": SOURCE_ID, "series": SERIES,
            "configured": any(row["source_id"] == SOURCE_ID for row in service.store.connections()), "api_key_required": False},
            "datasets": datasets[:1000], "recent_runs": runs,
            "limits": ["Indicative daily rates; fixed-holding reports require exact common dates, ledger reports use explicit bounded latest-observation sampling", "Separate single-currency paper accounts; reporting does not convert cash or route orders", "Fixed-holding attribution excludes trading; ledger attribution verifies every committed checkpoint and separates external flows from P&L"]}
