# Dated Rates and Multi-Curve Validation

Across QuantLib comparisons and independent cashflow/fixing checks, **3,051 reference checks passed** with zero failures ([reference evidence](evidence/multicurve-reference.json)).

The public-data USD SOFR acceptance run used received Eris SOFR end-of-day files together with official New York Fed SOFR observations—requiring no paid data and never inferring a term reference index from overnight rates.

| Check | Result |
|---|---|
| Eris curve instruments | 24 |
| Supplied fixed/overnight cashflows | 510 |
| Exact source discount nodes used | 115 |
| Original calibration inputs repriced | 25 |
| Maximum decimal-rate quote error | 9.87e-12 |
| Full-refit quote-risk buckets | 25 |
| Native experiments replayed exactly | 35 |
| Total public-data comparisons/controls | 2110 |
| Failed checks | 0 |

Realized daily SOFR compounding matched the official NYFed compounded index within the index's published eight-decimal endpoint rounding interval. Every rate entering valuation was observed on or before the declared knowledge cutoff, and tests confirmed that missing or late required observations are rejected.

Cashflow checks evaluate against each provider row's stated amount and PV precision, while the normalizer independently rejects mismatched indices, fixing offsets, spreads, notionals, coupon rates, accruals, discount factors, cashflow coverage, and payment dates.

Source evaluation dates remain distinct from observed receipt and knowledge timestamps. For the live USD fit, the frozen vendor curve was explicitly rolled to the receipt valuation date via `D(date) / D(anchor)`, and the short zero anchor derived from published discount factors was explicitly labelled as derived rather than presented as an observed deposit quote. Because historical API responses may contain revisions, no original publication timestamp is ever manufactured from a fixing date or a scheduled 08:00 publication window. Future calendar dates use versioned projections or explicit vendor holiday inputs while retaining known historical exceptions.

Multi-curve OIS, term, and basis calibration suites rely on explicitly synthetic known-target fixtures; live public acceptance in this run covers USD SOFR OIS only. Distinct term-index or basis quotes and fixings must be supplied explicitly rather than inferred from SOFR. Additional end-to-end tests verify CLI, Python SDK, authenticated HTTP endpoints, pipelines, missing-fixing rejection, clock conflicts, source/parent tamper checks, and exact archived replay.

See [workflow and setup](RATES_WORKFLOW.md), [numerical contracts](MULTICURVE_RATES.md), [sanitized market evidence](evidence/rates-market.json), [major-currency validation](CURRENCY_VALIDATION.md), and [published-curve validation](CURVE_VALIDATION.md).
