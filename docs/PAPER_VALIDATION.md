# Saved-market paper validation

Passed 2026-12-07T07:43:51.757627+00:00. 70 checks; 6 paper receipts and 3 monitoring evaluations reproduced with archived engines.

Two actual saved Alpha Vantage IBM daily snapshots were copied into a separate development store. Raw data, normalized rows, request metadata, provenance and original receipt times were preserved and their hashes verified. No connections or credentials were copied. Provider fetching and connector HTTP were blocked throughout the paper/monitor workflow.

| Original dataset | Actual receipt (UTC) | Selected quote date | Saved rows |
| --- | --- | --- | --- |
| d7807cd660d542148279658250c4c06e | 2026-12-07T00:51:20.428562Z | 2026-12-04 | 100 |
| c5429cefdd7c486bbfcce2a070750bf3 | 2026-12-07T00:58:14.631291Z | 2026-12-04 | 100 |

The case opens a USD 100,000 paper account, buys two IBM shares with 1 bp commission, 2 bp slippage and a USD 0.25 per-order fee, deposits USD 5,000, and commits a frozen 40% allocation preview. Independent 50-digit Decimal equations check cash, equity, cost attribution, unitization and post-cost weights. Currency comparisons allow USD 0.0000001, share comparisons 0.000000001 and return comparisons 0.000000000003; these tolerances were declared before execution.

The second source snapshot becomes visible only after the rebalance commit. A persisted scheduled monitoring tick selects it, adds exactly one valuation revision and no fill. An immediate tick and a later due cycle add no duplicate valuation or fill. The configured 30% concentration alert recurs as the same alert, retains acknowledgement, and replays. Quote age is limited to seven days. Observation and receipt timestamps remain the actual saved values; paper booking timestamps are explicitly simulated at offsets after the first receipt.

Reproduce using two increasing, recent, already saved IBM raw daily snapshots:

```powershell
python scripts/validate_paper_market.py --dataset d7807cd660d542148279658250c4c06e --newer-dataset c5429cefdd7c486bbfcce2a070750bf3
# Add --home PATH when the source snapshots are in a different QuantLab state directory.
```

Each run creates a unique `.quantlab/development/paper-market-UUID` state directory and retains the complete local replay evidence. It never trades a live brokerage account. The public aggregate receipt is [paper-market.json](evidence/paper-market.json).

This verifies a declared paper cash/share model against received daily data. Slippage and fees are explicit simulation assumptions, not executable prices or liquidity evidence. Alpha Vantage does not independently encode currency here: USD is the explicit IBM source binding, without FX conversion. Unknown original publication times use actual completed snapshot receipt, so these are retrospective paper bookings, not historical original-vintage performance. Equal market prices in successive receipts are retained unchanged. This case does not validate multi-asset portfolio optimization, live order routing, intraday coverage, full corporate-action coverage or investment performance.

Report SHA-256: `b7a484fb4d19f189716515bc4711213570513535459932bb4ca07b4caf926daf`. Native engine SHA-256: `cffa1841b0d4081c48d88433344878d1efe4a41060c46115f7ee633f742b90ff`.
