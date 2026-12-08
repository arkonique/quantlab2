# Dated rates and multi-curve validation

**3,051 independent reference checks passed** against QuantLib and separate cashflow/fixing calculations. [Reference evidence](evidence/multicurve-reference.json).

The final public-data run used received Eris SOFR end-of-day files and official New York Fed SOFR observations. It did not purchase data or infer a term reference index from overnight rates.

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

The realized daily SOFR product passes the official compounded-index comparison, including the index's eight-decimal endpoint rounding interval. Every used rate was observed at the declared valuation cutoff; deliberately missing or late required observations were rejected.

Cashflow checks use each provider row's stated amount/PV precision. The source normalizer independently rejects mismatched indices, fixing offsets, spreads, notionals, coupon rates, accruals, discount factors, cashflow coverage and payment dates.

The source evaluation date and the observed receipt/knowledge time are distinct. For the live fit, the frozen vendor curve was explicitly rolled to the receipt's valuation date using D(date)/D(anchor). A short zero anchor was derived from its published discount factors and labelled as derived; it is not an invented deposit quote.

Historical API replies can include revisions. No original-publication timestamp is manufactured from a fixing date or a scheduled 08:00 publication. Future calendar dates are versioned projections/custom vendor inputs, with known exceptions retained.

Independent OIS/term/basis curve tests use synthetic known targets. The actual free market acceptance run is SOFR OIS. Distinct paid term-index/basis quotes and fixing sources must be supplied explicitly; their availability is not inferred from SOFR.

The release also checks the terminal, SDK, authenticated HTTP, pipelines, missing-fixing rejection, clock conflicts, source/parent tampering and archive replay. [Workflow and setup](RATES_WORKFLOW.md), [numerical contracts](MULTICURVE_RATES.md), [sanitized market evidence](evidence/rates-market.json).
