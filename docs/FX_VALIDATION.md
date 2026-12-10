# FX Source and Portfolio Validation

Validation passed on `2026-12-07T07:44:25.562684+00:00`, completing **1,102 checks and 16 exact archived replays** across all eight supported reporting currencies.

Seven actual saved Bank of Canada daily FX series (60 observations each) were copied unchanged into an isolated workspace store, keeping original raw and normalized hashes, units, series identities, and receipt timestamps intact without issuing live provider requests or copying credentials.

Using the common observed FX dates `2026-12-03` and `2026-12-04`, independent 50-digit `Decimal` checks verified reporting-currency equity and cash, per-currency exposures and cross rates, proportional FX stress P&L, and fixed-holding local/FX/interaction reconciliation. Currency-value checks enforce a `0.00001` reporting-unit tolerance, and cross-rate checks enforce a `0.00000000001` tolerance.

All eight paper accounts and local share prices are explicitly synthetic and remain untouched by consolidation and attribution. Results verify retrospective valuation accuracy and source lineage rather than observed strategy performance, executable FX liquidity, or original historical publication vintages.

Reproduce locally against seven saved Bank of Canada CAD-pivot snapshots (passing `--home PATH` to select the private store directory):

```powershell
python scripts/validate_fx_market.py --datasets ID1,ID2,ID3,ID4,ID5,ID6,ID7
```

See [aggregate evidence](evidence/fx-market.json) and [workflow and scope](FX_PORTFOLIOS.md).
