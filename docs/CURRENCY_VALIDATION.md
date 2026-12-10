# Major-Currency Rates Validation

Across USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD, **9,934 independent reference checks passed**, spanning 224,624 individual calendar dates. Calendar comparisons are grouped by month so the raw date count does not inflate the numerical check total.

The independent verification runner compares QuantLab2 against QuantLib schedules, day-count conventions, realized and future overnight coupons, negative rates, shifted and locked observation windows, historical term fixings, OIS/term/basis curve calibration, and full quote-refit risk. Because these tests verify numerical contracts rather than live vendor pricing, every input to that runner is explicitly synthetic ([reference evidence](evidence/currency-rates-reference.json)).

On saved primary and explicitly identified redistributed observations, 63 comparisons and controls passed across all eight currencies, with 8 native experiments retained and verified for exact archived replay (`True`).

| Currency | Source or redistributor | State | Realized period | Day count |
|---|---|---|---|---|
| USD | `nyfed_sofr_fixings` | passed | 2026-11-17 to 2026-12-03 | ACT/360 |
| CAD | `boc_corra` | passed | 2026-11-18 to 2026-12-03 | ACT/365F |
| EUR | `ecb_estr` | passed | 2026-11-18 to 2026-12-03 | ACT/360 |
| GBP | `boe_sonia` | passed | 2026-11-17 to 2026-12-02 | ACT/365F |
| JPY | `boj_tona` | passed | 2026-11-16 to 2026-12-02 | ACT/365F |
| CHF | `snb_saron` | passed | 2026-11-02 to 2026-11-13 | ACT/360 |
| AUD | `dbnomics_aonia` | passed | 2026-11-18 to 2026-12-03 | ACT/365F |
| NZD | `bis_nziona` | passed | 2026-11-12 to 2026-11-27 | ACT/365F |

Each check compares native C++20 realized coupon amounts against an independent compounding product evaluated over the source's actual observation dates, while confirming that missing or late required observations are rejected. For CAD, the Bank of Canada's official compounded index provides an additional rounding-bounded check wherever the saved index covers the accrual interval.

For CHF, full-precision SARON closing history is fetched automatically from the exact SNB `zirepo/H0` series. That snapshot ends on 2026-11-13 and omits 14 administrator correction dates; historical realized-rate parity does not imply current freshness or complete history. Subsequent repair work added `six_saron_corrections` to supply those fourteen historical correction dates separately without modifying SNB snapshots, while retaining current exact SARON coverage as an accepted limitation (see [published-curve and SARON coverage](PUBLISHED_CURVES.md) and [the E1 repair record](RATES_DATA_REPAIR.md)).

Access to historical official fixings neither supplies nor validates forward discount, term, or basis curves. Separate validation suites cover the public Eris USD SOFR bundle, published Eurex and Bank of England curves for USD, EUR, GBP, JPY, and CHF, and—added separately in v0.11.2 for personal research—the 32-point vendor-modelled Atlantis CAD CORRA curve (see [CURVE_VALIDATION.md](CURVE_VALIDATION.md)). Full free AUD and NZD OIS curves remain unverified, and numerical loading of vendor or clearing grids remains distinct from observed par-quote calibration validation.

Built-in calendar rules are bounded, labelled projections outside verified observations, terminating in 2099 for JPY and 2052 for NZD while retaining known UK and Japan one-off closures as well as the 2026 NZD regional-anniversary rule change. Conservative UTC receipt timestamps remain distinct from local fixing dates and original publication vintages.

End-to-end suite coverage also validates cross-currency mixing rejection, foreign parent rejection, exact index and tenor enforcement, calendar and source artifact integrity, explicit valuation anchors, authenticated HTTP endpoints, CLI/SDK/pipeline execution, and archived replay. In the **Rates** workspace, CAD is selected by default and published-curve loading is separated from supplied-quote calibration, ensuring that full market-quote refits run only against a quote-calibrated parent.

See [currency profiles and scope](CURRENCY_RATES.md), [workflow setup](RATES_WORKFLOW.md), [rates-data repair record](RATES_DATA_REPAIR.md), and [aggregate source evidence](evidence/currency-market.json).
