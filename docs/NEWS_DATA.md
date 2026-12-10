# News inputs for research

## Direct world and Canadian RSS/Atom feeds

The `news_rss` source fetches selected publisher RSS and Atom endpoints without an API key from a fixed registry of 1,377 URL-deduplicated entries:

- **23 primary publisher routes** verified with bounded XML samples across 12 publishers and six declared languages.
- **1,354 additional catalog endpoints** extracted from the audited World Monitor public configuration, retaining the upstream commit, file path, and source hash. These entries have not all been live-tested or independently checked for availability, publisher ownership, or reuse terms, and no World Monitor application code is copied.

To search the local feed registry without making network calls, run a `feeds` query:

```json
{"mode":"feeds","query":"Canada","limit":100,"offset":0}
```

Filters for `categories`, `countries`, and `languages` match declared editorial metadata in the registry, where `WORLD` indicates global coverage and `UNSPECIFIED` / `unspecified` marks fields absent from the source catalog. These attributes are not automated article geocoding, language detection, or a guarantee of complete coverage within a country.

To retrieve articles, pass explicit feed IDs in `fetch` mode:

```json
{"mode":"fetch","feed_ids":["bbc_world","cbc_business","un_en"],"limit":100}
```

Each request fetches at most eight feeds, inspects up to 200 entries per feed, and returns at most 500 deduplicated articles; category filters matching more than eight feeds record explicit selection truncation in coverage metadata. The `query` parameter filters fetched titles and summaries locally rather than running a publisher archive search. Overlapping feeds are deduplicated by publisher plus canonical URL or reported item ID: the first selected feed supplies the text while all matched feed IDs remain linked. Partial feed failures, row caps, and selection bounds are recorded alongside the raw XML and selected feed definitions. QuantLab2 never scrapes linked web pages or presents RSS summaries as full article bodies.

## The Guardian Content API

The `guardian` adapter queries the official [Guardian Content API](https://open-platform.theguardian.com/documentation/) using a masked personal key stored in **Setup → Connections**. Supported parameters are `query`, a `section` list, `from_date`, `to_date`, `page`, `limit` (1–50), `order`, and `include_body` (enabled by default so API-supplied `bodyText` is available for downstream NLP). Headlines, summaries, bylines, sections, publication and first-publication timestamps, and last-modified timestamps are stored in separate fields. Every request retrieves exactly one page and reports the next page index instead of silently iterating through your daily quota.

According to the [Guardian developer access terms](https://open-platform.theguardian.com/access/), non-commercial developer keys allow up to 500 calls per day at one call per second; commercial text mining, sentiment services, and other commercial derived products require separate permission from The Guardian. Holding an API key or public RSS URL does not confer blanket redistribution rights, so keep publisher attribution intact and review each publisher's usage terms. Your API key is sent strictly to the fixed Guardian host, excluded from saved request metadata, and scrubbed from echoed response payloads.

## Clocks and downstream analysis

`published_at` and `updated_at` reflect publisher assertions, and `event_time` retains the reported publication time when present. Because feed descriptions and API article bodies can be edited after initial publication, `available_at`, `known_from`, and `retrieved_at` are stamped with actual local retrieval time, accompanied by `availability_basis="observed_payload_at_retrieval"` and `historical_text_version_available_at=null`. This supports prospective snapshot collection without backdating today's edited article text into historical backtests—an API archive query is not a point-in-time text-revision archive.

Saved news snapshots can be analyzed directly on the **Research** canvas using native C++20 **Natural Language & Text** nodes (`quantlab-core.exe`), processed through deterministic human-reviewed numeric and lexical extraction ([TEXT_FEATURES.md](TEXT_FEATURES.md)), or passed as read-only inputs into custom Python, SQL, or C++20 scripts under **Projects → Code** (optional isolated Docker research runtime). Offline NLP libraries in the runtime do not imply pre-downloaded pretrained models or corpora. Always publish derived features with reviewed source clocks before binding them to econometric or backtest methods—collecting more headlines never creates a trading edge or establishes predictive value on its own.
