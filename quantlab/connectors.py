"""Bounded data adapters with declared public/API/import access and no embedded keys.

This module owns transport/normalization, not storage or entitlement decisions.
An observation date is NEVER silently treated as its publication date.
"""
from __future__ import annotations

import base64
import csv
import http.client
import io
import ipaddress
import json
import math
import re
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, parse, request

MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 10000
from .resources import bundle_root
CATALOG_PATH = bundle_root() / "data" / "catalog.json"


class ConnectorError(ValueError):
    """User-safe transport, configuration, or provider schema error."""


def catalog():
    rows = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    by_id = {row["id"]: row for row in rows}
    for filename in ("free_market_sources.json", "free_geospatial_sources.json", "free_export_sources.json", "free_public_sources.json", "transport_sources.json", "gdelt_sources.json", "world_monitor_sources.json", "flight_sources.json", "us_transport_sources.json", "nasdaq_sources.json", "us_road_activity_sources.json", "news_sources.json", "environmental_sources.json", "crucix_sources.json", "upstream_sources.json", "public_context_sources.json", "agricultural_trade_sources.json", "satellite_sources.json", "osiris_sources.json", "document_sources.json", "public_file_sources.json", "arcgis_sources.json", "barentswatch_sources.json", "public_activity_sources.json", "crypto_market_sources.json"):
        path = CATALOG_PATH.parent / filename
        if path.is_file():
            for row in json.loads(path.read_text(encoding="utf-8")):
                by_id[row["id"]] = {**by_id.get(row["id"], {}), **row}
    shipping_overlay = CATALOG_PATH.parent / "global_shipping_sources.json"
    if shipping_overlay.is_file():
        for row in json.loads(shipping_overlay.read_text(encoding="utf-8")):
            by_id[row["id"]] = {**by_id.get(row["id"], {}), **row}
    caltrans_overlay = CATALOG_PATH.parent / "caltrans_sources.json"
    if caltrans_overlay.is_file():
        for row in json.loads(caltrans_overlay.read_text(encoding="utf-8")):
            by_id[row["id"]] = {**by_id.get(row["id"], {}), **row}
    public_world = CATALOG_PATH.parent / "world_monitor_public.json"
    if public_world.is_file() and "world_monitor" in by_id:
        by_id["world_monitor"]["public_datasets"] = json.loads(public_world.read_text(encoding="utf-8"))["datasets"]
    return list(by_id.values())


def _utc():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _id(value, pattern=r"[A-Za-z0-9_.:-]+", label="identifier"):
    value = str(value)
    if len(value) > 200 or not re.fullmatch(pattern, value):
        raise ConnectorError(f"Invalid {label}")
    return value


def _limit(params, default=100, maximum=1000, name="limit"):
    value = params.get(name, default)
    if isinstance(value, bool):
        raise ConnectorError(f"{name} must be an integer")
    try:
        n = int(value)
    except (ValueError, TypeError):
        raise ConnectorError(f"{name} must be an integer") from None
    if n < 1 or n > maximum or str(n) != str(value):
        raise ConnectorError(f"{name} must be between 1 and {maximum}")
    return n


def _date(value, label="date"):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
        raise ConnectorError(f"{label} must be YYYY-MM-DD")
    try:
        datetime.strptime(str(value), "%Y-%m-%d")
    except ValueError:
        raise ConnectorError(f"Invalid {label}") from None
    return str(value)


def _number(value):
    if value in (None, "", ".", "N/A", ".."):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def _epoch(value, milliseconds=False):
    return datetime.fromtimestamp(float(value) / (1000 if milliseconds else 1), timezone.utc).isoformat().replace("+00:00", "Z")


def _scrub(value, credentials):
    secrets = [str(v) for v in credentials.values() if v and len(str(v)) >= 3]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "[REDACTED]").replace(parse.quote(secret, safe=""), "[REDACTED]")
        return value
    if isinstance(value, list):
        return [_scrub(v, credentials) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v, credentials) for k, v in value.items()}
    return value


def _safe_public_url(url):
    """Validate custom endpoints; redirects stay disabled to prevent SSRF pivots."""
    try:
        parsed = parse.urlsplit(str(url))
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment or parsed.port not in (None, 443):
            raise ConnectorError("Custom endpoint must be a public HTTPS URL on port 443 without user information or fragments")
        if len(url) > 4096:
            raise ConnectorError("Endpoint URL is too long")
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ConnectorError("Private, loopback and reserved network destinations are prohibited")
    except (ValueError, OSError):
        raise ConnectorError("Unable to validate public endpoint address") from None
    return url


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    """Connect to validated numeric global IPs; preserve hostname for TLS/SNI.

    Resolving once and dialing only verified global numeric addresses closes
    the DNS rebinding gap while allowing failover across multi-homed public
    addresses when the first address is unreachable.
    """
    def connect(self):
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ConnectorError("Private, loopback and reserved network destinations are prohibited")
        last_error = None
        seen = set()
        for entry in addresses:
            address = entry[4][0]
            if address in seen:
                continue
            seen.add(address)
            sock = None
            try:
                sock = socket.create_connection((address, self.port), self.timeout, self.source_address)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                last_error = exc
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
        raise last_error or OSError("Unable to connect to public destination")


class _PublicHTTPSHandler(request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PublicHTTPSConnection, req, context=self._context)


def _request(url, query=None, headers=None, body=None, text=False, *, retry_429=True, allow_204=False):
    if type(retry_429) is not bool or type(allow_204) is not bool:
        raise ConnectorError("retry_429 and allow_204 must be boolean")
    if query:
        url += ("&" if "?" in url else "?") + parse.urlencode(query, doseq=True)
    h = {"User-Agent": "QuantLab2/0.1 research-client", "Accept": "application/json", "Accept-Encoding": "identity"}
    h.update(headers or {})
    payload = json.dumps(body, allow_nan=False).encode() if body is not None else None
    if payload is not None:
        h["Content-Type"] = "application/json"
    req = request.Request(url, data=payload, headers=h)
    # No proxy forwarding, redirects, or connection-time private destinations.
    opener = request.build_opener(request.ProxyHandler({}), _PublicHTTPSHandler(), _NoRedirect())
    for attempt in range(2 if retry_429 else 1):
        try:
            with opener.open(req, timeout=20) as response:
                status = getattr(response, "status", 200)
                length = response.headers.get("Content-Length")
                if length and int(length) > MAX_BYTES:
                    raise ConnectorError("Response exceeds the 8 MiB limit; narrow the query")
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ConnectorError("Response exceeds the 8 MiB limit; narrow the query")
            if allow_204 and status == 204 and not raw:
                return "" if text else None
            content = raw.decode("utf-8")
            return content if text else json.loads(content.lstrip("\ufeff"))
        except error.HTTPError as exc:
            # HTTPError owns the response stream. Release it before a retry or
            # safe wrapper exception, rather than waiting for garbage collection.
            exc.close()
            if exc.code == 429 and retry_429 and attempt == 0:
                try:
                    delay = float(exc.headers.get("Retry-After", "1"))
                except ValueError:
                    delay = 1
                if delay > 2:
                    raise ConnectorError("Provider rate limit reached; retry after its cooldown") from None
                time.sleep(max(0.25, delay))
                continue
            raise ConnectorError(f"Provider returned HTTP {exc.code}; check access, entitlement and query parameters") from None
        except (error.URLError, TimeoutError, OSError):
            raise ConnectorError("Provider could not be reached; check network access and try again") from None
        except (UnicodeError, json.JSONDecodeError):
            raise ConnectorError("Provider returned an unexpected format; no observations were accepted") from None


def _oauth2_client_credentials_token(token_url, client_id, client_secret, *, scope=None, token_auth="basic"):
    """Exchange long-term OAuth2 client credentials for a memory-only bearer token."""
    token_url = _safe_public_url(token_url)
    if parse.urlsplit(token_url).query:
        raise ConnectorError("OAuth2 token_url must not include query parameters")
    if token_auth not in ("basic", "body"):
        raise ConnectorError("OAuth2 token_auth must be basic or body")
    if not isinstance(client_id, str) or not 3 <= len(client_id) <= 1024 or any(ord(ch) < 33 or ord(ch) > 126 for ch in client_id):
        raise ConnectorError("Configure a valid OAuth2 client_id for custom_rest")
    if not isinstance(client_secret, str) or not 3 <= len(client_secret) <= 4096 or any(ord(ch) < 33 or ord(ch) > 126 for ch in client_secret):
        raise ConnectorError("Configure a valid OAuth2 client_secret for custom_rest")
    if token_auth == "basic" and ":" in client_id:
        raise ConnectorError("OAuth2 basic token_auth does not allow ':' in client_id; use token_auth='body'")
    form = {"grant_type": "client_credentials"}
    if scope is not None:
        if not isinstance(scope, str) or not 1 <= len(scope) <= 500 or any(ord(ch) < 32 or ord(ch) == 127 for ch in scope):
            raise ConnectorError("OAuth2 token_scope must be bounded printable text")
        form["scope"] = scope
    headers = {
        "User-Agent": "QuantLab2/0.1 research-client",
        "Accept": "application/json",
        "Accept-Encoding": "identity",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    derived_secrets = {}
    if token_auth == "basic":
        basic = base64.b64encode((client_id + ":" + client_secret).encode("utf-8")).decode("ascii")
        headers["Authorization"] = "Basic " + basic
        derived_secrets["derived_basic"] = basic
    else:
        form["client_id"] = client_id
        form["client_secret"] = client_secret
    payload = parse.urlencode(form).encode("ascii")
    req = request.Request(token_url, data=payload, headers=headers)
    opener = request.build_opener(request.ProxyHandler({}), _PublicHTTPSHandler(), _NoRedirect())
    try:
        with opener.open(req, timeout=20) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ConnectorError("OAuth2 token response exceeded the 64 KiB bound")
        document = json.loads(raw.decode("utf-8").lstrip("\ufeff"))
    except error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise ConnectorError(f"OAuth2 token endpoint returned HTTP {code}; check client_id, client_secret and scope") from None
    except (error.URLError, TimeoutError, OSError):
        raise ConnectorError("OAuth2 token endpoint could not be reached; check token_url and network access") from None
    except (UnicodeError, json.JSONDecodeError, ValueError):
        raise ConnectorError("OAuth2 token endpoint returned an invalid JSON response") from None
    token = document.get("access_token") if isinstance(document, dict) else None
    token_type = document.get("token_type", "bearer") if isinstance(document, dict) else None
    if (not isinstance(token, str) or not 3 <= len(token) <= 16384 or any(ord(ch) < 33 or ord(ch) > 126 for ch in token)
            or not isinstance(token_type, str) or token_type.lower() != "bearer"):
        raise ConnectorError("OAuth2 token endpoint did not return a usable bearer access_token")
    derived_secrets["derived_access_token"] = token
    return token, derived_secrets


def _build(source, p, c):
    """Return URL/query/headers/body/parser-kind. URLs use fixed hosts except custom."""
    h, q, body = {}, {}, None
    kind = source
    symbol = lambda default: _id(p.get("symbol", default), r"[A-Za-z0-9_.:^=-]+", "symbol")
    if source == "bank_of_canada":
        series = _id(p.get("series", "FXUSDCAD"))
        url = f"https://www.bankofcanada.ca/valet/observations/{series}/json"
        q = {"recent": _limit(p, 60, 1000)}
    elif source in ("fred", "alfred"):
        url = "https://api.stlouisfed.org/fred/series/observations"
        q = {"series_id": _id(p.get("series", "DGS10")), "file_type": "json", "api_key": c["api_key"], "limit": _limit(p, 100, 10000)}
        for key in ("observation_start", "observation_end", "realtime_start", "realtime_end"):
            if p.get(key): q[key] = _date(p[key], key)
        if source == "alfred" and not p.get("realtime_start"):
            raise ConnectorError("ALFRED requires realtime_start and realtime_end for an explicit historical vintage")
        if source == "alfred" and not p.get("realtime_end"):
            raise ConnectorError("ALFRED requires realtime_end")
    elif source == "world_bank":
        url = f"https://api.worldbank.org/v2/country/{_id(p.get('country', 'CAN'))}/indicator/{_id(p.get('indicator', 'NY.GDP.MKTP.CD'))}"
        q = {"format": "json", "per_page": _limit(p, 100, 1000), "page": _limit(p, 1, 10000, "page")}
    elif source == "kraken":
        url = "https://api.kraken.com/0/public/OHLC"
        interval = int(p.get("interval", 1440))
        if interval not in (1, 5, 15, 30, 60, 240, 1440, 10080, 21600): raise ConnectorError("Unsupported Kraken interval")
        q = {"pair": symbol("XBTUSD"), "interval": interval}
        if "since" in p: q["since"] = _limit(p, 1, 4102444800, "since")
    elif source == "coinbase":
        url = f"https://api.exchange.coinbase.com/products/{symbol('BTC-USD')}/candles"
        granularity = int(p.get("granularity", 86400))
        if granularity not in (60, 300, 900, 3600, 21600, 86400): raise ConnectorError("Unsupported Coinbase granularity")
        q = {"granularity": granularity}
        for key in ("start", "end"):
            if key in p: q[key] = _date(p[key], key)
    elif source == "binance":
        url = "https://api.binance.com/api/v3/klines"
        interval = str(p.get("interval", "1d"))
        if interval not in ("1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1M"): raise ConnectorError("Unsupported Binance interval")
        q = {"symbol": symbol("BTCUSDT"), "interval": interval, "limit": _limit(p, 100, 1000)}
    elif source == "defillama":
        url = f"https://api.llama.fi/v2/historicalChainTvl/{_id(p.get('chain', 'Ethereum'))}"
    elif source == "sec_edgar":
        cik = _id(p.get("cik", "0000320193"), r"[0-9]{1,10}", "CIK").zfill(10)
        h["User-Agent"] = c["user_agent"]
        if "@" not in h["User-Agent"]: raise ConnectorError("SEC User-Agent must include your organization/name and contact email")
        dataset = p.get("dataset", "submissions")
        if dataset == "submissions": url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        elif dataset == "companyfacts": url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"; kind = "sec_facts"
        else: raise ConnectorError("SEC dataset must be submissions or companyfacts")
    elif source == "alpha_vantage":
        url = "https://www.alphavantage.co/query"
        q = {"function": "TIME_SERIES_DAILY", "symbol": symbol("IBM"), "outputsize": "compact", "apikey": c["api_key"]}
    elif source == "alpaca":
        url = f"https://data.alpaca.markets/v2/stocks/{symbol('AAPL')}/bars"
        q = {"timeframe": "1Day", "feed": "iex", "limit": _limit(p, 100, 1000)}
        if p.get("start"): q["start"] = _date(p["start"])
        h = {"APCA-API-KEY-ID": c["api_key"], "APCA-API-SECRET-KEY": c["api_secret"]}
    elif source == "tiingo":
        url = f"https://api.tiingo.com/tiingo/daily/{symbol('AAPL')}/prices"
        q = {"startDate": _date(p.get("start", "2026-01-01"))}
        h["Authorization"] = "Token " + c["api_key"]
    elif source == "massive":
        start, end = _date(p.get("start", "2026-01-01")), _date(p.get("end", "2026-02-01"))
        url = f"https://api.massive.com/v2/aggs/ticker/{symbol('AAPL')}/range/1/day/{start}/{end}"
        q = {"adjusted": "true", "sort": "asc", "limit": _limit(p, 100, 1000), "apiKey": c["api_key"]}
    elif source == "twelve_data":
        url = "https://api.twelvedata.com/time_series"
        q = {"symbol": symbol("AAPL"), "interval": "1day", "outputsize": _limit(p, 100, 1000), "apikey": c["api_key"]}
    elif source == "nasdaq_data_link":
        dataset = _id(p.get("dataset", "FRED/GDP"), r"[A-Za-z0-9_]+/[A-Za-z0-9_]+", "dataset")
        url = f"https://data.nasdaq.com/api/v3/datasets/{dataset}.json"
        q = {"rows": _limit(p, 100, 1000), "api_key": c["api_key"]}
    elif source == "openfigi":
        url = "https://api.openfigi.com/v3/mapping"
        body = [{"idType": _id(p.get("id_type", "TICKER")), "idValue": symbol("AAPL")}]
        if c.get("api_key"): h["X-OPENFIGI-APIKEY"] = c["api_key"]
    elif source == "finnhub":
        url = "https://finnhub.io/api/v1/company-news"
        q = {"symbol": symbol("AAPL"), "from": _date(p.get("start", "2026-01-01")), "to": _date(p.get("end", "2026-01-07")), "token": c["api_key"]}
    elif source == "bls":
        url = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
        body = {"seriesid": [_id(p.get("series", "CUUR0000SA0"))], "startyear": str(p.get("start_year", "2025")), "endyear": str(p.get("end_year", "2026"))}
        if not all(re.fullmatch(r"\d{4}", body[k]) for k in ("startyear", "endyear")): raise ConnectorError("BLS years must have four digits")
        if c.get("api_key"): body["registrationkey"] = c["api_key"]
    elif source == "bea":
        url = "https://apps.bea.gov/api/data/"
        q = {"UserID": c["api_key"], "method": "GetData", "datasetname": "NIPA", "TableName": _id(p.get("table", "T10101")), "Frequency": "Q", "Year": str(p.get("year", "2025")), "ResultFormat": "JSON"}
    elif source == "census":
        year = _id(p.get("year", "2024"), r"\d{4}", "year")
        url = f"https://api.census.gov/data/{year}/acs/acs1"
        variable = _id(p.get("variable", "B01003_001E"))
        q = {"get": "NAME," + variable, "for": "state:*"}
        if c.get("api_key"): q["key"] = c["api_key"]
    elif source == "eia":
        dataset = _id(p.get("dataset", "petroleum/pri/spt"), r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+){0,5}", "dataset")
        url = f"https://api.eia.gov/v2/{dataset}/data/"
        q = {"api_key": c["api_key"], "frequency": "daily", "data[0]": "value", "length": _limit(p, 100, 1000), "sort[0][column]": "period", "sort[0][direction]": "desc"}
    elif source == "usda_nass":
        url = "https://quickstats.nass.usda.gov/api/api_GET/"
        q = {"key": c["api_key"], "format": "JSON", "commodity_desc": str(p.get("commodity", "CORN")), "year": _id(p.get("year", "2025"), r"\d{4}")}
        q["agg_level_desc"] = "NATIONAL"
    elif source == "cftc":
        url = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
        q = {"$limit": _limit(p, 100, 1000), "$order": "report_date_as_yyyy_mm_dd DESC"}
        if c.get("api_key"): h["X-App-Token"] = c["api_key"]
    elif source == "ecb":
        series = _id(p.get("series", "D.USD.EUR.SP00.A"))
        url = f"https://data-api.ecb.europa.eu/service/data/EXR/{series}"
        q = {"format": "csvdata", "lastNObservations": _limit(p, 100, 1000)}
        h["Accept"] = "text/csv"
    elif source == "gdelt":
        url = "https://api.gdeltproject.org/api/v2/doc/doc"
        q = {"query": str(p.get("query", "inflation"))[:500], "mode": "artlist", "format": "json", "maxrecords": _limit(p, 50, 250), "timespan": "1d"}
    elif source == "github":
        repository = _id(p.get("repository", "microsoft/vscode"), r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
        url = f"https://api.github.com/repos/{repository}/releases"
        q = {"per_page": _limit(p, 30, 100)}
        h["Accept"] = "application/vnd.github+json"
        if c.get("api_key"): h["Authorization"] = "Bearer " + c["api_key"]
    elif source == "npm":
        package = _id(p.get("package", "react"), r"(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+")
        url = "https://api.npmjs.org/downloads/point/last-month/" + parse.quote(package, safe="")
    elif source == "clinicaltrials":
        url = "https://clinicaltrials.gov/api/v2/studies"
        q = {"query.term": str(p.get("query", "diabetes"))[:500], "pageSize": _limit(p, 50, 100), "format": "json"}
        if p.get("page_token"): q["pageToken"] = str(p["page_token"])[:2000]
    elif source == "openfda":
        url = "https://api.fda.gov/drug/enforcement.json"
        q = {"limit": _limit(p, 100, 1000)}
        if c.get("api_key"): q["api_key"] = c["api_key"]
        if p.get("search"): q["search"] = str(p["search"])[:500]
    elif source == "federal_register":
        url = "https://www.federalregister.gov/api/v1/documents.json"
        q = {"conditions[term]": str(p.get("query", "energy"))[:500], "per_page": _limit(p, 50, 1000), "order": "newest"}
    elif source == "usaspending":
        url = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
        body = {"filters": {"award_type_codes": ["A", "B", "C", "D"], "keywords": [str(p.get("query", "semiconductor"))[:200]]}, "fields": ["Award ID", "Recipient Name", "Award Amount", "Start Date", "End Date", "Awarding Agency"], "page": _limit(p, 1, 10000, "page"), "limit": _limit(p, 50, 100), "sort": "Award Amount", "order": "desc"}
    elif source == "noaa":
        url = "https://www.ncei.noaa.gov/cdo-web/api/v2/data"
        q = {"datasetid": "GHCND", "stationid": _id(p.get("station", "GHCND:USW00094728")), "startdate": _date(p.get("start", "2026-01-01")), "enddate": _date(p.get("end", "2026-01-07")), "limit": _limit(p, 100, 1000), "units": "metric"}
        h["token"] = c["api_key"]
    elif source == "tfl":
        url = "https://api.tfl.gov.uk/Road/all/Disruption"
        if c.get("api_key"): q["app_key"] = c["api_key"]
    elif source == "bluesky":
        url = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"
        q = {"q": str(p.get("query", "inflation"))[:300], "limit": _limit(p, 50, 100)}
    elif source == "ontario_511":
        url = "https://511on.ca/api/v2/get/event"
        q = {"key": c["api_key"], "format": "json"}
    elif source == "custom_rest":
        url = _safe_public_url(p.get("endpoint", ""))
        if parse.urlsplit(url).query: raise ConnectorError("Put query arguments in params.query, not in the endpoint URL")
        q = p.get("query", {})
        if not isinstance(q, dict) or len(q) > 30: raise ConnectorError("Custom query must be an object with at most 30 fields")
        q = dict(q)
        auth = p.get("auth", "bearer")
        if auth not in ("none", "bearer", "header", "query", "oauth2_client_credentials"): raise ConnectorError("Unknown custom authentication mode")
        if auth == "oauth2_client_credentials":
            if not p.get("token_url"):
                raise ConnectorError("OAuth2 client_credentials requires params.token_url")
            token, derived = _oauth2_client_credentials_token(
                p["token_url"],
                c.get("client_id", ""),
                c.get("client_secret", ""),
                scope=p.get("token_scope"),
                token_auth=p.get("token_auth", "basic"),
            )
            c.update(derived)
            h["Authorization"] = "Bearer " + token
        elif auth != "none" and not c.get("api_key"):
            raise ConnectorError("Custom API key is required for this authentication mode")
        elif auth == "bearer":
            h["Authorization"] = "Bearer " + c["api_key"]
        elif auth in ("header", "query"):
            auth_name = _id(p.get("auth_name", "X-API-Key"), r"[A-Za-z][A-Za-z0-9_-]{0,70}", "authentication field")
            if auth == "header":
                if auth_name.lower() in ("host", "content-length", "connection", "proxy-authorization"): raise ConnectorError("Reserved authentication header")
                h[auth_name] = c["api_key"]
            else: q[auth_name] = c["api_key"]
    else:
        raise ConnectorError("This catalog entry has no automated adapter; use its documented manual import or connection workflow")
    return url, q, h, body, kind


def _normalize(kind, raw, p):
    warnings = []
    if kind == "bank_of_canada":
        series = p.get("series", "FXUSDCAD")
        rows = [{"event_time": r["d"], "series": series, "value": _number(r.get(series, {}).get("v"))} for r in raw["observations"]]
    elif kind in ("fred", "alfred"):
        if "error_message" in raw: raise ConnectorError("FRED rejected the query or key")
        rows = [{"event_time": r["date"], "series": p.get("series", "DGS10"), "value": _number(r["value"]), "vintage_start": r.get("realtime_start"), "vintage_end": r.get("realtime_end")} for r in raw["observations"]]
        warnings.append("Vintage dates have day precision; available_at is not inferred from the observation period or midnight of a vintage date.")
    elif kind == "world_bank":
        rows = [{"event_time": r["date"], "country": r["country"]["value"], "indicator": r["indicator"]["id"], "value": _number(r.get("value"))} for r in (raw[1] or [])]
        if raw[0].get("pages", 1) > raw[0].get("page", 1): warnings.append("More World Bank pages exist; use page to retrieve them.")
    elif kind == "kraken":
        if raw.get("error"): raise ConnectorError("Kraken rejected the pair or request")
        values = next((v for k, v in raw["result"].items() if k != "last"), [])
        # The last Kraken candle is the currently forming candle and is excluded.
        rows = [{"event_time": _epoch(r[0]), "open": float(r[1]), "high": float(r[2]), "low": float(r[3]), "close": float(r[4]), "volume": float(r[6])} for r in values[:-1]]
        warnings.append("Kraken returns at most 720 recent candles. The final unfinished candle is excluded. Candles are venue-specific.")
    elif kind == "coinbase":
        rows = [{"event_time": _epoch(r[0]), "low": float(r[1]), "high": float(r[2]), "open": float(r[3]), "close": float(r[4]), "volume": float(r[5])} for r in raw]
        rows.sort(key=lambda r: r["event_time"])
        warnings.append("Coinbase returns at most 300 candles; publication times are not provided.")
    elif kind == "binance":
        now_ms = time.time() * 1000
        rows = [{"event_time": _epoch(r[0], True), "open": float(r[1]), "high": float(r[2]), "low": float(r[3]), "close": float(r[4]), "volume": float(r[5])} for r in raw if r[6] < now_ms]
        warnings.append("Venue/geographic restrictions apply. Unfinished candles are excluded.")
    elif kind == "defillama":
        rows = [{"event_time": _epoch(r["date"]), "value": _number(r["tvl"]), "chain": p.get("chain", "Ethereum")} for r in raw]
    elif kind == "sec_edgar":
        recent = raw.get("filings", {}).get("recent", {})
        rows = [{"event_time": date, "available_at": recent.get("acceptanceDateTime", [None] * len(recent["filingDate"]))[i], "filing_date": date, "accession": recent["accessionNumber"][i], "form": recent["form"][i], "primary_document": recent.get("primaryDocument", [None] * len(recent["filingDate"]))[i], "issuer": raw.get("name"), "current_issuer_name": raw.get("name"), "issuer_name_basis":"current_submissions_metadata_not_historical_name"} for i, date in enumerate(recent.get("filingDate", []))]
        warnings.append("Recent submissions only; older filing-history shards require separate retrieval. Filing date differs from acceptance/publication time.")
        warnings.append("Issuer names and top-level ticker/exchange metadata describe the current submissions response, not historical security aliases. CIK identifies an issuer rather than a permanent security/share class.")
    elif kind == "sec_facts":
        rows = []
        taxonomy = p.get("taxonomy", "us-gaap")
        concept = _id(p.get("concept", "Revenues"))
        facts = raw.get("facts", {}).get(taxonomy, {}).get(concept, {}).get("units", {})
        for unit, values in facts.items():
            for r in values: rows.append({**r, "event_time": r.get("end"), "concept": concept, "unit": unit, "value": _number(r.get("val"))})
        warnings.append("Company facts preserve amendments and periods. filed has day precision and is not an intraday availability timestamp.")
    elif kind == "alpha_vantage":
        if "Time Series (Daily)" not in raw: raise ConnectorError("Alpha Vantage returned a quota, entitlement, key, or symbol error")
        rows = [{"event_time": d, "open": float(r["1. open"]), "high": float(r["2. high"]), "low": float(r["3. low"]), "close": float(r["4. close"]), "volume": float(r["5. volume"])} for d, r in sorted(raw["Time Series (Daily)"].items())]
        warnings.append("Daily endpoint is unadjusted; do not treat it as a total-return series.")
    elif kind == "alpaca":
        rows = [{"event_time": r["t"], "open": r["o"], "high": r["h"], "low": r["l"], "close": r["c"], "volume": r["v"]} for r in (raw.get("bars") or [])]
        warnings.append("IEX-only equity feed. Not a consolidated SIP market view.")
        if raw.get("next_page_token"): warnings.append("Additional Alpaca pages exist; this adapter returns the requested bounded page.")
    elif kind == "tiingo":
        rows = [{**r, "event_time": r.get("date"), "close": _number(r.get("close")), "adjusted_close": _number(r.get("adjClose"))} for r in raw]
    elif kind == "massive":
        if raw.get("status") == "ERROR": raise ConnectorError("Massive rejected the query or entitlement")
        rows = [{"event_time": _epoch(r["t"], True), "open": r["o"], "high": r["h"], "low": r["l"], "close": r["c"], "volume": r.get("v")} for r in raw.get("results", [])]
    elif kind == "twelve_data":
        if raw.get("status") == "error": raise ConnectorError("Twelve Data rejected the query, quota or key")
        rows = [{"event_time": r["datetime"], **{k: _number(r.get(k)) for k in ("open", "high", "low", "close", "volume")}} for r in reversed(raw["values"])]
    elif kind == "nasdaq_data_link":
        data = raw["dataset"]
        rows = [dict(zip(data["column_names"], r), event_time=r[0]) for r in data.get("data", [])]
    elif kind == "openfigi":
        rows = [r for result in raw for r in result.get("data", [])]
        warnings.append("Mappings are current lookup results, not historical security-master coverage.")
    elif kind == "finnhub":
        rows = [{**r, "event_time": _epoch(r["datetime"]), "available_at": _epoch(r["datetime"])} for r in raw]
    elif kind == "bls":
        if raw.get("status") != "REQUEST_SUCCEEDED": raise ConnectorError("BLS rejected the query or registration key")
        rows = [{**r, "event_time": r["year"] + "-" + r["period"], "value": _number(r.get("value")), "series": series["seriesID"]} for series in raw["Results"]["series"] for r in series["data"]]
    elif kind == "bea":
        results = raw["BEAAPI"]["Results"]
        if "Error" in results: raise ConnectorError("BEA rejected the query or key")
        rows = [{**r, "event_time": r.get("TimePeriod"), "value": _number(str(r.get("DataValue", "")).replace(",", ""))} for r in results.get("Data", [])]
    elif kind == "census":
        rows = [dict(zip(raw[0], r)) for r in raw[1:]]
        for r in rows: r["event_time"] = str(p.get("year", "2024"))
    elif kind == "eia":
        rows = [{**r, "event_time": r.get("period"), "value": _number(r.get("value"))} for r in raw["response"]["data"]]
    elif kind == "usda_nass":
        rows = [{**r, "event_time": r.get("year"), "value": _number(str(r.get("Value", "")).replace(",", ""))} for r in raw["data"]]
    elif kind == "cftc":
        rows = [{**r, "event_time": r.get("report_date_as_yyyy_mm_dd")} for r in raw]
        warnings.append("COT report date is the positioning date, not its delayed public release time.")
    elif kind == "ecb":
        rows = [{**r, "event_time": r.get("TIME_PERIOD"), "value": _number(r.get("OBS_VALUE"))} for r in csv.DictReader(io.StringIO(raw))]
    elif kind == "gdelt":
        rows = [{**r, "event_time": r.get("seendate")} for r in raw.get("articles", [])]
        warnings.append("seendate is GDELT discovery time; not a verified original publication timestamp. Article links only; no full-text redistribution.")
    elif kind == "github":
        rows = [{"id": r["id"], "tag": r["tag_name"], "name": r.get("name"), "url": r["html_url"], "event_time": r.get("published_at"), "available_at": r.get("published_at"), "prerelease": r.get("prerelease")} for r in raw]
    elif kind == "npm":
        rows = [{**raw, "event_time": raw.get("end"), "value": raw.get("downloads")}]
    elif kind == "clinicaltrials":
        rows = []
        for r in raw.get("studies", []):
            protocol = r.get("protocolSection", {})
            ident, status = protocol.get("identificationModule", {}), protocol.get("statusModule", {})
            rows.append({"id": ident.get("nctId"), "title": ident.get("briefTitle"), "status": status.get("overallStatus"), "event_time": status.get("lastUpdatePostDateStruct", {}).get("date"), "study": r})
        if raw.get("nextPageToken"): warnings.append("More studies exist; use page_token from raw.nextPageToken.")
    elif kind == "openfda":
        rows = [{**r, "event_time": r.get("report_date")} for r in raw.get("results", [])]
    elif kind == "federal_register":
        rows = [{**r, "event_time": r.get("publication_date")} for r in raw.get("results", [])]
    elif kind == "usaspending":
        rows = [{**r, "event_time": r.get("Start Date")} for r in raw.get("results", [])]
        warnings.append("Award start/action dates do not establish when records first became publicly available.")
    elif kind == "noaa":
        rows = [{**r, "event_time": r.get("date")} for r in raw.get("results", [])]
    elif kind == "tfl":
        rows = [{**r, "event_time": r.get("lastModifiedTime")} for r in raw]
    elif kind == "bluesky":
        rows = [{"uri": r.get("uri"), "cid": r.get("cid"), "event_time": r.get("record", {}).get("createdAt"), "indexed_at": r.get("indexedAt"), "text": r.get("record", {}).get("text"), "author": r.get("author", {}).get("handle")} for r in raw.get("posts", [])]
    elif kind == "ontario_511":
        rows = [{**r, "event_time": r.get("LastUpdated")} for r in raw]
    elif kind == "custom_rest":
        node = raw
        path = p.get("records_path", "")
        if not isinstance(path, str) or len(path) > 200: raise ConnectorError("records_path must be a dotted field path")
        for component in filter(None, path.split(".")):
            if not isinstance(node, dict) or component not in node: raise ConnectorError("Custom records_path not found in provider response")
            node = node[component]
        if isinstance(node, dict): node = [node]
        if not isinstance(node, list): raise ConnectorError("Custom response must select an object or list using records_path")
        rows = [r if isinstance(r, dict) else {"value": r} for r in node]
        warnings.append("Custom payload is untyped; map event_time/available_at explicitly before point-in-time research.")
    else:
        raise ConnectorError("No normalizer for this source")
    return rows, warnings


def fetch(source_id: str, params: dict | None = None, credentials: dict | None = None):
    params, credentials = params or {}, credentials or {}
    if not isinstance(params, dict) or not isinstance(credentials, dict): raise ConnectorError("Parameters and credentials must be objects")
    if any(not isinstance(v, str) or len(v) > 4096 for v in credentials.values()): raise ConnectorError("Credential fields must be strings of at most 4096 characters")
    if len(json.dumps(params, allow_nan=False)) > MAX_BYTES: raise ConnectorError("Query parameters exceed the 8 MiB limit")
    source = next((s for s in catalog() if s["id"] == source_id), None)
    if not source: raise ConnectorError("Unknown source")
    if source["status"] not in ("implemented", "configurable"): raise ConnectorError("This source requires manual import or access review; see the catalog instructions")
    for field in source["credential_fields"]:
        if field["required"] and not credentials.get(field["name"]): raise ConnectorError(f"Set up {source['name']}: {field['label']} is required")
        if field["secret"] and credentials.get(field["name"]) and len(credentials[field["name"]]) < 3:
            raise ConnectorError(f"{field['label']} must contain at least 3 characters")
    if any("\r" in str(v) or "\n" in str(v) for v in credentials.values()): raise ConnectorError("Credentials cannot contain line breaks")
    if source_id == "gdelt" and params.get("mode") == "bulk_events":
        from .gdelt_data import fetch as fetch_gdelt
        return fetch_gdelt(source_id, params, credentials)
    if (source_id == "openfda" and "mode" in params) or (source_id == "github" and params.get("mode") not in (None, "releases")):
        from .public_activity_data import fetch as fetch_public_activity
        return fetch_public_activity(source_id, params, credentials)
    if (source_id in {"binance", "kraken", "coinbase"} and params.get("mode") in {"trades", "quote", "order_book"}) or (source_id == "defillama" and params.get("mode") in {"stablecoins", "fees", "yield_history"}):
        from .crypto_market_data import fetch as fetch_crypto_market
        return fetch_crypto_market(source_id, params, credentials)
    if source_id in {"binance", "kraken", "coinbase"} and params.get("mode") not in (None, "candles", "ohlc"):
        raise ConnectorError("Choose candles, trades, quote or order_book for this exchange")
    if source_id == "defillama" and params.get("mode") not in (None, "tvl"):
        raise ConnectorError("Choose tvl, stablecoins, fees or yield_history for DeFiLlama")
    if source_id in {"news_rss", "guardian"}:
        from .news_data import fetch as fetch_news
        return fetch_news(source_id, params, credentials)
    if source_id == "public_file":
        from .public_files import fetch as fetch_public_file
        return fetch_public_file(source_id, params, credentials)
    if source_id == "public_arcgis":
        from .arcgis_data import fetch as fetch_arcgis
        return fetch_arcgis(source_id, params, credentials)
    if source_id == "barentswatch_ais":
        from .barentswatch_data import fetch as fetch_barentswatch
        return fetch_barentswatch(source_id, params, credentials)
    if source_id == "caltrans" and params.get("mode") in ("lane_closures", "travel_times"):
        from .caltrans_data import fetch as fetch_caltrans
        return fetch_caltrans(source_id, params, credentials)
    if source_id in {"imf_portwatch", "global_fishing_watch"} and params.get("mode") is not None:
        from .global_shipping_data import GFW_MODES, PORTWATCH_MODES, fetch as fetch_shipping
        modes = PORTWATCH_MODES if source_id == "imf_portwatch" else GFW_MODES
        if not isinstance(params["mode"], str) or params["mode"] not in modes:
            raise ConnectorError("Choose a documented global shipping mode: " + ", ".join(sorted(modes)))
        return fetch_shipping(source_id, params, credentials)
    if (source_id == "sec_archive" and params.get("mode") in {"filings", "filing_text", "document"}) or (source_id == "issuer_ir" and params.get("mode") == "document"):
        from .document_data import fetch as fetch_document
        return fetch_document(source_id, params, credentials)
    if source_id == "crucix_live" and params.get("mode") == "public_dashboard":
        from .crucix_data import fetch as fetch_crucix
        return fetch_crucix(source_id, params, credentials)
    if source_id == "osiris_ai" and params.get("mode") == "public_snapshot":
        from .osiris_data import fetch as fetch_osiris
        return fetch_osiris(source_id, params, credentials)
    if source_id in {"openaq", "celestrak", "noaa_space_weather", "cisa_kev", "openstreetmap"}:
        from .upstream_data import fetch as fetch_upstream
        return fetch_upstream(source_id, params, credentials)
    if source_id in {"safecast", "gdacs", "ofac_sdn", "reliefweb"}:
        from .public_context_data import fetch as fetch_public_context
        return fetch_public_context(source_id, params, credentials)
    if source_id == "usda_fas":
        from .agricultural_trade import fetch as fetch_agricultural_trade
        return fetch_agricultural_trade(source_id, params, credentials)
    if source_id == "un_comtrade":
        from .global_trade import fetch as fetch_global_trade
        return fetch_global_trade(source_id, params, credentials)
    if source_id in {"planetary_computer", "nasa_cmr"} or (source_id == "nasa_earthdata" and params.get("mode") in {"gibs_layers", "gibs_image"}):
        from .satellite_data import fetch as fetch_satellite
        return fetch_satellite(source_id, params, credentials)
    if source_id in {"usgs_earthquakes", "usgs_water", "nasa_eonet", "noaa_ndbc", "noaa_nhc", "nws_alerts", "nasa_firms", "open_meteo"}:
        from .environmental_data import fetch as fetch_environmental
        return fetch_environmental(source_id, params, credentials)
    if source_id == "world_monitor" and params.get("mode") in {"public_weather", "public_snapshot"}:
        from .world_monitor_data import fetch as fetch_world_weather
        return fetch_world_weather(source_id, params, credentials)
    if source_id == "nasdaq_data_link":
        if "mode" not in params and "dataset" not in params:
            if "table" in params:
                params = {"mode":"table", **params}
            elif not set(params)-{"limit"}:
                params = {**source["sample_params"], **params}
            else:
                raise ConnectorError("Choose an explicit Nasdaq table or legacy dataset")
        if params.get("mode") == "table":
            from .nasdaq_data import fetch as fetch_nasdaq
            return fetch_nasdaq(source_id, params, credentials)
        if "mode" in params:
            raise ConnectorError("Choose table mode or an explicit legacy dataset without mode")
    if source_id in {"tfl", "ontario_511"} and params.get("mode") in {"cameras", "camera_image"}:
        from .transport_data import fetch as fetch_transport
        return fetch_transport(source_id, params, credentials)
    if source_id == "alpha_vantage":
        from .free_market_data import supports, fetch as fetch_market
        if supports(source_id, params):
            return fetch_market(source_id, params, credentials)
    from .us_traffic_data import SOURCE_IDS as us_traffic_ids
    adapters = {
        "shipping_data": {"marine_cadastre", "imf_portwatch", "global_fishing_watch"},
        "free_market_data": {"yahoo_finance", "stooq", "sec_archive", "aqr", "occ", "finra", "issuer_rss", "indeed_hiring_lab"},
        "free_geospatial_data": {"copernicus", "landsat", "nasa_earthdata", "municipal_open_data", "uspto", "opensky"},
        "free_export_data": {"sedar_plus", "issuer_ir", "product_reviews", "google_trends", "crucix_live", "world_monitor", "osiris_ai"},
        "free_public_data": {"statcan", "canadabuys"},
        "flight_data": {"adsb_lol", "faa_nas_status", "aviation_weather", "bts_transportation"},
        "us_traffic_data": us_traffic_ids,
        "us_road_activity": {"us_road_activity"},
    }
    for module, identifiers in adapters.items():
        if source_id in identifiers:
            from importlib import import_module
            return import_module("." + module, __package__).fetch(source_id, params, credentials)
    if len(json.dumps(params, allow_nan=False)) > 16384: raise ConnectorError("Query parameters are too large")
    scrub_credentials = dict(credentials)
    url, query, headers, body, kind = _build(source_id, params, scrub_credentials)
    raw_text = _request(url, query, headers, body, text=True)
    try:
        raw = raw_text if kind == "ecb" else json.loads(raw_text.lstrip("\ufeff"))
    except (AttributeError, json.JSONDecodeError):
        raise ConnectorError("Provider returned an unexpected format; no observations were accepted") from None
    try:
        rows, warnings = _normalize(kind, raw, params)
    except ConnectorError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, OverflowError, StopIteration):
        raise ConnectorError("Provider response did not match the expected schema; no observations were accepted") from None
    fetched_at = _utc()
    if len(rows) > MAX_RECORDS:
        rows = rows[:MAX_RECORDS]
        warnings.append("Normalized output truncated at 10,000 records; narrow the request. Raw response is retained.")
    for row in rows:
        row.setdefault("event_time", None)
        row.setdefault("available_at", None)
        row["retrieved_at"] = fetched_at
        row["source_id"] = source_id
    return {"source_id": source_id, "request": {"url": _scrub(url, scrub_credentials), "params": _scrub(query, scrub_credentials), "method": "POST" if body is not None else "GET", "body": _scrub(body, scrub_credentials)}, "fetched_at": fetched_at, "records": _scrub(rows, scrub_credentials), "raw": _scrub(raw_text, scrub_credentials), "warnings": warnings + ["Check dataset-specific terms and your entitlement. Unknown publication times must not be inferred from observation dates."]}
