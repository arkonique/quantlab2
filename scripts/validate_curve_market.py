"""Offline independent checks of received published rate curves.

Published clearing curves are model outputs, not independent executable quotes.
Interpolation checks below are numerical reference checks, never market holdout
tests. Raw Eurex S/Z pairs and actual calendar dates supply distinct evidence.
No network requests or credentials are used by this runner.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
import base64
from collections import Counter
from copy import deepcopy
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
import uuid
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if (ROOT / ".validation-deps").is_dir():
    sys.path.insert(0, str(ROOT / ".validation-deps"))

# This map is independent of the production source parser. A numeric curve is
# not sufficient evidence of its economic identity; require the actual ID.
EUREX_IDENTITIES = {
    "CHF.SARON.1D": ("CHF", "CHF-SARON", 360),
    "EUR.ESTR.1D": ("EUR", "EUR-ESTR", 360),
    "GBP.SONIA.1D": ("GBP", "GBP-SONIA", 365),
    "JPY.TONAR.1D": ("JPY", "JPY-TONA", 365),
    "USD.SOFR.1D": ("USD", "USD-SOFR", 360),
    "EUR.EURIBOR.1M": ("EUR", "EUR-EURIBOR-1M", 360),
    "EUR.EURIBOR.3M": ("EUR", "EUR-EURIBOR-3M", 360),
    "EUR.EURIBOR.6M": ("EUR", "EUR-EURIBOR-6M", 360),
    "EUR.EURIBOR.1Y": ("EUR", "EUR-EURIBOR-12M", 360),
}
EXPECTED_INDICES = {"CAD": "CAD-CORRA", "EUR": "EUR-ESTR", "GBP": "GBP-SONIA",
                    "JPY": "JPY-TONA", "CHF": "CHF-SARON", "AUD": "AUD-AONIA", "NZD": "NZD-NZIONA"}


def instant(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("An explicit timezone is required")
    return result.astimezone(timezone.utc)


def reference_discount(times, factors, query):
    """Scalar explicit log-discount interpolation, with no extrapolation."""
    if len(times) != len(factors) or not times:
        raise ValueError("Nonempty matching curve vectors required")
    previous = -1.
    for t, factor in zip(times, factors):
        if not math.isfinite(t) or t <= previous or t < 0 or not math.isfinite(factor) or factor <= 0:
            raise ValueError("Increasing nonnegative times and positive finite factors required")
        if t == 0 and abs(factor - 1.) > 5e-14:
            raise ValueError("A curve epoch must have unit discount")
        previous = t
    if not math.isfinite(query) or query < 0 or query > times[-1]:
        raise ValueError("Reference curve does not extrapolate")
    if query == 0:
        return 1.
    j = bisect_left(times, query)
    if j < len(times) and times[j] == query:
        return factors[j]
    left, right = (times[j-1], times[j]) if j else (0., times[0])
    dl, dr = (factors[j-1], factors[j]) if j else (1., factors[0])
    weight = (query-left)/(right-left)
    return math.exp(math.log(dl) + weight*(math.log(dr)-math.log(dl)))


def reference_curve(records, currency, index, curve_date, curve_id, *, role="discount"):
    """Check source identities and dates without invoking production adapters."""
    if role == "discount":
        if EXPECTED_INDICES.get(currency, "USD-SOFR" if currency == "USD" else None) != index:
            raise ValueError("Currency and overnight benchmark do not match")
    elif role == "projection":
        if ".EURIBOR." not in curve_id or EUREX_IDENTITIES.get(curve_id, ())[:2] != (currency, index):
            raise ValueError("Projection curve requires an exact supported EURIBOR identity")
    else:
        raise ValueError("Curve role must be explicitly discount or projection")
    epoch = date.fromisoformat(curve_date)
    selected = [row for row in records if row.get("record_type") == "curve_node"
                and row.get("curve_id") == curve_id and row.get("curve_date") == curve_date]
    if not selected:
        raise ValueError("No received source nodes for the requested curve")
    parsed = []
    for row in selected:
        if row.get("currency") != currency or row.get("index") != index or row.get("curve_role") != role:
            raise ValueError("Currency, index or curve role mismatch")
        if row.get("native_time_basis") != "ACT/365F":
            raise ValueError("Native curve time basis must be explicit ACT/365F")
        if "government" in str(row.get("source_curve_family", "")).lower() or "gilt" in str(row.get("source_curve_family", "")).lower():
            raise ValueError("A government curve does not establish an overnight OIS curve")
        t = float(row["node_time_years"])
        if row.get("node_date"):
            actual = (date.fromisoformat(row["node_date"])-epoch).days/365.
            if abs(actual-t) > 5e-14:
                raise ValueError("Curve node maturity/date axis mismatch")
        instant(row["available_at"])
        factor = float(row["discount_factor"])
        if not math.isfinite(t) or t <= 0 or not math.isfinite(factor) or factor <= 0:
            raise ValueError("Invalid source curve node")
        parsed.append((t, factor, row))
    parsed.sort(key=lambda item: item[0])
    if any(a[0] == b[0] for a, b in zip(parsed, parsed[1:])):
        raise ValueError("Duplicate curve node time")
    return {"times": [item[0] for item in parsed], "discount_factors": [item[1] for item in parsed],
            "records": [item[2] for item in parsed], "extrapolate": False}


def eurex_raw_reference(text):
    """Pair administrator S factors with Z rates and exact maturity offsets.

    Values are printed to 14 decimals. The tolerance propagates a half-unit of
    Z rounding through the source compounding, and includes S rounding. For
    periodic zeros it also bounds floating arithmetic in the compounding base.
    This does not compare a derived native zero rate with itself.
    """
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    required = {"Value DateTime", "Curve ID", "Maturity Offset", "Maturity Date", "Value Type", "Value", "Fact DateTime"}
    if set(reader.fieldnames or []) != required:
        raise ValueError("Unexpected raw Eurex curve schema")
    pairs = {}
    for row in reader:
        curve_id = row["Curve ID"]
        if curve_id not in EUREX_IDENTITIES:
            continue
        kind = row["Value Type"]
        if kind not in {"S", "Z"}:
            raise ValueError("Unexpected Eurex value type")
        key = (curve_id, row["Value DateTime"], row["Maturity Date"])
        pair = pairs.setdefault(key, {})
        if kind in pair:
            raise ValueError("Duplicate raw Eurex node")
        pair[kind] = row
    if not pairs:
        raise ValueError("No recognized actual overnight Eurex curves")
    report = {}
    for (curve_id, epoch_text, maturity_text), pair in pairs.items():
        if set(pair) != {"S", "Z"}:
            raise ValueError("Raw Eurex S/Z pair is incomplete")
        s, z = pair["S"], pair["Z"]
        if s["Maturity Offset"] != z["Maturity Offset"] or s["Fact DateTime"] != z["Fact DateTime"]:
            raise ValueError("Raw Eurex S/Z identity mismatch")
        epoch, maturity = date.fromisoformat(epoch_text[:10]), date.fromisoformat(maturity_text[:10])
        offset = int(s["Maturity Offset"])
        if offset <= 0 or (maturity-epoch).days != offset:
            raise ValueError("Raw Eurex maturity date and offset disagree")
        currency, index, basis = EUREX_IDENTITIES[curve_id]
        factor, zero = float(s["Value"]), float(z["Value"])
        t = offset/basis
        frequency = {"1M": 12, "3M": 4, "6M": 2, "1Y": 1}.get(curve_id.rsplit(".", 1)[-1]) if ".EURIBOR." in curve_id else None
        if frequency:
            if 1+zero/frequency <= 0:
                raise ValueError("Invalid periodically compounded source zero")
            expected = math.exp(-frequency*t*math.log1p(zero/frequency))
            low = math.exp(-frequency*t*math.log1p((zero+.5e-14)/frequency))
            high = math.exp(-frequency*t*math.log1p((zero-.5e-14)/frequency))
            # A small source-side base error is amplified by the exponent.
            # This is an IEEE arithmetic envelope, not a market-fit tolerance.
            arithmetic = expected*frequency*t*2**-50/(1+zero/frequency)
            tolerance = max(expected-low, high-expected) + arithmetic + .5e-14 + 2e-15
        else:
            expected = math.exp(-zero*t)
            tolerance = expected*math.expm1(.5e-14*t) + .5e-14 + 2e-15
        error = abs(expected-factor)
        if factor <= 0 or not math.isfinite(error) or error > tolerance:
            raise ValueError("Raw Eurex S/Z conversion fails printed-precision bound")
        entry = report.setdefault(curve_id, {"currency": currency, "index": index, "source_zero_day_basis": basis,
                    "curve_role": "projection_pseudo_discount" if ".EURIBOR." in curve_id else "overnight_discount",
                    "source_zero_compounding": "periodic" if frequency else "continuous", "source_zero_frequency": frequency,
                    "pair_count": 0, "max_df_error": 0., "max_error_fraction_of_rounding_bound": 0.,
                    "curve_date": epoch.isoformat(), "first_maturity": maturity.isoformat(), "last_maturity": maturity.isoformat()})
        if entry["curve_date"] != epoch.isoformat():
            raise ValueError("A raw Eurex file contains multiple curve epochs")
        entry["pair_count"] += 1
        entry["max_df_error"] = max(entry["max_df_error"], error)
        entry["max_error_fraction_of_rounding_bound"] = max(entry["max_error_fraction_of_rounding_bound"], error/tolerance)
        entry["first_maturity"] = min(entry["first_maturity"], maturity.isoformat())
        entry["last_maturity"] = max(entry["last_maturity"], maturity.isoformat())
    return list(report.values())


def saron_raw_reference(text, records):
    """Match every retained exact H0 observation to the received source text."""
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    if rows[0] != ["CubeId", "zirepo"] or rows[3] != ["Date", "D0", "Value"]:
        raise ValueError("Unexpected raw SNB SARON schema")
    raw = {row[0]: row[2] for row in rows[4:] if len(row) == 3 and row[1] == "H0"
           and row[0] >= "1999-06-30" and row[2]}
    normalized = {row["fixing_date"]: row for row in records if row.get("record_type") == "fixing"}
    if len(normalized) != len(records) or not normalized:
        raise ValueError("Expected only distinct normalized SARON fixings")
    max_error = 0.
    for day, row in normalized.items():
        if row.get("currency") != "CHF" or row.get("index") != "CHF-SARON" or row.get("benchmark_isin") != "CH0049613687":
            raise ValueError("SARON exact source identity was not retained")
        if day not in raw:
            raise ValueError("A normalized SARON observation is absent from the exact raw H0 series")
        expected = float(Decimal(raw[day])/Decimal(100))
        error = abs(row["value"]-expected)
        if error != 0:
            raise ValueError("SARON decimal conversion changed the published value")
        max_error = max(max_error, error)
    first, last = min(normalized), max(normalized)
    omitted = sorted(day for day in raw if first <= day <= last and day not in normalized)
    if omitted:
        raise ValueError("Actual source observations were dropped inside the normalized interval")
    return {"series": "zirepo/D0(H0)", "currency": "CHF", "index": "CHF-SARON",
            "benchmark_isin": "CH0049613687", "observation_count": len(normalized), "first_observation": first,
            "last_observation": last, "max_decimal_conversion_error": max_error,
            "complete_history_asserted": False}


def saron_receipt_selection(metadata):
    """Keep broadest received history distinct from the latest filtered fetch."""
    candidates = [item for item in metadata if item["source_id"] == "snb_saron"]
    largest = max(candidates, key=lambda item: (item["count"], instant(item["fetched_at"])), default=None)
    latest = max(candidates, key=lambda item: instant(item["fetched_at"]), default=None)
    return largest, latest


def source_identity(metadata):
    from quantlab.store import digest
    return {**{key: metadata[key] for key in ("id", "source_id", "raw_hash", "records_hash", "fetched_at")},
            "provenance_hash": digest(metadata.get("provenance", {})), "request_hash": digest(metadata.get("request", {}))}


def original_eurex_bytes(raw):
    if not isinstance(raw, dict) or raw.get("format") != "gzip+base64":
        raise ValueError("Exact compressed original Eurex bytes were not retained")
    binary = gzip.decompress(base64.b64decode(raw["payload"], validate=True))
    if hashlib.sha256(binary).hexdigest() != raw["uncompressed_sha256"] or len(binary) != raw["uncompressed_bytes"]:
        raise ValueError("Original Eurex source-byte identity failed")
    return binary


def boe_raw_reference(binary, records):
    """Read original worksheet coordinates independently with OOXML primitives."""
    if not records:
        raise ValueError("No received Bank of England nodes")
    first = records[0]
    segment, curve_date = first["source_segment"], first["curve_date"]
    worksheet_name = {"short": "3. spot, short end", "whole": "4. spot curve"}[segment]
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    relation_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(io.BytesIO(binary)) as outer:
        workbook_bytes = outer.read("OIS daily data current month.xlsx")
    with zipfile.ZipFile(io.BytesIO(workbook_bytes)) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        properties = workbook.find("m:workbookPr", ns)
        epoch = date(1904, 1, 1) if properties is not None and properties.get("date1904") in {"true", "1"} else date(1899, 12, 30)
        relationships = {element.get("Id"): element.get("Target")
                         for element in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
        sheet = next(element for element in workbook.findall("m:sheets/m:sheet", ns) if element.get("name") == worksheet_name)
        target = relationships[sheet.get("{"+relation_ns+"}id")]
        path = target.lstrip("/") if target.startswith("/") else "xl/"+target
        strings = ["".join(element.itertext()) for element in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        table = []
        for element in ET.fromstring(archive.read(path)).findall("m:sheetData/m:row", ns):
            row = {}
            for cell in element.findall("m:c", ns):
                value = cell.find("m:v", ns)
                if value is None:
                    continue
                column = "".join(char for char in cell.get("r") if char.isalpha())
                row[column] = strings[int(value.text)] if cell.get("t") == "s" else value.text
            table.append(row)
    horizon_row = next(row for row in table if row.get("A", "").strip() == "years:")
    data_row = next(row for row in table if row.get("A", "").isdigit()
                    and (epoch+timedelta(days=int(row["A"]))).isoformat() == curve_date)
    expected = {float(value): float(data_row[column])/100 for column, value in horizon_row.items()
                if column != "A" and data_row.get(column) not in {None, "", "..", "NA", "N/A"}}
    if len(expected) != len(records):
        raise ValueError("Normalized BoE node count differs from original selected worksheet")
    maximum = 0.
    for row in records:
        if row["curve_date"] != curve_date or row["source_segment"] != segment or row["node_date"] is not None:
            raise ValueError("BoE segment or source-coordinate identity changed")
        horizon = row["node_time_years"]
        zero = expected[horizon]
        if row["zero_rate"] != zero:
            raise ValueError("BoE normalized percentage zero differs from original workbook")
        error = abs(row["discount_factor"]-math.exp(-zero*horizon))
        if error > 5e-15:
            raise ValueError("BoE continuous percentage zero conversion failed")
        maximum = max(maximum, error)
    return {"kind": "Bank of England original OOXML continuous-percent conversion", "curve_date": curve_date,
            "segment": segment, "worksheet": worksheet_name, "node_count": len(records),
            "original_zip_sha256": hashlib.sha256(binary).hexdigest(), "max_df_conversion_error": maximum,
            "maturity_policy": "published fractional-year horizons retained; no calendar maturity fabricated"}


def atlantis_raw_reference(text, records, metadata=None):
    """Check the received CAD export directly, without the source normalizer.

    These are vendor-modelled discount factors on an exported year grid, not
    observed OIS par quotes, calendar maturities or original publication times.
    The declared underlying object hash is checked for internal consistency;
    this function does not claim to have fetched that underlying object.
    """
    def distinct_pairs(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError("Duplicate key in original Atlantis JSON")
            result[name] = value
        return result

    def finite_number(value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Original Atlantis coordinates and factors must be finite numbers")
        return value

    if not isinstance(text, str) or len(text.encode("utf-8")) > 1024*1024:
        raise ValueError("Expected bounded original Atlantis JSON text")
    body = json.loads(text.lstrip("\ufeff"), object_pairs_hook=distinct_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite original Atlantis JSON")))
    required = {"benchmark_limitation", "convention", "currency", "curve", "curve_source", "date", "max_years",
                "method", "min_years", "points", "publication", "source", "status", "terms", "type", "unit", "url", "version"}
    if not isinstance(body, dict) or set(body) != required:
        raise ValueError("Unexpected original Atlantis CAD JSON schema")
    identity = {"currency": "CAD", "curve": "CAD-CORRA", "type": "discount", "unit": "discount_factor",
                "convention": "ACT/365F discount factor", "source": "Atlantis Data Solutions", "status": "available",
                "url": "https://atlantisdatasolutions.com/swap-curves", "version": "ois-discount-v2-cad-dated",
                "publication": None, "benchmark_limitation": None}
    if any(body[name] != expected for name, expected in identity.items()):
        raise ValueError("Original Atlantis CAD source identity, units or availability declaration changed")
    curve_date = body["date"]
    if not isinstance(curve_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", curve_date):
        raise ValueError("Original Atlantis curve date must be explicit YYYY-MM-DD")
    epoch = date.fromisoformat(curve_date)
    for name in ("method", "terms"):
        if not isinstance(body[name], str) or not body[name].strip() or len(body[name]) > 4096:
            raise ValueError("Original Atlantis method and terms declarations are required")
    underlying = body["curve_source"]
    if (not isinstance(underlying, dict) or set(underlying) != {"object", "sha256"}
            or not isinstance(underlying["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", underlying["sha256"])
            or underlying["object"] != "research/swap_trade_curves/v1/days/"+curve_date+"/"+underlying["sha256"]+".json.gz"):
        raise ValueError("Original Atlantis underlying object/date/hash declaration is inconsistent")
    if not 0 < finite_number(body["min_years"]) <= .25 or not 30 <= finite_number(body["max_years"]) <= 200:
        raise ValueError("Original Atlantis underlying range does not contain the exported grid")
    # Independent explicit export coordinates, not imported from the adapter.
    grid = [("3M", .25), ("6M", .5)] + [(f"{year}Y", float(year)) for year in range(1, 31)]
    points = body["points"]
    if not isinstance(points, list) or len(points) != 32 or len(records) != 32:
        raise ValueError("Original and normalized Atlantis grids must each retain all 32 points")
    expected_row_identity = {"record_type": "curve_node", "source_id": "atlantis_cad_ois", "currency": "CAD",
        "source_reference": "https://atlantisdatasolutions.com/v1/swap-curves", "index": "CAD-CORRA",
        "curve_id": "ATLANTIS.CAD.CORRA", "curve_role": "discount", "curve_date": curve_date,
        "node_date": None, "native_time_basis": "ACT/365F", "quality_scope": "vendor_derived_discount_curve",
        "source_publication_time": None, "zero_rate": None, "rate_compounding": None}
    maximum = 0.
    for point, row, (tenor, horizon) in zip(points, records, grid):
        if not isinstance(point, dict) or set(point) != {"tenor", "years", "value"}:
            raise ValueError("Unexpected original Atlantis point schema")
        factor = finite_number(point["value"])
        if point["tenor"] != tenor or finite_number(point["years"]) != horizon or not 0 < factor < 1e100:
            raise ValueError("Original Atlantis exported coordinate or discount factor is invalid")
        if not isinstance(row, dict) or any(name not in row or row[name] != expected for name, expected in expected_row_identity.items()):
            raise ValueError("Normalized Atlantis source identity, quality or publication declaration differs")
        if row.get("source_tenor") != tenor or type(row.get("node_time_years")) not in (int, float) or row["node_time_years"] != horizon:
            raise ValueError("Normalized Atlantis export grid differs from original received coordinates")
        if type(row.get("discount_factor")) not in (int, float) or row["discount_factor"] != factor:
            raise ValueError("Normalized Atlantis discount factor differs from original received JSON")
        maximum = max(maximum, abs(row["discount_factor"]-factor))
        received = instant(row["available_at"])
        if epoch > received.date():
            raise ValueError("Atlantis curve date is later than actual receipt")
        if metadata is not None and (received != instant(metadata["fetched_at"]) or row.get("retrieved_at") != metadata["fetched_at"]):
            raise ValueError("Atlantis availability must be the actual completed source receipt")
    raw_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if metadata is not None:
        provenance = metadata.get("provenance", {})
        if metadata.get("source_id") != "atlantis_cad_ois" or provenance.get("original_json_sha256") != raw_sha256:
            raise ValueError("Atlantis original source identity differs from archived receipt")
        for name in ("currency", "index", "curve_id", "curve_role", "curve_date", "quality_scope"):
            if provenance.get(name) != expected_row_identity[name]:
                raise ValueError("Atlantis receipt provenance identity or quality differs")
    return {"kind": "Atlantis original CAD JSON identity, complete grid and exact discount-factor retention",
            "currency": "CAD", "index": "CAD-CORRA", "curve_date": curve_date, "curve_id": "ATLANTIS.CAD.CORRA",
            "quality_scope": "vendor_derived_discount_curve", "node_count": len(points),
            "original_json_sha256": raw_sha256, "max_df_copy_error": maximum,
            "first_node_time": .25, "last_node_time": 30., "native_time_basis": "ACT/365F",
            "maturity_policy": "exported fractional-year coordinates retained; no calendar maturities fabricated",
            "underlying_source_hash_verified": False,
            "validation_scope": "Numerical retention, interpolation, cashflow pricing and replay; no executable-quote or independent market-fit claim"}


def dtcc_raw_coverage(binary):
    """Audit public transaction coverage without manufacturing a full curve.

    Candidate counts intentionally precede lifecycle reconciliation. They are
    not asserted to be surviving independent trades or calibration quotes.
    """
    with zipfile.ZipFile(io.BytesIO(binary)) as archive:
        names = archive.namelist()
        if len(names) != 1 or not names[0].startswith("CFTC_CUMULATIVE_RATES_") or not names[0].endswith(".csv"):
            raise ValueError("Expected one exact CFTC cumulative rates CSV")
        report_day = date.fromisoformat(names[0][-14:-4].replace("_", "-"))
        rows = list(csv.DictReader(io.StringIO(archive.read(names[0]).decode("utf-8-sig"))))
    ids = {row["Dissemination Identifier"] for row in rows}
    result = {"kind": "DTCC public transaction coverage audit, not a curve reconstruction",
              "original_zip_sha256": hashlib.sha256(binary).hexdigest(), "report_date": report_day.isoformat(),
              "row_count": len(rows), "field_count": len(rows[0]) if rows else 0, "currencies": [],
              "absent_contract_fields": ["explicit coupon schedules", "payment lags", "business-day convention and payment calendar",
                                         "overnight observation lookback/shift/lockout", "collateral/remuneration agreement"],
              "limits": ["Daily files include corrections, modifications, terminations and packaged transactions.",
                         "Candidate counts have not reconciled every lifecycle chain; they are not accepted market quotes.",
                         "Calendar-day start proximity is only a coverage diagnostic, not an established spot convention.",
                         "No missing spot anchor, maturity or curve shape is invented from sparse forward swaps."]}
    for currency in ("CAD", "AUD", "NZD"):
        observed = [row for row in rows if row["Notional currency-Leg 1"] == row["Notional currency-Leg 2"] == currency
                    and row["UPI FISN"] == "NA/Swap OIS "+currency]
        candidates = [row for row in observed if row["Action type"] == "NEWT" and row["Event type"] == "TRAD"
                      and row["Package indicator"] == "FALSE" and not row["Other payment amount"] and row["Amendment indicator"] != "TRUE"]
        recent = [row for row in candidates if report_day-timedelta(days=1) <= date.fromisoformat(row["Execution Timestamp"][:10]) <= report_day]
        near = [row for row in recent if 0 <= (date.fromisoformat(row["Effective Date"])-date.fromisoformat(row["Execution Timestamp"][:10])).days <= 4]
        intervals = Counter((row["Effective Date"], row["Expiration Date"]) for row in near)
        references = [row["Original Dissemination Identifier"] for row in observed if row["Original Dissemination Identifier"]]
        frequencies = Counter((row["Fixed rate payment frequency period-Leg 1"] or row["Fixed rate payment frequency period-Leg 2"],
                               row["Fixed rate payment frequency period multiplier-Leg 1"] or row["Fixed rate payment frequency period multiplier-Leg 2"])
                              for row in recent)
        result["currencies"].append({"currency": currency, "same_currency_ois_rows": len(observed),
            "underlier_names": dict(Counter(row["UPI Underlier Name"] for row in observed)),
            "action_types": dict(Counter(row["Action type"] for row in observed)),
            "packaged_rows": sum(row["Package indicator"] == "TRUE" for row in observed),
            "unreconciled_new_nonpackage_candidates": len(candidates),
            "candidate_execution_dates": dict(Counter(row["Execution Timestamp"][:10] for row in candidates)),
            "recent_execution_candidates": len(recent), "near_start_calendar_day_candidates": len(near),
            "near_start_exact_intervals": [{"start": a, "end": b, "term_days": (date.fromisoformat(b)-date.fromisoformat(a)).days,
                                             "unreconciled_candidates": count} for (a, b), count in sorted(intervals.items())],
            "recent_fixed_payment_frequencies": [{"period": period, "multiplier": multiplier, "unreconciled_candidates": count}
                                                   for (period, multiplier), count in frequencies.items()],
            "lifecycle_original_references": len(references), "original_references_not_in_this_report": sum(item not in ids for item in references),
            "full_curve_established": False})
    return result


def native_reference_case(curve, index):
    """Non-par future coupons with payment lag, using actual received nodes.

    Schedule times are explicit numerical probes, not purported vendor quotes
    or a claim that a hypothetical contract trades at the resulting price.
    """
    from quantlab import native
    import QuantLib as ql
    times, factors = curve["times"], curve["discount_factors"]
    horizon = min(times[-1], 5.)
    if horizon < .1:
        raise ValueError("At least a tenth of a year of source coverage is required")
    steps = [horizon*x for x in (.07, .23, .53, .88)]
    ends = steps[1:]
    starts = steps[:-1]
    payments = [x + .01*horizon for x in ends]
    discount = lambda x: reference_discount(times, factors, x)
    # Same published source nodes, independent library implementation.
    qtimes, qfactors = [0.]+times, [1.]+factors
    qcurve = ql.LogLinearInterpolation(qtimes, qfactors)
    queries = sorted(set(starts + ends + payments))
    comparisons = [{"time": t, "direct_df": discount(t), "quantlib_df": float(qcurve(t))} for t in queries]
    # The numerical core accepts at most 500 nodes. Keep the original source
    # neighbors around every cashflow query, so this probe introduces exactly
    # zero grid compression error at the dates actually valued.
    selected = {0, len(times)-1}
    for query in queries:
        j = bisect_left(times, query)
        if j < len(times):
            selected.add(j)
        if j:
            selected.add(j-1)
    source_positions = sorted(selected)
    native_times = [times[j] for j in source_positions]
    native_factors = [factors[j] for j in source_positions]
    rate, notional, spread, gearing = .0173, 1e6, .00037, 1.13
    coupons = [{"start_time": a, "end_time": b, "payment_time": p, "accrual": b-a}
               for a, b, p in zip(starts, ends, payments)]
    params = {"discount_curve": {"times": native_times, "discount_factors": native_factors, "extrapolate": False},
              "projection_curves": {index: "discount"}, "notional": notional,
              "legs": [{"kind": "fixed", "direction": "pay", "rate": rate, "coupons": coupons},
                       {"kind": "overnight", "direction": "receive", "index": index,
                        "spread": spread, "gearing": gearing,
                        "coupons": [dict(c, forecast_mode="telescopic_future", observation_shift_weighting="observation_period") for c in coupons]}]}
    fixed = notional*rate*math.fsum((b-a)*discount(p) for a, b, p in zip(starts, ends, payments))
    floating = notional*math.fsum((gearing*(discount(a)/discount(b)-1)+spread*(b-a))*discount(p)
                                for a, b, p in zip(starts, ends, payments))
    result = native.run("multicurve_swap", params)
    return {"params": params, "result": result, "fixed_pv": fixed, "floating_pv": floating,
            "expected_pv": floating-fixed, "interpolation_comparisons": comparisons,
            "native_node_count": len(native_times), "source_positions": source_positions,
            "quantlib_version": ql.__version__}


def published_native_reference(curve, index):
    """Check every loaded node, native zero conversion, and a non-knot roll."""
    from quantlab import native
    times, factors = curve["times"], curve["discount_factors"]
    anchor = min(2/365, times[-1]/20)
    queries = sorted({0., min(.001, (times[-1]-anchor)/10), min(.37, (times[-1]-anchor)/3),
                      min(2.17, (times[-1]-anchor)*.8)})
    params = {"curve": {"times": times, "discount_factors": factors, "extrapolate": False},
              "projection_indices": [index], "roll_time": anchor, "query_times": queries}
    result = native.run("published_rates_curve", params)
    base = reference_discount(times, factors, anchor)
    expected = [(t-anchor, d/base) for t, d in zip(times, factors) if t > anchor]
    if len(result["discount_curve"]["times"]) != len(expected):
        raise ValueError("Published native loading dropped source nodes above the roll epoch")
    time_error = max(abs(t-a) for (t, _), a in zip(expected, result["discount_curve"]["times"]))
    node_error = max(abs(d-a) for (_, d), a in zip(expected, result["discount_curve"]["discount_factors"]))
    query_error = max(abs(row["discount_factor"]-reference_discount(times, factors, row["time"]+anchor)/base)
                      for row in result["queries"])
    zero_params = {"curve": {"times": times, "zero_rates": [-math.log(d)/t for t, d in zip(times, factors)], "extrapolate": False},
                   "projection_indices": [index], "roll_time": 0., "query_times": queries}
    zero_result = native.run("published_rates_curve", zero_params)
    zero_error = max(abs(a-b) for a, b in zip(factors, zero_result["discount_curve"]["discount_factors"]))
    return {"source_node_count": result["source_node_count"], "retained_node_count": len(expected),
            "roll_time": anchor, "roll_anchor_df_error": abs(result["roll_anchor_discount_factor"]-base),
            "rolled_node_time_error": time_error, "rolled_node_df_error": node_error,
            "query_df_error": query_error, "continuous_zero_conversion_error": zero_error,
            "projection_alias_exact": result["projection_curves"][index] == result["discount_curve"],
            "acceptance_scope": result["acceptance_scope"]}


def bound_source_reference(service, snapshot, curve, currency):
    """Exercise source freeze, dated-parent pricing and exact archived replay."""
    from quantlab import rates_workflow
    from quantlab.store import digest
    metadata = snapshot["dataset"]
    received = metadata["fetched_at"]
    parent = service.run({"method": "published_rates_curve", "dataset_id": metadata["id"],
                          "rate_selection": {"currency": currency, "valuation_time": received},
                          "params": {"query_times": [0., .25, 1.]}})
    binding = parent["data_binding"]
    roll = (date.fromisoformat(binding["valuation_date"])-date.fromisoformat(binding["source_evaluation_date"])).days/365.
    times, factors = curve["times"], curve["discount_factors"]
    base = reference_discount(times, factors, roll)
    df = lambda t: reference_discount(times, factors, roll+t)/base
    query_error = max(abs(item["discount_factor"]-df(item["time"])) for item in parent["result"]["queries"])
    anchor = date.fromisoformat(binding["valuation_date"])
    start, end = (anchor+timedelta(days=14)).isoformat(), (anchor+timedelta(days=744)).isoformat()
    trade = {"currency": currency, "valuation_time": binding["valuation_time"], "valuation_date": anchor.isoformat(),
             "notional": 1e6, "legs": [{"kind": "fixed", "start": start, "end": end, "frequency_months": 12, "rate": .0173},
                 {"kind": "overnight", "start": start, "end": end, "frequency_months": 12, "spread": .00037, "gearing": 1.13}]}
    child = service.run({"method": "multicurve_swap", "rate_curve_fit_id": parent["id"], "dated_trade": trade})
    expected_pv = 0.
    for leg in child["params"]["legs"]:
        value = 0.
        for coupon in leg["coupons"]:
            if leg["kind"] == "fixed":
                amount = 1e6*leg["rate"]*coupon["accrual"]
            elif leg["kind"] == "overnight" and coupon.get("forecast_mode") == "telescopic_future":
                amount = 1e6*(leg["gearing"]*(df(coupon["start_time"])/df(coupon["end_time"])-1)+leg["spread"]*coupon["accrual"])
            else:
                raise ValueError("Independent bound PV case requires explicit plain future numerical coupons")
            value += amount*df(coupon["payment_time"])
        expected_pv += -value if leg["direction"] == "pay" else value
    replays = [service.reproduce(receipt["id"]) for receipt in (parent, child)]
    invalid = {}
    early = (instant(received)-timedelta(seconds=1)).isoformat()
    for label, selected, candidate in (
            ("source unavailable before actual receipt", {"currency": currency, "valuation_time": early}, snapshot),
            ("foreign currency source rejected", {"currency": "CAD" if currency != "CAD" else "EUR", "valuation_time": received}, snapshot)):
        try:
            rates_workflow.published_curve_inputs(candidate, selected)
            invalid[label] = False
        except ValueError:
            invalid[label] = True
    late = deepcopy(snapshot)
    late["records"][0]["available_at"] = "2099-12-31T23:59:59Z"
    try:
        rates_workflow.published_curve_inputs(late, {"currency": currency, "valuation_time": received})
        invalid["late source node rejected"] = False
    except ValueError:
        invalid["late source node rejected"] = True
    try:
        service.run({"method": "multicurve_quote_risk", "rate_curve_fit_id": parent["id"], "dated_trade": trade})
        invalid["published nodes rejected as independent market quote calibration"] = False
    except ValueError:
        invalid["published nodes rejected as independent market quote calibration"] = True
    expected_identity = {key: metadata[key] for key in ("id", "source_id", "raw_hash", "records_hash", "fetched_at")}
    expected_identity.update(provenance_hash=digest(metadata.get("provenance", {})), request_hash=digest(metadata.get("request", {})))
    return {"parent_id": parent["id"], "child_id": child["id"], "parent_receipt_hash": parent["receipt_hash"],
            "child_receipt_hash": child["receipt_hash"], "all_reproduced": all(item["matches"] for item in replays),
            "parent_source_identity_exact": expected_identity in binding["datasets"],
            "child_source_identity_exact": expected_identity in child["data_binding"]["datasets"],
            "child_parent_receipt_exact": child["data_binding"]["curve_fit"]["receipt_hash"] == parent["receipt_hash"],
            "bound_query_df_error": query_error, "bound_child_pv_error": abs(child["result"]["pv"]-expected_pv),
            "reference_pv": expected_pv, "native_pv": child["result"]["pv"], "roll_time": roll, "rejections": invalid,
            "pv_reference_scope": "Independent discount-factor cashflow sums on the bound contract's explicit dated coupon schedule"}


def bound_projection_reference(service, discount_snapshot, discount_curve, projections):
    """Bind all received EURIBOR grids and value term coupons independently.

    Coupon schedules are the contract's explicit dated inputs. Forecast rates,
    payment discounting and cashflow sums are independently calculated from the
    original received ESTR and EURIBOR factors, not native output curve points.
    """
    if not projections:
        raise ValueError("At least one actual EURIBOR source is required")
    metadata = discount_snapshot["dataset"]
    all_sources = [metadata]+[snapshot["dataset"] for snapshot, _ in projections.values()]
    received = max((item["fetched_at"] for item in all_sources), key=instant)
    parent = service.run({"method": "published_rates_curve", "dataset_id": metadata["id"],
        "rate_selection": {"currency": "EUR", "valuation_time": received,
                           "projection_dataset_ids": [snapshot["dataset"]["id"] for snapshot, _ in projections.values()]},
        "params": {"query_times": [0., .25, 1.]}})
    binding = parent["data_binding"]
    anchor = date.fromisoformat(binding["valuation_date"])
    roll = (anchor-date.fromisoformat(binding["source_evaluation_date"])).days/365.
    base = reference_discount(discount_curve["times"], discount_curve["discount_factors"], roll)
    discount = lambda t: reference_discount(discount_curve["times"], discount_curve["discount_factors"], roll+t)/base
    import QuantLib as ql
    first = ql.TARGET().adjust(ql.Date((anchor+timedelta(days=14)).isoformat(), "%Y-%m-%d"))
    start, end = first.ISO(), (first+ql.Period(2, ql.Years)).ISO()
    expected_identities = [source_identity(item) for item in all_sources]
    parent_replay = service.reproduce(parent["id"])["matches"]
    children = []
    for index, (snapshot, curve) in projections.items():
        tenor = {"EUR-EURIBOR-1M": 1, "EUR-EURIBOR-3M": 3, "EUR-EURIBOR-6M": 6, "EUR-EURIBOR-12M": 12}[index]
        projection_base = reference_discount(curve["times"], curve["discount_factors"], roll)
        projection = lambda t: reference_discount(curve["times"], curve["discount_factors"], roll+t)/projection_base
        native_curve = parent["result"]["projection_curves"][index]
        expected_nodes = [(t-roll, factor/projection_base) for t, factor in zip(curve["times"], curve["discount_factors"]) if t > roll]
        if len(native_curve["times"]) != len(expected_nodes):
            raise ValueError("Bound parent dropped received projection source nodes")
        node_df_error = max(abs(expected-factor) for (_, expected), factor in zip(expected_nodes, native_curve["discount_factors"]))
        node_time_error = max(abs(expected-time) for (expected, _), time in zip(expected_nodes, native_curve["times"]))
        trade = {"currency": "EUR", "valuation_time": binding["valuation_time"], "valuation_date": anchor.isoformat(), "notional": 1e6,
            "legs": [{"kind": "fixed", "start": start, "end": end, "frequency_months": 12, "rate": .0173},
                     {"kind": "term", "index": index, "tenor_months": tenor, "frequency_months": tenor,
                      "start": start, "end": end, "stub_rate_treatment": "full_tenor", "spread": .00037, "gearing": 1.13}]}
        child = service.run({"method": "multicurve_swap", "rate_curve_fit_id": parent["id"], "dated_trade": trade})
        expected_pv, reference_legs, forecast_errors = 0., [], []
        coupon_count = 0
        for leg_no, leg in enumerate(child["params"]["legs"]):
            value = 0.
            for coupon_no, coupon in enumerate(leg["coupons"]):
                if leg["kind"] == "fixed":
                    amount = 1e6*leg["rate"]*coupon["accrual"]
                elif leg["kind"] == "term":
                    if coupon.get("fixing_required") or "fixing" in coupon:
                        raise ValueError("Reference term case requires purely future fixing observations")
                    forward = (projection(coupon["rate_start_time"])/projection(coupon["rate_end_time"])-1)/coupon["rate_accrual"]
                    amount = 1e6*(leg["gearing"]*forward+leg["spread"])*coupon["accrual"]
                    actual_rate = child["result"]["legs"][leg_no]["coupons"][coupon_no]["effective_rate"]
                    forecast_errors.append(abs(actual_rate-(leg["gearing"]*forward+leg["spread"])))
                    coupon_count += 1
                else:
                    raise ValueError("Expected fixed and term legs only")
                value += amount*discount(coupon["payment_time"])
            signed = -value if leg["direction"] == "pay" else value
            reference_legs.append(signed)
            expected_pv += signed
        replay = service.reproduce(child["id"])["matches"]
        children.append({"index": index, "projection_dataset_id": snapshot["dataset"]["id"], "child_id": child["id"],
            "child_receipt_hash": child["receipt_hash"], "reproduced": replay,
            "child_source_identities_exact": all(item in child["data_binding"]["datasets"] for item in expected_identities),
            "child_parent_receipt_exact": child["data_binding"]["curve_fit"]["receipt_hash"] == parent["receipt_hash"],
            "projection_source_node_count": len(curve["times"]), "retained_projection_node_count": len(expected_nodes),
            "max_rolled_projection_df_error": node_df_error, "max_rolled_projection_time_error": node_time_error,
            "future_term_coupon_count": coupon_count, "max_term_effective_rate_error": max(forecast_errors),
            "max_leg_pv_error": max(abs(actual-expected) for actual, expected in zip(child["result"]["leg_pvs"], reference_legs)),
            "pv_error": abs(child["result"]["pv"]-expected_pv), "reference_pv": expected_pv, "native_pv": child["result"]["pv"]})
    return {"kind": "bound EUR discount and explicit EURIBOR projection validation", "currency": "EUR",
            "parent_id": parent["id"], "parent_receipt_hash": parent["receipt_hash"], "parent_reproduced": parent_replay,
            "parent_source_identities_exact": all(item in binding["datasets"] for item in expected_identities),
            "source_count": len(all_sources), "projection_count": len(projections), "roll_time": roll, "children": children,
            "pv_reference_scope": "Independent original-source pseudo-discount forwards and ESTR discount sums on explicit dated contract schedules"}


def validate(home=None, *, eurex_csv=None, dtcc_zip=None, output=None):
    from quantlab import native
    from quantlab.service import Service
    from quantlab.store import digest, utcnow
    service = Service(home)
    store = service.store
    report = {"id": uuid.uuid4().hex, "kind": "received-published-curve-independent-validation",
              "started_at": utcnow(), "engine_sha256": hashlib.sha256(native.engine_path().read_bytes()).hexdigest(),
              "validator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "checks": [], "curves": [], "projection_curves": [], "projection_bindings": [], "raw_references": [], "experiments": [],
              "limits": ["Clearing, official fitted and vendor-derived discount curves are published model outputs, not executable quotes.",
                         "Interpolation probes are numerical checks; no independent market holdout or liquidity test is claimed.",
                         "Exact received source nodes do not establish an independently observed term or basis curve.",
                         "Receipt time is knowledge time. Historical curve dates are not original publication vintages."]}
    def check(currency, label, actual, expected, tolerance=0.):
        error = abs(actual-expected)
        report["checks"].append({"currency": currency, "case": label, "actual": actual, "expected": expected,
                                  "absolute_error": error, "absolute_tolerance": tolerance,
                                  "passed": math.isfinite(actual) and math.isfinite(expected) and error <= tolerance})
    if eurex_csv:
        path = Path(eurex_csv)
        payload = path.read_bytes()
        report["raw_references"].append({"kind": "Eurex independent S/Z source conversion",
            "sha256": hashlib.sha256(payload).hexdigest(), "byte_count": len(payload),
            "curves": eurex_raw_reference(payload.decode("utf-8-sig"))})
    if dtcc_zip:
        report["raw_references"].append(dtcc_raw_coverage(Path(dtcc_zip).read_bytes()))
    all_metadata = store.datasets()
    largest_saron, latest_saron = saron_receipt_selection(all_metadata)
    if largest_saron:
        try:
            snapshot = store.dataset(largest_saron["id"])
            raw = store.read_blob(largest_saron["raw_hash"])
            reference = saron_raw_reference(raw, snapshot["records"])
            reference.update(source=source_identity(largest_saron), selection_policy="largest normalized observation coverage, then newest receipt")
            report["raw_references"].append(reference)
            check("CHF", "exact published six-decimal-percent SARON source conversion", reference["max_decimal_conversion_error"], 0.)
            most_recent = store.dataset(latest_saron["id"])
            latest_reference = saron_raw_reference(store.read_blob(latest_saron["raw_hash"]), most_recent["records"])
            report["saron_receipts"] = {"largest_coverage": reference,
                "most_recent_saved": {**latest_reference, "source": source_identity(latest_saron),
                    "selection_policy": "newest saved receipt; may be a filtered interval instead of the complete retained source"}}
            check("CHF", "latest filtered SARON receipt exact source conversion", latest_reference["max_decimal_conversion_error"], 0.)
        except (ValueError, RuntimeError, KeyError, TypeError, ArithmeticError) as exc:
            report["raw_references"].append({"kind": "SARON original source conversion", "status": "failed", "error": str(exc)})
            check("CHF", "exact published SARON original source conversion", 0., 1.)
    latest = {}
    for metadata in all_metadata:
        snapshot = store.dataset(metadata["id"])
        for row in snapshot["records"]:
            if row.get("record_type") != "curve_node" or row.get("curve_role") not in {"discount", "projection"}:
                continue
            key = (metadata["source_id"], row.get("currency"), row.get("index"), row.get("curve_id"))
            if key not in latest or metadata["fetched_at"] > latest[key]["fetched_at"]:
                latest[key] = metadata
    checked_raw = {}
    found = set()
    verified_discounts = {}
    for metadata in {item["id"]: item for item in latest.values()}.values():
        snapshot = store.dataset(metadata["id"])
        groups = sorted({(row.get("currency"), row.get("index"), row.get("curve_date"), row.get("curve_id"))
                         for row in snapshot["records"] if row.get("record_type") == "curve_node" and row.get("curve_role") == "discount"})
        for currency, index, curve_date, curve_id in groups:
            if currency not in EXPECTED_INDICES:
                continue
            entry = {"currency": currency, "index": index, "curve_date": curve_date, "curve_id": curve_id,
                     "source": {key: metadata[key] for key in ("id", "source_id", "records_hash", "raw_hash", "fetched_at")}}
            try:
                raw = store.read_blob(metadata["raw_hash"])
                curve = reference_curve(snapshot["records"], currency, index, curve_date, curve_id)
                if any(instant(row["available_at"]) > instant(metadata["fetched_at"]) for row in curve["records"]):
                    raise ValueError("Source node has knowledge time later than its receipt")
                if metadata["source_id"] == "eurex_curves":
                    sha = raw.get("uncompressed_sha256")
                    if sha not in checked_raw:
                        binary = original_eurex_bytes(raw)
                        text = binary.decode("utf-8-sig")
                        actual_nodes = {}
                        for row in csv.DictReader(io.StringIO(text)):
                            if row["Curve ID"] in EUREX_IDENTITIES and row["Value Type"] == "S":
                                actual_nodes[(row["Curve ID"], row["Value DateTime"][:10], row["Maturity Date"][:10])] = float(row["Value"])
                        checked_raw[sha] = actual_nodes
                        report["raw_references"].append({"kind": "Eurex original source S/Z conversion", "sha256": sha,
                            "byte_count": len(binary), "curves": eurex_raw_reference(text)})
                    actual_nodes = checked_raw[sha]
                    for row in curve["records"]:
                        expected = actual_nodes[(curve_id, curve_date, row["node_date"])]
                        if row["discount_factor"] != expected:
                            raise ValueError("Normalized factor differs from original published S factor")
                    check(currency, "all normalized source factors match original received CSV", len(curve["records"]),
                          sum(key[0] == curve_id and key[1] == curve_date for key in actual_nodes))
                if metadata["source_id"] == "boe_ois_curve":
                    binary = base64.b64decode(raw["payload"], validate=True)
                    if raw.get("format") != "zip+base64" or hashlib.sha256(binary).hexdigest() != raw["uncompressed_sha256"]:
                        raise ValueError("Original BoE ZIP identity failed")
                    report["raw_references"].append(boe_raw_reference(binary, curve["records"]))
                if metadata["source_id"] == "atlantis_cad_ois":
                    reference = atlantis_raw_reference(raw, snapshot["records"], metadata)
                    report["raw_references"].append(reference)
                    check(currency, "all normalized Atlantis factors match original received JSON", reference["max_df_copy_error"], 0.)
                    entry.update(quality_scope=reference["quality_scope"], numerical_check_scope=reference["validation_scope"])
                case = native_reference_case(curve, index)
                check(currency, "fixed coupon PV versus independent source-DF sum", -case["result"]["leg_pvs"][0], case["fixed_pv"], 2e-7)
                check(currency, "overnight coupon PV versus independent source-DF ratios", case["result"]["leg_pvs"][1], case["floating_pv"], 2e-7)
                check(currency, "swap PV versus independent source-DF cashflows", case["result"]["pv"], case["expected_pv"], 3e-7)
                for comparison in case["interpolation_comparisons"]:
                    check(currency, "actual source-node interpolation versus QuantLib", comparison["direct_df"], comparison["quantlib_df"], 5e-14)
                loaded = published_native_reference(curve, index)
                for field in ("roll_anchor_df_error", "rolled_node_time_error", "rolled_node_df_error", "query_df_error", "continuous_zero_conversion_error"):
                    check(currency, "full published grid "+field, loaded[field], 0., 5e-14)
                check(currency, "native published source node count retained", loaded["source_node_count"], len(curve["times"]))
                check(currency, "native published overnight projection alias exact", int(loaded["projection_alias_exact"]), 1)
                frozen = bound_source_reference(service, snapshot, curve, currency)
                for field in ("all_reproduced", "parent_source_identity_exact", "child_source_identity_exact", "child_parent_receipt_exact"):
                    check(currency, "immutable source parent "+field, int(frozen[field]), 1)
                check(currency, "bound source query versus independent rolled curve", frozen["bound_query_df_error"], 0., 5e-14)
                check(currency, "bound dated child versus independent source-factor PV", frozen["bound_child_pv_error"], 0., 3e-7)
                for label, rejected in frozen["rejections"].items():
                    check(currency, label, int(rejected), 1)
                report["experiments"].append({"currency": currency, **frozen})
                entry.update(status="passed", node_count=len(curve["times"]), first_node_time=curve["times"][0],
                             last_node_time=curve["times"][-1], quantlib_version=case["quantlib_version"],
                             native_probe_node_count=case["native_node_count"],
                             native_node_policy="exact source neighbors at every explicit cashflow query; no approximation at probe times",
                             native_full_grid_checks=loaded,
                             native_pv=case["result"]["pv"], reference_pv=case["expected_pv"])
                found.add(currency)
                if metadata["source_id"] == "eurex_curves":
                    verified_discounts[(currency, curve_date)] = (snapshot, curve)
            except (ValueError, RuntimeError, KeyError, TypeError, ArithmeticError, ImportError, StopIteration, ET.ParseError, zipfile.BadZipFile) as exc:
                entry.update(status="failed", error={"type": type(exc).__name__, "message": str(exc)})
            report["curves"].append(entry)
    verified_projections = {}
    for metadata in {item["id"]: item for item in latest.values()}.values():
        snapshot = store.dataset(metadata["id"])
        rows = snapshot["records"]
        if not rows or rows[0].get("record_type") != "curve_node" or rows[0].get("curve_role") != "projection":
            continue
        currency, index, curve_date, curve_id = (rows[0][field] for field in ("currency", "index", "curve_date", "curve_id"))
        entry = {"currency": currency, "index": index, "curve_date": curve_date, "curve_id": curve_id,
                 "source": source_identity(metadata), "curve_role": "projection_pseudo_discount"}
        try:
            curve = reference_curve(rows, currency, index, curve_date, curve_id, role="projection")
            if any(instant(row["available_at"]) > instant(metadata["fetched_at"]) for row in rows):
                raise ValueError("Projection source node was unavailable at its receipt")
            raw = store.read_blob(metadata["raw_hash"])
            if metadata["source_id"] != "eurex_curves":
                raise ValueError("Independent projection validation supports exact received Eurex EURIBOR identities")
            sha = raw["uncompressed_sha256"]
            if sha not in checked_raw:
                binary = original_eurex_bytes(raw)
                text = binary.decode("utf-8-sig")
                checked_raw[sha] = {(row["Curve ID"], row["Value DateTime"][:10], row["Maturity Date"][:10]): float(row["Value"])
                    for row in csv.DictReader(io.StringIO(text)) if row["Curve ID"] in EUREX_IDENTITIES and row["Value Type"] == "S"}
                report["raw_references"].append({"kind": "Eurex original source S/Z conversion", "sha256": sha,
                    "byte_count": len(binary), "curves": eurex_raw_reference(text)})
            actual_nodes = checked_raw[sha]
            for row in rows:
                if row["discount_factor"] != actual_nodes[(curve_id, curve_date, row["node_date"])]:
                    raise ValueError("Normalized projection factor differs from original source S factor")
            check(currency, index+" all source pseudo-discounts match original received CSV", len(rows),
                  sum(key[0] == curve_id and key[1] == curve_date for key in actual_nodes))
            loaded = published_native_reference(curve, index)
            for field in ("roll_anchor_df_error", "rolled_node_time_error", "rolled_node_df_error", "query_df_error", "continuous_zero_conversion_error"):
                check(currency, index+" full projection grid "+field, loaded[field], 0., 5e-14)
            check(currency, index+" full numerical source node count retained", loaded["source_node_count"], len(rows))
            import QuantLib as ql
            interpolation = ql.LogLinearInterpolation([0.]+curve["times"], [1.]+curve["discount_factors"])
            ql_error = max(abs(float(interpolation(t))-reference_discount(curve["times"], curve["discount_factors"], t))
                           for t in (.001, .37, 2.17))
            check(currency, index+" pseudo-discount interpolation versus QuantLib", ql_error, 0., 5e-14)
            entry.update(status="passed", node_count=len(rows), native_full_grid_checks=loaded, quantlib_version=ql.__version__,
                         numerical_check_scope="Pseudo-discount grid conversion, interpolation and rebasing only; this source is never admitted as an overnight discount curve")
            verified_projections[index] = (snapshot, curve)
        except (ValueError, RuntimeError, KeyError, ArithmeticError, ImportError) as exc:
            entry.update(status="failed", error={"type": type(exc).__name__, "message": str(exc)})
        report["projection_curves"].append(entry)
    projection_dates = sorted({snapshot["records"][0]["curve_date"] for snapshot, _ in verified_projections.values()})
    for curve_date in projection_dates:
        try:
            discount_snapshot, discount_curve = verified_discounts[("EUR", curve_date)]
            selected = {index: pair for index, pair in verified_projections.items() if pair[0]["records"][0]["curve_date"] == curve_date}
            frozen = bound_projection_reference(service, discount_snapshot, discount_curve, selected)
            for field in ("parent_reproduced", "parent_source_identities_exact"):
                check("EUR", "bound EURIBOR parent "+field, int(frozen[field]), 1)
            for child in frozen["children"]:
                index = child["index"]
                for field in ("reproduced", "child_source_identities_exact", "child_parent_receipt_exact"):
                    check("EUR", index+" bound term "+field, int(child[field]), 1)
                for field in ("max_rolled_projection_df_error", "max_rolled_projection_time_error", "max_term_effective_rate_error"):
                    check("EUR", index+" bound term "+field, child[field], 0., 5e-14)
                for field in ("max_leg_pv_error", "pv_error"):
                    check("EUR", index+" bound term "+field, child[field], 0., 3e-7)
            frozen["status"] = "passed"
            report["projection_bindings"].append(frozen)
        except (ValueError, RuntimeError, KeyError, ArithmeticError, ImportError) as exc:
            report["projection_bindings"].append({"curve_date": curve_date, "status": "failed",
                "error": {"type": type(exc).__name__, "message": str(exc)}})
            check("EUR", "dated EURIBOR source binding and independent PV", 0., 1.)
    failed = [item for item in report["checks"] if not item["passed"]]
    missing = sorted(set(EXPECTED_INDICES)-found)
    available_status = "passed" if report["curves"] and not failed and all(c["status"] == "passed" for c in report["curves"]+report["projection_curves"]+report["projection_bindings"]) else "incomplete"
    report.update(finished_at=utcnow(), status="passed" if available_status == "passed" and not missing else "incomplete",
                  available_curve_validation_status=available_status,
                  check_count=len(report["checks"]), failed_check_count=len(failed), failed_checks=failed,
                  currency_count=len(found), missing_currencies=missing, projection_curve_count=len(verified_projections),
                  projection_experiment_count=sum(1+len(item.get("children", [])) for item in report["projection_bindings"]),
                  saron_observation_count=report.get("saron_receipts", {}).get("largest_coverage", {}).get("observation_count", 0))
    report["receipt_hash"] = digest(report)
    path = Path(output) if output else store.home/"evidence"/report["id"]/"curve-market.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False)+"\n")
    summary = {key: report[key] for key in ("id", "status", "available_curve_validation_status", "check_count", "failed_check_count", "currency_count",
                                          "projection_curve_count", "projection_experiment_count", "saron_observation_count", "missing_currencies", "finished_at")}
    summary["path"] = str(path)
    store.set_setting("latest_curve_market_validation", summary)
    print(json.dumps(summary), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home")
    parser.add_argument("--eurex-csv", help="Optional separately captured original CSV for independent S/Z pairing")
    parser.add_argument("--dtcc-zip", help="Optional public cumulative report for a coverage audit, never an inferred full curve")
    parser.add_argument("--output")
    args = parser.parse_args()
    raise SystemExit(int(validate(args.home, eurex_csv=args.eurex_csv, dtcc_zip=args.dtcc_zip, output=args.output)["status"] != "passed"))
