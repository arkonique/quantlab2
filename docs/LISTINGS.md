# Historical listing snapshots

`alpha_listings` reads Alpha Vantage's `LISTING_STATUS` CSV with the user's own
API key. It provides provider-reported active or delisted US stocks and ETFs
for the latest trading-day list or an explicitly requested date after
2010-01-01. This supplies historical listing evidence; it does not certify a
complete survivorship-free security master.

The [official endpoint documentation](https://www.alphavantage.co/documentation/#listing-status)
links to free-key registration. The standard allowance is 25 shared requests per
day, according to [Alpha Vantage support](https://www.alphavantage.co/support/).
The same key and allowance may be used by other Alpha Vantage endpoints. A
dated active/delisted pair uses two requests. A successful query establishes
access to that specific response, not permanent eligibility, complete coverage
or a higher allowance. Configure keys through source setup; keys are never
included in stored request metadata or raw-response evidence.

Each listing fetch makes at most one HTTP request attempt. HTTP 429 is surfaced
without a transparent retry, so a throttled call cannot silently consume a second
attempt. This policy is specific to listings; existing adapters retain their
bounded retry behavior.

## Fetching a paired historical list

Choose the same explicit date for both states. Without `date`, the provider
chooses its latest trading-day list; receipt time alone does not identify an
exact historical market date. Future request dates and dates on or before
2010-01-01 are rejected. No symbol filter, row limit, alternate function or
custom URL can be supplied.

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

The adapter interface is
`quantlab.listings.fetch(source_id, params, credentials)`, where credentials
contain `api_key` and parameters contain only `state` and optional `date`.
`state` defaults to `active`. Each snapshot retains the full credential-redacted
CSV, the key-free request, receipt timestamp, normalized records, warnings and
validation provenance. HTTP 200 JSON quota/entitlement/key messages are errors,
not empty listing populations.

Successful snapshots expose the adapter source hash captured when the module
was imported as `provenance.adapter_sha256` and
`provenance.module_hashes['listings.py']`. Failed normalization exposes the same
value as `ListingValidationError.adapter_sha256`. Later file edits cannot make
an older loaded adapter claim it executed a newer on-disk revision.

## Exact schema and explicit quarantine

The CSV header must contain exactly these seven unique columns; column order
may vary:

`symbol, name, exchange, assetType, ipoDate, delistingDate, status`

Original CSV fields are retained under `original_fields`. Accepted rows expose
`symbol`, `name`, `exchange`, `asset_type`, `ipo_date`, `delisting_date`, normalized
lowercase `status`, and original `provider_status`. Stock/ETF types and
Active/Delisted status values are validated. Literal `null` or an empty field
means an unknown/absent delisting date, which is expected for an active row.
Symbol punctuation and case are preserved; punctuation is not treated as a
cross-provider alias rule.

Missing names, exchanges or IPO dates, invalid date formats, unknown asset
types/statuses, or missing required delisting dates enter an explicit quarantine
with the original fields, reason, row number and receipt timestamp. Other valid
rows remain usable as a **partial** provider snapshot. `quarantined_records`,
`raw_row_count`, `quarantine_count` and completeness diagnostics must be retained
with ingestion evidence. Rows are never silently discarded or deduplicated.
Exact economic duplicates are reduced to one accepted fact with explicit
`duplicate_rows_removed` and `duplicate_episodes` evidence, including the retained
and removed row numbers. When one episode key has conflicting economic facts,
**every** competing row for that episode goes to quarantine, including repeated
copies of a competing fact. CSV order never decides which issuer name wins.
Other episodes remain available as a partial snapshot.

Different-IPO episodes sharing a literal symbol, exchange and asset type are
also quarantined locally when their reported lifetimes overlap or touch on the
same day. Every involved original row is quarantined, including duplicate copies
and episodes that also have conflicting names. Nested overlaps are checked
against the greatest earlier end date, so a long episode cannot hide an overlap
behind a shorter adjacent episode. When conflicting end dates exist, the greatest
reported end is used conservatively. Clean disjoint episodes remain separate and
usable; they are never merged into one permanent security.

`overlapping_episode_count`, `lifetime_conflict_group_count` and
`lifetime_conflict_groups` retain the extent of this ambiguity. Same-day reuse
remains unresolved at the source's date precision, rather than being silently
assigned an end-exclusive interpretation.

The adapter enforces
`raw_row_count = record_count + quarantine_count + duplicate_rows_removed`.
`snapshot_complete` means all returned economic facts normalized without
quarantine, with duplicate accounting preserved; `coverage_certified` remains
false even when that normalization is complete.

Malformed CSV, changed/duplicate/missing header fields, wrong row widths and
contradictory individual-row date ordering or query status reject the entire
response. Localized duplicate/conflicting facts or lifetime overlaps are handled
explicitly as described above rather than rejecting unrelated rows.
The adapter accepts at most 8 MiB and 200,000 CSV rows, counting quarantined rows;
exceeding a bound rejects the response instead of returning a truncated universe.

A header-only response is distinguished from a missing header. Only an exact
valid schema with **zero original data rows** sets
`validated_empty_response=True`. A response whose rows all went to quarantine
does not qualify. An empty provider answer is evidence of that query's result,
not independent proof that the market population was empty.

## Listing lifetimes and identifiers

Accepted IPO dates cannot follow the query/observation date; delisting cannot
precede IPO. A delisted query requires a delisting date on or before its requested
date. An active-at-date row requires no delisting date or a date strictly later
than the requested date. Any retained later delisting is explicitly flagged as
retrospective future information. These checks use date precision and do not
resolve the intraday sequence of same-day events.

`listing_id` is SHA256 of canonical source ID, literal symbol, exchange, asset
type and IPO date. It is a source-specific listing **episode key**. `fact_id`
adds name, delisting date and status to that economic content. Receipt time and
requested date do not change either content ID. A changed status/name can change
the fact ID while preserving the episode key; a reused symbol with a different
IPO date produces a different episode key.

Neither identifier is a provider-certified permanent security ID. `security_id`
and `issuer_id` remain null. A provider's IPO date is not necessarily the start
date of its current ticker or current venue. Ticker changes, current aliases
backfilled into historical responses, symbol reuse, relistings, exchange moves,
share-class relationships and merger predecessors need independent evidence.
No CIK, ISIN, FIGI, CUSIP or issuer equivalence is inferred from a name or symbol.

Live validation of a 2019 active-list response found `META` in place of the
original `FB` ticker: the provider can back-project current aliases. The
[Nasdaq ticker-change notice](https://m.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125)
dates the FB-to-META change to 2022-06-09. Other source rows can preserve older
episodes, such as the 2019 `S` record for Sprint rather than today's SentinelOne.
This mixed behavior means an accepted listing date and episode key cannot certify
the literal ticker that was in use on that historical date.

## Historical membership versus historical knowledge

For a dated query, `event_time` is the requested date with
`event_time_basis='provider_query_date'`. For an undated query it is the receipt
timestamp with a current-snapshot basis. `requested_date` remains explicit.

`retrieved_at`, `known_from` and `available_at` all equal the actual receipt
timestamp. `available_at_basis='snapshot_first_observed'` states the meaning of
that timestamp. `asof_basis='provider_retrospective_not_original_vintage'` is
present on every accepted record. None of these fields pretends the retrieved
facts were published or known on the historical query date.

As a result, a snapshot received in 2026 must not be automatically eligible for
a 2019 information-time backtest, even when its membership query date is in
2019. The endpoint does not establish original publication timestamps, correction
vintages, delisting returns/proceeds, corporate-action adjustment history,
original historical tickers or index-constituent membership. A paired listing
reconstruction is a separate research artifact with those limitations.

## Replaying normalization without more API requests

`ListingValidationError` retains a rejected response as credential-redacted
`raw_response`, key-free `request`, original `fetched_at` and `source_id`.
Ingestion can archive the failed raw artifact and its hash without accepting a
dataset or spending another provider request. Error messages omit response
bodies and secret-bearing URLs. JSON provider errors are decoded and recursively
redacted, including escaped credential echoes. Invalid/nontext or oversized public
replay inputs are not attached as an unbounded failure body: `raw_response` is
null and `raw_omitted_reason` states why. Actual HTTPS responses are capped before
normalization.

`normalize_listing_csv(raw, params, *, fetched_at)` validates an already-redacted
archival CSV using its trusted original receipt timestamp. It performs no
network requests or credential lookup. Preserve that original timestamp when
replaying; changing a query date never manufactures a publication vintage.

Unit tests cover exact schema, valid empty versus all-quarantined responses,
HTTP 200 provider errors, credential redaction, date bounds, identity/fact hashes,
symbol punctuation, future delisting facts, contradictory and overlapping
lifetimes, no truncation, and exact network-free replay. Live request evidence
is recorded separately from these fixtures.

## Use rights

[Alpha Vantage's terms](https://www.alphavantage.co/terms_of_service/) default to
private individual noncommercial use unless otherwise agreed in writing. Firm
use and commercial provision of information require appropriate permission.
This free-key source is not an open-data redistribution licence; snapshots and
derived outputs must remain within the user's actual entitlement. Packaging the
adapter does not grant permission to distribute the provider's data.
