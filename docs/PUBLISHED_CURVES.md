# Published Curves in QuantLab2

The `published_rates_curve` method loads complete published discount-factor or continuous zero-rate grids directly in the native C++20 compute engine (`quantlab-core.exe`), converting zero rates, interpolating positive discount factors, and rolling the frozen curve to a declared valuation date. This workflow is strictly separate from `multicurve_bootstrap`, which calibrates supplied market instruments and verifies quote repricing. Setting `accepted=true` on a loaded curve confirms that numerical loading succeeded—it does not certify an independent executable-market quote fit.

QuantLab2 v2.11.1 ships **60 quantitative methods** in `quantlab-core.exe` (with only `cvar_optimize` and `convex_calibrate` calling pinned HiGHS via the solver adapter) and **140 catalog source entries**, each carrying its own access and validation state rather than representing a count of active live connections. Aggregate numerical and market validation results are recorded in [VALIDATION.md](VALIDATION.md).

## Free Published Curve Inputs

Three no-key curve adapters—`eurex_curves`, `boe_ois_curve`, and `atlantis_cad_ois`—can be configured in **Setup** without an API key; each connection still records your permitted research, storage, and display usage. **Data** defaults to free implemented sources, and every fetch writes a private immutable snapshot holding original response bytes, normalized records, cryptographic hashes, and the actual UTC receipt time.

The [Eurex settlement-curve publication](https://www.eurex.com/ec-en/clear/eurex-otc-clear/settlement-prices) provides explicit curve IDs, valuation labels, exact maturity dates, maturity offsets, discount factors (`S`), and zero rates (`Z`). In the received December 4, 2026 report, QuantLab2 supports nine curve identities (node counts and terminal dates reflect that specific snapshot rather than guaranteed future file structure):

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

These are clearing-house settlement outputs rather than independently executable par instruments or complete CSA specifications. Projection pseudo-discounts stay separate from OIS discounting, collateral currencies are never inferred from currency labels, and the source curve ID, index, role, and administrator context are preserved in the receipt.

The adapter verifies every selected `S`/`Z` pair against its exact offset and printed precision. Overnight curves use continuous ACT/360 for USD, EUR, and CHF and continuous ACT/365 for GBP and JPY, whereas the EURIBOR projection curves use nominal periodic compounding at frequencies of 12, 4, 2, and 1 per year for 1M, 3M, 6M, and 12M. Original zero text, compounding basis, and day-count metadata are stored alongside—never overwritten by—the native continuous ACT/365F zero derived from `S`. Negative rates and increasing positive discount factors are permitted, while FX, inflation, or unrecognized curve IDs are rejected rather than coerced into OIS curves.

For GBP, the [Bank of England yield-curve publication](https://www.bankofengland.co.uk/statistics/yield-curves) supplies a second source of fitted SONIA OIS spot curves. The adapter reads only the spot sheets from the OIS workbook—excluding gilt, inflation, and instantaneous forward sheets. In the received current-month bundle (covering December 1–3, 2026, with December 3 as the latest curve), `segment="short"` retains 60 monthly horizons out to 5 years and `segment="whole"` retains 50 half-year horizons out to 25 years, without backfilling missing cells.

Because `short` and `whole` are independently fitted curves whose overlapping tenors can differ, they are never silently stitched together. Fractional-year coordinates and source percentage text are preserved verbatim without inventing calendar maturity dates, and rates convert from annual continuous percent to decimal before `quantlab-core.exe` computes discount factors. As outlined in the Bank of England's [methodology and terminology notes](https://www.bankofengland.co.uk/statistics/yield-curves/terminology-and-concepts), these are smoothed statistical fits rather than executable quotes or an instrument-level calibration set.

## Loading and Valuing with Published Curves

Pass the dataset ID returned by `fetch` into `published_rates_curve`, then bind the resulting parent ID into `multicurve_swap`:

```powershell
python -m quantlab connect eurex_curves
python -m quantlab fetch eurex_curves --params '{"currency":"CHF"}'
python -m quantlab run published_rates_curve --dataset CHF_DATASET_ID --rate-selection '{"currency":"CHF"}' --params '{"query_times":[0.25,1,5]}'
python -m quantlab run multicurve_swap --rate-curve-fit LOADED_CURVE_ID --dated-trade YOUR_CHF_TRADE.json
python -m quantlab reproduce EXPERIMENT_ID
```

In the **Rates** workspace (which defaults to CAD), select the target currency, choose **Published curve**, pick a saved same-currency discount dataset, and click **Load published curve**. Leaving the optional valuation date and instant blank anchors the load to the snapshot receipt. Saved loaded curves and calibrated curves carry distinct labels: a loaded curve supports dated valuation and zero-curve sensitivities, while market-quote refit risk is disabled in the UI and rejected by the service. The node preview shows at most the first and last 20 knots while keeping the entire source grid intact in the saved inputs.

To fetch a specific Bank of England segment and date:

```powershell
python -m quantlab connect boe_ois_curve
python -m quantlab fetch boe_ois_curve --params '{"segment":"whole","date":"2026-12-03"}'
```

Because `2026-12-03` comes from the received current-month bundle, later bundles may no longer include it. Requests for absent dates fail closed rather than substituting another date, and Eurex download URLs are discovered dynamically from published administrator links rather than guessed.

EURIBOR projection curves can be fetched by explicit `curve_id` and bound alongside an ESTR discount snapshot through `rate_selection.projection_dataset_ids`:

```powershell
python -m quantlab fetch eurex_curves --params '{"currency":"EUR","curve_id":"EUR.EURIBOR.3M"}'
python -m quantlab run published_rates_curve --dataset ESTR_DATASET_ID --rate-selection '{"currency":"EUR","projection_dataset_ids":["EURIBOR_3M_DATASET_ID"]}' --params '{"query_times":[]}'
```

Every attached projection snapshot must carry a distinct supported index, the same currency and source evaluation date as the discount parent, the projection role, and receipt eligibility at the valuation cutoff. Maturity bounds remain tracked per curve: an overnight alias may reuse its OIS discount curve, but term projections are never synthesized from overnight fixings. Bound loads accept only `query_times` in native parameter JSON—callers cannot inject custom knots or override the no-extrapolation policy.

## Clocks, Interpolation, and Replay

Source evaluation date, model valuation date, and UTC knowledge instant are kept strictly separate. Actual completed download receipt serves as the conservative availability timestamp for both the snapshot and its individual knots; timezone-free administrator report labels are never promoted to invented publication timestamps. Loading rejects snapshots received after the requested cutoff, mixed curve IDs, mismatched currencies or roles, conflicting dates, invalid offsets, duplicate knots, and unsupported numeric values.

Source age defaults to a maximum of seven calendar days. Setting `rate_selection.max_age_days` (an integer from `0` to `3660`) explicitly acknowledges an older frozen curve without claiming it is fresh, and anchoring before the source evaluation date is rejected. Both source age and anchor age are recorded in the receipt.

Grids are preserved at full resolution with no downsampling, up to native C++20 limits of 100,000 nodes per curve and 200,000 total source nodes. Interpolation is log-linear in positive discount factors anchored at `D(0)=1`, continuous source zeros convert via `D(t) = exp(-z(t) * t)`, and rolling a frozen curve forward by `roll` years computes:

```text
D_rolled(t) = D_source(t + roll) / D_source(roll)
```

Knots predating the rolled anchor remain in archived inputs while the active future curve retains the shifted post-anchor grid. Because bound published-curve workflows disable extrapolation, any query or payment date outside remaining curve coverage is rejected.

Rolling or interpolating a published grid neither recreates a fresh market curve nor reproduces an administrator's proprietary internal smoothing. Accordingly, `accepted` and `converged` flags certify numerical loading only—not quote-residual or bid/ask approval. Raw and normalized hashes, adapter dependencies, source inputs, parent receipts, and exact executable metadata are retained for deterministic archived replay, and no private data tables or credentials are bundled into portable releases.

## Personal CAD Model Curve (`atlantis_cad_ois`)

The `atlantis_cad_ois` adapter fetches the public [Atlantis CAD CORRA discount export](https://atlantisdatasolutions.com/api) without an API key, preserving all 32 published coordinates from `0.25` to `30` ACT/365F years. These are vendor-modelled discount factors rather than executable par quotes. The private snapshot retains the raw response, attribution text, smoothing declaration, and source identity; because original publication time and collateral conventions are not independently established, actual completed receipt governs availability.

The C++20 loader applies the same `D(0)=1` anchor, log-discount interpolation, and frozen-date roll without downsampling and rejects queries past the remaining horizon. In **Rates**, choose CAD, select **Published curve**, and pick the saved Atlantis snapshot to run dated valuation and zero-curve sensitivities (market-quote refit risk remains unavailable without calibration instruments):

```powershell
python -m quantlab connect atlantis_cad_ois
python -m quantlab fetch atlantis_cad_ois --params '{"currency":"CAD"}'
```

On this installation, the local personal-use connection is already configured. Live ingestion, independent swap PV verification, and archived replay evidence are stored in [evidence/personal-cad-curve.json](evidence/personal-cad-curve.json).

## Remaining Free-Data Boundaries

While v0.11.1 added the fourteen published historical SARON corrections (`six_saron_corrections`) and v0.11.2 connected the personal-use Atlantis CAD model curve (`atlantis_cad_ois`), both current exact SARON fixing coverage and complete free AUD/NZD OIS curves remain accepted limitations documented in [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md).

No verified complete free AUD AONIA or NZD OCR/NZIONA discount curve was identified in the checked public sources. The Eurex report contains no CAD, AUD, or NZD curve identities; ASX rate-tracker data provides 18 monthly cash-rate futures implied yields rather than a full compounded AONIA OIS curve; and public NZD swap curves reference BKBM rather than OCR/NZIONA. Government bond curves, historical overnight fixings, term fixings, and sparse futures observations are never substituted for complete OIS discount curves.

In the [DTCC December 4, 2026 public rates report](https://pddata.dtcc.com/ppd/api/report/cumulative/cftc/CFTC_CUMULATIVE_RATES_2026_12_04.zip), 477 CAD, 28 AUD, and 8 NZD same-currency OIS rows appear, narrowing to 87 CAD, 19 AUD, and 4 NZD recent new-trade, non-package candidates once amendment and other-payment flags are excluded. Because lifecycle chains remain unreconciled, AUD/NZD tenor coverage is sparse, and schedules, payment lags, calendars, overnight conventions, and collateral terms are absent, no curve is manufactured from those candidate rows.

Other checked providers also remained outside free automated coverage: LCH public-page reuse terms barred automated ingestion, Chatham's checked page exposed no usable free numeric CORRA swap table, and the optional keyed BlueGamma adapter is synthetic-fixture-tested rather than live validated (its 14-day trial does not qualify as a permanent free source). No trial or paid feed was used to satisfy free coverage.

Separately from curve availability, the exact SNB `zirepo/H0` SARON series ends on November 13, 2026 and omits 14 administrator correction dates; a December 4 Eurex SARON discount curve cannot supply missing historical realized fixings. On SIX's public reference page, the direct download returned HTML and the anonymous report-download API returned HTTP 403 from this installation, preventing an automated current feed (see [CURRENCY_RATES.md](CURRENCY_RATES.md)).

## Source Rights and Continuity

The [Eurex website terms](https://www.eurex.com/ec-en/disclaimer) permit personal, non-commercial informational copies retaining rights notices and unaltered content. QuantLab2 stores original bytes losslessly and makes no commercial redistribution claim; Bank of England, Atlantis, and other source terms remain binding on their respective outputs. Access rights, analytical derivation rights, and redistribution rights are distinct, and local connection flags never grant upstream permissions absent from the provider's terms.

[Eris's October 7, 2026 notice](https://erisfutures.com/news/action-required-changes-erisfuturescom-and-eris-public-ftp-effective-january-1-2027) schedules retirement of anonymous public FTP and HTTPS access on January 1, 2027, transitioning to free registered MarketView access and onboarded SFTP. QuantLab2 v2.11.3 implements authenticated Eris MarketView SFTP (SSH public-key auth with pinned server host keys) and manual four-file CSV import (`mode="import"`) inside `eris_sofr`, while retaining `eurex_curves` (`USD.SOFR.1D`) as a keyless published USD SOFR alternative. Live verification of an onboarded Eris SFTP connection requires the user's registered MarketView SSH key; already-frozen Eris receipts remain deterministically replayable.
