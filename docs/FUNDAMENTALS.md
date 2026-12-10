# SEC Company Fundamentals Ledger

`sec_companyfacts` provides a typed XBRL fact ledger backed by the SEC's public `companyfacts` endpoint, complementing the base `sec_edgar` submissions and raw fact adapter. It adds deterministic observation and revision identity, strict unit separation, fiscal period metadata, local filtering, and explicit filing-day revision selection.

Configure your own name or organization and contact email in the required `user_agent` field during source setup (no API key is required). Requests run over QuantLab2's bounded public HTTPS transport—preserving public-IP pinning, TLS hostname verification, timeouts, and the 8 MiB response cap. Your identifying `User-Agent` header is sent to the SEC as required by its fair-access policy but omitted from stored request metadata and reports, and QuantLab2 never invents or defaults a placeholder identity.

## Querying facts

```python
from quantlab.fundamentals import companyfacts

# Read credentials from the configured local provider connection.
snapshot = companyfacts(
    {"cik": "0000320193", "taxonomy": "us-gaap", "concept": "Assets", "unit": "USD"},
    credentials,
)
```

Through the shared provider dispatcher, call `fetch("sec_companyfacts", params, credentials)` with the following parameters:

| Field | Meaning |
| --- | --- |
| `cik` | Single issuer's one-to-ten-digit CIK, automatically zero-padded to ten digits (default `0000320193`). |
| `taxonomy` | Exact reported XBRL taxonomy (default `us-gaap`). |
| `concept` | Exact reported XBRL concept (default `Assets`); no tag aliases or cross-concept equivalence are inferred. |
| `unit` | Optional exact source unit such as `USD`, `shares`, or `USD/shares`; omitting it retains each unit as a separate series. |
| `start`, `end` | Inclusive ISO-date filters on **period end** without modifying each fact's reported period start. |
| `filed_start`, `filed_end` | Inclusive filing-day filters (calendar dates, not intraday publication cutoffs). |
| `limit` | Maximum selected observations accepted per query, from 1 to 10,000 (default 10,000). |

Because the SEC returns all reported concepts for an issuer in a single payload, concept and date filtering run locally after download. If the filtered selection exceeds `limit`, the adapter fails and requests narrower bounds rather than silently truncating a revision group. Similarly, unusually large issuer files can exceed the 8 MiB transport limit; this adapter neither downloads SEC bulk archives nor silently switches to a different endpoint.

## Financial observation identity

Each normalized record retains `taxonomy`, `concept`, `unit`, reported `start`/`end` (also exposed as `period_start`/`period_end`), `fy`, `fp`, `form`, `filed`, `accn`, `frame`, and numeric `value`. Integer facts keep exact integer precision without floating-point coercion, and monetary amounts stay in their reported units without rescaling to millions or currency conversion.

Identifier fields separate entity, filing, and observation scope cleanly:

- `entity_id` represents the SEC filing entity (CIK), not a permanent security or share class.
- `filing_id` pairs the issuer CIK with the SEC accession number.
- `record_id` hashes the issuer, taxonomy, concept, unit, and complete source fact so retrieval timestamps or display-label changes leave it stable.
- `revision_group` groups observations sharing the same issuer, concept, unit, and **exact period start and end**. Comparative disclosures repeated in later accessions stay distinct even when numeric values match; only byte-equivalent normalized source facts are deduplicated.

Original response text and query provenance remain preserved in the immutable local dataset store. `is_amendment` flags forms carrying a `/A` suffix without guessing whether an amendment altered a specific fact or whether a changed figure constitutes a restatement. Optional `frame` values stay null when absent, and rows with invalid numeric, date, or accession contexts are excluded with explicit counts and warnings while the raw payload stays intact. Because the SEC `companyfacts` aggregation supplies standardized whole-entity facts only, `dimensions` is empty and `dimension_scope` explicitly notes that segment and custom dimensional breakdowns are unavailable.

## Availability and filing-day revisions

`event_time` records the reported period-end date with day precision, while `filed` records the SEC filing calendar date. Neither date is converted into an intraday publication clock, so `available_at` remains null and `retrieved_at` records local receipt. Consequently, QuantLab2's generic point-in-time `asof_records` engine excludes `sec_companyfacts` rows unless publication timing is supplied independently; pairing a separate SEC submission acceptance timestamp still requires an explicit policy for XBRL extraction and dissemination latency rather than equating the two silently.

When a calendar-day filing view is appropriate for research, use `filing_day_view`:

```python
from quantlab.fundamentals import filing_day_view

view = filing_day_view(snapshot["records"], filed_before="2025-01-01")
```

For each exact `revision_group`, `filing_day_view` selects the latest filing day **strictly before** `filed_before`, excluding both filings on the cutoff date and rows missing a filing date. If multiple distinct facts share that latest filing day, the helper rejects the ambiguous tie rather than using accession strings to invent an intraday sequence, though an earlier ambiguous day does not block a later unambiguous filing from winning. Input records and null `available_at` fields remain untouched; the result is a declared filing-day research view rather than an intraday point-in-time guarantee.

## Duration semantics and scope limits

`period_kind` and inclusive `duration_days` are computed directly from the reported `start` and `end` dates, with an absent `start` indicating an instantaneous balance-sheet context. Because a single Q2 filing can report a standalone three-month quarter, a six-month year-to-date flow, and prior-year comparatives under overlapping fiscal tags, the ledger keeps every distinct period context separate. It does not subtract YTD figures, sum EPS or ratios, assemble trailing twelve-month (TTM) series, or equate fiscal quarters with calendar quarters—all of which require explicit additive-flow typing, aligned period boundaries, consistent units, and declared filing cutoffs.

The SEC `frames` endpoint is intentionally excluded because it exposes a latest-filed calendar-aligned snapshot without the accession-level revision history required here. This ledger also excludes custom issuer tags, segment-level financial statements, security-master linkage, and full vendor-curated historical fundamentals coverage.

Ten deterministic offline unit tests verify transport arguments without network access, `User-Agent` omission from logs and metadata, preserved revisions and units, exact integer precision, stable hashing, YTD-versus-quarter separation, invalid-record filtering, filing-day tie rejection, filter and limit enforcement, and exclusion of null publication times from generic as-of queries.

Primary references: [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) (defining `companyfacts`, taxonomy/unit structures, and `frames` scope) and [SEC developer resources](https://www.sec.gov/about/developer-resources) (defining automated-access identification and aggregate fair-access rate limits). QuantLab2 issues bounded single-issuer requests locally and claims neither exclusive throughput nor a complete historical publication archive.
