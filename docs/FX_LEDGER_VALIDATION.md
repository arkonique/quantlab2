# Ledger FX attribution validation

Passed 2026-12-07T07:45:01.596106+00:00: 641 checks and 8 exact archived report replays.

Seven actual saved Bank of Canada daily series were copied unchanged to an isolated store, retaining raw/normalized hashes and actual receipt times. No credentials or provider requests were used.

Eight synthetic paper accounts exercise costed buys and sells, price changes, deposits, withdrawals, dividends, interest, fees and a split. Each committed revision is retained. Every supported reporting currency is checked against independent 50-digit Decimal equations for starting/ending equity, converted flows, local/FX/interaction P&L and local event categories. Money tolerance is 0.00001 reporting units.

The three FX dates are 2026-12-02, 2026-12-03, 2026-12-04. Local marks and every account event are hypothetical. This is retrospective indicative daily reporting, not event-time availability, executable liquidity, investment performance or GIPS compliance.

Reproduce with `python scripts/validate_fx_ledger_market.py --datasets ID1,ID2,ID3,ID4,ID5,ID6,ID7`; `--home PATH` selects the private store.

[Aggregate evidence](evidence/fx-ledger-market.json), [workflow and limits](FX_LEDGER_ATTRIBUTION.md).
