"""Direct publisher RSS/Atom snapshots and the keyed Guardian content API."""
from datetime import datetime, timezone
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import re
from urllib import parse

from .resources import bundle_root
from .connectors import ConnectorError, _date, _request
from .free_geospatial_data import _asset_url, _redact
from .free_market_data import _provenance_url, _rss
from .store import digest

SOURCE_IDS = frozenset({"news_rss", "guardian"})
REGISTRY = bundle_root() / "data" / "news_feeds.json"
GUARDIAN = "https://content.guardianapis.com/search"
MAX_FEEDS = 8
MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_RAW_BYTES = 8 * 1024 * 1024


def _keys(value, allowed):
    if not isinstance(value, dict) or set(value) - allowed:
        raise ConnectorError("Unsupported news request fields")


def _integer(value, label, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ConnectorError(label + " must be an integer from 1 to " + str(maximum))
    return value


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.astimezone(timezone.utc).isoformat() if result.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        elif tag in {"p", "br", "li", "div"} and not self.hidden:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        elif tag in {"p", "li", "div"} and not self.hidden:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _plain(value, maximum=131072):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > maximum:
        raise ConnectorError("News text exceeds its field bound or has an invalid type")
    reader = _Plain()
    reader.feed(value)
    return re.sub(r"\s+", " ", "".join(reader.parts)).strip()


def _canonical_url(value):
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 for c in value):
        return None
    try:
        url = parse.urlsplit(value)
        base = parse.urlunsplit((url.scheme.lower(), url.netloc.lower(), url.path, "", ""))
        if url.scheme != "https" or _asset_url(base) is None:
            return None
        query = [(key, item) for key, item in parse.parse_qsl(url.query, keep_blank_values=True)
                 if not key.lower().startswith("utm_") and key.lower() not in {"cmp", "cmpid", "ocid", "at_medium", "at_campaign"}]
        return _provenance_url(parse.urlunsplit((url.scheme.lower(), url.netloc.lower(), url.path, parse.urlencode(query), "")))
    except ValueError:
        return None


def registry():
    rows = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or len(rows) > 2000 or len({row["id"] for row in rows}) != len(rows):
        raise RuntimeError("News feed registry integrity failure")
    for row in rows:
        if (not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", row["id"]) or _canonical_url(row["url"]) is None
                or not row["url"].startswith("https://") or any(not isinstance(row[key], list) or not row[key] for key in ("categories", "countries", "languages"))):
            raise RuntimeError("News feed registry contains an invalid endpoint or filter")
    return rows


def _filter(value, label, known):
    if value is None:
        return None
    if (not isinstance(value, list) or not 1 <= len(value) <= 20 or any(not isinstance(item, str) or item not in known for item in value)
            or len(set(value)) != len(value)):
        raise ConnectorError(label + " must select distinct registered values")
    return set(value)


def _receipt(source, request, records, raw, stamp, provenance, warnings, credentials):
    for row in records:
        row.update(source_id=source, retrieved_at=stamp, known_from=stamp, available_at=stamp,
                   availability_basis="observed_payload_at_retrieval", historical_text_version_available_at=None)
    return {"source_id": source, "fetched_at": stamp, "records": _redact(records, credentials),
            "request": _redact(request, credentials), "raw": json.dumps(_redact(raw, credentials), ensure_ascii=False, allow_nan=False),
            "warnings": ["Published/updated dates are publisher assertions. Current text is available prospectively at this retrieval; earlier text versions are not reconstructed.", *warnings],
            "provenance": {"module_hashes": {"news_data.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                              "news_feeds.json": hashlib.sha256(REGISTRY.read_bytes()).hexdigest()},
                           "historical_publication_clock": "publisher_asserted_not_vintage_verified",
                           "availability_basis": "observed_payload_at_retrieval", **provenance}}


def _feeds(params, credentials):
    _keys(params, {"mode", "feed_ids", "categories", "countries", "languages", "query", "limit", "per_feed_limit", "offset"})
    if credentials:
        raise ConnectorError("Public publisher feeds do not accept or forward credentials")
    rows = registry()
    mode = params.get("mode", "fetch")
    if not isinstance(mode, str) or mode not in {"feeds", "fetch"}:
        raise ConnectorError("News RSS mode must be feeds or fetch")
    filters = {key: _filter(params.get(key), key, {value for row in rows for value in row[key]}) for key in ("categories", "countries", "languages")}
    feed_ids = _filter(params.get("feed_ids"), "feed_ids", {row["id"] for row in rows})
    if feed_ids and len(feed_ids) > MAX_FEEDS:
        raise ConnectorError("Select at most eight feeds per request")
    selected = [row for row in rows if (feed_ids is None or row["id"] in feed_ids) and all(value is None or value.intersection(row[key]) for key, value in filters.items())]
    query = params.get("query", "")
    if not isinstance(query, str) or len(query) > 400 or any(ord(c) < 32 for c in query):
        raise ConnectorError("News query must contain at most 400 printable characters")
    limit = _integer(params.get("limit", 100), "limit", 500)
    per_feed = _integer(params.get("per_feed_limit", 100), "per_feed_limit", 200)
    if mode == "feeds":
        stamp = datetime.now(timezone.utc).isoformat()
        selected = [row for row in selected if not query or query.casefold() in json.dumps(row, ensure_ascii=False).casefold()]
        offset = params.get("offset", 0)
        if type(offset) is not int or not 0 <= offset <= 2000:
            raise ConnectorError("Registry offset must be an integer from 0 to 2000")
        records = [{"record_type": "news_feed_definition", **row, "event_time": None} for row in selected[offset:offset + limit]]
        return _receipt("news_rss", {"url": None, "params": params, "method": "REGISTRY"}, records,
                        {"registry": selected, "total": len(selected)}, stamp,
                        {"provider_origin_verified": False, "scope": "Local curated feed definitions, not a provider news request", "registered_feeds": len(rows),
                         "pagination": {"total": len(selected), "offset": offset, "limit": limit, "next_offset": offset + limit if offset + limit < len(selected) else None}},
                        ["Feed country and language describe editorial coverage; they are not inferred article locations or a completeness claim."], {})
    if "offset" in params:
        raise ConnectorError("Offset applies only to local feed-registry pages")
    if not selected:
        raise ConnectorError("No registered news feed matches these filters")
    if feed_ids is None and not any(filters.values()):
        selected = [row for row in rows if row["id"] in {"bbc_world", "cbc_world", "un_en"}]
    available = len(selected)
    selected = selected[:MAX_FEEDS]
    payloads, failures, articles = [], [], {}
    raw_bytes, matched, parsed_count = 0, 0, 0
    for feed in selected:
        if raw_bytes >= MAX_RAW_BYTES:
            failures.append({"feed_id": feed["id"], "error": "Aggregate feed response budget reached"})
            continue
        try:
            raw = _request(feed["url"], headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"}, text=True, retry_429=False)
            size = len(raw.encode("utf-8"))
            if size > MAX_FEED_BYTES or raw_bytes + size > MAX_RAW_BYTES:
                raise ConnectorError("Feed response exceeds the per-feed or aggregate byte bound")
            parsed = _rss(raw)
            if len(parsed) > 5000:
                raise ConnectorError("Feed exceeds 5,000 article entries")
            staged = []
            for original in parsed[:per_feed]:
                title, summary = _plain(original["title"], 20000), _plain(original["description"])
                if not title:
                    continue
                if query and query.casefold() not in (title + " " + summary).casefold():
                    continue
                url = _canonical_url(original["url"])
                identity = {"publisher": feed["publisher"], "identity": url or original["feed_id"] or title + str(original["event_time"])}
                staged.append({"record_type": "news_article", "article_id": digest(identity), "publisher": feed["publisher"],
                               "feed_ids": [feed["id"]], "feed_categories": list(feed["categories"]), "coverage_countries": list(feed["countries"]),
                               "language": feed["languages"][0], "language_basis": "feed_registry_not_article_detection",
                               "publisher_identity_verified": feed["publisher_identity_verified"], "feed_origin": feed["origin"],
                               "title": title, "summary": summary, "text": title + ("\n" + summary if summary else ""),
                               "body_text": None, "body_scope": "publisher_feed_summary_only", "url": url, "reported_url": original["url"],
                               "reported_id": original["feed_id"], "published_at": _instant(original["event_time"]),
                               "updated_at": _instant(original["updated_at"]), "event_time": _instant(original["event_time"]),
                               "article_country": None, "attribution": feed["publisher"], "terms_url": feed["terms_url"]})
            payloads.append({"feed_id": feed["id"], "url": feed["url"], "feed_definition": feed, "xml": raw, "bytes": size,
                             "parsed_entries": len(parsed), "examined_entries": min(len(parsed), per_feed), "matched_entries": len(staged)})
            raw_bytes += size
            parsed_count += len(parsed)
            matched += len(staged)
            for item in staged:
                if item["article_id"] not in articles:
                    articles[item["article_id"]] = item
                else:
                    existing = articles[item["article_id"]]
                    for key in ("feed_ids", "feed_categories", "coverage_countries"):
                        existing[key] = sorted(set(existing[key] + item[key]))
        except (ConnectorError, ValueError, TypeError, KeyError, UnicodeError, OverflowError):
            failures.append({"feed_id": feed["id"], "error": "Publisher feed unavailable or invalid; no records from this feed were accepted"})
    if not payloads:
        raise ConnectorError("All selected publisher feeds were unavailable or invalid; no news snapshot was accepted")
    records = sorted(articles.values(), key=lambda row: (row["published_at"] or "", row["article_id"]), reverse=True)[:limit]
    stamp = datetime.now(timezone.utc).isoformat()
    coverage = {"registered_feeds": len(rows), "matching_feeds": available, "selected_feed_ids": [row["id"] for row in selected],
                "successful_feeds": len(payloads), "failed_feeds": failures, "parsed_entries": parsed_count, "matched_entries": matched,
                "unique_matching_articles": len(articles), "returned_articles": len(records), "selection_truncated": available > MAX_FEEDS,
                "output_truncated": len(articles) > limit, "deduplication": "Publisher plus canonical URL or reported ID; first selected feed text retained"}
    return _receipt("news_rss", {"url": None, "params": params, "method": "GET", "feed_urls": [row["url"] for row in selected]}, records,
                    {"feeds": payloads, "coverage": coverage}, stamp,
                    {"provider_origin_verified": True, "scope": "Direct publisher RSS/Atom titles and supplied summaries", "coverage": coverage},
                    ["Feed coverage/language filters describe publishers and editorial feeds, not article geocoding.",
                     "No linked article page is fetched. RSS availability does not grant unrestricted republication or full-text rights.",
                     "Partial feed failures and all selection/output truncation are retained in coverage metadata."], {})


def _guardian(params, credentials):
    _keys(params, {"mode", "query", "section", "from_date", "to_date", "page", "limit", "order", "include_body"})
    _keys(credentials, {"api_key"})
    key = credentials.get("api_key")
    if not isinstance(key, str) or not 3 <= len(key) <= 4096 or any(c in key for c in "\r\n\x00"):
        raise ConnectorError("Configure a Guardian Open Platform API key")
    if params.get("mode", "search") != "search":
        raise ConnectorError("Guardian mode must be search")
    limit = _integer(params.get("limit", 20), "limit", 50)
    page = _integer(params.get("page", 1), "page", 100)
    include_body = params.get("include_body", True)
    order = params.get("order", "newest")
    if type(include_body) is not bool or not isinstance(order, str) or order not in {"newest", "oldest", "relevance"}:
        raise ConnectorError("Choose a boolean include_body and newest, oldest or relevance order")
    query = {"page-size": limit, "page": page, "order-by": params.get("order", "newest"),
             "show-fields": "headline,trailText,byline,firstPublicationDate,lastModified,wordcount" + (",bodyText" if include_body else "")}
    if "query" in params:
        if not isinstance(params["query"], str) or not params["query"].strip() or len(params["query"]) > 400 or any(ord(c) < 32 for c in params["query"]):
            raise ConnectorError("Guardian query must contain 1–400 printable characters")
        query["q"] = params["query"]
    if "section" in params:
        sections = params["section"]
        if not isinstance(sections, list) or not 1 <= len(sections) <= 5 or any(not isinstance(section, str) or not re.fullmatch(r"[a-z][a-z0-9/-]{0,80}", section) for section in sections):
            raise ConnectorError("Guardian section selects 1–5 documented section IDs")
        query["section"] = "|".join(sections)
    for field in ("from_date", "to_date"):
        if field in params:
            query[field.replace("_", "-")] = _date(params[field], field)
    if params.get("from_date", "") > params.get("to_date", "9999-12-31"):
        raise ConnectorError("Guardian from_date must not follow to_date")
    raw = _request(GUARDIAN, {**query, "api-key": key}, retry_429=False)
    response = raw.get("response") if isinstance(raw, dict) else None
    if not isinstance(response, dict) or response.get("status") != "ok" or not isinstance(response.get("results"), list):
        raise ConnectorError("Guardian returned an invalid content response")
    if len(response["results"]) > limit or any(type(response.get(field)) is not int or response[field] < 0 for field in ("total", "pages", "currentPage")) or response["currentPage"] != page:
        raise ConnectorError("Guardian page metadata or result count is invalid")
    records = []
    for item in response["results"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or len(item["id"]) > 500 or not isinstance(item.get("fields", {}), dict):
            raise ConnectorError("Guardian article identity or fields are invalid")
        fields = item.get("fields", {})
        title = _plain(fields.get("headline", item.get("webTitle")), 20000)
        if not title:
            raise ConnectorError("Guardian article is missing its headline")
        summary = _plain(fields.get("trailText"))
        body = fields.get("bodyText") if include_body else None
        if body is not None and (not isinstance(body, str) or len(body) > 1024 * 1024):
            raise ConnectorError("Guardian article body exceeds 1 MiB or has an invalid type")
        published, updated = _instant(item.get("webPublicationDate")), _instant(fields.get("lastModified"))
        records.append({"record_type": "news_article", "article_id": item["id"], "publisher": "The Guardian", "title": title,
                        "summary": summary, "body_text": body, "text": body if body else title + ("\n" + summary if summary else ""),
                        "body_scope": "licensed_api_article_text" if body else "api_headline_and_summary", "byline": _plain(fields.get("byline"), 20000),
                        "section_id": item.get("sectionId"), "section_name": item.get("sectionName"), "content_type": item.get("type"),
                        "url": _canonical_url(item.get("webUrl")), "published_at": published, "updated_at": updated,
                        "first_published_at": _instant(fields.get("firstPublicationDate")), "event_time": published,
                        "word_count_reported": fields.get("wordcount"), "language": "en", "article_country": None,
                        "attribution": "The Guardian", "terms_url": "https://www.theguardian.com/open-platform/terms-and-conditions"})
    stamp = datetime.now(timezone.utc).isoformat()
    return _receipt("guardian", {"url": GUARDIAN, "params": query, "method": "GET"}, records, raw, stamp,
                    {"provider_origin_verified": True, "scope": "Guardian licensed content search, one explicit page",
                     "pagination": {key: response[key] for key in ("total", "pages", "currentPage")} | {"next_page": page + 1 if page < response["pages"] else None},
                     "include_body": include_body},
                    ["Developer access is non-commercial and quota-limited; commercial text mining/sentiment use requires appropriate Guardian permission.",
                     "No article-page scraping occurs. API text rights remain provider-specific; no redistribution right is inferred from possession of a key.",
                     "Historical search returns current retained article versions, not an historical text-vintage archive."], credentials)


def fetch(source_id, params=None, credentials=None):
    params = {} if params is None else params
    credentials = {} if credentials is None else credentials
    if not isinstance(params, dict) or not isinstance(credentials, dict) or source_id not in SOURCE_IDS:
        raise ConnectorError("Choose a supported news source and object parameters/credentials")
    return _feeds(params, credentials) if source_id == "news_rss" else _guardian(params, credentials)
