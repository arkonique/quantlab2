# E1 Rates-Data Repair Record

This record documents the E1 rates-data repairs delivered in v0.11.1 and v0.11.2 (and carried forward into QuantLab2 v2.11.1), addressing only the first item in [KNOWN_ISSUES.md](KNOWN_ISSUES.md). It introduces no new numerical models and leaves all other issue scopes unchanged.

## Fixed: Fourteen Historical SARON Omissions

SIX Exfeed Message 11/2019 publishes all fourteen historical SARON closing rates missing from the raw SNB series under exact ISIN `CH0049613687`. Both PDF pages and every entry in the SARON column were visually verified, producing a reviewed static transcription bound strictly to the administrator PDF SHA256 `af95fb70aa3ff0eff385f4e6d87f23c9705490e404d3ab6b1cf9a2adb617f524` (rather than an arbitrary runtime PDF parser).

The no-key adapter `six_saron_corrections` archives the original administrator PDF bytes in the user's private snapshot and retains each published percentage verbatim prior to `Decimal` conversion. Those fourteen observations remain separate from SNB's raw `H0` snapshots, and actual receipt governs availability rather than inventing a contemporaneous timestamp from the 2019 notice date.

To apply them, locate `six_saron_corrections` under **Sources**, then in **Rates** choose CHF and bind the correction snapshot alongside the SNB fixing snapshot. Because these fourteen records are static historical corrections ending in 2012, they are never treated as a current daily feed, and coupons referencing dates prior to the built-in calendar horizon still require an explicitly supplied calendar.

Live source verification passed 36 assertions covering all fourteen independent percentage conversions, fixing selection, missing-fixing rejection, a native C++20 source-bound coupon calculation, and exact archived replay—leaving original SNB snapshots untouched ([repair evidence](evidence/saron-corrections.json)).

## Accepted Limitations: Current Exact SARON and Full AUD/NZD OIS

Following the v0.11.1 and v0.11.2 investigations, both current exact SARON fixing acquisition and full free AUD/NZD OIS curve coverage were formally accepted as documented limitations and closed as active gap-filling tasks. The fourteen historical SARON corrections and the connected personal-use CAD model curve remain active and supported.

A fresh download from the exact SNB `zirepo/H0` endpoint still returns 6,903 observations terminating on 2026-11-13, while its documented recent-date JSON query yields no values—confirming an upstream SNB snapshot boundary rather than local date filtering. Although SIX advertises delayed historical SARON downloads as free (with distinct terms for the first 24 hours), the legacy official CSV URL redirects to an HTML landing page and the public IndexData endpoint returns HTTP 403 from this installation. Current exact SARON history is therefore an automated access/integration blocker here—**not an established paywall**—and rounded two-decimal SNB policy rates are never substituted for the exact closing fixing.

## CAD, AUD, and NZD Curve Findings

### CAD Personal-Use Model Curve

The bounded public-source check located the no-key Atlantis CAD CORRA discount curve export: 32 vendor-modelled discount factors from 3M through 30Y, dated 2026-12-04. Because the smoothing methodology and node grid are vendor-defined—and neither original publication time nor collateral conventions are independently established—these nodes represent a vendor model rather than executable par quotes.

Following user authorization for personal research use, v0.11.2 connected `atlantis_cad_ois` as a no-key source. Live ingestion retained all 32 exported nodes and passed 20 checks covering C++20 source-bound loading, an independently verified swap PV, and exact archived replay for the 2026-12-04 snapshot ([live CAD evidence](evidence/personal-cad-curve.json)). Source attribution and redistribution notices are archived intact, and personal-use configuration asserts no broader redistribution rights.

### Bounded AUD and NZD Free-Source Checks

Bounded verification of public AUD and NZD rate sources identified genuine numeric data while preserving the strict distinction between those instruments and a complete OIS discount curve:

- **AUD (ASX cash-rate futures):** ASX's documented rate-tracker CSV returned 18 monthly cash-futures implied yields spanning December 2026 through May 2028 (dated 2026-12-04, starting at 4.845% and ending at 4.300%). Because these contracts reference the monthly simple average interbank overnight cash rate quoted as 100 minus yield, they are short-end futures inputs whose averaging and convexity conventions cannot be silently equated with compounded AONIA OIS conventions.
- **NZD (NZFMA, RBNZ B2, Business Borrowing):** NZFMA lists BKBM, 1-year and 3-year ordinary swaps, and the OCR compound index as free delayed products while keeping real-time OIS paid. RBNZ Table B2 documents 1/2/3/4/5/7/10/15-year swaps referencing the **90-day bank-bill rate** rather than NZIONA; its public numeric table for 2026-12-04 reported an OCR of 2.75% and a 90-day bill rate of 3.28%, while the linked workbook returned HTTP 403 (so no current workbook IRS values are claimed). Business Borrowing likewise published a free 2026-12-03 curve and BKBM data without identifying a full OCR/NZIONA OIS quote set.
- **Public DTCC transaction reports:** The retained 2026-12-04 DTCC cumulative rates audit contains 28 AUD and 8 NZD same-currency OIS rows, narrowing to 19 AUD and 4 NZD non-package candidates. Unreconciled lifecycle chains, sparse maturity coverage, and missing contractual conventions prevent using these rows as accepted quotes for a complete curve.

These checks establish the coverage boundary of the inspected free sources without claiming that no other free source exists anywhere. Supplied-instrument calibration (`multicurve_bootstrap`) and official/secondary historical fixing workflows remain fully operational for AUD and NZD.

See [bounded access and coverage evidence](evidence/rates-free-coverage-check.json) and [AUD/NZD observations and source hashes](evidence/aud-nzd-free-coverage.json).

## Primary Sources

- [SIX correction notice](https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf)
- [SIX SARON page and access FAQ](https://www.six-group.com/en/market-data/indices/switzerland/saron.html)
- [Exact SNB H0 history](https://data.snb.ch/en/topics/ziredev/cube/zirepo)
- [Atlantis documented API](https://atlantisdatasolutions.com/api) and [terms](https://atlantisdatasolutions.com/terms-of-service)
- [NZFMA data products](https://www.nzfma.org/nzdata/)
- [ASX cash-futures contract specification](https://www.asx.com.au/markets/trade-our-derivatives-market/overview/interest-rate-derivatives/short-term-derivatives) and [RBA rate tracker](https://www.asx.com.au/markets/trade-our-derivatives-market/futures-market/rba-rate-tracker)
- [ASX documented numeric rate-tracker data](https://www.asx.com.au/content/dam/asx/data/yield_curve.csv)
- [RBNZ B2 data and instrument definitions](https://www.rbnz.govt.nz/statistics/series/exchange-and-interest-rates/wholesale-interest-rates)
- [Business Borrowing public curve](https://businessborrowing.co.nz/) and [BKBM forward definition](https://businessborrowing.co.nz/forwards)
