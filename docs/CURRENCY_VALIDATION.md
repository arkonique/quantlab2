# Major-currency rates validation

**9,934 independent checks passed**, including 224,624 individual calendar dates across USD, CAD, EUR, GBP, JPY, CHF, AUD and NZD. Calendar comparisons are grouped by month; the date count is not added again to the numerical-check total.

The independent runner compares QuantLib schedules, day counts, realized/future overnight coupons, negative rates, shifted/locked observations, historical term fixings, OIS/term/basis calibration and full quote-refit risk. Inputs in that runner are explicitly synthetic. [Reference evidence](evidence/currency-rates-reference.json).

Saved primary and explicitly identified redistributed observations passed 63 comparisons/controls across 8 currencies. 8 native experiments were retained; exact archived replay: True.

Full-precision SARON closing history is now fetched automatically from the exact SNB zirepo/H0 series. The received full snapshot ends on 2026-11-13 and omits 14 administrator correction dates. Historical realized-rate comparisons do not establish current freshness or complete history. See [published-curve and SARON coverage](PUBLISHED_CURVES.md).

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

These checks compare native realized amounts against a separate product over the source's actual observation dates. Missing and late required values reject. CAD's official compounded index provides an additional rounding-bounded comparison where the saved index covers the interval.

Official historical fixing access does not provide or validate every forward discount, term or basis curve. USD SOFR has separate public Eris curve/cashflow checks; published EUR, GBP, JPY and CHF curves have separate raw-source, QuantLib and replay checks. CAD/AUD/NZD full free curves remain unverified. Numerical loading is distinct from observed par-quote fit validation.

Built-in calendar rules are bounded and labelled projections outside verified observations. Japan ends in 2099; NZD ends in 2052. Known UK/Japan one-off closures and the NZD 2026 anniversary-calendar change are retained. UTC receipt availability is distinct from a local fixing date and original publication vintage.

The release tests currency mixing, foreign parent rejection, exact index/tenor, calendar/source artifact integrity, explicit anchors, authenticated HTTP, terminal/SDK/pipelines and archived replay. The dashboard defaults to CAD and separates published-curve loading from quote calibration. Full market-quote refits require an actual quote-calibrated parent.

[Currency profiles and scope](CURRENCY_RATES.md), [workflow setup](RATES_WORKFLOW.md), [aggregate source evidence](evidence/currency-market.json).
