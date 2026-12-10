# Major-Currency Rates and CAD Workflows

QuantLab2 supports eight explicit single-currency rate profiles: **USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD**. Every trade and curve parent belongs to a single currency. Each profile supplies dated research-template defaults, while the native C++20 compute engine (`quantlab-core.exe`) values explicit coupons and discount or projection curves strictly within that currency. Single-currency rates workflows do not perform automatic FX conversion or cross-currency swap valuation; spot-FX consolidation and attribution for cash/share paper accounts are handled separately in [FX portfolios](FX_PORTFOLIOS.md) and [ledger FX attribution](FX_LEDGER_ATTRIBUTION.md).

## Reference Definitions and Business Dates

| Currency | Overnight reference identity | Reference accrual basis | Default observation calendar | Calendar coverage |
|---|---|---|---|---|
| USD | `USD-SOFR` | ACT/360 | `US_SOFR` | 2018–2100 |
| CAD | `CAD-CORRA` | ACT/365 Fixed | `CAD_TORONTO` | 2018–2100 |
| EUR | `EUR-ESTR` | ACT/360 | `EUR_TARGET` | 2018–2100 |
| GBP | `GBP-SONIA` | ACT/365 Fixed | `GBP_LONDON` | 2018–2100 |
| JPY | `JPY-TONA` | ACT/365 Fixed | `JPY_TOKYO` | 2018–2099 |
| CHF | `CHF-SARON` | ACT/360 | `CHF_ZURICH` | 2018–2100 |
| AUD | `AUD-AONIA` | ACT/365 Fixed | `AUD_SYDNEY` | 2018–2100 |
| NZD | `NZD-NZIONA` | ACT/365 Fixed | `NZD_NZFMA` | 2018–2052 |

The overnight observation day-count basis is tracked separately from both the ACT/365F curve-time axis and the contractual coupon accrual basis. Recognized reference rates cannot be relabelled with a different compounding denominator, though explicit custom indices may declare their own supported basis.

The Canadian profile follows Toronto banking dates—including Family Day, Civic Holiday, National Day for Truth and Reconciliation, and Remembrance Day—rather than substituting the TSX or a US holiday calendar. Actual/365 Fixed compounding and banking-day weights follow the Bank of Canada's [CORRA methodology](https://www.bankofcanada.ca/rates/interest-rates/corra/methodology-calculating-corra/). Payment lags, lookbacks, and other schedule parameters are template defaults that must be verified against the actual trade confirmation; a loan convention is never applied automatically to every OIS.

Built-in calendars are versioned, bounded rule projections paired with source references, known exception dates, and explicit sourced overrides rather than claims to universally verified future holiday schedules. `JPY_TOKYO` stops at 2099 prior to the unvalidated century extension of equinox rules, and `NZD_NZFMA` stops at 2052, the final year in the published Matariki table. Trades extending beyond a declared calendar boundary are rejected unless the caller supplies an explicit custom calendar, and emergency closures or future statutory changes require either a version update or a sourced override.

Known historical and declared exceptions are built into the templates: the UK calendar includes Jubilee, state funeral, and coronation closures; Sydney includes the declared 2026 and 2027 ANZAC Day substitutes; TARGET never invents substitute holidays when fixed closing dates fall on a weekend; and the US government-securities and SOFR calendars preserve their distinct 2026 Good Friday behavior.

## NZD Reference and Calendar Identity

By reference-rate definition, `NZD-NZIONA` uses the RBNZ Official Cash Rate (OCR)—an explicit exception to the usual distinction between a policy target and a transaction-based overnight benchmark. Both Section 10.3.12 of the [2021 ISDA Definitions](https://www.sc.com/en/uploads/sites/66/content/docs/2021-ISDA-Interest-Rate-Derivatives-Definitions-as-of-30-September-2021.pdf) and [CFTC-filed contract Rule 1364](https://www.cftc.gov/sites/default/files/filings/orgrules/24/01/rules01122410781.pdf) specify OCR as the floating input. The OCR Compound Index level, realized NZONIA rate, and overnight interbank transaction average remain separate record types and are never substituted for the daily input.

The default `NZD_NZFMA` calendar reflects the current NZBD regime, under which Auckland and Wellington regional anniversaries become business days starting in 2026 (while the legacy pre-2026 schedule retains both anniversaries), consistent with [NZFMA guidance](https://www.nzfma.org/download/169338/NZBD%20FAQs%20-%20updated%2014.11.2025%20compare%2001.09.2025.pdf) and the [2026 ASX clearing calendar notice](https://www.asxonline.com/content/asxonline/public/notices/2026/march/0317.26.03.html). Contracts that explicitly specify Wellington regional holidays can still select `NZD_WELLINGTON`.

## Dashboard and Terminal Workflows

The **Rates** workspace opens with CAD selected. Switching currencies lets you inspect that currency's profile and generate a dated fixed/overnight trade template. Within the workspace, **Published curve** loads a saved same-currency discount snapshot (Eurex, Bank of England, or Atlantis CAD), whereas **Supplied quotes** bootstraps a curve from caller-supplied instruments. Loaded and calibrated parents carry separate labels: a loaded parent supports dated valuation and zero-curve risk, while market-quote refit risk requires a calibrated instrument set. To keep the interface responsive, the source preview renders at most the first and last 20 nodes while storing the full knot grid in the underlying snapshot. The public Eris bundle remains strictly USD SOFR—selecting CAD never rebinds or converts a foreign curve.

Free published-curve coverage is tracked independently from overnight fixing availability:

| Currency | Free published discount input | Remaining market-data boundary |
|---|---|---|
| USD | Eurex SOFR; existing Eris model bundle | Source outputs are not executable quote bands; Eris anonymous access retires 2027-01-01 |
| EUR | Eurex ESTR; four separately identified EURIBOR projection curves | Projection and collateral context remain declared; no independent term or basis bid/ask validation |
| GBP | Eurex SONIA; separate BoE short and whole fitted SONIA OIS spot curves | The two BoE fits are never stitched; fractional-year coordinates remain explicit |
| JPY | Eurex TONAR, normalized as `JPY-TONA` | Clearing-curve output is not an independent market-par calibration |
| CHF | Eurex SARON | Incomplete current realized SARON fixings remain a separate blocker |
| CAD | Public Atlantis CORRA model discount curve (32 points, 3M–30Y) | Personal research only; vendor-modelled nodes support valuation and zero-curve risk, not independent par-quote calibration |
| AUD | No verified usable free complete AONIA publication found | Sparse public trades and cash-rate futures do not establish a full OIS curve |
| NZD | No verified usable free complete OCR/NZIONA publication found | Ordinary BKBM swaps and realized NZONIA are distinct inputs |

The `published_rates_curve` method converts and rolls complete grids in C++20 (`quantlab-core.exe`), enforcing actual receipt cutoffs, a default seven-calendar-day source-age limit, and no automatic extrapolation. Full curve identities, source zero conventions, maturity bounds, projection bindings, and CLI commands are documented in [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md). No paid or time-limited trial feeds were used to satisfy the free-data scope.

You can inspect currency profiles directly without fetching market data:

```powershell
python -m quantlab instrument rate_profile --params '{"currency":"CAD"}'
python -m quantlab instrument rate_profiles
```

Supplied-quote calibrations are anchored by `rate_selection.currency`, `rate_selection.valuation_time`, and an optional `rate_selection.valuation_date`:

```powershell
python -m quantlab run multicurve_bootstrap --file YOUR_CAD_QUOTES.json --rate-selection '{"currency":"CAD","valuation_time":"2026-12-06T20:00:00Z"}'
python -m quantlab run multicurve_swap --rate-curve-fit ACCEPTED_CAD_FIT_ID --dated-trade YOUR_CAD_TRADE.json
python -m quantlab run multicurve_quote_risk --rate-curve-fit ACCEPTED_CAD_FIT_ID --dated-trade YOUR_CAD_TRADE.json --params '{"bump":0.0001}'
python -m quantlab reproduce EXPERIMENT_ID
```

The valuation instant above is an illustrative anchor; replace it with a valid knowledge cutoff for the supplied quotes and fixing receipts. Every dated trade declares a top-level `currency` (omitting it preserves the legacy USD contract). The bound curve parent must match that currency and model valuation date and must have been available by the declared valuation instant. Individual legs cannot override the trade's currency, and recognizable foreign currency or benchmark identifiers are rejected rather than renamed.

The following **hypothetical contract terms** illustrate a CAD swap (the 3% fixed coupon is an example contract input, not an observed market quote):

```json
{
  "currency":"CAD",
  "valuation_time":"2026-12-06T20:00:00Z",
  "notional":1000000,
  "legs":[
    {"kind":"fixed","direction":"pay","start":"2027-01-04","end":"2028-01-04","rate":0.03},
    {"kind":"overnight","direction":"receive","start":"2027-01-04","end":"2028-01-04","index":"CAD-CORRA"}
  ]
}
```

## Fixings, Forward Curves, and Custom Providers

Official and secondary fixing adapters maintain separate catalog and live-validation states:

| Adapter | Reference input |
|---|---|
| `boc_corra` | Bank of Canada CORRA observations for `CAD-CORRA` |
| `boc_corra_index` | Bank of Canada CORRA Compounded Index for independent realized-accrual checks |
| `ecb_estr` | ECB euro short-term rate observations for `EUR-ESTR` |
| `boe_sonia` | Bank of England public statistical SONIA observations for `GBP-SONIA` |
| `boj_tona` | Bank of Japan uncollateralized overnight call-rate observations for `JPY-TONA` |
| `snb_saron` | Exact SNB `zirepo/D0(H0)` secondary historical SARON closing fixings; supplied precision retained, current coverage incomplete |
| `six_saron_corrections` | Verified transcription of the 14 historical SARON closing rates published in SIX Exfeed Message 11/2019 |
| `rba_aonia` | RBA actual overnight cash-rate observations for `AUD-AONIA` |
| `rbnz_nziona` | RBNZ OCR observations, the defined daily input for `NZD-NZIONA` |
| `bis_nziona` | BIS's separately identified daily NZ OCR series, retaining the original RBNZ publisher and weekly publication lag |
| `dbnomics_aonia` | DBnomics republication of the exact RBA `F1/FIRMMCRID` daily actual overnight cash rate |

Bounded fetches passed for CORRA, the CORRA index, ESTR, SONIA, TONA, DBnomics AONIA, BIS NZ OCR, SNB historical SARON, and the SIX historical SARON corrections; direct RBA and RBNZ workbook fetch failures remain tracked separately from those secondary sources. Because a passing source request does not guarantee current coverage, dated per-provider results are retained in [VALIDATION.md](VALIDATION.md) and [LIVE_VALIDATION.md](LIVE_VALIDATION.md). In particular, the public BoE statistical series carries its own publication delay, and conservative snapshot receipt timestamps never manufacture an earlier original availability time.

Every official fixing adapter preserves exact index, tenor, and date identities alongside full numeric precision, actual retrieval time, and provider provenance, while connection settings in **Setup** record permitted research, storage, and display usage. Any provider credentials—including free API keys—belong strictly in masked setup storage.

Historical overnight fixings establish realized accruals only; they do not supply today's full OIS discount curve, forward-looking term rates, or basis spreads. While public inputs cover the Eris USD bundle, Eurex and BoE grids, and the personal-use Atlantis CAD model curve, independent par-instrument calibration still requires actual supplied deposit, OIS, term, or basis quotes with an explicit currency, date anchor, and knowledge cutoff. Full free AUD and NZD OIS curves remain unverified in the checked public sources, and synthetic calibration targets remain explicitly labelled as synthetic.

Users with licensed or authorized feeds can ingest data via masked `custom_rest` connections or typed fixing JSON imports (`import-json`). Each record must declare its exact benchmark, tenor, fixing date, decimal value, observed availability, and source assertions. Saved snapshot IDs bind through `--fixing-datasets ID1,ID2` or `fixing_dataset_ids` in the SDK and API. Raw and record hashes as well as historical cutoff enforcement are verified automatically, while declared vendor semantics remain explicitly labelled. Any missing, late, conflicting, or wrong-index required fixing rejects valuation. Because a Japanese or New Zealand local fixing date can begin on the preceding UTC calendar day, the conservative date guard accommodates that offset without inventing an intraday publication timestamp.

## SARON Historical Coverage and Limits

The `snb_saron` adapter reads exact SNB cube `zirepo`, dimension `D0`, member `H0`—the final 18:00 Europe/Zurich SARON closing fixing (benchmark ISIN `CH0049613687`, original publisher SIX Index Ltd), distinct from intraday rates, other repo tenors, and SARON compounded-rate indices. Official metadata and raw snapshots are pinned and archived, preserving up to six percentage decimal places prior to division by 100 rather than substituting two-decimal monetary-policy displays.

The received full-history SNB snapshot contains **6,903 eligible observations spanning 1999-06-30 through 2026-11-13**, excludes pre-official values, and omits **14 dates listed in the administrator's 2019 correction notice**. Those fourteen missing dates are supplied separately by the verified no-key `six_saron_corrections` source (introduced in v0.11.1), which you can select alongside the SNB snapshot without modifying the original SNB data; see [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md) for the full verification record.

Even with the fourteen historical corrections supplied, the SNB series remains stale for current realized coupons: receiving the file later does not turn the 2026-11-13 value into a current rate, and **Data** flags the latest fixing date and stale status independently of connectivity. On the [public SIX reference page](https://indexdata.six-group.com/pro/swiss_reference_rates/reference_rates.html), the direct file link returned an HTML shell and the anonymous report-download API returned HTTP 403 from this installation, so a public manifest flag does not establish an automated current feed. Current exact SARON closing coverage is therefore an accepted limitation: valuation rejects any CHF leg that requires a missing or late past fixing, and while the Eurex SARON discount curve supports future forecasting within its domain, it cannot backfill missing realized SARON observations.

Primary source documentation remains attached for reference—[SNB exact history](https://data.snb.ch/en/topics/ziredev/cube/zirepo), [SIX methodology](https://www.six-group.com/dam/download/market-data/indices/swiss-reference-rates/six-methodology-swiss-reference-rates-rules-en.pdf), and [the administrator's correction notice](https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf)—and SIX licensing terms continue to govern republished data.

## Execution Architecture, Evidence, and Scope

All four dated instrument/calibration methods (`overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap`, `multicurve_quote_risk`) and the published-curve loader (`published_rates_curve`) execute in the native C++20 engine (`quantlab-core.exe`). The Python host layer handles dated schedule translation and records source, currency profile, parent curve, and executable lineage. Archived replay verifies those saved dependencies and reruns the stored numerical inputs directly, ensuring that a later calendar update never alters a historical valuation.

Independent reference suites check currency day counts, business calendars, realized and projected overnight amounts, term/basis calibration, and full quote-refit risk. Final counts and public-data acceptance results are documented in [VALIDATION.md](VALIDATION.md) and [RATES_VALIDATION.md](RATES_VALIDATION.md); neither synthetic reference checks nor official fixing fetches certify live forward curves from external providers.

Cross-currency swaps, FX hedge valuation, collateral switching, XVA, and universal legal convention certification remain outside single-currency rates scope, alongside the accepted historical-security-data limits and deferred iOS delivery. See [RATES_WORKFLOW.md](RATES_WORKFLOW.md) and [MODEL_COVERAGE.md](MODEL_COVERAGE.md) for operational setup and broader method coverage.
