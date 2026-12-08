# FX source and portfolio validation

Passed 2026-12-07T07:44:25.562684+00:00: 1102 checks and 16 exact archived replays across all eight reporting currencies.

Seven actual saved Bank of Canada daily series, each with 60 observations, were copied unchanged into isolated state. Original raw/normalized hashes, units, identities and receipt timestamps were retained. No provider request or credential copy occurred during the workflow.

The common observed FX dates were 2026-12-03 and 2026-12-04. Independent 50-digit Decimal calculations check reporting-currency equity/cash, every currency exposure and cross-rate, FX-only stress P&L and asset/FX/interaction reconciliation. Currency-value tolerance is 0.00001 reporting units; cross-rate tolerance is 0.00000000001.

The eight paper accounts and local share prices are explicitly synthetic. All remain unchanged by reporting. These are retrospective valuation and source-lineage checks, not observed strategy performance, executable FX quotes or current original-publication vintages.

Run `python scripts/validate_fx_market.py --datasets ID1,ID2,ID3,ID4,ID5,ID6,ID7` with seven already-saved BoC CAD-pivot snapshots; `--home PATH` selects their private state directory.

[Aggregate evidence](evidence/fx-market.json), [workflow and scope](FX_PORTFOLIOS.md).
