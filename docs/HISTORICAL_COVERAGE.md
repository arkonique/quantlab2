# Historical Instrument Data: Accepted Capability Limits

On **December 6, 2026**, QuantLab2's historical US instrument-master scope was formally finalized as an **accepted reduced capability** and closed as an open development gap. Within the bounds documented below, the built-in listing, reconciliation, and coverage-gate workflow is fully supported; establishing a complete survivorship-free US security master with universal permanent identifiers, verified terminal delisting payoffs, and original historical publication vintages lies outside the free default product scope. Optional user-licensed datasets (such as Sharadar) can expand coverage, though no paid subscription is required to use QuantLab2.

## Supported dates and scope

No single historical cutoff governs every model in QuantLab2. Pricing, risk, backtesting, and simulation methods in the native C++20 engine operate on their declared inputs, so usable history depends on each dataset's source coverage and verified identity or event evidence.

| Capability | Current bound |
| --- | --- |
| Built-in Alpha Vantage historical listing queries | Requested dates **after January 1, 2010**, up to the receipt or current UTC date. This applies to the listing endpoint only, not to prices or numerical models. |
| Paired listing snapshots validated in this installation | **December 31, 2019; June 8 and 9, 2022; October 27, 2022; November 9, 2022; December 4, 2026.** Both active and delisted files exist for each date—six exact anchor dates rather than continuous daily coverage between them. |
| Latest validated listing date in retained evidence | **December 4, 2026** (a saved validation snapshot, not a hard platform end date). |
| Reviewed Meta Class A alias evidence | `FB` from **January 1, 2013 to June 9, 2022**; `META` from **June 9, 2022 to January 1, 2024** (start-inclusive, end-exclusive, retrospective). Other intervals require additional source evidence. |
| Other price and fundamental histories | Source- and dataset-specific; verify stored timestamps and vendor coverage directly rather than inferring availability from listing bounds. |
| Imported historical data | Supported whenever the relevant import schema, model contract, and evidence checks pass; the Alpha Vantage 2010 listing floor does not restrict imported datasets. |
| Out-of-scope claims | A complete survivorship-free US universe/return history, universal permanent security identity, verified terminal outcomes for every exit, and original-vintage historical knowledge. |

Quarantine, receipt-cutoff, and coverage-gate enforcement remain active. When a workflow asks for complete-universe certification without complete underlying evidence, returning a blocked status enforces this boundary rather than signaling a bug.

## Completed free-data reconciliation

All twelve requested Alpha Vantage active/delisted listing queries have valid archived CSV payloads after seven paced requests recovered earlier JSON rate-limit responses (with the rejected payloads preserved in the archive). Every validated anchor date includes both active and delisted rosters:

| Query date | Active episodes | Delisted episodes | Quarantined observations |
| --- | ---: | ---: | ---: |
| 2019-12-31 | 8,308 | 3,586 | 532 |
| 2022-06-08 | 10,839 | 5,554 | 806 |
| 2022-06-09 | 10,843 | 5,554 | 806 |
| 2022-10-27 | 10,796 | 5,924 | 820 |
| 2022-11-09 | 10,759 | 5,989 | 821 |
| 2026-12-04 | 14,174 | 9,209 | 870 |

These figures count source listing episodes and observations rather than certified unique securities. As additional conflicting history enters the store, quarantine counts rise naturally while previously saved views keep their frozen inputs and reproduce identically. Six paired dates do not establish continuous membership across intervening trading days; see [query and view evidence](evidence/security-master-validation.json).

Three complete official documents were archived locally to anchor concrete reconciliation cases: Nasdaq's `FB`-to-`META` symbol-change notice, Meta's 2023 annual report confirming `FB` trading history from its 2012 IPO, and the NYSE Form 25 notice for Twitter. Six reviewed assertions capture two bounded alias intervals, a symbol-change boundary, cash-merger terms, trading suspension, and legal delisting, binding local issuer/security IDs, provider listing IDs, content hashes, reviewer identity, and receipt timestamps (internal implementation review, not independent external audit).

Against real archived data, reconciliation resolves vendor `META` to economic alias `FB` on December 31, 2019 and June 8, 2022, switching to `META` on June 9, 2022 without conflating Meta with today's unrelated `FB` ETF. Similarly, Sprint and SentinelOne remain distinct despite reusing ticker `S`, and Twitter's USD 54.20 merger terms (October 27), trading suspension (October 28), and legal removal (November 8) remain separate events without fabricating confirmed cash settlement or terminal return figures; see [reconciliation and archived replay](evidence/official-reconciliation.json).

## Implemented software controls

Across the terminal CLI, Python SDK, authenticated HTTP API, and desktop **Tools → Securities** workbench, QuantLab2 supports:

- Listing ingestion with explicit conflict quarantine and paged exact-date views.
- Event-evidence JSON imports with claim-bound reviews, correction lineage, and conflict quarantine while keeping issuer CIKs separate from individual share-class securities.
- Reviewed alias overlays keyed to explicit listing IDs, leaving raw provider fields intact, unknown aliases unresolved, and trading eligibility separate.
- A finite-scope master import and coverage gate that independently verifies security identity, reference rosters, aliases, corporate actions, lifecycle events, terminal outcomes, and original publication vintages.
- Immutable evidence receipts and frozen-policy/archived-engine replay, ensuring imported payloads cannot promote their own verification registry into trusted host policy.
- Optional bring-your-own-key Sharadar adapters (`sharadar_tickers`, `sharadar_actions`, `sharadar_stocks`, `sharadar_funds`), verified with offline unit fixtures while live licensed validation remains user-side.

Consistent with these rules, the free official-event bundle remains **blocked** at the coverage gate because it lacks a complete master/reference roster, full alias and lifecycle coverage, confirmed cash outcomes, and original-vintage records; see [exact blockers and successful replay](evidence/official-coverage.json).

## Optional expansion beyond the accepted scope

Alpha Vantage's dated listing endpoint extends back past January 1, 2010 but does not supply universal permanent issue IDs, complete alias ledgers, corporate-action cashflows, or original publication vintages. Targeted SEC filings and Nasdaq notices reconcile individual securities accurately, yet they do not assemble an all-US delisting return history, and quarantining ambiguous rows does not prove missing outcomes are zero or equal to the last traded price.

Closing those gaps for a chosen research universe and date span requires authorized third-party data and matching evidence covering every gate requirement. A bounded, well-documented universe can pass the coverage gate when all required evidence is supplied without implying global market completeness, and none of the commercial packages reviewed in [HISTORICAL_SOURCE_AUDIT.md](HISTORICAL_SOURCE_AUDIT.md) guarantees every terminal outcome or original historical vintage out of the box.

## Historical milestone validation and CLI usage

During the December 2026 milestone that locked in these boundaries, 409 regression tests passed with Docker isolation enabled alongside 6,901 independent numerical comparisons against that release's C++ engine binary. Desktop checks confirmed all six observed listing pairs, the live `FB`/`META` alias overlay, archived evidence replay, and blocked coverage status; automated native OS file-picker interaction timed out and was explicitly left unverified, while authenticated HTTP JSON import and terminal import/replay passed.

To replay saved evidence offline or inspect and certify local history bundles:

```powershell
# Saved evidence only — makes zero provider network requests.
python scripts/validate_security_master.py --max-requests 0
python scripts/collect_official_history.py
python scripts/reconcile_official_history.py
python scripts/check_official_coverage.py

python -m quantlab reconcile-events PATH_TO_EVENT_IMPORT.json
python -m quantlab resolve-history VIEW_ID EVENT_REPORT_ID --symbols META,TWTR
python -m quantlab certify-coverage PATH_TO_COVERAGE_IMPORT.json
python -m quantlab history-report REPORT_ID --section blockers
python -m quantlab reproduce-history REPORT_ID
```

Related guides: [SECURITY_EVENTS.md](SECURITY_EVENTS.md), [COVERAGE_GATE.md](COVERAGE_GATE.md), and [SHARADAR.md](SHARADAR.md). Local credentials, downloaded raw documents, registries, and books are excluded from release archives.
