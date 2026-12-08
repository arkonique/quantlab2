# Major-currency rates and CAD workflows

Release 0.7 retains the eight explicit currency profiles delivered in 0.6:
**USD, CAD, EUR, GBP, JPY, CHF, AUD and NZD**. Each trade remains in one
currency. The profile supplies dated research-template defaults; the numerical
engine values explicit coupons and discount/projection curves in that currency.
There is no automatic FX conversion or cross-currency swap valuation.

## Reference definitions and business dates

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

The day-count basis for an overnight observation is separate from the ACT/365F
curve-time axis and the contractual coupon accrual basis. Recognized reference
rates cannot be relabelled with another compounding denominator. Explicit custom
indices can declare their own supported basis.

The Canadian profile follows Toronto banking dates, including Family Day,
Civic Holiday, National Day for Truth and Reconciliation and Remembrance Day.
It does not substitute the TSX or US calendar. The Bank of Canada's
[CORRA methodology](https://www.bankofcanada.ca/rates/interest-rates/corra/methodology-calculating-corra/)
defines actual/365 fixed compounding and the applicable banking-day weights.
Payment lags, lookbacks and other schedule settings are template defaults that
must be checked against the trade confirmation; a loan convention is not
automatically applied to every OIS.

The calendars are versioned bounded rule projections, with source references,
known exception dates and explicit sourced overrides. New non-US calendars do
not claim a universally verified future holiday schedule. JPY ends before the
unvalidated equinox-rule century extension; NZD ends at the last year in the
published Matariki table. A trade beyond the declared calendar boundary rejects
unless the caller supplies an appropriate explicit custom calendar. Emergency
closures and future legal changes require a version update or sourced override.

The UK template includes known Jubilee, funeral and coronation exceptions;
Sydney includes the specifically declared 2026/2027 ANZAC substitutes. TARGET
does not invent substitute holidays when its fixed closing dates fall on a
weekend. The US government-securities and SOFR calendars retain their distinct
2026 Good Friday behavior.

## NZD reference and calendar identity

`NZD-NZIONA` uses the RBNZ official cash rate by its reference-rate definition.
This is an explicit exception to the general distinction between a policy target
and an overnight transaction benchmark. Section 10.3.12 of the
[2021 ISDA Definitions](https://www.sc.com/en/uploads/sites/66/content/docs/2021-ISDA-Interest-Rate-Derivatives-Definitions-as-of-30-September-2021.pdf)
defines that identity. The [CFTC-filed contract Rule 1364](https://www.cftc.gov/sites/default/files/filings/orgrules/24/01/rules01122410781.pdf)
also names OCR as the floating input. An OCR Compound Index level, a realized
NZONIA rate and an overnight interbank transaction average remain distinct
record types and are not substituted for the daily input.

The default `NZD_NZFMA` calendar reflects the current NZBD convention: Auckland
and Wellington regional anniversaries are business days from 2026. The legacy
calendar includes both regional anniversaries before 2026. This follows the
[NZFMA guidance](https://www.nzfma.org/download/169338/NZBD%20FAQs%20-%20updated%2014.11.2025%20compare%2001.09.2025.pdf)
and the [2026 ASX clearing calendar notice](https://www.asxonline.com/content/asxonline/public/notices/2026/march/0317.26.03.html).
`NZD_WELLINGTON` remains an explicit regional calendar choice for a contract
that actually specifies it.

## Dashboard and terminal

**Rates** opens with CAD selected. Choose another currency to inspect its profile
and generate a dated fixed/overnight template. **Published curve** loads a saved
same-currency Eurex/BoE discount snapshot; **Supplied quotes** fits actual supplied
instruments. Loaded and calibrated parents are labelled separately. A loaded
parent supports dated valuation and zero-curve risk; quote-refit risk requires a
calibrated instrument set. The source preview shows at most the first/last 20
nodes while every source knot remains saved. The Eris public bundle remains USD
SOFR; selecting CAD does not convert a foreign curve into CAD.

Current free published-curve coverage is separate from fixing availability:

| Currency | Published discount input in 0.7 | Remaining market-data boundary |
|---|---|---|
| USD | Eurex SOFR; existing Eris model bundle | Source outputs are not executable quote bands; Eris anonymous access retires 2027-01-01 |
| EUR | Eurex ESTR; four separately identified EURIBOR projection curves | Projection/collateral context remains declared; no independent term/basis bid/ask validation |
| GBP | Eurex SONIA; separate BoE short/whole fitted SONIA OIS spot curves | The two BoE fits are not stitched; fractional-year coordinates remain explicit |
| JPY | Eurex TONAR, normalized as `JPY-TONA` | Source clearing curve is not independent market-par calibration |
| CHF | Eurex SARON | Missing current realized fixings remain a separate blocker |
| CAD | Public Atlantis CORRA model discount curve, 32 points from 3M–30Y | Personal research; vendor-modelled nodes support valuation and zero-curve risk, not independent par-quote calibration |
| AUD | No verified usable free complete AONIA publication found | Sparse public trades/futures do not establish the full OIS curve |
| NZD | No verified usable free complete OCR/NZIONA publication found | Ordinary BKBM swaps and realized NZONIA are different inputs |

`published_rates_curve` converts and rolls complete grids in C++, with actual
receipt cutoffs, a default seven-calendar-day source-age limit and no automatic
extrapolation. Exact identities, source zero conventions, maturity bounds,
projection binding and commands are in [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md).
No trial or paid request was used to satisfy the current free-only data scope.

Profiles can be inspected without fetching market data:

```powershell
python -m quantlab instrument rate_profile --params '{"currency":"CAD"}'
python -m quantlab instrument rate_profiles
```

A supplied calibration is anchored by `rate_selection.currency`,
`rate_selection.valuation_time` and optional `rate_selection.valuation_date`:

```powershell
python -m quantlab run multicurve_bootstrap --file YOUR_CAD_QUOTES.json --rate-selection '{"currency":"CAD","valuation_time":"2026-12-06T20:00:00Z"}'
python -m quantlab run multicurve_swap --rate-curve-fit ACCEPTED_CAD_FIT_ID --dated-trade YOUR_CAD_TRADE.json
python -m quantlab run multicurve_quote_risk --rate-curve-fit ACCEPTED_CAD_FIT_ID --dated-trade YOUR_CAD_TRADE.json --params '{"bump":0.0001}'
python -m quantlab reproduce EXPERIMENT_ID
```

The displayed instant is an example anchor. Replace it with a valid knowledge
cutoff for the actual supplied quotes and fixing receipts. A dated trade declares
its top-level `currency`; omitted currency preserves the earlier USD contract.
The selected parent must share that currency and model valuation date, and must
have been available by the declared valuation instant. Currency cannot be
overridden separately on an individual leg. Recognizable foreign currency or
benchmark identities reject instead of being renamed.

For example, the following **hypothetical contract terms** define a CAD trade;
the fixed coupon is a contract input, not an observed fair market quote:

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

## Fixings, forward curves and your own provider

The additional official adapters have separate catalog and validation states:

| Adapter | Reference input |
|---|---|
| `boc_corra` | Bank of Canada CORRA observations for `CAD-CORRA` |
| `boc_corra_index` | Bank of Canada CORRA Compounded Index for independent realized-accrual checks |
| `ecb_estr` | ECB euro short-term rate observations for `EUR-ESTR` |
| `boe_sonia` | Bank of England public statistical SONIA observations for `GBP-SONIA` |
| `boj_tona` | Bank of Japan uncollateralized overnight call-rate observations for `JPY-TONA` |
| `snb_saron` | Exact SNB `zirepo/D0(H0)` secondary historical SARON closing fixings; supplied precision retained, current coverage incomplete |
| `rba_aonia` | RBA actual overnight cash-rate observations for `AUD-AONIA` |
| `rbnz_nziona` | RBNZ OCR observations, the defined daily input for `NZD-NZIONA` |
| `bis_nziona` | BIS's separately identified daily NZ OCR series, with original RBNZ publisher and weekly publication lag retained |
| `dbnomics_aonia` | DBnomics republication of the exact RBA `F1/FIRMMCRID` daily actual overnight cash rate |

Actual bounded fetches passed for CORRA, the CORRA index, ESTR, SONIA, TONA,
DBnomics AONIA and BIS NZ OCR in the prior currency delivery. Direct AUD and NZD
workbook access failures remain distinct from those named secondary sources.
Release 0.7 adds exact SNB H0 historical SARON acquisition, with the date and
correction limitations below. A successful source request does not prove current
coverage. [Current validation](VALIDATION.md) retains dated results.

The public BoE statistical history has its own publication delay. Conservative
snapshot receipt never manufactures an earlier original availability time.

Official fixing adapters retain exact index/tenor/date identities, numeric
precision, actual retrieval time and provider source identity. Connection setup
retains research/storage/display choices. Adapter availability and a successful
bounded fetch are separate states; the current per-provider results are in
[live validation](LIVE_VALIDATION.md). Keys and other provider credentials belong
in masked setup, including when the provider issues a free key.

Historical overnight observations establish realized accruals. They do not
establish today's full OIS discount curve, a forward-looking term rate or a basis
quote. The public Eris input supplies a specifically modelled USD bundle; 0.7 also loads
the published Eurex/BoE grids above. Par instrument calibration still requires
actual supplied deposit/OIS/term/basis quotes with declared currency, date anchor
and knowledge cutoff. CAD has a connected personal-use model curve in 0.11.2;
full free AUD/NZD OIS curves remain unverified in the checked sources.
Hypothetical examples and independent synthetic calibration targets remain
labelled as such.

Licensed/authorized providers can use the existing masked `custom_rest` setup
or typed fixing import. Records require the exact benchmark, tenor, fixing date,
decimal value, observed availability and source assertions. Bind snapshot IDs
with `--fixing-datasets ID1,ID2` or `fixing_dataset_ids` in the SDK/API. Declared
provider semantics remain labelled; raw/record hashes and historical cutoff
enforcement are verified. Missing, late, conflicting or wrong-index required
fixings reject. A Japanese or New Zealand local fixing date can begin on the
previous UTC date; the conservative date guard retains that distinction without
inventing an intraday publication timestamp.

## SARON historical coverage in 0.7

Patch 0.11.1 supplies all fourteen administrator correction dates as a separate
verified free source, `six_saron_corrections`. Select it alongside SNB history;
the original SNB data remains unchanged. Current exact-history access is still
unresolved. [Repair, verification and remaining limits](RATES_DATA_REPAIR.md).

`snb_saron` now selects exact SNB cube `zirepo`, dimension `D0`, member `H0`:
SARON close of trading, benchmark ISIN `CH0049613687`, original publisher SIX
Index Ltd. It is the final 18:00 Europe/Zurich closing fixing, distinct from
intraday values, other repo tenors and SARON compounded-rate indices. Official
metadata and raw snapshots are pinned and retained. The source's up to six
percentage decimal places are preserved before division by 100; no two-decimal
monetary-policy display is substituted.

The received full-history snapshot has **6,903 eligible observations from
1999-06-30 through 2026-11-13**. It omits **14 dates listed in the administrator's
2019 correction notice**. These missing entries are reported, not filled or
reconstructed. Pre-official values are excluded. The last observation is stale
for current realized coupons: actual receipt in December does not make the last
fixing a December rate. The source row in **Data** shows its latest fixing date
and a stale marker independently of connectivity status.

A current, complete SIX closing-series acquisition remains under research. No
closing-fixing completeness, original publication vintage or universal derived-use
entitlement is asserted. For a CHF leg requiring an absent/late past fixing,
valuation rejects. An exact December 4 Eurex SARON discount curve can support
future forecasting in its domain, but cannot fill missing realized SARON.

The [public SIX reference page](https://indexdata.six-group.com/pro/swiss_reference_rates/reference_rates.html)
exposes a historical-file manifest. In this installation the direct file request
returned an HTML shell and the page's anonymous report-download API returned
HTTP 403. A public manifest flag alone therefore does not establish a usable
verified current automated feed.

[SNB exact history](https://data.snb.ch/en/topics/ziredev/cube/zirepo),
[SIX methodology](https://www.six-group.com/dam/download/market-data/indices/swiss-reference-rates/six-methodology-swiss-reference-rates-rules-en.pdf)
and [the administrator's correction notice](https://www.six-group.com/dam/download/market-data/news/exfeed-messages/2019/exfeed-message-2019-11.pdf)
remain attached source references. SIX use/licensing terms still apply to the
republished data; public historical access is not a blanket commercial or
curve-building licence.

## Evidence and remaining scope

The four instrument/calibration rate methods and new published-curve loader execute C++20. Python translates explicit dated
conventions and retains source, currency/profile, parent and executable lineage.
Replay uses the archived numerical inputs and verifies the saved dependencies;
an updated calendar does not silently change a prior valuation.

Independent comparisons cover currency day counts, business dates, realized and
future overnight amounts, term/basis calibration and quote refits. The final
counts and actual public-data acceptance are retained in [validation](VALIDATION.md)
and [rates evidence](RATES_VALIDATION.md). A numerical reference test and a fetched
official rate do not certify every provider's complete live forward curve.

Cross-currency swaps, FX conversion/hedging, collateral switching, XVA and
universal legal convention certification remain separate capabilities. The
accepted historical-security-data limits and deferred iOS delivery are unchanged.
See [workflow](RATES_WORKFLOW.md) and [model coverage](MODEL_COVERAGE.md).
