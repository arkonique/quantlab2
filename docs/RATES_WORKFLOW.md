# Dated rates workflow and data setup

The **Rates** dashboard, terminal, SDK and authenticated API support
dated fixed, term-floating and compounded overnight legs in USD, CAD, EUR, GBP,
JPY, CHF, AUD and NZD, with OIS discount curves,
ordered projection/basis curves and full-refit quote sensitivities. Release 0.7
adds full published-grid loading to the four instrument/calibration contracts.
All five run in C++: `overnight_coupon`, `multicurve_swap`,
`multicurve_bootstrap`, `multicurve_quote_risk` and `published_rates_curve`.

The dashboard begins with CAD selected. Each trade and saved parent has one
currency. Choose **Published curve** to load a source grid or **Supplied quotes**
to calibrate instruments. Both support same-currency dated valuation; quote-refit
risk requires actual calibration instruments and rejects a published-grid parent. Inspect template defaults
with `python -m quantlab instrument rate_profile --params '{"currency":"CAD"}'`.
[Currency profiles, Canadian calendars and limits](CURRENCY_RATES.md) describe
the exact local reference definitions, projection bounds and source distinctions.

## Free data and connection setup

Configure these sources in **Setup**. They need no API key, but
research/storage/display choices are retained like other connections:

| Source | Saved inputs |
|---|---|
| `eurex_curves` | Published USD SOFR, EUR ESTR, GBP SONIA, JPY TONAR and CHF SARON discount grids; four exact EURIBOR projection identities remain separate |
| `boe_ois_curve` | Separate short/whole fitted GBP SONIA OIS spot grids from the current-month bundle |
| `eris_sofr` | Exact-date public par coupons, fixed/overnight cashflows, daily model discounts and holiday tables |
| `nyfed_sofr_fixings` | Official SOFR rates converted from percent to annualized decimal ACT/360 |
| `nyfed_sofr_index` | Official compounded index and backward-looking averages, with their published rounding |
| `boc_corra` / `boc_corra_index` | CORRA rates and a separately typed official compounded index |
| `ecb_estr` | Official ECB euro short-term rate observations |
| `boe_sonia` | Public BoE statistical SONIA observations, with their publication delay |
| `boj_tona` | Official Bank of Japan overnight uncollateralized call-rate observations |
| `snb_saron` | Exact historical SNB `zirepo/D0(H0)` SARON close, preserving supplied precision; received coverage ends 2026-11-13 with known correction omissions |
| `rba_aonia` | Actual RBA overnight cash-rate observations, distinct from its policy target |
| `rbnz_nziona` | RBNZ OCR observations used by the NZIONA reference definition |

Each adapter has its own catalog/live-query state; an entry does not establish
that every bounded request passed or that a connected series is current. The
SNB exact H0 snapshot has 6,903 eligible observations, 1999-06-30–2026-11-13, and
omits 14 known correction dates. It is not a current complete SIX fixing feed.
Rounded policy displays and missing rates are not substituted.
[Currency definitions and SARON limits](CURRENCY_RATES.md),
[published source identities](PUBLISHED_CURVES.md), and
[validation evidence](VALIDATION.md) retain those distinctions.

The current data decision is free sources only. No verified usable free full
CAD/AUD/NZD OIS publication was found. DTCC's observed transaction candidates do
not establish a complete curve or all cashflow/lifecycle/collateral conventions.
No paid or time-limited trial feed was used to satisfy free coverage.

Eris's [public file guide](https://www.erisfutures.com/index.php/forum/ftp-site-guide)
and the New York Fed's [SOFR methodology](https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates)
identify the inputs and conventions. Public access does not imply executable
quotes or unrestricted redistribution. Private source tables stay in local state;
release evidence exports aggregate diagnostics.

```powershell
python -m quantlab fetch eris_sofr
python -m quantlab fetch nyfed_sofr_fixings --params '{"start_date":"2026-11-01","end_date":"2026-12-04"}'
python -m quantlab fetch nyfed_sofr_index --params '{"start_date":"2026-11-01","end_date":"2026-12-04"}'
python -m quantlab run multicurve_bootstrap --dataset ERIS_DATASET_ID
python -m quantlab run multicurve_swap --rate-curve-fit ACCEPTED_FIT_ID --dated-trade YOUR_TRADE.json
python -m quantlab reproduce EXPERIMENT_ID
```

An Eris request without `date` selects the latest observed file date. An explicit
date requests that exact four-file bundle; missing files fail instead of falling
back to another date. The current files cover par tenors from one day to 50 years.
The forward-start quotes do not independently determine discounting before spot;
the builder labels its short zero anchor as derived from the provider discount
factor. It does not call that anchor an observed deposit.

## Load a complete published curve

```powershell
python -m quantlab connect eurex_curves
python -m quantlab fetch eurex_curves --params '{"currency":"EUR"}'
python -m quantlab run published_rates_curve --dataset ESTR_DATASET_ID --rate-selection '{"currency":"EUR"}' --params '{"query_times":[0.25,1,5]}'
python -m quantlab run multicurve_swap --rate-curve-fit LOADED_CURVE_ID --dated-trade YOUR_EUR_TRADE.json
python -m quantlab reproduce EXPERIMENT_ID
```

Use the IDs returned by fetch and run. **Rates** filters published datasets by
the selected currency and discount role, distinguishes loaded from calibrated
parents, and displays at most the first/last 20 nodes in a closed preview.
Primary results appear before collapsed numerical output, assumptions and
receipts. Actual stale/missing data and rejected calculations remain visible;
failed submissions clear the previous result.

The bound loader accepts only `query_times` in native parameter JSON. Source
values, interpolation and no-extrapolation policy come from the frozen source.
Optional `rate_selection` fields are `currency`, `valuation_time`,
`valuation_date`, `max_age_days` and `projection_dataset_ids`. Default age is
seven calendar days; a larger explicit age limit accepts a stale model input
without claiming it became fresh. Default clocks use actual snapshot receipt.

Attach up to eight distinct saved same-date EURIBOR projection snapshots through
`projection_dataset_ids`. Their exact indices and projection role remain separate
from ESTR discounting. The source file's periodic zero conventions are retained;
C++ loads the published factors without downsampling. BoE short/whole spot curves
stay separate; their continuous percentage zeros and exact year coordinates do
not become invented dates or instantaneous forwards.

Published-grid `accepted` / `converged` flags mean successful numerical loading.
They do not certify an independent par-instrument fit, liquidity or executable
bid/ask bands. `multicurve_swap` and `overnight_coupon` can use a same-currency
loaded parent; `multicurve_quote_risk` rejects one. Use that method only with an
actual calibrated instrument set. Full loading conventions, node limits, source
precision and roles are in [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md).

## Curve epoch and historical availability

Curve/payment times use ACT/365F from an explicit **valuation date**. Quote and
fixing availability use a distinct UTC **valuation instant**. The default dated
workflow keeps the model valuation date within one day of that instant. It rejects source
receipts later than the requested knowledge cutoff and conflicting trade/curve
epochs.

For bound Eris and published-grid inputs, the source evaluation date remains
visible. The frozen source curve is rolled to the declared valuation-date anchor
(receipt date by default) using
`D(date)/D(anchor)`. This is a model roll of a received curve, not a new market
observation or a claim to the original historical vintage. Source cashflow
alignment dates can be unadjusted; actual accrual ends and payment dates remain
separate and are checked against the vendor's declared calendar and full legs.

For published grids, every original source knot remains archived; nodes before
the new anchor are not future rolled nodes. Interpolation is log-linear in
positive discount factors with `D(0)=1`, and zero conversion/rolling execute in
C++. Payment/query dates outside source support reject. A curve cannot be used
before its receipt or bound to a different role/currency/date. The administrator
source timestamp is retained separately from actual availability.

Every fixing record retains its exact index, tenor, fixing date and observed
availability. A value date or expected publication time cannot prove original
availability. The default official adapter therefore uses the received snapshot
timestamp. Missing, late, ambiguous or unverified required fixings reject the
valuation; no last-known-rate fill is performed.

## Dated trades

`dated_trade` has `currency`, `valuation_time`, optional `valuation_date`, `notional` and a
list of legs. Each leg declares `kind` (`fixed`, `overnight`, `term`), start/end,
frequency and its contractual parameters. The dashboard supplies a readable JSON
template and fills the chosen curve's valuation anchors. A loaded or calibrated parent must be
accepted and have that same currency and dated anchor; otherwise use explicit
curves with their declared times. Omitted trade currency preserves the earlier
USD contract. Individual legs cannot override the trade currency. Recognizable
foreign currency/benchmark identities are rejected.

For supplied native quote calibration, pass `rate_selection` with explicit
`currency` and `valuation_time`, plus optional `valuation_date`. This anchors a
saved curve for later same-currency dated pricing and quote-refit risk. It does
not certify the source of caller-supplied numerical quotes. The Eris public
bundle is strictly USD; it cannot be rebound as CAD or another currency.

The dated builder supports adjusted accrual boundaries, modified-following and
other explicit business-day rules, end-of-month treatment, short/long front/back
stubs, payment lags and their anchor convention. Overnight lookback, observation
shift and lockout remain distinct. Both raw observation-period and annualized
interest-period weighting are explicit. Spreads are simple outside compounding.
Term tenors and past term fixings are distinct from overnight reference rates.

`US_GOVT_SECURITIES` and `US_SOFR` are separate versioned calendars. The former
does not certify every securities-settlement system. Known publication exceptions
are retained; dates beyond the verified snapshot use labelled projected rules or
an explicit custom calendar. In particular, the New York Fed's
[2026 Good Friday notice](https://www.newyorkfed.org/markets/opolicy/operating_policy_260312a)
does not permit inventing a SOFR fixing on that trading-calendar date.

Other currency templates use their local business calendars and ACT/360 or
ACT/365 fixed observation weights. Calendars cover 2018–2100 except JPY through
2099 and NZD through 2052, with projection/exception metadata and sourced
overrides. The NZD default uses the current NZBD regime; Auckland/Wellington
anniversaries are business dates from 2026. The timezone date guard allows a
local fixing date to begin on the preceding UTC day without inventing publication
availability. Every eligible rate still requires an observed timestamp by the
declared knowledge cutoff.

Only strictly future plain overnight coupons can use exact telescopic forecast
compression. Shifted, locked, clipped or realized periods retain explicit
observations and fixing checks. Discounting always uses the actual payment date.

## Eris access continuity

Eris anonymous file access retires January 1, 2027. The
[source guide](PUBLISHED_CURVES.md#source-rights-and-continuity) records the
primary notice, free-registration alternative, unvalidated replacement transport
and retained frozen-replay policy.

## Your own licensed data and keys

These are optional expansion paths, separate from the current free-only delivery.
No paid or trial request was used for its market validation. For an authorized
HTTPS JSON provider, configure `custom_rest` in setup. Its API
key/token prompt is masked. Choose its documented authentication mode and record
path when fetching. Never put a key into trade JSON or a model parameter file.
Provider-specific OAuth or pagination still needs its own adapter where required.

Alternatively import permitted typed fixing JSON with `import-json`. Each fixing
must declare `record_type="fixing"`, `index`, `tenor` (for example `3M` or `ON`),
`fixing_date`, decimal `value`, timezone-bearing `available_at`, `event_time`,
`source_id`, `source_reference`, and `source_verified=true` as an explicit source
identity assertion. Bind these saved IDs with `--fixing-datasets` or
`fixing_dataset_ids` in the SDK/API. Untyped prices or mixed records are rejected.

Imported/custom-provider source identities and publication times remain declared
assertions; they are labelled as such in the receipt. Immutable records, raw
blobs and cutoff enforcement are verified, but vendor semantics are not
independently certified. Official observations retain their separate provider basis.

Projection groups take actual supplied deposit, zero, fixed-term or basis quotes
and explicit instruments, in dependency order. No independent term-index or
basis quote is fabricated from an overnight fixing. All original calibration
quotes and every bumped scenario must reprice within the declared tolerance.

## Saved evidence and limits

Experiments archive source/raw hashes, dated translation dependencies, the model
contract, executable bytes, resolved native inputs and parent curve receipts.
Replay verifies these artifacts and reruns the archived engine. It does not
silently rebuild schedules using updated calendars. Failed fits remain saved and
block downstream pipelines/approved curve binding. Published source outputs are
never relabelled independent calibration quotes to bypass those checks.

See [numerical contracts](MULTICURVE_RATES.md) and
[independent/public-data results](RATES_VALIDATION.md) and
[currency scope](CURRENCY_RATES.md). The defined single-currency workflows
do not constitute universal ISDA certification, cross-currency valuation, XVA,
stochastic-rate options or independent operational/model approval.
