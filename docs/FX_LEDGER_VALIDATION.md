# Ledger FX Attribution Validation

Validation passed on `2026-12-07T07:45:01.596106+00:00`, completing **641 checks and 8 exact archived report replays** across all eight supported reporting currencies.

Seven actual saved Bank of Canada daily FX series were copied verbatim into an isolated workspace store, preserving original raw and normalized hashes alongside actual receipt timestamps with no live provider requests or credential copies required.

Eight synthetic single-currency paper accounts exercise costed buys and sells, mark price changes, deposits, withdrawals, dividends, interest, fees, and a stock split across retained committed revisions. For every supported reporting currency, native C++20 outputs are verified against independent 50-digit `Decimal` equations covering starting and ending equity, converted external flows, local/FX/interaction P&L, and all signed local event categories within a `0.00001` reporting-unit money tolerance.

The run uses actual Bank of Canada FX observations from `2026-12-02`, `2026-12-03`, and `2026-12-04`, while all local marks and paper-account events are explicitly hypothetical. Results establish retrospective indicative daily reporting and replay integrity—not event-time availability, executable FX liquidity, observed investment performance, or GIPS compliance.

Reproduce locally against seven saved Bank of Canada snapshots (using `--home PATH` to point at the private store):

```powershell
python scripts/validate_fx_ledger_market.py --datasets ID1,ID2,ID3,ID4,ID5,ID6,ID7
```

See [aggregate evidence](evidence/fx-ledger-market.json) and [workflow and limits](FX_LEDGER_ATTRIBUTION.md).
