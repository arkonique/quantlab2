# Saved-market paper validation

This document records the historical saved-market validation run executed on `2026-12-07T07:43:51.757627+00:00`, which passed all 70 checks and reproduced 6 paper receipts and 3 monitoring evaluations bit-for-bit against archived native engine binaries.

## Isolated test store and source snapshots

Two real, previously saved Alpha Vantage IBM daily snapshots were copied into an isolated development store with raw payloads, normalized rows, request metadata, provenance records, and original receipt timestamps preserved and hash-verified. No API connections or credentials were copied into the store, and all provider fetching and connector HTTP traffic were blocked for the entire paper and monitoring workflow.

| Original dataset | Actual receipt (UTC) | Selected quote date | Saved rows |
| --- | --- | --- | --- |
| `d7807cd660d542148279658250c4c06e` | `2026-12-07T00:51:20.428562Z` | `2026-12-04` | 100 |
| `c5429cefdd7c486bbfcce2a070750bf3` | `2026-12-07T00:58:14.631291Z` | `2026-12-04` | 100 |

## Accounting scenario and verification tolerances

The validation harness opens a USD 100,000 paper account, buys 2 shares of IBM under 1 bp commission, 2 bp slippage, and a USD 0.25 per-order fee, books a USD 5,000 cash deposit, and commits a frozen 40% target-allocation rebalance preview. Independent 50-digit `Decimal` equations verify cash balances, portfolio equity, cost attribution, NAV unitization, and post-cost weights against pre-declared tolerances:

- Currency quantities: `USD 0.0000001`
- Share quantities: `0.000000001`
- Returns: `0.000000000003`

## Scheduled monitoring and alert checks

The second saved snapshot becomes eligible only after the rebalance commits. A persisted scheduled monitoring tick picks up that snapshot and writes exactly one valuation revision with zero fills; both an immediate follow-up tick and a later due cycle confirm that no duplicate valuations or fills are created. The configured 30% position-concentration rule triggers a single recurring alert that preserves operator acknowledgment across ticks and reproduces cleanly on replay. Quote age is capped at seven days. Observation and receipt timestamps keep their true saved values, while paper booking timestamps sit at explicit simulated offsets after the first snapshot receipt.

## Reproducing the validation

Run the script against any two chronological, recent, already saved IBM raw daily snapshots (pass `--home PATH` if the snapshots reside in a non-default QuantLab state directory):

```powershell
python scripts/validate_paper_market.py --dataset d7807cd660d542148279658250c4c06e --newer-dataset c5429cefdd7c486bbfcce2a070750bf3
```

Each invocation writes into a fresh `.quantlab/development/paper-market-UUID` state directory, retains complete local replay evidence, and never touches a live brokerage account. The aggregate public verification receipt is stored at [paper-market.json](evidence/paper-market.json).

## Scope and limitations

This validation exercises the declared paper cash-and-share accounting model against saved daily market quotes. Slippage and fees represent explicit simulation assumptions rather than executable fill prices or liquidity guarantees. Because Alpha Vantage's daily endpoint does not encode currency independently, USD is declared through the IBM source binding with no FX conversion. Where original vendor publication times are unknown, eligibility relies on completed snapshot receipt time, making these retrospective paper bookings rather than original-vintage historical simulations. Identical prices across successive receipts are preserved as received. This run does not validate multi-asset portfolio optimization, live order routing, intraday pricing, full corporate-action coverage, or investment performance.

## Recorded historical digests

- Report SHA-256: `b7a484fb4d19f189716515bc4711213570513535459932bb4ca07b4caf926daf`
- Archived native engine SHA-256 (December 2026 run): `cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`
