# Historical instrument data: accepted capability limits

Status updated December 6, 2026 by user decision: **accepted reduced capability; removed from the open development gaps.** The existing historical-data workflow is supported within the bounds below. Complete market-wide identity, corporate-action outcomes and original publication vintages are outside the current product scope. Optional licensed data can expand coverage. No purchase is required to continue development.

## Supported dates and scope

There is no single historical date cutoff for every numerical model. Pricing,
risk and simulation methods operate on their declared inputs; usable history
depends on the specific source, dataset and verified identity/event evidence.

| Capability | Current bound |
| --- | --- |
| Built-in Alpha Vantage historical listing queries | Requested dates **after January 1, 2010**, up to the receipt/current UTC date. This is a listing endpoint boundary, not a price-history or model boundary. |
| Paired listing snapshots validated in this installation | **December 31, 2019; June 8 and 9, 2022; October 27, 2022; November 9, 2022; December 4, 2026.** Both active/delisted sides exist for each date. This is six exact dates, not continuous coverage between the earliest and latest. |
| Latest validated listing date in the retained evidence | **December 4, 2026.** This is a saved validation snapshot, not a permanent platform end date. |
| Reviewed Meta Class A alias evidence | FB from **January 1, 2013 to June 9, 2022**; META from **June 9, 2022 to January 1, 2024**. Intervals are start-inclusive/end-exclusive and retrospective. Other dates require additional evidence. |
| Other price/fundamental histories | Source- and dataset-specific; inspect stored timestamps and provider coverage. The listing date bounds do not establish available price history. |
| Imported historical data | Supported when the relevant import/model contracts and evidence checks pass. The listing adapter's 2010 boundary does not impose a global cutoff on imported data. |
| Unsupported claims | A complete survivorship-free US universe/return history, universal permanent identity, all terminal outcomes, and original-vintage historical knowledge. |

Existing quarantine, receipt-cutoff and coverage checks remain active. An
unsupported complete-universe request can still return a blocked result; that
enforces the accepted capability boundary and does not reopen a development gap.

## Completed free-data work

All twelve requested Alpha Vantage date/status queries now have valid saved CSV. The seven earlier JSON failures were recovered with seven paced requests. Rejected bodies remain archived. Every tested date has both exact-date sides.

| Query date | Active episodes | Delisted episodes | Quarantined observations |
| --- | ---: | ---: | ---: |
| 2019-12-31 | 8,308 | 3,586 | 532 |
| 2022-06-08 | 10,839 | 5,554 | 806 |
| 2022-06-09 | 10,843 | 5,554 | 806 |
| 2022-10-27 | 10,796 | 5,924 | 820 |
| 2022-11-09 | 10,759 | 5,989 | 821 |
| 2026-12-04 | 14,174 | 9,209 | 870 |

Counts are source episodes/observations, not certified unique securities. More conflicting history increases quarantine; earlier saved views retain their original frozen inputs and reproduce exactly. Six date pairs do not establish continuous coverage of every intervening date. [Query and view evidence](evidence/security-master-validation.json).

Three full official documents were archived locally: Nasdaq's FB-to-META notice, Meta's 2023 annual report describing FB use since its 2012 IPO, and the NYSE Form 25 notice for Twitter. Six reviewed assertions retain two bounded alias intervals, a symbol-change boundary, cash-merger terms, trading suspension and legal delisting. Claims bind explicit local issuer/security IDs, provider listing IDs, source hashes, review identity and receipt timestamps. The identified implementation review is not independent external approval.

Real-data checks resolve provider META to economic alias FB in 2019 and on June 8, 2022, and to META on June 9. Today's unrelated FB ETF is not joined to Meta. Sprint and SentinelOne are not joined through S. Twitter's USD54.20 merger terms on October 27, suspension on October 28 and legal removal on November 8 remain separate. No confirmed payment or terminal return is invented. [Reconciliation and archived replay](evidence/official-reconciliation.json).

## Implemented software controls

Terminal, SDK, authenticated HTTP and Instrument history support:

- Listing ingestion, explicit quarantine and exact-date view paging.
- Event-evidence JSON imports, claim-bound reviews, correction lineage and conflict quarantine; issuer CIKs stay separate from individual securities.
- Reviewed alias overlays through explicit listing IDs. Provider values remain intact, unknown aliases unresolved and trading eligibility separate.
- A finite-scope master import/coverage gate checking identity, reference roster, aliases, actions, lifecycle, terminal outcomes and original vintages separately.
- Immutable evidence and frozen-policy/archived-engine replay. Imports cannot promote their own verification registry into trusted policy.
- Optional bring-your-own-key Sharadar master/actions/stock/fund adapters, tested with offline fixtures. Licensed live access remains unvalidated.

The actual official-event bundle correctly remains **blocked** at the coverage gate: it lacks a complete master/reference roster, full alias/lifecycle coverage, confirmed cash outcomes and original-vintage evidence. [Exact blockers and successful replay](evidence/official-coverage.json).

## Optional expansion beyond the accepted scope

Alpha Vantage documents dated listing queries after January 1, 2010, but does not establish all permanent issue IDs, historical aliases, action cashflows or original vintages. SEC filings and selected Nasdaq notices reconcile specific cases; they do not supply a complete ready-made issue history or economic outcome for every delisted security. Missing outcomes cannot become zero or the last observed price. Quarantining unknown records does not certify their absence.

Expanding these capabilities requires authorized source data and qualified evidence covering the chosen research universe and period. A finite documented scope can pass when every required component is supplied; it never implies global completeness. No paid package reviewed was proven to guarantee every terminal outcome or original historical vintage by itself. These upgrades are optional, rather than open completion blockers. [Primary-source audit and access paths](HISTORICAL_SOURCE_AUDIT.md).

## Validation and use

409 regression tests passed with Docker isolation enabled. All 6,901 independent numerical comparisons passed against the rebuilt C++ executable. Dashboard checks verified all six observed pairs, the actual FB alias overlay, evidence replay and blocked coverage. Native file-picker automation timed out; that upload step is not claimed verified. Authenticated HTTP JSON import and terminal import/replay passed their tests.

```powershell
# Saved evidence only: no provider requests.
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

See [events](SECURITY_EVENTS.md), [coverage/import](COVERAGE_GATE.md) and [optional Sharadar setup](SHARADAR.md). Local credentials, downloaded raw documents, registry and books are excluded from releases.
