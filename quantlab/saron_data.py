"""SNB's full-precision daily SARON closing-rate history.

The exact ``zirepo / D0(H0)`` series is separate from SNB's rounded monetary
policy display and from backward-looking SARON compound rates. A received
historical snapshot is never represented as an original publication vintage.
"""
from __future__ import annotations

import csv
from copy import deepcopy
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import os
from pathlib import Path
import re

from .resources import bundle_root
from .connectors import ConnectorError, _request
from .international_rates_data import _dataset, _instant, _range, _raw_text
from .store import utcnow
from . import windows_http

SOURCE_IDS = FIXING_SOURCE_IDS = frozenset({"snb_saron"})
CSV_URL = "https://data.snb.ch/api/cube/zirepo/data/csv/en"
METADATA_URL = "https://data.snb.ch/api/cube/zirepo/dimensions/en"
PROVIDER_PAGE = "https://data.snb.ch/en/topics/ziredev/cube/zirepo"
METHODOLOGY_URL = "https://www.six-group.com/dam/download/market-data/indices/swiss-reference-rates/six-methodology-swiss-reference-rates-rules-en.pdf"
CORRECTION_NOTICE_URL = "https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf"
OFFICIAL_HISTORY_START = date(1999, 6, 30)
_SOURCE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
_MANIFEST_BYTES = (bundle_root() / "data" / "saron_sources.json").read_bytes()
_MANIFEST_HASH = hashlib.sha256(_MANIFEST_BYTES).hexdigest()
_PERCENT = re.compile(r"[+-]?\d+(?:\.\d{1,6})?\Z")
# These are dates explicitly listed in the administrator's 2019 correction
# notice. They are diagnostics only: values are never filled or synthesized.
KNOWN_CORRECTION_DATES = (
    "1999-07-06", "1999-07-08", "1999-07-09", "1999-07-16",
    "1999-07-22", "1999-07-30", "1999-09-09", "1999-09-14",
    "1999-09-22", "1999-12-31", "2000-01-03", "2001-12-31",
    "2011-09-27", "2012-10-31",
)


def _schema_proof(manifest):
    """Verify retained official identity/unit documents, not a third-party label."""
    decoded = {}
    for key in ("dimensions_proof", "series_metadata_proof"):
        proof = manifest[key]
        if hashlib.sha256(proof["body_utf8"].encode("utf-8")).hexdigest() != proof["sha256"]:
            raise ValueError("SARON official metadata proof hash does not match")
        decoded[key] = json.loads(proof["body_utf8"])
    dimensions = decoded["dimensions_proof"]
    if dimensions.get("cubeId") != "zirepo" or len(dimensions.get("dimensions", [])) != 1:
        raise ValueError("SARON metadata must identify zirepo's one dimension")
    dimension = dimensions["dimensions"][0]
    matches = [item for item in dimension.get("dimensionItems", []) if item.get("id") == "H0"]
    if dimension.get("id") != "D0" or len(matches) != 1 or matches[0].get("name") != "Overnight (SARON), close of trading":
        raise ValueError("SARON metadata must identify exact H0 closing observations")
    series = decoded["series_metadata_proof"].get("timeseries", [])
    if len(series) != 1 or series[0].get("header") != [{"dim": "Overview", "dimItem": "Overnight (SARON), close of trading"}]:
        raise ValueError("SARON unit document must identify the exact closing series")
    metadata = series[0].get("metadata")
    if metadata != {"key": "EPB@SNB.zirepo{H0}", "frequency": "P1D_L", "scale": "", "unit": "In percent"}:
        raise ValueError("SARON metadata must identify unscaled daily percentage observations")
    return {"dimensions": {key: manifest["dimensions_proof"][key] for key in ("url", "received_at", "sha256")},
        "series_metadata": {key: manifest["series_metadata_proof"][key] for key in ("url", "received_at", "sha256")},
        "series_name": matches[0]["name"], "metadata": metadata}


_OFFICIAL_SCHEMA_PROOF = _schema_proof(json.loads(_MANIFEST_BYTES))


def _parse_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("SNB daily date must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid SNB daily date") from None


def normalize_snb(raw, *, fetched_at, request):
    """Normalize only the exact six-decimal-percent SARON close series.

    CSV numbers omit trailing zeros, so a legitimately short representation is
    accepted without rounding. More than six decimal places, exponents and
    non-finite values are rejected. Other cube members are never substituted.
    """
    text = _raw_text(raw)
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=";", strict=True))
    except csv.Error:
        raise ValueError("Malformed SNB zirepo CSV") from None
    if len(rows) > 200000:
        raise ValueError("SNB response contains too many rows")
    if len(rows) < 5 or rows[0] != ["CubeId", "zirepo"]:
        raise ValueError("SNB response must be the exact zirepo cube")
    if len(rows[1]) != 2 or rows[1][0] != "PublishingDate":
        raise ValueError("SNB response lacks its publishing metadata")
    try:
        publishing = datetime.strptime(rows[1][1], "%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("Unexpected SNB PublishingDate format") from None
    if rows[2] or rows[3] != ["Date", "D0", "Value"]:
        raise ValueError("SNB zirepo must have exact Date/D0/Value columns")
    receipt = _instant(fetched_at)
    observations = []
    seen = set()
    excluded_prehistory = 0
    for row in rows[4:]:
        if not row:
            continue
        if len(row) != 3:
            raise ValueError("Unaligned SNB zirepo observation")
        day = _parse_day(row[0])
        if row[1] not in {"H0", "H1", "H2", "H3", "H4", "H5", "H6", "H7", "H8"}:
            raise ValueError("Unknown SNB zirepo series member")
        if row[1] != "H0":
            continue
        if row[0] in seen:
            raise ValueError("Repeated SNB SARON daily date")
        seen.add(row[0])
        if not row[2]:
            continue
        if not _PERCENT.fullmatch(row[2]):
            raise ValueError("SARON percentage must be finite with at most six decimal places")
        try:
            percentage = Decimal(row[2])
        except InvalidOperation:
            raise ValueError("Invalid SARON percentage") from None
        if abs(percentage) > 1000:
            raise ValueError("SARON percentage outside supported range")
        if day < OFFICIAL_HISTORY_START:
            excluded_prehistory += 1
            continue
        if day.weekday() >= 5:
            raise ValueError("SARON closing observations must be business-day observations")
        # 18:00 Zurich cannot occur before 16:00 UTC in either seasonal offset.
        # This is a conservative impossibility guard, not a publication claim.
        if receipt < datetime.combine(day, time(16), timezone.utc):
            raise ValueError("SARON close is after the receipt's earliest possible market close")
        observations.append({"date": row[0], "value": float(percentage / Decimal(100)),
            "provider_fields": {"provider_date": row[0], "provider_value_percent": row[2],
                "cube": "zirepo", "dimension": "D0", "member": "H0"}})
    present = {row["date"] for row in observations}
    if not present:
        raise ConnectorError("SNB zirepo response contains no eligible SARON H0 closing observations")
    missing_corrections = [day for day in KNOWN_CORRECTION_DATES if day not in present]
    result = _dataset("snb_saron", raw, observations, fetched_at=fetched_at, request=request,
        metadata={
            "original_publisher": "SIX Index Ltd", "redistributor": "Swiss National Bank",
            "provider_series": "zirepo/D0(H0)", "benchmark_isin": "CH0049613687",
            "benchmark_fixing": "SARON final 18:00 Europe/Zurich closing fixing (SRFXON3)",
            "source_metadata_reference": METADATA_URL, "source_page": PROVIDER_PAGE,
            "official_schema_proof": deepcopy(_OFFICIAL_SCHEMA_PROOF),
            "methodology_reference": METHODOLOGY_URL,
            "source_precision": "up to six decimal places in percentage units; no rounding performed",
            "snapshot_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "provider_publishing_date": publishing.strftime("%Y-%m-%d %H:%M"),
            "provider_publishing_date_basis": "Provider metadata without a timezone; not used as record availability",
            "official_history_start": OFFICIAL_HISTORY_START.isoformat(),
            "excluded_preofficial_observations": excluded_prehistory,
            "coverage": {"first_observation": min(present), "last_observation": max(present),
                "observation_count": len(observations), "complete_history_asserted": False,
                "missing_administrator_2019_correction_dates": missing_corrections,
                "correction_notice_reference": CORRECTION_NOTICE_URL},
            "adapter_sha256": _SOURCE_HASH,
        },
        warnings=[
            "Source: SIX Index Ltd, republished by the Swiss National Bank, exact zirepo H0 SARON close; percentage values are divided by 100.",
            "This secondary historical snapshot may lag SIX and omit corrected observations. Inspect its final date and coverage; no missing rates are filled.",
            "SIX usage and licensing conditions continue to apply. Public historical access does not establish an entitlement for every commercial or derived-data use.",
        ])
    result["provenance"]["module_hashes"]["saron_data.py"] = _SOURCE_HASH
    result["provenance"]["module_hashes"]["windows_http.py"] = windows_http._SOURCE_HASH
    result["provenance"]["module_hashes"]["saron_sources.json"] = _MANIFEST_HASH
    for row in result["records"]:
        row.update(source_role="official_secondary", original_publisher="SIX Index Ltd",
            provider_series="zirepo/D0(H0)", benchmark_isin="CH0049613687",
            verification_basis="Official SNB HTTPS exact zirepo/H0 SARON closing-series schema and pinned metadata; original SIX publication vintage not established")
    return result


def fetch(source_id, params=None):
    if source_id not in SOURCE_IDS:
        raise ValueError("Unknown SARON data source")
    start, end = _range(params)
    if start < OFFICIAL_HISTORY_START:
        raise ValueError("Published SARON benchmark history starts on 1999-06-30")
    request = {"url": CSV_URL, "method": "GET", "requested_start": start.isoformat(),
        "requested_end": end.isoformat(), "series_selector": "D0(H0)"}
    if os.name == "nt":
        response_bytes = windows_http.get_public_bytes(CSV_URL, max_bytes=8*1024*1024, timeout=30)
        raw = response_bytes.decode("utf-8-sig")
        transport = "Windows native HTTPS with default OS certificate verification, redirects disabled"
    else:
        raw = _request(CSV_URL, headers={"Accept": "text/csv"}, text=True)
        response_bytes = raw.encode("utf-8")
        transport = "Python public HTTPS with default certificate verification, redirects disabled"
    result = normalize_snb(raw, fetched_at=utcnow(), request=request)
    result["provenance"]["transport"] = transport
    result["provenance"]["response_bytes_sha256"] = hashlib.sha256(response_bytes).hexdigest()
    result["records"] = [row for row in result["records"] if start.isoformat() <= row["fixing_date"] <= end.isoformat()]
    if not result["records"]:
        last = result["provenance"]["coverage"]["last_observation"]
        raise ConnectorError("SNB SARON snapshot has no observations in the requested range; its final available date is " + last)
    result["provenance"]["requested_range"] = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    return result
