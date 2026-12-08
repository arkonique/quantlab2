# E1: rates-data repair through 0.11.2

This record addresses only the first issue in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).
It adds no numerical model and does not change any other issue's scope.

## Fixed: fourteen historical SARON omissions

SIX Exfeed Message 11/2019 publishes all fourteen missing SARON closing rates,
with the exact ISIN CH0049613687. Both PDF pages and the SARON column were
visually checked. The correction table is a reviewed transcription, bound to
the actual administrator PDF SHA256
`af95fb70aa3ff0eff385f4e6d87f23c9705490e404d3ab6b1cf9a2adb617f524`.
It is not a runtime parser for arbitrary PDFs.

The new no-key source `six_saron_corrections` retains the original PDF bytes in
the user's private snapshot and preserves each original percentage before
Decimal conversion. Its fourteen observations remain separate from SNB's raw
H0 history. Actual receipt controls availability; the 2019 notice date is not
invented as a contemporaneous publication timestamp.

Use **Sources** to find the correction source. In **Rates**, choose CHF and
select the correction snapshot alongside the relevant SNB fixing snapshot.
These are static historical corrections, not a current daily feed. Their 2012
last date must not be interpreted as today's SARON. Existing calendar coverage
is unchanged; an earlier historical coupon needs an explicitly supplied calendar.

The actual source check passed 36 assertions, including all fourteen independent
percentage conversions, existing fixing selection, missing-fixing rejection,
a native source-bound coupon and exact archived replay. Original SNB snapshots
were unchanged. [Repair evidence](evidence/saron-corrections.json).

## Accepted limitation: current exact SARON history

User decision after 0.11.1: retain current SARON coverage as a limitation for now.
Further SARON acquisition work is stopped; the fourteen historical corrections
remain fixed and available.

A fresh download from the exact SNB H0 endpoint still contains 6,903 observations,
ending 2026-11-13, and its documented recent-date JSON query returns no values.
This is a source-coverage limit of that SNB snapshot, not local date filtering.

SIX explicitly advertises delayed historical SARON downloads as free; its first
24 hours have different access conditions. The old official CSV link redirects
to an HTML landing page, while the public IndexData page returns HTTP 403 from
this installation. Therefore current history is an access/integration blocker
here, **not an established paywall**. No rounded SNB policy-display rate is
substituted for the exact closing fixing.

After the 0.11.2 coverage explanation, the user also accepted full AUD/NZD OIS
coverage as a limitation. Current SARON and full AUD/NZD OIS acquisition are no
longer active gap-closing tasks. CAD's connected model curve remains available.

## CAD, AUD and NZD curves

The bounded recheck found a public Atlantis CAD CORRA model-curve response:
32 discount factors, 3M through 30Y, dated 2026-12-04, returned without a key.
Its smoothing method and exported grid are vendor-defined; it is not a set of
independent executable par quotes. Original publication time and collateral
conventions are not independently established.

The user authorized personal use of public CAD data. In 0.11.2 this no-key CORRA
model-curve source is connected for personal research. The live ingestion retained
all 32 supplied nodes and passed 20 checks, including a C++ source-bound curve,
an independently checked swap PV and exact archived replay. The checked source
date is 2026-12-04. [Live CAD evidence](evidence/personal-cad-curve.json).

Source attribution and the response's redistribution notice are retained. The
curve remains a vendor model, not independent executable par quotes. Its unknown
original publication time and collateral conventions remain explicit. Personal-use
authorization does not assert broader redistribution rights.

Bounded AUD/NZD source verification is now complete for the sources below. The
checks establish useful free numeric data, while preserving the distinction
between those instruments and a full OIS curve:

- **AUD:** ASX's documented rate-tracker data returned 18 monthly cash-futures
  implied yields, December 2026 through May 2028, dated 2026-12-04. The first
  yield was 4.845% and the last 4.300%. These contracts reference the monthly
  average interbank overnight cash rate and quote 100 minus yield. They are
  short-end futures inputs, not a complete compounded AONIA OIS curve; futures
  averaging and convexity conventions must not be silently replaced by OIS
  conventions.
- **NZD:** NZFMA explicitly lists BKBM, 1- and 3-year ordinary swaps and the
  OCR compound index as free delayed products, with real-time OIS in its paid
  list. RBNZ B2 publicly documents 1/2/3/4/5/7/10/15-year IRS against the
  **90-day bank-bill rate**, not NZIONA. Its public numeric table was retrieved;
  on 2026-12-04 OCR was 2.75% and the 90-day bill rate 3.28%. The linked workbook
  returned HTTP 403 in this check, so no current workbook IRS values are claimed.
  Business Borrowing also displayed a free 2026-12-03 curve and BKBM data; its
  materials checked do not identify a full OCR/NZIONA OIS quote set.
- **Public transaction reports:** The retained 2026-12-04 DTCC audit contains
  28 AUD and 8 NZD OIS rows. Its 19 AUD and 4 NZD non-package candidates remain
  unreconciled, with sparse maturity coverage and missing contract conventions;
  they are not accepted independent quotes for a complete curve.

A complete usable free AUD/NZD OIS curve was not established by these checks.
This is the coverage boundary of the checked sources, not proof that no other
free source exists. Existing supplied-instrument calibration and official
historical fixing workflows remain usable. These findings update E1; they add
no new issue or model requirement.

[Bounded access/coverage evidence](evidence/rates-free-coverage-check.json).
[AUD/NZD observations and source hashes](evidence/aud-nzd-free-coverage.json).

## Primary sources

- [SIX correction notice](https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf)
- [SIX SARON page and access FAQ](https://www.six-group.com/en/market-data/indices/switzerland/saron.html)
- [Exact SNB H0 history](https://data.snb.ch/en/topics/ziredev/cube/zirepo)
- [Atlantis documented API](https://atlantisdatasolutions.com/api) and [terms](https://atlantisdatasolutions.com/terms-of-service)
- [NZFMA data products](https://www.nzfma.org/nzdata/)
- [ASX cash-futures contract specification](https://www.asx.com.au/markets/trade-our-derivatives-market/overview/interest-rate-derivatives/short-term-derivatives) and [RBA rate tracker](https://www.asx.com.au/markets/trade-our-derivatives-market/futures-market/rba-rate-tracker)
- [ASX documented numeric rate-tracker data](https://www.asx.com.au/content/dam/asx/data/yield_curve.csv)
- [RBNZ B2 data and instrument definitions](https://www.rbnz.govt.nz/statistics/series/exchange-and-interest-rates/wholesale-interest-rates)
- [Business Borrowing public curve](https://businessborrowing.co.nz/) and [BKBM forward definition](https://businessborrowing.co.nz/forwards)
