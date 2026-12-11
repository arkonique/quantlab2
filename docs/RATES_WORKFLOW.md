# Dated Rates Workflow and Data Setup

QuantLab2 supports dated fixed, term-floating, and compounded overnight legs across USD, CAD, EUR, GBP, JPY, CHF, AUD, and NZD—along with OIS discount curves, ordered projection and basis curves, published curve loading, and full-refit market-quote sensitivities. All five rates methods (`overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap`, `multicurve_quote_risk`, and `published_rates_curve`) execute in the native C++20 compute engine (`quantlab-core.exe`) and can be driven from the **Rates** dashboard, visual **Research** canvas, CLI, Python SDK, or authenticated HTTP API.

The **Rates** workspace opens with CAD selected, and every trade or saved curve parent belongs to a single currency. Choose **Published curve** to load a complete source discount grid or **Supplied quotes** to bootstrap caller-supplied calibration instruments. Both parent types support same-currency dated valuation and zero-curve sensitivities, whereas market-quote refit risk requires an actual calibrated instrument set and rejects published-grid parents. You can inspect a currency profile without fetching data via `python -m quantlab instrument rate_profile --params '{"currency":"CAD"}'`. For local reference identities, calendar coverage bounds, and currency-specific source limits, see [CURRENCY_RATES.md](CURRENCY_RATES.md).

## Free Data and Connection Setup

Configure free rates adapters in **Setup**. None requires an API key, though each connection records your permitted research, storage, and display usage just like keyed feeds:

| Source | Saved inputs |
|---|---|
| `eurex_curves` | Published USD SOFR, EUR ESTR, GBP SONIA, JPY TONAR, and CHF SARON discount grids, plus four separately identified EURIBOR projection grids |
| `boe_ois_curve` | Separate `short` and `whole` fitted GBP SONIA OIS spot grids from the current-month Bank of England bundle |
| `atlantis_cad_ois` | Public Atlantis CAD CORRA vendor-modelled discount curve (32 coordinates from 3M through 30Y) for personal research |
| `eris_sofr` | Exact-date public USD SOFR par coupons, fixed/overnight cashflows, daily model discounts, and holiday tables |
| `nyfed_sofr_fixings` | Official SOFR rates converted from percent to annualized decimal ACT/360 |
| `nyfed_sofr_index` | Official compounded SOFR index and backward-looking averages with published rounding preserved |
| `boc_corra` / `boc_corra_index` | Official Bank of Canada CORRA rates and separately typed CORRA Compounded Index |
| `ecb_estr` | Official ECB euro short-term rate observations |
| `boe_sonia` | Public Bank of England statistical SONIA observations (subject to BoE publication delay) |
| `boj_tona` | Official Bank of Japan uncollateralized overnight call-rate observations |
| `snb_saron` | Exact historical SNB `zirepo/D0(H0)` SARON closing fixings at full precision (received snapshot ends 2026-11-13 and omits 14 correction dates) |
| `six_saron_corrections` | Verified static transcription of the 14 historical SARON closing rates published in SIX Exfeed Message 11/2019 |
| `rba_aonia` / `dbnomics_aonia` | Actual RBA overnight cash-rate observations (`AUD-AONIA`) directly or via DBnomics republication, distinct from the policy target |
| `rbnz_nziona` / `bis_nziona` | RBNZ Official Cash Rate observations (`NZD-NZIONA`) directly or via the separately identified BIS daily series |

Each adapter tracks its own catalog and live-validation state, so listing a source does not imply that every bounded query passed or that a series is current. In particular, the SNB `zirepo/H0` snapshot contains 6,903 eligible observations from `1999-06-30` through `2026-11-13` and omits 14 known administrator correction dates (supplied separately via `six_saron_corrections` without altering raw SNB history). Current exact SARON closing history remains an accepted limitation, and rounded monetary-policy displays are never substituted for missing closing fixings.

Likewise, while `atlantis_cad_ois` provides a vendor-modelled CAD CORRA curve for personal research (distinct from executable par quotes), no verified complete free OIS discount curve was found for AUD or NZD, and DTCC transaction candidates do not establish a complete curve or full contractual conventions. No paid or trial feeds were used to satisfy free coverage. See [CURRENCY_RATES.md](CURRENCY_RATES.md), [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md), [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md), and [VALIDATION.md](VALIDATION.md).

For USD SOFR, Eris's [public file guide](https://www.erisfutures.com/index.php/forum/ftp-site-guide) and the New York Fed's [SOFR methodology](https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates) define the input files and accrual conventions. Public access implies neither executable market quotes nor unrestricted redistribution; raw source tables stay in private local state while validation reports export aggregate diagnostics:

```powershell
python -m quantlab fetch eris_sofr
python -m quantlab fetch nyfed_sofr_fixings --params '{"start_date":"2026-11-01","end_date":"2026-12-04"}'
python -m quantlab fetch nyfed_sofr_index --params '{"start_date":"2026-11-01","end_date":"2026-12-04"}'
python -m quantlab run multicurve_bootstrap --dataset ERIS_DATASET_ID
python -m quantlab run multicurve_swap --rate-curve-fit ACCEPTED_FIT_ID --dated-trade YOUR_TRADE.json
python -m quantlab reproduce EXPERIMENT_ID
```

Fetching `eris_sofr` without a `date` parameter retrieves the latest published bundle; passing an explicit date requests that exact four-file set and fails closed if any file is absent rather than falling back to another date. The bundle spans par tenors from one day to 50 years, and because forward-start quotes do not independently determine discounting prior to spot, the builder labels its short continuous-zero anchor as derived from the provider's discount factor rather than as an observed deposit.

## Loading Complete Published Curves

Use the dataset and curve IDs returned by `fetch` and `run`:

```powershell
python -m quantlab connect eurex_curves
python -m quantlab fetch eurex_curves --params '{"currency":"EUR"}'
python -m quantlab run published_rates_curve --dataset ESTR_DATASET_ID --rate-selection '{"currency":"EUR"}' --params '{"query_times":[0.25,1,5]}'
python -m quantlab run multicurve_swap --rate-curve-fit LOADED_CURVE_ID --dated-trade YOUR_EUR_TRADE.json
python -m quantlab reproduce EXPERIMENT_ID
```

In **Rates**, published datasets filter automatically by the active currency and discount role, loaded and calibrated curve parents carry distinct labels, and the collapsed knot preview displays at most the first and last 20 nodes while keeping the full grid in saved inputs. Primary valuation outputs render ahead of collapsed numerical tables, assumptions, and receipts; stale or missing data warnings remain visible, and rejected submissions clear any stale prior output.

Bound published-curve loads accept only `query_times` in native parameter JSON so that source knots, interpolation, and the no-extrapolation policy remain fixed by the frozen snapshot. Optional `rate_selection` controls include `currency`, `valuation_time`, `valuation_date`, `max_age_days`, and `projection_dataset_ids`. Source age defaults to seven calendar days (widening `max_age_days` explicitly accepts an older frozen input without marking it fresh), and omitted clocks anchor to the snapshot's actual receipt timestamp.

Up to eight distinct same-date EURIBOR projection snapshots can be attached via `projection_dataset_ids`, preserving their exact indices, projection roles, and periodic source zero conventions separately from ESTR discounting while loading the full grids into C++20 without downsampling. Bank of England `short` and `whole` spot curves remain separate and retain their fractional-year coordinates and continuous percent conventions without inventing calendar dates or instantaneous forwards.

On a loaded curve, `accepted` and `converged` certify numerical grid loading—not an independent par-quote calibration or bid/ask liquidity check. While `multicurve_swap` and `overnight_coupon` accept a same-currency loaded parent, `multicurve_quote_risk` rejects it and requires an actual quote-calibrated curve. Full node limits, precision rules, and source roles are detailed in [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md).

## Curve Epoch and Historical Availability

Curve and payment times use ACT/365F measured from an explicit **valuation date**, whereas quote and fixing eligibility are enforced against a separate UTC **valuation instant** (knowledge cutoff). By default, dated workflows keep the model valuation date within one calendar day of the knowledge instant and reject source receipts later than the cutoff or conflicting trade and curve epochs.

For bound Eris and published-grid snapshots, the original source evaluation date stays visible while the frozen curve rolls to the declared valuation-date anchor (the receipt date by default) via `D(date) / D(anchor)`. Rolling a frozen curve is a deterministic model transformation rather than a fresh market observation or an assertion of original historical publication vintage. Where vendor cashflow alignment dates are unadjusted, accrual ends and payment dates stay separate and are checked against the vendor's calendar and leg schedule.

Every original source knot stays archived in full (with pre-anchor nodes excluded from the rolled future curve), interpolation is log-linear in positive discount factors anchored at `D(0)=1`, and both zero-to-discount conversion and curve rolling execute in C++20. Queries or cashflows outside source support are rejected, and a curve can never be bound prior to its receipt or to an incompatible currency, role, or evaluation date.

Fixing records likewise preserve exact index, tenor, fixing date, and observed availability. Because neither a value date nor a scheduled publication window proves original historical availability, official fixing adapters default to the received snapshot timestamp, and any missing, late, ambiguous, or unverified required fixing rejects valuation rather than applying last-known-rate fill.

## Dated Trades and Calendars

A `dated_trade` object specifies `currency`, `valuation_time`, optional `valuation_date`, `notional`, and `legs`, where each leg declares `kind` (`fixed`, `overnight`, or `term`), start and end dates, frequency, and contractual terms. The **Rates** workspace generates an editable JSON template pre-populated with the selected parent's valuation anchors. Any bound loaded or calibrated parent must be accepted and match the trade's currency and valuation anchor (omitting `currency` retains the legacy USD contract); individual legs cannot override the trade currency, and recognizable foreign currency or benchmark labels are rejected.

When calibrating supplied native quotes, provide `rate_selection` with explicit `currency` and `valuation_time` (plus optional `valuation_date`) to anchor the resulting parent for same-currency dated pricing and quote-refit risk. Anchoring does not certify caller-supplied numeric quotes, and the public Eris bundle remains strictly USD.

The schedule builder supports adjusted accrual boundaries, modified-following and other explicit business-day conventions, end-of-month rolls, short or long front/back stubs, payment lags and lag anchors, distinct lookback/observation-shift/lockout mappings, explicit `observation_period` vs. `interest_period` scaling, simple spreads outside compounding, and distinct term-tenor fixings.

`US_GOVT_SECURITIES` and `US_SOFR` are separate versioned calendars with known publication exceptions retained; in particular, the New York Fed's [2026 Good Friday notice](https://www.newyorkfed.org/markets/opolicy/operating_policy_260312a) prohibits inventing a SOFR fixing on that date. Built-in currency calendars span `2018–2100` except JPY (`2018–2099`) and NZD (`2018–2052`), using labelled rule projections and sourced overrides outside verified dates. Under `NZD_NZFMA`, Auckland and Wellington regional anniversaries become business days starting in 2026 in line with NZBD rules. Because local fixing dates in Japan or New Zealand can open on the preceding UTC calendar day, the conservative date guard permits that offset without fabricating an intraday publication time, while still enforcing observed receipt availability by the knowledge cutoff.

Only strictly future plain overnight coupons may use exact telescopic compression; shifted, locked, clipped, or realized coupons keep explicit daily observations, and discounting always applies at the actual payment date.

## Eris Access Continuity

Anonymous public Eris FTP and HTTPS access (`https://files.erisfutures.com/ftp/`) retires on **January 1, 2027**. QuantLab2 v2.11.3 adds two permanent replacements directly inside `eris_sofr`:

1. **Authenticated Eris MarketView SFTP (`transport="sftp"`, auto-selected when configured):** Register at [erisfutures.com/erismarketview](https://www.erisfutures.com/erismarketview), upload your SSH public key, and configure `sftp_host`, `sftp_username`, `sftp_private_key_path`, and pinned `sftp_host_key` (plus optional `sftp_port` and `sftp_remote_dir`) in **Setup → Sources → `eris_sofr`**. A setup file can map those fields to `ERIS_SFTP_HOST`, `ERIS_SFTP_USERNAME`, `ERIS_SFTP_PRIVATE_KEY_PATH`, and `ERIS_SFTP_HOST_KEY`. Those names do nothing until the setup JSON references them; an empty referenced variable fails that import. The shipped setup templates leave `eris_sofr` credentials empty, so keyless public HTTPS stays the default until those files stop. QuantLab2 uses Windows's native OpenSSH `sftp` client with strict host-key verification (`StrictHostKeyChecking=yes`), public-IP DNS checks, and an 8 MiB per-file bound—keeping private keys on disk and out of receipts.
2. **Secured-browser CSV bundle import (`mode="import"`):** Pass `date` (`YYYY-MM-DD`) and the four official CSV files (`ParCouponCurve_SOFR`, `CurveSwapLegAnalysis_SOFR`, `DiscountFactors_SOFR`, `Holidays`) downloaded from Eris's secured browser portal.

Keyless published USD SOFR discount curves also remain available through `eurex_curves` (`{"currency":"USD","curve_id":"USD.SOFR.1D"}`), and already-frozen Eris receipts remain deterministically replayable. See [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md#source-rights-and-continuity).

## Licensed Providers and Typed Fixing Imports

Paid or authorized feeds are optional expansion paths separate from free-source coverage and were not used in free market validation. To connect an authorized HTTPS JSON provider, configure `custom_rest` in **Setup** with either a masked `api_key` or long-term OAuth2 `client_id` + `client_secret`, then choose `none`, `bearer`, `header`, `query`, or `oauth2_client_credentials` (with a public HTTPS `token_url` and optional `token_scope`) and the JSON `records_path` on fetch—never embed credentials in trade JSON or model parameters. Feeds requiring non-standard pagination or interactive browser OAuth still require dedicated adapters.

You can also ingest permitted local fixing files via `import-json`. Every record must declare `record_type="fixing"`, `index`, `tenor` (for example `3M` or `ON`), `fixing_date`, decimal `value`, timezone-bearing `available_at`, `event_time`, `source_id`, `source_reference`, and `source_verified=true` as an explicit provenance assertion. Bind imported snapshots using `--fixing-datasets` in the CLI or `fixing_dataset_ids` in the SDK and API; untyped prices or mixed record sets are rejected. Imported and custom-provider provenance claims remain explicitly labelled in the receipt: while raw blob hashes and knowledge cutoffs are verified, vendor semantics are not independently certified.

Ordered projection groups require actual supplied deposit, zero, fixed-term, or basis quotes rather than fabricated quotes derived from overnight fixings, and every original quote and bumped scenario must reprice within tolerance.

## Saved Evidence and Scope Boundaries

Every experiment archives source and raw hashes, dated translation dependencies, the method contract, engine binary metadata, resolved native inputs, and parent curve receipts. Replay verifies those artifacts and reruns the archived inputs directly without rebuilding schedules under newer calendars. Failed fits remain saved in history and block downstream pipeline binding, and published clearing or vendor outputs are never relabelled as independent calibration quotes to bypass fit checks.

For full numerical definitions and validation results, see [MULTICURVE_RATES.md](MULTICURVE_RATES.md), [RATES_VALIDATION.md](RATES_VALIDATION.md), and [CURRENCY_RATES.md](CURRENCY_RATES.md). These single-currency workflows do not represent universal ISDA certification, cross-currency swap valuation, XVA, stochastic-rate option pricing, or independent operational model approval.
