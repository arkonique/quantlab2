# Published curves in QuantLab2

`published_rates_curve` loads a complete published discount-factor or continuous
zero-rate grid in C++. It converts zeros, interpolates positive discounts and
rolls the frozen curve to a declared valuation date. This is separate from
`multicurve_bootstrap`, which fits supplied calibration instruments and checks
their repricing. A loaded curve's `accepted=true` certifies numerical loading;
it does not establish an independent executable-market quote fit.

The release has 58 numerical methods, including two native HiGHS contracts
through the pinned adapter. Its 98 catalog entries have
individual access and validation states. These totals are not a count of live
connections. Final numerical and market evidence is in [VALIDATION.md](VALIDATION.md).

## Free published curve inputs

Configure `eurex_curves`, `boe_ois_curve` or `atlantis_cad_ois` in **Setup**. None requires an API
key; the connection retains permitted research, storage and display use. **Data**
defaults to free implemented sources. Fetching creates a private immutable
snapshot with original response bytes, normalized records, hashes and actual
receipt time.

The [Eurex settlement-curve publication](https://www.eurex.com/ec-en/clear/eurex-otc-clear/settlement-prices)
contains explicit curve IDs, valuation labels, exact maturity dates, maturity
offsets, discount factors (`S`) and zero rates (`Z`). The received December 4,
2026 report has the following supported identities. Counts and final dates
describe this particular received file, not guaranteed future coverage.

| Curve ID | Normalized identity / role | Source nodes | Final maturity |
|---|---|---:|---|
| `USD.SOFR.1D` | `USD-SOFR` discount | 18,673 | 2078-01-20 |
| `EUR.ESTR.1D` | `EUR-ESTR` discount | 22,333 | 2088-01-28 |
| `GBP.SONIA.1D` | `GBP-SONIA` discount | 18,673 | 2078-01-20 |
| `JPY.TONAR.1D` | `JPY-TONA` discount | 11,373 | 2058-01-25 |
| `CHF.SARON.1D` | `CHF-SARON` discount | 11,373 | 2058-01-25 |
| `EUR.EURIBOR.1M` | `EUR-EURIBOR-1M` projection | 22,332 | 2088-01-28 |
| `EUR.EURIBOR.3M` | `EUR-EURIBOR-3M` projection | 22,332 | 2088-01-28 |
| `EUR.EURIBOR.6M` | `EUR-EURIBOR-6M` projection | 22,332 | 2088-01-28 |
| `EUR.EURIBOR.1Y` | `EUR-EURIBOR-12M` projection | 22,332 | 2088-01-28 |

These are administrator clearing-curve outputs. Projection pseudo-discounts
remain separate from OIS discounting. No collateral currency is guessed from
the currency label. The source curve ID, index, role and administrator context
remain in the receipt; the report is not presented as a complete CSA or a set
of independently tradable par instruments.

The adapter verifies every selected `S`/`Z` pair against its exact offset and
printed precision. Overnight pairs use continuous ACT/360 for USD/EUR/CHF and
ACT/365 for GBP/JPY. The actual EURIBOR pairs use nominal periodic compounding
with frequencies 12, 4, 2 and 1 per year for 1M, 3M, 6M and 12M. Source zero
text, compounding and day count are retained separately from the native
continuous ACT/365F zero derived from `S`. Negative rates and increasing positive
discount factors are allowed. Other FX, inflation or unknown curve IDs are not
silently treated as OIS.

The [Bank of England curve publication](https://www.bankofengland.co.uk/statistics/yield-curves)
is a second source for fitted GBP SONIA OIS spot curves. The adapter selects the
OIS workbook and its spot sheets, excluding gilt, inflation and instantaneous
forward sheets. The received current-month bundle contains December 1–3, 2026;
its latest curve is December 3. `segment="short"` retains 60 monthly horizons
through five years; `segment="whole"` retains 50 half-year horizons through
25 years. Missing values are not filled.

Short and whole are separate fitted curves. Their overlapping published values
can differ, so they are never silently stitched. Source year coordinates and
percentage text are retained; no calendar maturity is invented from a fractional
year. Rates are converted from annual continuous percent to decimal, with the
discount conversion performed by C++. The Bank's
[methodology and terminology](https://www.bankofengland.co.uk/statistics/yield-curves/terminology-and-concepts)
describe fitted curves, rather than executable prices or an available complete
instrument-level calibration dataset.

## Load and value

Use the dataset ID returned by `fetch`:

```powershell
python -m quantlab connect eurex_curves
python -m quantlab fetch eurex_curves --params '{"currency":"CHF"}'
python -m quantlab run published_rates_curve --dataset CHF_DATASET_ID --rate-selection '{"currency":"CHF"}' --params '{"query_times":[0.25,1,5]}'
python -m quantlab run multicurve_swap --rate-curve-fit LOADED_CURVE_ID --dated-trade YOUR_CHF_TRADE.json
python -m quantlab reproduce EXPERIMENT_ID
```

The dashboard **Rates** page defaults to CAD. Choose the actual currency,
**Published curve**, a saved same-currency discount dataset, and **Load published
curve**. Optional valuation date/instant fields control the anchor; blank fields
use the received snapshot. Saved loaded and calibrated curves have distinct
labels. A loaded curve supports dated valuation and zero-curve risk; market-quote
refit risk is disabled and rejected by the service. The preview renders at most
the first and last 20 nodes; the complete grid remains in the saved inputs.

To select a Bank of England segment:

```powershell
python -m quantlab connect boe_ois_curve
python -m quantlab fetch boe_ois_curve --params '{"segment":"whole","date":"2026-12-03"}'
```

This explicit date is an example from the received bundle. A later current-month
bundle may no longer contain it. Requests for absent dates fail; the adapter does
not substitute another date or invent a Eurex download URL. Eurex file URLs are
discovered from the administrator's actual published links.

EURIBOR projections can be fetched by exact ID, then attached through CLI/SDK/API
`rate_selection.projection_dataset_ids`:

```powershell
python -m quantlab fetch eurex_curves --params '{"currency":"EUR","curve_id":"EUR.EURIBOR.3M"}'
python -m quantlab run published_rates_curve --dataset ESTR_DATASET_ID --rate-selection '{"currency":"EUR","projection_dataset_ids":["EURIBOR_3M_DATASET_ID"]}' --params '{"query_times":[]}'
```

Each projection must have a distinct supported index, the same currency and
source evaluation date, the projection role, and receipt eligibility at
valuation. Its maturity coverage remains separate. An overnight alias can reuse
its corresponding OIS curve; a term projection is not fabricated from an
overnight fixing. Bound loading accepts only `query_times` as native controls;
source knots and extrapolation policy cannot be replaced in the parameter JSON.

## Clocks, interpolation and replay

The source evaluation date, the model valuation date and the UTC knowledge
instant are separate. Actual completed receipt is the conservative availability
of the snapshot and each node. A report's timezone-free evaluation label is not
converted into an invented publication timestamp. The loader rejects receipts
after the requested cutoff, mixed curve identities, incompatible currency or
role, conflicting dates, bad offsets, duplicate nodes and unsupported values.

Source age defaults to at most seven calendar days. `rate_selection.max_age_days`
is an explicit integer from 0 to 3660; increasing it declares acceptance of an
older frozen input and does not make the source fresh. An anchor before the
evaluation date rejects. The source and anchor age remain in the receipt.

The complete original grid is preserved without downsampling. The native limit
is 100,000 nodes per curve and 200,000 total source nodes. Discount interpolation
is log-linear with `D(0)=1`. Continuous source zeros are converted using
`D(t)=exp(-z(t)*t)`. The frozen roll is
`D_rolled(t)=D_source(t+roll)/D_source(roll)`. Source nodes before the new anchor
remain in archived source inputs; the rolled future curve retains the remaining
nodes with shifted times. Queries and payment dates outside available coverage
reject; the bound workflow disables extrapolation.

These transformations do not recreate a new observed market curve or the
administrator's undisclosed interpolation. `accepted` and `converged` on a loaded
curve are not quote-residual or bid/ask-fit approval. Source raw/record hashes,
adapter dependencies, original inputs, parent receipt and exact executable are
retained for archived replay. No source table or key is included in a portable
software release.

## Personal CAD model curve

`atlantis_cad_ois` downloads the public [Atlantis CAD CORRA discount export](https://atlantisdatasolutions.com/api)
without a key. It preserves 32 published year coordinates from 0.25 through 30
ACT/365F years. These are vendor-modelled discount factors, distinct from
executable par quotes. The source response, attribution, smoothing declaration
and source identity remain in the private snapshot. Original publication time
and collateral conventions are not independently established; actual completed
receipt controls availability.

The existing C++ loader supplies an explicit unit epoch anchor, log-discount
interpolation and frozen-date roll. It retains every source node and rejects
queries beyond the remaining received horizon. In **Rates**, select CAD,
**Published curve**, then the saved Atlantis dataset. Loaded curves support
dated valuation and zero-curve risk. Market-quote refit risk requires calibration
instruments and is unavailable for these vendor nodes.

```powershell
python -m quantlab connect atlantis_cad_ois
python -m quantlab fetch atlantis_cad_ois --params '{"currency":"CAD"}'
```

The local personal-use connection is already configured on this installation.
[Actual source, independent PV and archived replay evidence](evidence/personal-cad-curve.json).

## Remaining free-data boundaries

Patch 0.11.1 supplied fourteen published historical SARON corrections. Patch
0.11.2 connects the public CAD model curve for personal research. Current exact
SARON coverage remains an accepted limitation. Bounded AUD/NZD source checks are
complete: ASX supplies eighteen monthly cash-futures implied yields; checked NZD
swap curves reference BKBM. Neither establishes full AONIA/NZIONA OIS coverage.
[Current repair record](RATES_DATA_REPAIR.md).

No full AUD AONIA or NZD OCR/NZIONA published discount curve was verified in the
checked free sources. The actual Eurex report has no CAD/AUD/NZD identities;
the separate Atlantis export supplies CAD. Government bond curves, past overnight fixings, term-rate
fixings and sparse futures observations are not substituted as complete OIS
curves. Ordinary NZD BKBM swaps and realized NZONIA remain distinct from OCR OIS.

The actual [DTCC December 4 public rates report](https://pddata.dtcc.com/ppd/api/report/cumulative/cftc/CFTC_CUMULATIVE_RATES_2026_12_04.zip)
contains 477 CAD, 28 AUD and 8 NZD same-currency OIS rows. Restricting to recent
new-trade, non-package candidates without the identified amendment/other-payment
flags leaves 87, 19 and 4 respectively. These are candidate rows, not accepted
independent quotes: lifecycle chains remain unreconciled, AUD/NZD coverage is
sparse, and schedules, payment lags/calendars, overnight observation conventions
and collateral agreements are not established. No complete curve is asserted or
manufactured from that report.

LCH public-page reuse restrictions prevented an automated integration; Chatham
did not expose usable free numeric CORRA swap data in the checked page. Optional
keyed provider code is separate from free coverage. The BlueGamma adapter is
synthetic-fixture-tested and not live validated; its 14-day trial is not a
permanent free source. No trial or paid request was used to satisfy this release.

Current SARON fixings are also a distinct issue: SNB's exact historical H0
adapter is delivered, while its received data ends November 13, 2026 and omits
14 known correction dates. A December 4 SARON discount curve cannot supply those
missing realized fixings. See [currency data limits](CURRENCY_RATES.md).
The current SIX page's history manifest was inspected, but its direct download
returned HTML and its anonymous report-download API returned HTTP 403 from this
installation; a current usable automated SIX feed was not established.

## Source rights and continuity

The [Eurex website terms](https://www.eurex.com/ec-en/disclaimer) describe a
personal, non-commercial informational copy with rights notices and unaltered
content. QuantLab2 retains the original bytes losslessly and does not claim a
commercial redistribution licence. Bank of England and other source-specific
terms remain applicable to their own outputs. Access, permission to derive a
particular analytic and permission to redistribute it are separate conditions.
Local connection declarations do not create rights absent from the source.

[Eris's October 7, 2026 notice](https://erisfutures.com/news/action-required-changes-erisfuturescom-and-eris-public-ftp-effective-january-1-2027)
announces retirement of its anonymous public FTP and HTTPS file access on
January 1, 2027. It describes free registered MarketView access and separately
onboarded SFTP. Existing frozen receipts remain replayable, but this release
does not claim to have validated a replacement authenticated Eris transport.
