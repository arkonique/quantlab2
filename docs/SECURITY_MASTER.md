# Historical listing views and security identity

`quantlab.security_master` builds conservative listing membership views over
immutable `alpha_listings` datasets. It also inventories `nasdaq_symbols`
snapshots without turning a current directory into historical membership.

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

The store must contain an explicitly requested **active and delisted pair for
the exact effective date**. A current query with no date, a neighboring date, or
a current Nasdaq directory never substitutes for a missing side. The listing
adapter requires your own free Alpha Vantage API key during setup. This module
performs no requests, reads no credentials and downloads no additional data.

`inventory(store)` returns snapshot IDs, source/query date and state, receipt
times, content hashes, source quarantine counts and exact dates with both status
queries present. Its coverage is explicitly incomplete. Query schemas, validated
empty responses and receipt timestamps must be identifiable. A genuine,
schema-validated zero-row response can establish an observed empty side; missing
data cannot do so.

## Membership, knowledge and revisions

`build_view(store, effective_date, knowledge_as_of=None,
policy="retrospective", symbols=None, *, max_snapshots=32, max_rows=250000)` returns:

| Field | Meaning |
| --- | --- |
| `status` | `ready` when the required source pair is available, otherwise `blocked`. Ready does not certify complete market coverage. |
| `universe` | Unambiguous active-at-query-date source episodes. |
| `delisted` | Separate inactive episodes with their reported lifecycle dates. |
| `quarantined` | Rows whose bounds, identity or source facts cannot be reconciled. |
| `exceptions` | Explicit coverage errors, quarantine reasons and missing-symbol notices. |
| `source_bindings` | Exact dataset IDs and raw/normalized/provenance hashes, including evidence used to resolve ticker reuse. |
| `coverage` | Pair availability, included/excluded counts and explicit incompleteness/original-vintage limits. |
| `nasdaq_observations` | Receipt-time directory observations, never historical universe enrichment. |
| `engine`, `view_hash` | Archived query source and deterministic view identity. |

Both policies preserve the distinction between an economic date and system
knowledge. A historical Alpha Vantage answer downloaded today is a **vendor
retrospective assertion**, not evidence of what the market or a researcher knew
on that historical date. `original_point_in_time` therefore remains false.
Historical alias validity is a separate limitation: a live query for December
31, 2019 returned `META`, although Nasdaq's
[FB-to-META announcement](https://m.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125)
made that trading-symbol change effective June 9, 2022. The provider can
back-project a later alias into an earlier response. Each row therefore keeps
`provider_symbol` and
`alias_basis="provider_query_alias_may_be_retrospectively_renamed"`, while
coverage declares `historical_aliases_verified=false`. `symbol` remains the
provider-returned alias for compatibility; it is not certified as the ticker
originally used on the effective date. This engine neither rewrites META to FB
nor infers permanent security or issuer continuity from the alias or IPO date.

Observed policy requires an explicit timezone-qualified `knowledge_as_of`.
Every source used for membership **or identity-conflict checks** must have been
received by that cutoff. A supplied cutoff also applies under retrospective
policy. Row receipt, `known_from` and availability cannot predate the source
receipt. If the requested knowledge date precedes the available pair, the result
is blocked with coverage errors, not a valid-looking empty universe. No timestamp
is fabricated at midnight from an IPO, delisting or request date.

For each requested date/state, the latest eligible receipt is selected. Distinct
evidence tied at the same latest receipt is ambiguous and blocks the view even
if its accepted rows match: raw, normalized-record, quarantine, request and
provenance hashes and counts must agree. This applies to identity-evidence
snapshots as well as the requested membership pair. Source facts are not
overwritten in storage. An earlier knowledge cutoff
can still select an earlier preserved revision. A newly fetched future snapshot
cannot change an already defined observed view with an earlier cutoff.

An explicit normalization correction can identify its predecessor with
`provenance.reparsed_from_dataset`. Supersession is allowed only when that
ancestor exists and source, exact query/request hash, raw hash and original
receipt match. Cycles, missing/changed ancestors and unequal surviving forks
block the view. A newer parser version alone is not authority to discard
conflicting evidence. Verified ancestors remain source-bound and integrity
checked as `normalization_ancestor`; `normalization_lineage` records the
relationships needed for replay. Only the selected descendant contributes
membership facts.

Schema-valid responses containing only quarantined rows remain visible in the
inventory as `quarantine_only_snapshot`. They can supersede an earlier parser's
accepted subset through verified lineage, but a required active/delisted side
with no accepted rows and nonempty quarantine blocks with
`quarantine_only_required_snapshot`. It is not an observed zero-asset universe.

## Materialization limits

Before loading any source arrays, metadata preflight counts the selected
membership pair, all latest eligible historical identity inputs, verified
normalization ancestors and the selected Nasdaq directory observation.
Accepted and quarantined rows both count toward the aggregate limit. The
defaults are **32 snapshots and 250,000 rows**; explicit controls accept 1–128
snapshots and 1–1,000,000 rows. Symbol filters do not reduce the preflight cost of
loading a complete source file.

If either budget is exceeded, the engine returns a deterministic blocked
receipt with planned source bindings and `materialization_snapshot_limit` or
`materialization_row_limit`. It does not truncate data or silently omit identity
evidence. `coverage.materialization` reports limits, planned totals and actual
loaded totals. Unread bindings carry `data_materialized=false`; verified loaded
bindings carry true. Callers must preserve this distinction and must not preload
blocked source arrays before honoring the budget. A successful view verifies
actual record counts and artifact hashes against metadata.

## Ticker episodes and quarantine

`listing_id` is a provider episode key derived from source, symbol, exchange,
asset type and IPO date. `fact_id` identifies the provider's economic observation.
They are not permanent security identifiers. `security_id` and `issuer_id` stay
null; no CIK, ISIN, CUSIP or issuer linkage is synthesized.

Ticker reuse alone does not erase a valid historical episode. For example,
Sprint's `S` episode ending in 2020 and SentinelOne's `S` episode beginning in
2021 can remain separate dated records. The selected eligible episode survives,
with `symbol_reuse_detected=true` and `cross_episode_join_allowed=false`.
The engine does not join prices across the two episodes. A reported name change
within the same source episode is flagged as name history while the selected
snapshot's own name is retained; it is not proof of permanent issuer continuity.

Overlapping, same-day touching or unresolved episode intervals, simultaneous conflicting active
identities, the same episode appearing active and delisted at the same query
date, inconsistent facts, missing starts and invalid date bounds are quarantined.
For date-level checks the reported start is inclusive and a reported terminal
date ends membership; an active row on or after its reported delisting date is
inconsistent. These are date-level validation rules, not exchange opening or
closing timestamps.
Conflict detection uses an explicit optional-end sort and a prefix-maximum
interval sweep. Every episode in a connected conflicting cluster is retained
in quarantine, including nested nonadjacent intervals; separate disjoint
clusters remain eligible. Venue-specific keys are never merged merely because
IPO dates or symbols agree. Same-day boundary changes require independent
identity/timing evidence rather than assuming a seamless transition.

Upstream adapter quarantine counts and artifact hashes remain visible. A view
with excluded rows is an explicitly available subset and never claims complete
coverage. An absent selected symbol produces an explicit exception. Delisting
does not imply a zero price, a total loss, an execution, a recovery amount or a
corporate-action cashflow. Future delisting dates retained in historical vendor
answers are retrospective fields, not features known on the old query date.

## Integrity and reproducibility

Before using a selected snapshot, the engine verifies the normalized-record
hash. The view records all membership and identity-evidence source bindings.
Its own Python source is archived as an immutable store blob with a SHA-256.
The view hash includes query controls, policy, source hashes, rows and exceptions;
it includes no generated creation time. Repeating the same query over unchanged
eligible snapshots and query source returns the same hash. A later ineligible
receipt cannot change an earlier observed view's hash.

These views improve historical universe construction for the specifically
queried dates. They do not establish continuous ticker history, complete
survivorship-free coverage, historical index membership, all corporate actions,
terminal trading prices or a permanent security master. The official
[Alpha Vantage listing endpoint documentation](https://www.alphavantage.co/documentation/#listing-status)
describes active/delisted historical queries after January 1, 2010; source access
and vendor coverage are distinct from original historical publication validity.
