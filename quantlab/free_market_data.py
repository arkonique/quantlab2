"""Small public-data downloads and typed imports from the original source list.

Imports accept file contents, never a server-side path. Downloads use the shared
bounded transport; no cookies, browser challenges, or licensed feeds are bypassed.
An observation date does not establish when a revision became public.
"""
from __future__ import annotations

import base64
import binascii
import csv
import hashlib
import io
import json
import math
import re
import zipfile
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from xml.etree import ElementTree as ET

SOURCE_IDS = frozenset(("yahoo_finance", "stooq", "sec_archive", "aqr", "occ", "finra", "issuer_rss", "indeed_hiring_lab"))
ALPHA_MODES = frozenset(("overview", "income_statement", "balance_sheet", "cash_flow", "news", "earnings_calendar"))
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000
COUNTRIES = frozenset(("AU", "CA", "DE", "EA", "ES", "FR", "GB", "IE", "IT", "NL", "US"))
TREASURY_FIELDS = ("tradeDate", "productCategory", "yearsToMaturity", "benchmark", "atsInterdealerCount", "atsInterdealerVolume", "dealerCustomerCount", "dealerCustomerVolume", "volumeWeightedAveragePrice")
MAX_CALENDAR_ROWS = 50000


def supports(source_id, params=None):
    return source_id in SOURCE_IDS or source_id == "alpha_vantage" and isinstance(params, dict) and params.get("mode") in ALPHA_MODES


def _fail(message):
    from .connectors import ConnectorError
    raise ConnectorError(message)


def _text(value, label="file contents"):
    if not isinstance(value, str) or len(value.encode("utf-8")) > MAX_BYTES or "\x00" in value:
        _fail(f"{label} must be text of at most 8 MiB without null bytes")
    return value


def _json(text):
    return json.loads(text, parse_constant=lambda _: _fail("Provider JSON contains a non-finite value"))


def _date(value):
    from .connectors import _date as validate
    return validate(value)


def _iso_date(value):
    """Provider spreadsheet dates, including Excel's 1900 date system."""
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y%m%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    if re.fullmatch(r"\d{4,5}(?:\.0+)?", value) and 10000 <= float(value) <= 80000:
        return (datetime(1899, 12, 30) + timedelta(days=float(value))).date().isoformat()
    _fail("Data row has an invalid observation date")


def _timestamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = parsedate_to_datetime(str(value))
        except (ValueError, TypeError, OverflowError):
            return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _numeric(value, *, required=False, nonnegative=False):
    if value is None or str(value).strip() in ("", ".", "NA", "N/A", "nan", "NaN", "-", "--"):
        if required:
            _fail("Required numeric field is missing")
        return None
    try:
        number = float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        _fail("Data row has an invalid numeric value")
    if not math.isfinite(number) or (nonnegative and number < 0):
        _fail("Data row has a non-finite or negative numeric value")
    return number


def _identifier(value, pattern=r"[A-Za-z0-9_.:^=+-]{1,40}", label="symbol"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        _fail(f"Invalid {label}")
    return value


def _provenance_url(value, hosts=None):
    """Metadata only: this URL is never passed to the network transport."""
    if not isinstance(value, str) or len(value) > 2048:
        _fail("Provide the official export or feed HTTPS URL for provenance")
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None, 443) or parsed.fragment:
            raise ValueError
        if hosts and parsed.hostname not in hosts:
            raise ValueError
        for name, item in parse_qsl(parsed.query, keep_blank_values=True):
            normalized = re.sub(r"[^a-z0-9]", "", name.lower())
            if (any(word in normalized for word in ("apikey", "token", "secret", "password", "credential", "authorization", "signature"))
                    or normalized in {"key", "sig", "code"} or re.fullmatch(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", item)):
                raise ValueError
    except ValueError:
        _fail("Provenance URL must use the documented provider HTTPS host")
    return value


def _xml(text):
    text = _text(text, "XML contents")
    # ElementTree has no network loader, but reject DTD/entity expansion too.
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
        _fail("XML declarations containing DTDs or entities are prohibited")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        _fail("Malformed XML; no records were accepted")
    if sum(1 for _ in root.iter()) > 200000:
        _fail("XML contains too many elements")
    return root


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child(node, path, default=""):
    current = node
    for part in path.split("/"):
        current = next((x for x in current if _local(x.tag) == part), None)
        if current is None:
            return default
    return (current.text or "").strip()


def _key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _csv_rows(text, required, delimiter=","):
    rows = list(csv.reader(io.StringIO(_text(text).lstrip("\ufeff")), delimiter=delimiter))
    for index, row in enumerate(rows[:80]):
        names = [_key(x) for x in row]
        if required <= set(names):
            if len(names) != len(set(names)):
                _fail("Duplicate column names in provider file")
            output = []
            for values in rows[index + 1:]:
                if not any(x.strip() for x in values):
                    continue
                if len(values) != len(names):
                    _fail("Provider CSV row has the wrong number of columns")
                output.append(dict(zip(names, values)))
            return output
    _fail("File does not contain the documented provider columns")


def _xlsx_rows(encoded, sheet_name=None):
    """Read AQR's data worksheet without executing formulas or external links."""
    if not isinstance(encoded, str) or len(encoded) > MAX_BYTES:
        _fail("XLSX base64 must be at most 8 MiB")
    try:
        content = base64.b64decode(encoded, validate=True)
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (ValueError, binascii.Error, zipfile.BadZipFile):
        _fail("Invalid XLSX file")
    with archive:
        members = archive.infolist()
        if len(members) > 300 or len({x.filename for x in members}) != len(members) or sum(x.file_size for x in members) > 32 * 1024 * 1024:
            _fail("XLSX exceeds the bounded worksheet limits")
        if any(x.flag_bits & 1 or ".." in x.filename.split("/") or x.filename.startswith("/") for x in members):
            _fail("Unsafe or encrypted XLSX archive")
        names = set(archive.namelist())
        def read(name):
            if name not in names:
                _fail("XLSX is missing a required workbook part")
            try:
                return _xml(archive.read(name).decode("utf-8"))
            except (UnicodeError, zipfile.BadZipFile, RuntimeError):
                _fail("Invalid XLSX workbook part")
        workbook = read("xl/workbook.xml")
        props = next((x for x in workbook if _local(x.tag) == "workbookPr"), None)
        if props is not None and props.attrib.get("date1904") in ("1", "true"):
            _fail("Export this 1904-date-system workbook to CSV before import")
        sheets = [x for x in workbook.iter() if _local(x.tag) == "sheet"]
        sheet = next((x for x in sheets if x.attrib.get("name") == sheet_name), None) if sheet_name else (sheets[0] if sheets else None)
        if sheet is None:
            _fail("Selected AQR data worksheet is absent")
        rid = next((v for k, v in sheet.attrib.items() if _local(k) == "id"), None)
        rels = read("xl/_rels/workbook.xml.rels")
        rel = next((x for x in rels if x.attrib.get("Id") == rid), None)
        if rel is None or rel.attrib.get("TargetMode") == "External":
            _fail("Invalid data worksheet relationship")
        target = rel.attrib.get("Target", "")
        target = target.lstrip("/") if target.startswith("/xl/") else "xl/" + target
        if ".." in target.split("/") or not re.fullmatch(r"xl/worksheets/[A-Za-z0-9_.-]+\.xml", target):
            _fail("Unsupported data worksheet location")
        strings = []
        if "xl/sharedStrings.xml" in names:
            strings = ["".join(x.itertext()) for x in read("xl/sharedStrings.xml")]
        output = []
        for row in read(target).iter():
            if _local(row.tag) != "row":
                continue
            values = []
            for cell in row:
                if _local(cell.tag) != "c":
                    continue
                address = cell.attrib.get("r", "")
                match = re.fullmatch(r"([A-Z]{1,3})\d+", address)
                if not match:
                    _fail("Invalid XLSX cell address")
                column = 0
                for letter in match[1]:
                    column = column * 26 + ord(letter) - 64
                if column > 512:
                    _fail("AQR worksheet exceeds 512 columns")
                values.extend([""] * max(0, column - len(values)))
                if any(_local(x.tag) == "f" for x in cell):
                    _fail("Export formula-bearing data worksheets to values-only CSV")
                value = _child(cell, "v")
                if cell.attrib.get("t") == "s":
                    try:
                        value = strings[int(value)]
                    except (ValueError, IndexError):
                        _fail("Invalid XLSX shared string")
                elif cell.attrib.get("t") == "inlineStr":
                    value = "".join(x.text or "" for x in cell.iter() if _local(x.tag) == "t")
                values[column - 1] = value
            output.append(values)
            if len(output) > 20000:
                _fail("AQR worksheet exceeds 20,000 rows; export a narrower date range")
        return output


def _prices(text, source, params):
    required = {"date", "open", "high", "low", "close", "volume"}
    rows = _csv_rows(text, required)
    output = []
    for row in rows:
        record = {"symbol": params.get("symbol"), "event_time": _iso_date(row["date"]), "price_basis": "provider_reported"}
        for field in ("open", "high", "low", "close", "volume"):
            record[field] = _numeric(row[field], nonnegative=True)
        if record["close"] is None:
            continue
        if source == "yahoo_finance":
            record["adjusted_close"] = _numeric(row.get("adjclose"), nonnegative=True)
            record["price_basis"] = "unadjusted_ohlc_with_separate_adjusted_close"
        output.append(record)
    return output


def _yahoo(raw, params):
    document = _json(raw)
    chart = document.get("chart", {})
    if chart.get("error"):
        _fail("Yahoo rejected the chart request; no records were accepted")
    results = chart.get("result")
    if not isinstance(results, list) or len(results) != 1:
        _fail("Yahoo chart response has an unexpected schema")
    result = results[0]
    timestamps = result.get("timestamp", [])
    quote = result["indicators"]["quote"][0]
    adjusted = result.get("indicators", {}).get("adjclose", [{}])[0].get("adjclose", [None] * len(timestamps))
    if not isinstance(timestamps, list) or any(not isinstance(quote.get(k), list) or len(quote[k]) != len(timestamps) for k in ("open", "high", "low", "close", "volume")) or len(adjusted) != len(timestamps):
        _fail("Yahoo chart arrays do not align")
    from .connectors import _epoch
    output = []
    for index, stamp in enumerate(timestamps):
        if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
            _fail("Invalid Yahoo bar timestamp")
        record = {"symbol": result.get("meta", {}).get("symbol", params.get("symbol")), "event_time": _epoch(stamp), "currency": result.get("meta", {}).get("currency"), "exchange_timezone": result.get("meta", {}).get("exchangeTimezoneName"), "price_basis": "unadjusted_ohlc_with_separate_adjusted_close"}
        for field in ("open", "high", "low", "close", "volume"):
            record[field] = _numeric(quote[field][index], nonnegative=True)
        record["adjusted_close"] = _numeric(adjusted[index], nonnegative=True)
        if record["close"] is not None:
            output.append(record)
    return output


def _sec_xml(text, params):
    root = _xml(text)
    kind = _local(root.tag)
    output = []
    if kind == "ownershipDocument":
        issuer = next((x for x in root if _local(x.tag) == "issuer"), None)
        common = {"form": _child(root, "documentType"), "issuer_cik": _child(issuer, "issuerCik") if issuer is not None else None, "issuer_name": _child(issuer, "issuerName") if issuer is not None else None, "symbol": _child(issuer, "issuerTradingSymbol") if issuer is not None else None, "reporting_owners": []}
        for owner in root:
            if _local(owner.tag) == "reportingOwner":
                common["reporting_owners"].append({"cik": _child(owner, "reportingOwnerId/rptOwnerCik"), "name": _child(owner, "reportingOwnerId/rptOwnerName")})
        for item in root.iter():
            item_kind = _local(item.tag)
            if item_kind not in ("nonDerivativeTransaction", "derivativeTransaction", "nonDerivativeHolding", "derivativeHolding"):
                continue
            day = _child(item, "transactionDate/value") or _child(root, "periodOfReport")
            output.append({**common, "record_kind": item_kind, "event_time": _iso_date(day) if day else None, "security_title": _child(item, "securityTitle/value"), "transaction_code": _child(item, "transactionCoding/transactionCode"), "shares": _numeric(_child(item, "transactionAmounts/transactionShares/value")), "price_per_share": _numeric(_child(item, "transactionAmounts/transactionPricePerShare/value")), "acquired_disposed": _child(item, "transactionAmounts/transactionAcquiredDisposedCode/value"), "shares_owned_after": _numeric(_child(item, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")), "ownership_type": _child(item, "ownershipNature/directOrIndirectOwnership/value")})
    elif kind == "informationTable":
        for item in root:
            if _local(item.tag) != "infoTable":
                continue
            output.append({"record_kind": "13f_holding", "event_time": _date(params["report_period"]) if params.get("report_period") else None, "issuer_name": _child(item, "nameOfIssuer"), "class_title": _child(item, "titleOfClass"), "cusip": _child(item, "cusip"), "figi": _child(item, "figi"), "reported_value": _numeric(_child(item, "value")), "reported_value_unit": params.get("value_unit", "as_filed_check_form_version"), "shares_or_principal": _numeric(_child(item, "shrsOrPrnAmt/sshPrnamt")), "shares_or_principal_type": _child(item, "shrsOrPrnAmt/sshPrnamtType"), "put_call": _child(item, "putCall"), "investment_discretion": _child(item, "investmentDiscretion"), "voting_sole": _numeric(_child(item, "votingAuthority/Sole")), "voting_shared": _numeric(_child(item, "votingAuthority/Shared")), "voting_none": _numeric(_child(item, "votingAuthority/None"))})
    else:
        _fail("SEC XML import supports ownership Forms 3/4/5 and 13F information tables; other filings use archive index metadata")
    return output


def _aqr(params):
    if params.get("xlsx_base64") is not None:
        matrix = _xlsx_rows(params["xlsx_base64"], params.get("sheet"))
    else:
        matrix = list(csv.reader(io.StringIO(_text(params.get("csv_text"), "AQR CSV contents").lstrip("\ufeff"))))
    header_index = next((i for i, row in enumerate(matrix[:80]) if row and _key(row[0]) in ("date", "month", "yearmonth")), None)
    if header_index is None:
        _fail("AQR data worksheet must have a Date/Month column followed by named return series")
    headers = matrix[header_index]
    names = [x.strip() for x in headers[1:]]
    if not names or any(not x for x in names) or len(names) != len(set(names)):
        _fail("AQR return-series headers must be nonempty and unique")
    units = params.get("return_units")
    if units not in ("decimal", "percent"):
        _fail("Specify return_units as decimal or percent from the workbook methodology")
    dataset = params.get("dataset")
    if not isinstance(dataset, str) or not dataset.strip() or len(dataset) > 200:
        _fail("Provide the AQR dataset name")
    output = []
    for values in matrix[header_index + 1:]:
        if not any(str(x).strip() for x in values):
            continue
        if len(values) > len(headers) or len(values) < 2:
            _fail("AQR data row does not match the worksheet headers")
        day = _iso_date(values[0])
        for series, value in zip(names, values[1:]):
            number = _numeric(value)
            if number is not None:
                output.append({"dataset": dataset.strip(), "series": series, "event_time": day, "value": number / 100 if units == "percent" else number, "unit": "decimal_return", "reported_value": number, "reported_unit": units})
                if len(output) > MAX_ROWS:
                    return output
    return output


def _occ(text, params):
    # The daily URL returns a month with multiple tables and summary rows.
    # Keep the requested trading day; later rows in that month are not its data.
    matrix = list(csv.reader(io.StringIO(_text(text).lstrip("\ufeff"))))
    day = _date(params.get("date"))
    output, headers, report, found_header = [], None, None, False
    for values in matrix:
        if not any(x.strip() for x in values):
            continue
        if len(values) == 1 and values[0].startswith("Daily "):
            report = "futures_contract_volume" if "Futures" in values[0] else "occ_contract_volume"
            headers = None
            continue
        if _key(values[0]) == "date" and any(_key(x) in ("occtotal", "total", "totalvolume") for x in values):
            headers = values
            if len({_key(x) for x in headers}) != len(headers):
                _fail("Duplicate OCC column names")
            found_header = True
            continue
        if headers is None:
            continue
        if not re.fullmatch(r"\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2}", values[0]):
            if re.search(r"\b(?:Total|Avg)\b", values[0], re.I):
                continue
            _fail("Unexpected row in OCC volume table")
        if len(values) == len(headers) + 1 and not values[-1]:
            values = values[:-1]  # OCC emits a trailing comma on data rows.
        if len(values) != len(headers):
            _fail("OCC CSV row has the wrong number of columns")
        observation = _iso_date(values[0])
        if observation != day:
            continue
        original = dict(zip(headers, values))
        record = {"event_time": observation, "report": report or "occ_contract_volume", "reported_fields": original, "unit": "contracts"}
        for name, value in zip(headers[1:], values[1:]):
            record[_key(name)] = _numeric(value, nonnegative=True)
        output.append(record)
    if not found_header:
        _fail("OCC CSV must contain Date and OCC Total volume columns")
    return output


def _finra_short(text, params):
    lines = _text(text).lstrip("\ufeff").splitlines()
    if lines and re.fullmatch(r"\d+", lines[-1].strip()):
        lines.pop()  # FINRA's trailer is a record count, not an observation.
    rows = _csv_rows("\n".join(lines), {"date", "symbol", "shortvolume", "shortexemptvolume", "totalvolume", "market"}, "|")
    output = []
    symbol = params.get("symbol")
    for row in rows:
        if symbol and row["symbol"] != symbol:
            continue
        output.append({"event_time": _iso_date(row["date"]), "symbol": row["symbol"], "short_volume": _numeric(row["shortvolume"], required=True, nonnegative=True), "short_exempt_volume": _numeric(row["shortexemptvolume"], required=True, nonnegative=True), "total_volume": _numeric(row["totalvolume"], required=True, nonnegative=True), "market": row["market"], "dataset": "consolidated_nms_short_sale_volume"})
    return output


def _finra_treasury(raw, csv_import=False):
    if csv_import:
        normalized = _csv_rows(raw, {"tradedate", "productcategory", "atsinterdealervolume", "dealercustomervolume"})
        rows = [{field: item.get(_key(field)) for field in TREASURY_FIELDS} for item in normalized]
    else:
        rows = _json(raw)
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not {"tradeDate", "productCategory", "atsInterdealerVolume", "dealerCustomerVolume"} <= set(row) for row in rows):
        _fail("FINRA Treasury aggregates response does not match the documented dataset")
    output = []
    for row in rows:
        record = {"dataset": "treasury_daily_aggregates", "event_time": _date(row["tradeDate"]), "product_category": row["productCategory"], "years_to_maturity": row.get("yearsToMaturity"), "benchmark": row.get("benchmark"), "volume_unit": "USD_billions"}
        for field in TREASURY_FIELDS[4:]:
            record[field] = _numeric(row.get(field), nonnegative=True)
        output.append(record)
    return output


def _rss(text):
    root = _xml(text)
    root_type = _local(root.tag)
    if root_type not in ("rss", "RDF", "feed"):
        _fail("Expected an RSS or Atom feed")
    output = []
    for item in root.iter():
        kind = _local(item.tag)
        if kind not in ("item", "entry"):
            continue
        title = _child(item, "title")
        link = _child(item, "link")
        if kind == "entry":
            link_node = next((x for x in item if _local(x.tag) == "link" and x.attrib.get("rel", "alternate") == "alternate"), None)
            link = link_node.attrib.get("href", "") if link_node is not None else link
        # Feed content and article HTML are deliberately not rendered or fetched.
        if link:
            try:
                link = _provenance_url(link)
            except ValueError:
                link = None
        published = _timestamp(_child(item, "pubDate") or _child(item, "published") or _child(item, "date"))
        updated = _timestamp(_child(item, "updated"))
        output.append({"title": title, "url": link, "feed_id": _child(item, "guid") or _child(item, "id"), "event_time": published, "available_at": published, "updated_at": updated, "availability_basis": "feed_reported_publication" if published else "unknown", "description": _child(item, "description") or _child(item, "summary"), "form": next((x.text for x in item.iter() if _local(x.tag) == "formType"), None)})
    return output


def _indeed(text, params):
    province = params.get("dataset") == "provinces"
    required = {"date", "province", "indeedjobpostingsindex"} if province else {"date", "jobcountry", "indeedjobpostingsindexsa", "indeedjobpostingsindexnsa", "variable"}
    rows = _csv_rows(text, required)
    output = []
    for row in rows:
        if province:
            output.append({"event_time": _iso_date(row["date"]), "country": "CA", "region": row["province"], "series": "job_postings_index", "value": _numeric(row["indeedjobpostingsindex"]), "unit": "index", "attribution": "Indeed Hiring Lab (CC BY 4.0)"})
        else:
            for suffix in ("sa", "nsa"):
                output.append({"event_time": _iso_date(row["date"]), "country": row["jobcountry"], "series": row["variable"], "seasonal_adjustment": suffix.upper(), "value": _numeric(row["indeedjobpostingsindex" + suffix]), "unit": "index", "attribution": "Indeed Hiring Lab (CC BY 4.0)"})
    return output


def _sec_headers(credentials):
    agent = credentials.get("user_agent", "").strip()
    if len(agent) < 8 or not re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", agent):
        _fail("SEC downloads require an application name and contact email in user_agent")
    return {"User-Agent": agent, "Accept": "application/json, application/xml, text/xml"}


def _earnings_calendar(raw, params):
    """Expected calendar dates, not confirmed release events or historical vintages."""
    raw = _text(raw, "earnings-calendar CSV")
    if raw.lstrip("\ufeff \t\r\n").startswith(("{", "[", "<")):
        _fail("Alpha Vantage calendar returned an access, quota or non-CSV response; no events accepted")
    reader = csv.DictReader(io.StringIO(raw.lstrip("\ufeff"), newline=""), strict=True)
    required = {"symbol", "name", "reportDate", "fiscalDateEnding", "estimate", "currency"}
    columns = reader.fieldnames
    if (not columns or len(columns) > 20 or len(set(columns)) != len(columns) or not required <= set(columns)
            or any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) for name in columns)):
        _fail("Alpha Vantage calendar CSV lacks its documented unique column schema")
    output, seen = [], set()
    for index, row in enumerate(reader):
        if index >= MAX_CALENDAR_ROWS:
            _fail("Earnings calendar exceeds50,000 rows; select a symbol or shorter horizon")
        if None in row or any(value is None or len(value) > 4096 for value in row.values()):
            _fail("Earnings calendar row width/field size does not match its header")
        symbol = _identifier(row["symbol"])
        if params.get("symbol") is not None and symbol.casefold() != params["symbol"].casefold():
            _fail("Alpha Vantage calendar returned an unrequested symbol")
        report_date = _date(row["reportDate"])
        fiscal = _date(row["fiscalDateEnding"]) if row["fiscalDateEnding"] else None
        if row["estimate"].strip().lower() in {"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}:
            _fail("Earnings calendar estimates must be finite numbers or missing")
        estimate = _numeric(row["estimate"])
        currency = row["currency"].strip()
        if currency in ("", "None", "null", "N/A", "NA"):
            currency = None
        elif not re.fullmatch(r"[A-Za-z]{3}", currency):
            _fail("Earnings calendar currency must be a reported three-letter code or missing")
        identity = (symbol, report_date, fiscal)
        if identity in seen:
            _fail("Earnings calendar contains duplicate event identities; no events accepted")
        seen.add(identity)
        output.append({"record_kind": "earnings_calendar", "symbol": symbol, "issuer_name": row["name"],
                       "expected_report_date": report_date, "date_precision": "date",
                       "event_time": report_date, "event_time_basis": "provider_expected_calendar_date",
                       "provider_status": "expected_upcoming", "confirmation_status": "not_supplied",
                       "confirmed_report_date": None, "release_time": None, "exchange_timezone": None,
                       "release_session_reported": row.get("timeOfTheDay") or None,
                       "release_session_basis": "provider timeOfTheDay; no exact release time/timezone supplied",
                       "publication_time": None, "fiscal_date_ending": fiscal,
                       "estimate_reported": estimate, "estimate_unit": "not specified by calendar response schema",
                       "currency_reported": currency, "provider_row_index": index, "reported_fields": row})
    return output


def _alpha(raw, params):
    if params["mode"] == "earnings_calendar":
        return _earnings_calendar(raw, params)
    document = _json(raw)
    if not isinstance(document, dict) or any(key in document for key in ("Error Message", "Information", "Note")):
        _fail("Alpha Vantage returned an access, quota or query message; no records were accepted")
    mode = params["mode"]
    if mode == "overview":
        if not document.get("Symbol"):
            _fail("Alpha Vantage company overview is absent")
        return [{"record_kind": "company_overview", "symbol": document["Symbol"], "event_time": None, "reported_fields": document}]
    if mode == "news":
        items = document.get("feed")
        if not isinstance(items, list):
            _fail("Alpha Vantage news feed has an unexpected schema")
        output = []
        for item in items:
            stamp = item.get("time_published", "")
            try:
                published = datetime.strptime(stamp, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
            except (TypeError, ValueError):
                _fail("Alpha Vantage news item has an invalid UTC publication timestamp")
            link = _provenance_url(item.get("url"))
            output.append({"record_kind": "news_sentiment", "event_time": published, "available_at": published, "availability_basis": "provider_reported_publication_UTC", "title": item.get("title"), "url": link, "summary": item.get("summary"), "publisher": item.get("source"), "overall_sentiment_score": _numeric(item.get("overall_sentiment_score")), "overall_sentiment_label": item.get("overall_sentiment_label"), "ticker_sentiment": item.get("ticker_sentiment", []), "topics": item.get("topics", [])})
        return output
    if not document.get("symbol") or not any(key in document for key in ("annualReports", "quarterlyReports")):
        _fail("Alpha Vantage financial statements are absent")
    output = []
    for key, frequency in (("annualReports", "annual"), ("quarterlyReports", "quarterly")):
        items = document.get(key, [])
        if not isinstance(items, list):
            _fail("Alpha Vantage financial-report schema is invalid")
        for item in items:
            output.append({"record_kind": mode, "symbol": document["symbol"], "event_time": _date(item["fiscalDateEnding"]), "frequency": frequency, "currency": item.get("reportedCurrency"), "reported_fields": item})
    return output


def fetch(source_id, params=None, credentials=None):
    from .connectors import ConnectorError, _request, _scrub, _utc, _limit
    if not supports(source_id, params):
        _fail("Unsupported free-market source")
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(params, dict) or not isinstance(credentials, dict):
        _fail("Parameters and credentials must be objects")
    if any(not isinstance(v, str) or len(v) > 4096 or "\r" in v or "\n" in v for v in credentials.values()):
        _fail("Credentials must be strings without line breaks and at most 4096 characters")
    try:
        if len(json.dumps(params, allow_nan=False).encode()) > MAX_BYTES:
            _fail("Import parameters exceed 8 MiB")
    except (TypeError, ValueError):
        _fail("Parameters must be finite JSON values of at most 8 MiB")
    limit = _limit(params, MAX_ROWS, MAX_ROWS)
    mode = params.get("mode", "import" if source_id == "aqr" else "download")
    if not isinstance(mode, str):
        _fail("mode must be a string")
    imported = any(key in params for key in ("csv_text", "xml_text", "xlsx_base64"))
    if sum(key in params for key in ("csv_text", "xml_text", "xlsx_base64")) > 1:
        _fail("Provide one imported file at a time")
    if mode == "import" and not imported:
        _fail("Choose an exported file for import")
    url, query, headers, body = None, {}, {}, None
    warnings = []
    parser = None
    secret_values = dict(credentials)
    try:
        if source_id == "alpha_vantage":
            if imported:
                _fail("Alpha Vantage modes use the documented API, not file imports")
            if len(credentials.get("api_key", "")) < 3:
                _fail("Set up your free Alpha Vantage API key first")
            mode = params["mode"]
            url = "https://www.alphavantage.co/query"
            query = {"function": "NEWS_SENTIMENT" if mode == "news" else mode.upper(), "apikey": credentials["api_key"]}
            if mode == "earnings_calendar":
                if set(params) - {"mode", "symbol", "horizon", "limit", "offset"}:
                    _fail("Earnings calendar accepts symbol, horizon and local limit/offset only")
                horizon = params.get("horizon", "3month")
                if not isinstance(horizon, str) or horizon not in {"3month", "6month", "12month"}:
                    _fail("Earnings calendar horizon must be3month,6month or12month")
                if type(params.get("limit", MAX_ROWS)) is not int:
                    _fail("Earnings calendar limit must be an integer")
                offset = params.get("offset", 0)
                if type(offset) is not int or not 0 <= offset <= MAX_CALENDAR_ROWS:
                    _fail("Earnings calendar offset must be an integer from0 through50,000")
                query["horizon"] = horizon
                if "symbol" in params:
                    query["symbol"] = _identifier(params["symbol"])
                warnings.append("Earnings calendar dates are expected/upcoming, not provider-confirmed releases. No intraday release time, confirmation evidence or historical as-issued calendar is supplied. Estimates retain unspecified provider units.")
            elif mode == "news":
                query.update({"limit": min(limit, 1000), "sort": "LATEST"})
                if params.get("tickers"):
                    query["tickers"] = _identifier(params["tickers"], r"[A-Za-z0-9_.:^=+,-]{1,200}", "tickers")
                for field in ("time_from", "time_to"):
                    if field in params:
                        value = params[field]
                        if not isinstance(value, str) or not re.fullmatch(r"\d{8}T\d{4}", value):
                            _fail("News times must use YYYYMMDDTHHMM UTC")
                        datetime.strptime(value, "%Y%m%dT%H%M")
                        query[field] = value
            else:
                query["symbol"] = _identifier(params.get("symbol", "IBM"))
            parser = lambda: _alpha(raw, params)
            warnings.append("Alpha Vantage free quotas and endpoint entitlements apply. Current official documentation marks overview and news as premium. Current overviews/statements are not point-in-time fundamentals: fiscal period endings are not publication times. News timestamps and sentiment are provider assertions.")
        elif source_id == "yahoo_finance":
            if mode not in ("download", "import"):
                _fail("Yahoo mode must be download or import")
            params = {**params, "symbol": _identifier(params.get("symbol", "AAPL"))}
            warnings.append("Unofficial Yahoo chart endpoint for personal research; unsupported and subject to Yahoo data rights, blocking and revisions. No cookie or paid-download bypass is used.")
            if imported:
                if "csv_text" not in params:
                    _fail("Yahoo import requires csv_text")
                raw = _text(params["csv_text"])
                parser = lambda: _prices(raw, source_id, params)
                url = "https://finance.yahoo.com/"
            else:
                start, end = _date(params.get("start", "2026-01-01")), _date(params.get("end", datetime.now(timezone.utc).date().isoformat()))
                span = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days
                if not 0 < span <= 3660:
                    _fail("Yahoo requires start < end (exclusive) and a range of at most ten years")
                url = "https://query1.finance.yahoo.com/v8/finance/chart/" + params["symbol"]
                query = {"period1": int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp()), "period2": int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp()), "interval": "1d", "events": "div,splits", "includeAdjustedClose": "true"}
                parser = lambda: _yahoo(raw, params)
        elif source_id == "stooq":
            if mode not in ("download", "import"):
                _fail("Stooq mode must be download or import")
            params = {**params, "symbol": _identifier(params.get("symbol", "aapl.us"), r"[A-Za-z0-9_.^-]{1,40}").lower()}
            url = "https://stooq.com/q/d/l/"
            warnings.append("Stooq may block automated downloads. Prices retain the provider's reported basis; adjustment and delisted-security completeness are not guaranteed.")
            if imported:
                if "csv_text" not in params:
                    _fail("Stooq import requires csv_text")
                raw = _text(params["csv_text"])
            else:
                start, end = _date(params.get("start", "2026-01-01")), _date(params.get("end", datetime.now(timezone.utc).date().isoformat()))
                if start > end or (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days > 3660:
                    _fail("Stooq requires an ordered range of at most ten years")
                query = {"s": params["symbol"], "d1": start.replace("-", ""), "d2": end.replace("-", ""), "i": "d"}
            parser = lambda: _prices(raw, source_id, params)
        elif source_id == "sec_archive":
            if mode not in ("download", "index", "xml", "import"):
                _fail("SEC archive mode must be index, xml or import")
            if imported:
                if "xml_text" not in params:
                    _fail("SEC import requires xml_text")
                raw = _text(params["xml_text"])
                url = "https://www.sec.gov/Archives/edgar/data/"
                parser = lambda: _sec_xml(raw, params)
            else:
                cik = _identifier(str(params.get("cik", "")), r"[0-9]{1,10}", "CIK")
                accession = _identifier(params.get("accession", ""), r"(?:\d{10}-\d{2}-\d{6}|\d{18})", "accession")
                filename = _identifier(params.get("filename", "index.json"), r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,150}\.(?:json|xml)", "SEC archive filename")
                if filename.endswith(".json") and filename != "index.json":
                    _fail("Only index.json or a named structured XML filing can be downloaded")
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{filename}"
                headers = _sec_headers(credentials)
                if filename == "index.json":
                    def parse_index():
                        items = _json(raw)["directory"]["item"]
                        if not isinstance(items, list):
                            _fail("SEC index has an unexpected schema")
                        return [{"cik": cik, "accession": accession, "filename": x["name"], "size": x.get("size"), "type": x.get("type"), "last_modified": x.get("last-modified"), "event_time": None} for x in items]
                    parser = parse_index
                else:
                    parser = lambda: _sec_xml(raw, params)
            warnings.append("SEC archive index/ownership/13F XML only; other 13D/G documents remain original filing links. Filing period and archive last-modified are not acceptance/publication times. Respect SEC's aggregate 10 requests/second limit.")
        elif source_id == "aqr":
            if not imported or mode != "import":
                _fail("AQR uses official export import: provide csv_text or xlsx_base64 from the data worksheet")
            if "xml_text" in params:
                _fail("AQR import requires CSV or XLSX")
            url = _provenance_url(params.get("source_url", "https://www.aqr.com/Insights/Datasets"), {"www.aqr.com", "aqr.com", "images.aqr.com"})
            raw = _text(params.get("csv_text", params.get("xlsx_base64")))
            parser = lambda: _aqr(params)
            warnings.append("Official AQR research-data export import, not an automated API or fund returns. Select the data worksheet and confirm return units from its methodology; current files may revise past observations.")
        elif source_id == "occ":
            if mode not in ("download", "import"):
                _fail("OCC mode must be download or import")
            url = "https://marketdata.theocc.com/daily-volume-statistics"
            day = _date(params.get("date"))
            if imported:
                if "csv_text" not in params:
                    _fail("OCC import requires csv_text")
                raw = _text(params["csv_text"])
            else:
                query = {"reportDate": day.replace("-", ""), "format": "csv"}
            parser = lambda: _occ(raw, params)
            warnings.append("OCC daily aggregate volume report only; not OPRA quotes, option-chain history or a complete corporate-action master. Group totals can overlap; do not sum them indiscriminately.")
        elif source_id == "finra":
            used_legacy_token = False
            if mode == "download":
                mode = "treasury_daily"
            if mode in ("treasury_daily", "treasury_csv"):
                url = "https://api.finra.org/data/group/fixedIncomeMarket/name/treasuryDailyAggregates"
                if imported:
                    if "csv_text" not in params:
                        _fail("FINRA Treasury import requires csv_text")
                    raw = _text(params["csv_text"])
                    parser = lambda: _finra_treasury(raw, True)
                else:
                    if mode == "treasury_csv":
                        _fail("Provide csv_text for Treasury CSV import")
                    offset = params.get("offset", 0)
                    if type(offset) is not int or not 0 <= offset <= 1000000:
                        _fail("FINRA offset must be an integer between 0 and 1,000,000")
                    client_id = credentials.get("client_id", "").strip()
                    secret = credentials.get("client_secret", "").strip()
                    legacy_token = credentials.get("access_token", "").strip()
                    if client_id or secret:
                        if not client_id or not secret or ":" in client_id:
                            _fail("FINRA OAuth requires both client_id and client_secret (without ':' in client_id); CSV import needs no key")
                        basic = base64.b64encode((client_id + ":" + secret).encode()).decode()
                        auth_raw = _request("https://ews.fip.finra.org/fip/rest/ews/oauth2/access_token", {"grant_type": "client_credentials"}, {"Authorization": "Basic " + basic}, {}, text=True)
                        auth = _json(auth_raw)
                        token = auth.get("access_token")
                        if not isinstance(token, str) or not token or len(token) > 16000 or "\r" in token or "\n" in token:
                            _fail("FINRA did not return a usable access token")
                        secret_values["derived_access_token"] = token
                        secret_values["derived_basic"] = basic
                    elif legacy_token:
                        token = legacy_token
                        used_legacy_token = True
                    else:
                        _fail("FINRA Treasury API requires long-term free Public client_id/client_secret (recommended) or an unexpired access_token; CSV import needs no key")
                    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
                    query = {"limit": limit, "offset": offset}
                    parser = lambda: _finra_treasury(raw)
                warnings.append("Free FINRA Public credentials cover Treasury daily aggregates, not unrestricted TRACE trade history. Daily data are published the following day; exact historical publication time is unknown. Volumes are USD billions. API requests are bounded pages; use offset for more.")
            elif mode in ("short_volume", "short_volume_csv"):
                day = _date(params.get("date"))
                if params.get("symbol"):
                    _identifier(params["symbol"])
                url = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol" + day.replace("-", "") + ".txt"
                if imported:
                    if "csv_text" not in params:
                        _fail("FINRA short-volume import requires csv_text")
                    raw = _text(params["csv_text"])
                elif mode == "short_volume_csv":
                    _fail("Provide csv_text for short-volume import")
                parser = lambda: _finra_short(raw, params)
                warnings.append("FINRA Consolidated NMS short-sale volume covers reported off-exchange activity; it is not short interest or all-market consolidated volume. Files may later be corrected.")
            else:
                _fail("FINRA mode must be treasury_daily, treasury_csv, short_volume or short_volume_csv")
        elif source_id == "issuer_rss":
            if mode not in ("download", "sec_xbrl", "import"):
                _fail("RSS mode must be sec_xbrl or import")
            if imported:
                if "xml_text" not in params:
                    _fail("RSS import requires xml_text")
                raw = _text(params["xml_text"])
                url = _provenance_url(params.get("source_url"))
            else:
                if mode == "import":
                    _fail("Provide xml_text and source_url for an issuer RSS/Atom import")
                url = "https://www.sec.gov/Archives/edgar/xbrlrss.all.xml"
                headers = _sec_headers(credentials)
            parser = lambda: _rss(raw)
            warnings.append("SEC structured-filing RSS download or user-provided issuer RSS/Atom import; arbitrary issuer URLs are not fetched. Feed timestamps are provider assertions, not independently verified first availability. RSS descriptions may contain markup and must be displayed as text.")
        elif source_id == "indeed_hiring_lab":
            if mode not in ("download", "import"):
                _fail("Indeed mode must be download or import")
            country = params.get("country", "CA")
            dataset = params.get("dataset", "aggregate")
            if country not in COUNTRIES or dataset not in ("aggregate", "provinces") or dataset == "provinces" and country != "CA":
                _fail("Choose a documented Indeed country, or CA provinces")
            ref = params.get("commit", "master")
            if ref != "master" and not re.fullmatch(r"[a-f0-9]{40}", str(ref)):
                _fail("Indeed commit must be master or a full lowercase Git commit hash")
            path = "CA/provincial_postings_ca.csv" if dataset == "provinces" else f"{country}/aggregate_job_postings_{country}.csv"
            url = f"https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/{ref}/{path}"
            if imported:
                if "csv_text" not in params:
                    _fail("Indeed import requires csv_text")
                raw = _text(params["csv_text"])
            parser = lambda: _indeed(raw, {**params, "dataset": dataset})
            warnings.append("Attribute Indeed Hiring Lab under CC BY 4.0. Job-postings indices are not vacancy counts. Current files can revise history; a pinned commit preserves that file version, not an intraday publication timestamp.")
        if not imported:
            if source_id == "alpha_vantage" and mode == "earnings_calendar":
                raw = _request(url, query, headers, body, text=True, retry_429=False)
            else:
                try:
                    raw = _request(url, query, headers, body, text=True)
                except ConnectorError as exc:
                    if source_id == "finra" and mode == "treasury_daily" and used_legacy_token and "HTTP 401" in str(exc):
                        _fail("FINRA access token was rejected (HTTP 401 — manual tokens expire). Configure long-term FINRA client_id and client_secret in Setup for automatic OAuth token refresh.")
                    raise
        if source_id == "stooq" and re.search(r"<html|verify your browser|captcha", raw[:2000], re.I):
            _fail("Stooq requires browser verification; import an official CSV downloaded by you. Automated verification is not attempted.")
        rows = parser()
    except ConnectorError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, OverflowError, AttributeError, csv.Error):
        _fail("Provider file did not match the expected schema; no records were accepted")
    fetched_at = _utc()
    calendar_total = None
    if source_id == "alpha_vantage" and mode == "earnings_calendar":
        calendar_total = len(rows)
        rows = rows[params.get("offset", 0):]
    if len(rows) > limit:
        warnings.append(f"Normalized output truncated at {limit:,} records; narrow or page the request. The received raw file is retained.")
        rows = rows[:limit]
    for row in rows:
        row.setdefault("event_time", None)
        row.setdefault("available_at", None)
        row["retrieved_at"] = fetched_at
        row["source_id"] = source_id
        if calendar_total is not None:
            row["known_from"] = fetched_at
    request = {"url": url, "params": query, "method": "IMPORT" if imported else "GET", "body": None}
    provenance = {"mode": "official_export_import" if imported else "public_download", "raw_format": "xlsx_base64" if "xlsx_base64" in params else "xml" if "xml_text" in params or source_id == "issuer_rss" else "provider_response", "source_url": url, "publication_time": "provider_asserted" if source_id == "issuer_rss" or source_id == "alpha_vantage" and mode == "news" else "unknown", "schema_validated": True, "import_origin_verified": False if imported else None, "module_hashes": {"free_market_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}
    if calendar_total is not None:
        offset = params.get("offset", 0)
        provenance.update(raw_format="csv", calendar_status="expected_upcoming; confirmation not supplied",
                          validated_empty_response=calendar_total == 0,
                          selection={"provider_rows": calendar_total, "offset": offset, "limit": limit,
                                     "returned_rows": len(rows), "local_selection": True,
                                     "next_offset": offset + limit if offset + limit < calendar_total else None,
                                     "complete_market_coverage_verified": False})
    return _scrub({"source_id": source_id, "request": request, "fetched_at": fetched_at, "records": rows, "raw": raw, "warnings": warnings + ["Observation dates are not publication timestamps. Verify dataset-specific terms before storing, displaying or redistributing data."], "provenance": provenance}, secret_values)
