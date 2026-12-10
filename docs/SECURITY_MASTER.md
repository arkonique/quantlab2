# Historical listing views and security identity

`quantlab.security_master` builds conservative historical listing membership views over immutable `alpha_listings` datasets and inventories `nasdaq_symbols` directory snapshots without misrepresenting a current exchange directory as historical universe membership.

```python
from quantlab.security_master import inventory, build_view

coverage = inventory(store)
view = build_view(store, "2019-12-31", policy="retrospective")
observed = build_view(
    store, "2019-12-31", policy="observed",
    knowledge_as_of="2026-12-05T23:59:59Z",
    symbols=["S", "TWTR"],
)
```

Building a view requires an explicitly requested **active and delisted pair for the exact effective date** already present in the store—undated current queries, adjacent calendar dates, and current Nasdaq symbol directories never substitute for a missing side. Although fetching `alpha_listings` requires your own free Alpha Vantage API key during source setup, `quantlab.security_master` operates strictly offline against stored snapshots: it issues no network calls, reads no credentials, and downloads no data.

`inventory(store)` lists snapshot IDs, source and query dates/states, receipt timestamps, content hashes, upstream quarantine counts, and exact dates that possess both active and delisted snapshots, while explicitly marking overall coverage as incomplete. Query schemas, receipt timestamps, and validated empty responses must be identifiable; only a schema-validated zero-row snapshot can establish an observed empty side, never a missing file.

## Membership, knowledge clocks, and revisions

`build_view(store, effective_date, knowledge_as_of=None, policy="retrospective", symbols=None, *, max_snapshots=32, max_rows=250000)` returns a structured view receipt:

| Field | Meaning |
| --- | --- |
| `status` | `ready` when the required source pair is eligible, otherwise `blocked`. A `ready` status does not certify complete market coverage. |
| `universe` | Unambiguous source listing episodes active on `effective_date`. |
| `delisted` | Separate inactive episodes with their reported lifecycle dates. |
| `quarantined` | Rows whose date bounds, identity, or source facts cannot be reconciled. |
| `exceptions` | Coverage errors, quarantine diagnostics, and requested-symbol absence notices. |
| `source_bindings` | Exact dataset IDs and raw, normalized, and provenance hashes, including snapshots used to check ticker reuse. |
| `coverage` | Pair availability, included/excluded counts, and explicit incompleteness and original-vintage caveats. |
| `nasdaq_observations` | Receipt-time directory snapshots recorded strictly as observations, never used to backfill historical membership. |
| `engine`, `view_hash` | Archived module source digest and deterministic content hash of the view. |

Both `retrospective` and `observed` policies separate the economic date from system knowledge. An Alpha Vantage historical list downloaded today is a **vendor retrospective assertion**, not proof of what market participants knew on that past date, so `original_point_in_time` always stays `false`. Historical ticker aliases present an independent caveat: a live query for `2019-12-31` returned `META` even though Nasdaq's [FB-to-META announcement](https://m.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125) took effect on June 9, 2022, showing that the provider can back-project newer tickers onto older query dates. Accordingly, each row preserves `provider_symbol` with `alias_basis="provider_query_alias_may_be_retrospectively_renamed"`, coverage sets `historical_aliases_verified=false`, and `symbol` remains the provider-supplied string strictly for compatibility—never certified as the literal historical ticker, never rewritten from `META` to `FB`, and never used to infer permanent issuer or security continuity.

Under `policy="observed"`, `knowledge_as_of` must carry an explicit timezone and gates every snapshot used for membership **and** identity-conflict checks (an explicit cutoff is honored under `retrospective` as well). Row receipt, `known_from`, and availability clocks can never predate snapshot receipt, and no midnight timestamp is ever synthesized from an IPO, delisting, or request date. If `knowledge_as_of` precedes the available snapshot pair, the engine returns `status="blocked"` with coverage errors rather than an empty universe that looks valid.

For each date and state, the builder selects the latest eligible receipt. If two distinct snapshots tie at the exact latest receipt timestamp, the view blocks unless raw, normalized-record, quarantine, request, and provenance hashes and counts match identically—a rule enforced equally on identity-evidence snapshots and the primary membership pair. Because storage is append-only, earlier knowledge cutoffs continue to resolve earlier preserved revisions, and later fetches never mutate an existing observed view.

Explicit parser corrections declare their predecessor via `provenance.reparsed_from_dataset`. Supersession succeeds only when the ancestor exists and matches on source, exact query/request hash, raw payload hash, and original receipt timestamp; cycles, missing or altered ancestors, and unequal surviving forks block the view, and a newer parser version by itself never overrides conflicting evidence. Verified ancestors remain integrity-checked as `normalization_ancestor` entries and recorded in `normalization_lineage` for audit replay, while only the selected descendant contributes rows.

Schema-valid responses whose rows all landed in quarantine remain visible in inventory as `quarantine_only_snapshot`. They may supersede an earlier parser's accepted subset via verified lineage, but when a required active or delisted side has zero accepted rows and a nonempty quarantine, `build_view` blocks with `quarantine_only_required_snapshot` instead of emitting a zero-asset universe.

## Materialization limits

Before reading any record arrays into memory, a metadata preflight counts the selected active/delisted pair, all latest eligible historical identity snapshots, verified normalization ancestors, and the selected Nasdaq directory observation. Both accepted and quarantined rows count toward the aggregate cap, which defaults to **32 snapshots and 250,000 rows** (configurable via explicit bounds of 1–128 snapshots and 1–1,000,000 rows). Passing `symbols` filters output rows after loading and does not reduce the preflight cost of reading full source files.

Exceeding either budget yields a deterministic blocked receipt carrying the planned `source_bindings` and `materialization_snapshot_limit` or `materialization_row_limit`, avoiding partial truncation or silent omission of identity checks. `coverage.materialization` reports the configured caps alongside planned and actually loaded totals, marking unread bindings `data_materialized=false` and verified loaded bindings `data_materialized=true`. Callers must respect this boundary and avoid preloading blocked source files before checking the budget; every successful view validates actual row counts and artifact digests against stored metadata.

## Ticker episodes and quarantine

`listing_id` is a provider-scoped episode key derived from source, symbol, exchange, asset type, and IPO date, while `fact_id` captures the provider's broader economic observation. Neither is a permanent security identifier: `security_id` and `issuer_id` remain `null`, and no CIK, ISIN, CUSIP, or issuer mapping is synthesized.

Ticker reuse across distinct eras does not automatically discard a valid record—for example, Sprint's `S` episode ending in 2020 and SentinelOne's `S` episode starting in 2021 remain separate dated episodes. The eligible episode for the query date survives with `symbol_reuse_detected=true` and `cross_episode_join_allowed=false`, preventing downstream joins across unrelated price histories. Name changes observed within the same episode are logged as name history while preserving the selected snapshot's reported name, without claiming permanent issuer continuity.

Rows are quarantined whenever episode intervals overlap, touch on the same calendar day, or remain unresolved; when simultaneous conflicting active identities exist; when one episode appears both active and delisted on the query date; or when facts, start dates, or bounds are inconsistent. Date-level checks treat the start date as inclusive and a reported delisting date as terminating membership, so an active row on or after its own delisting date is rejected (these are date-precision checks, not intraday exchange open/close timestamps).

Conflict detection runs an optional-end sort followed by a prefix-maximum interval sweep so that every episode in a connected conflicting cluster—including nested nonadjacent intervals—moves to quarantine while disjoint clusters remain eligible. Venue-specific keys are never merged solely because symbols or IPO dates match, and same-day boundary changes require independent identity and timing evidence rather than assuming an uninterrupted handoff.

Upstream adapter quarantine counts and artifact digests stay attached to the view. Any view with quarantined rows represents a partial available subset rather than complete coverage, and requesting a missing symbol emits an explicit exception. A delisting record never implies a zero price, total loss, trade fill, recovery value, or cash distribution, and future delisting dates reported inside historical vendor snapshots remain flagged as retrospective data unavailable on the earlier query date.

## Integrity and reproducibility

Every selected snapshot has its normalized-record digest verified before rows are read, all membership and identity-evidence bindings are archived into the view, and the `security_master` Python source is stored as an immutable blob referenced by SHA-256. Because `view_hash` covers query parameters, policy, source hashes, rows, and exceptions while omitting wall-clock creation time, re-running an identical query against unchanged snapshots and engine source reproduces the exact hash—and newly arrived snapshots past `knowledge_as_of` cannot alter an earlier observed view.

These views improve auditability when reconstructing historical universes on specifically queried dates, but they do not deliver continuous ticker histories, survivorship-free market coverage, historical index constituents, full corporate-action records, terminal delisting prices, or a permanent security master. Refer to the [Alpha Vantage listing endpoint documentation](https://www.alphavantage.co/documentation/#listing-status) for vendor coverage details after January 1, 2010, keeping in mind that provider access and coverage are distinct from original historical publication validity.
