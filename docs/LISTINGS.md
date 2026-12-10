# Historical listing snapshots

The `alpha_listings` adapter fetches Alpha Vantage's `LISTING_STATUS` CSV endpoint using your own API key, returning provider-reported active or delisted US stocks and ETFs either for the latest trading day or for an explicit historical date after `2010-01-01`. It supplies auditable historical listing evidence rather than certifying a complete, survivorship-free security master.

Free-key registration is linked from the [official endpoint documentation](https://www.alphavantage.co/documentation/#listing-status); per [Alpha Vantage support](https://www.alphavantage.co/support/), the standard free tier provides 25 shared requests per day across all Alpha Vantage endpoints, so fetching a dated active/delisted pair consumes two calls. Receiving a valid response confirms access for that specific query—not permanent entitlement, full market coverage, or higher quota. Configure your API key through QuantLab2 setup so keys are kept out of stored request metadata and raw-response archives.

Unlike other adapters that use bounded retries, each `alpha_listings` fetch performs at most one HTTP request and surfaces `HTTP 429` immediately without a transparent retry, preventing rate-limited calls from silently burning additional daily quota.

## Fetching a paired historical list

Always pass the same explicit `date` to both the `active` and `delisted` queries. Omitting `date` delegates selection to the provider's latest trading-day snapshot, where local receipt time alone cannot establish an exact historical market date. Future dates and dates on or before `2010-01-01` are rejected, and no symbol filter, row cap, alternate endpoint function, or custom URL is permitted.

```python
from quantlab.service import Service

service = Service()
# Configure alpha_listings and confirm permitted storage/display in setup first.
active = service.fetch({
    "source_id": "alpha_listings",
    "params": {"state": "active", "date": "2019-01-02"},
})
delisted = service.fetch({
    "source_id": "alpha_listings",
    "params": {"state": "delisted", "date": "2019-01-02"},
})
```

Internally, `quantlab.listings.fetch(source_id, params, credentials)` expects `api_key` in `credentials` and accepts only `state` (default `"active"`) and optional `date` in `params`. Each persisted snapshot retains the full credential-redacted CSV, key-free request parameters, receipt timestamp, normalized rows, warnings, and validation provenance. `HTTP 200` JSON payloads indicating quota exhaustion, missing entitlement, or key errors are rejected rather than misread as empty listing universes.

Both successful snapshots (`provenance.adapter_sha256` and `provenance.module_hashes['listings.py']`) and validation failures (`ListingValidationError.adapter_sha256`) record the adapter source digest captured at module import time, ensuring later edits on disk cannot be attributed retroactively to an already-loaded process.

## Exact schema and explicit quarantine

The CSV header must contain exactly seven unique columns in any order:

```text
symbol, name, exchange, assetType, ipoDate, delistingDate, status
```

Accepted rows retain raw values under `original_fields` alongside normalized `symbol`, `name`, `exchange`, `asset_type`, `ipo_date`, `delisting_date`, lowercase `status`, and `provider_status`. Only valid Stock/ETF asset types and Active/Delisted statuses pass. A literal `null` or empty `delistingDate` denotes an absent delisting date (the normal case for active rows), and symbol case and punctuation are preserved verbatim without applying cross-provider alias rules.

Rows with missing names, exchanges, or IPO dates, malformed dates, unrecognized asset types or statuses, or missing delisting dates on delisted records are routed to an explicit quarantine carrying original fields, reason code, CSV row number, and receipt timestamp. Remaining valid rows stay available as a **partial** snapshot while ingestion evidence preserves `quarantined_records`, `raw_row_count`, `quarantine_count`, and completeness diagnostics—rows are never dropped or silently deduplicated:

- **Exact economic duplicates** collapse to one accepted fact while recording kept and dropped row numbers in `duplicate_rows_removed` and `duplicate_episodes`.
- **Conflicting facts for one episode** move **every** competing row for that episode (including duplicates) to quarantine so CSV row order never picks a winning issuer name, leaving unrelated episodes intact.
- **Overlapping or same-day-touching lifetimes** across different-IPO episodes sharing literal symbol, exchange, and asset type quarantine every involved original row (including duplicates and name-conflicting rows). Nested overlaps are detected against the running maximum earlier end date, taking the greatest reported end conservatively whenever competing end dates exist. Clean disjoint episodes stay separate and usable without merging into a permanent security.

Ambiguity metrics are preserved in `overlapping_episode_count`, `lifetime_conflict_group_count`, and `lifetime_conflict_groups`. Because the source carries date precision only, same-day ticker reuse stays quarantined rather than silently adopting an end-exclusive rule.

Every normalized snapshot satisfies the row-accounting invariant:

```text
raw_row_count = record_count + quarantine_count + duplicate_rows_removed
```

`snapshot_complete` indicates only that every economic fact normalized cleanly without quarantine (with duplicate accounting retained); `coverage_certified` always remains `false`.

Structural failures—malformed CSV, missing/extra/duplicate headers, inconsistent column widths, contradictory row-level date ordering or query status, or payloads exceeding **8 MiB** or **200,000 CSV rows** (inclusive of quarantined rows)—reject the entire response rather than returning a truncated universe. A valid header with **zero original data rows** sets `validated_empty_response=True`, distinct from both missing headers and all-quarantined responses; even a validated empty response documents only the provider's reply to that query, not independent proof that no listings existed.

## Listing lifetimes and identifiers

Accepted IPO dates cannot follow the query or observation date, and delisting dates cannot precede IPO dates. Delisted queries require `delistingDate <= requested_date`; active queries require either no delisting date or a date strictly after `requested_date` (which is explicitly tagged as retrospective future information). All checks operate at date precision and cannot order intraday same-day events.

`listing_id` is the SHA-256 digest of canonical `(source_id, literal symbol, exchange, asset_type, ipo_date)`—a source-scoped listing **episode key**—while `fact_id` extends that hash with `name`, `delisting_date`, and `status`. Neither hash depends on receipt time or query date: a name or status update alters `fact_id` while keeping `listing_id` stable, whereas ticker reuse with a different IPO date yields a new `listing_id`.

Neither key is a vendor-certified permanent security identifier, so `security_id` and `issuer_id` remain `null`. An IPO date does not guarantee the start of a current ticker or venue, and ticker changes, retrospectively backfilled aliases, symbol reuse, relistings, venue transfers, share-class structures, and mergers all require external evidence—no CIK, ISIN, FIGI, CUSIP, or issuer equivalence is inferred from names or symbols.

Live testing of a 2019 active-list snapshot illustrates this mixed behavior: Alpha Vantage returned `META` instead of the historical `FB` ticker even though the [Nasdaq ticker-change notice](https://m.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125) took effect on `2022-06-09`, while preserving Sprint's 2019 `S` episode separately from SentinelOne's later `S` listing. An accepted listing date and episode key therefore never certify the literal trading symbol in use on that historical date.

## Historical membership versus historical knowledge

Dated queries set `event_time` to `requested_date` with `event_time_basis='provider_query_date'`, whereas undated queries set `event_time` to the receipt timestamp under a current-snapshot basis while keeping `requested_date` explicit. Across every accepted row, `retrieved_at`, `known_from`, and `available_at` equal the actual receipt timestamp, annotated with `available_at_basis='snapshot_first_observed'` and `asof_basis='provider_retrospective_not_original_vintage'` so retrieved rows never masquerade as information available on the historical date.

Consequently, a 2019 listing query downloaded in 2026 is barred from entering a 2019 information-time backtest automatically. The endpoint supplies neither original publication timestamps, correction vintages, delisting returns or proceeds, corporate-action adjustment histories, verified historical tickers, nor index membership; any paired historical listing reconstruction remains a separate research artifact bounded by those limits.

## Offline normalization replay

When validation fails, `ListingValidationError` preserves credential-redacted `raw_response`, key-free `request`, original `fetched_at`, and `source_id` so ingestion can archive the failed payload and digest without accepting a dataset or spending another API call. Exception messages omit response bodies and secret-bearing URLs, JSON provider error responses undergo recursive redaction (including escaped credential echoes), HTTPS bodies are size-capped before parsing, and non-text or oversized replay inputs set `raw_response=None` with an explanatory `raw_omitted_reason`.

To re-validate an archived, already-redacted CSV offline without network traffic or credential lookups, call `normalize_listing_csv(raw, params, *, fetched_at)` with the original trusted receipt timestamp. Never alter `fetched_at` during replay—changing query parameters cannot synthesize a historical publication vintage.

Unit tests cover strict schema checks, validated-empty versus all-quarantined handling, `HTTP 200` provider errors, credential redaction, date bounds, episode and fact hashing, symbol punctuation, retrospective future delistings, conflicting and overlapping lifetimes, strict size caps without truncation, and network-free replay; live request receipts are tracked separately from unit fixtures.

## Use rights

Under [Alpha Vantage's terms of service](https://www.alphavantage.co/terms_of_service/), standard free-key access defaults to private, individual, noncommercial use unless agreed otherwise in writing; firm-wide usage or commercial redistribution requires explicit permission. This adapter does not grant open-data redistribution rights, and all archived snapshots and derived outputs must stay within your actual provider entitlement.
