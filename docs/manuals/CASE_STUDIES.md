# QuantLab2 case studies

This notebook presents eight empirical studies built and evaluated in QuantLab2. Each chapter follows a uniform scientific notebook structure—**Aim**, **Hypothesis**, **Procedure**, **Results**, **Implementation**, and **Conclusion**—so you can read the research design like an empirical paper and then build the entire workflow—including live Signal and Metric Listeners—yourself from a blank canvas.

**Outcome indicator legend:** 🟢 The augmented model beat its baseline out-of-sample under the prespecified Clark-West test (`edge_supported = true`) · 🔴 It did not (`edge_supported = false`). Because beating a weak baseline does not automatically make a model an accurate standalone predictor, every Results table also reports standalone out-of-sample $R^2$ against both a zero forecast and the holdout sample mean.

| Ch. | Study | Universe & Horizon | Outcome |
| --- | --- | --- | --- |
| 1 | Panama Canal Shipping, Rainfall, and Brent Crude | Weekly Brent crude (2023–2024) | 🔴 Not supported |
| 2 | Treasury ETF Returns, Interest Rates, and Federal Reserve Statements | Daily TLT & FOMC statements (2022–2024) | 🔴 Not supported (forecast) |
| 3 | CFTC Wheat Positioning, Plains Weather, and WEAT Returns | Weekly CBOT Wheat / WEAT (2015–2025) | 🟢 Supported |
| 4 | Financial News Polarity and Long-Duration Treasury Returns | Weekly TLT, 2-week return & Guardian news (2015–2025) | 🟢 Supported (relative) |
| 5 | Short-Term Moving Average, RSI, and MACD Stock Signals | 30 Dow-30 US stocks OHLCV (2012–2025) | 🔴 Not supported |
| 6 | Multi-Indicator Technical Stock Selection | 30 Dow-30 US stocks OHLCV (2012–2025) | 🟢 Supported |
| 7 | Crude Oil Realized Volatility, Physical Inventories, and Credit Stress | Weekly USO 21d volatility · EIA/FRED/Tiingo/CFTC (2015–2026) | 🟢 Supported (strong) |
| 8 | Nasdaq-100 (`QQQ`) Risk Regimes, Volatility Term Structure, and Cash-Account Defense | Weekly QQQ + SHY cash ETFs · Tiingo/FRED + Live Listener (2009–2026) | 🟢 Supported (strong) |

## 1. Panama Canal Shipping, Rainfall, and Brent Crude 🔴

### Aim

Test whether physical maritime-chokepoint indicators—weekly declines in Panama Canal vessel transits and rainfall anomalies near Gatun Lake—improve one-week-ahead forecasts of Brent crude spot returns beyond a simple lagged-oil benchmark.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding weekly Panama Canal transit shocks (`shipping_shock`) and Gatun-area precipitation (`rainfall_100mm`) does not lower out-of-sample forecast error for `next_brent_return` relative to a lagged-return baseline (`brent_return`).
- **Alternative hypothesis ($H_1$):** Declining canal transits (`shipping_shock > 0`) exert upward supply-disruption pressure on subsequent weekly Brent returns ($\beta_{\text{shipping}} > 0$) and reduce frozen holdout RMSE during 2024.

### Procedure

#### Data and sample

Three public data series span December 19, 2022 through December 29, 2024 so that the initial lag and final lead remain fully inside the collection window. Daily Panama Canal vessel calls (`n_total` for chokepoint `chokepoint2`) are drawn from IMF PortWatch; daily precipitation (`precipitation_sum`) at the Gatun Lake ERA5 grid cell (`9.12°N, 79.72°W`) is drawn from the Open-Meteo archive; and daily Brent crude spot prices (`DCOILBRENTEU`) are retrieved from FRED. Because PortWatch and Open-Meteo cap individual queries at 366 days, each year is fetched separately and stacked chronologically.

#### Feature and target construction

All observations are aligned to Monday-to-Sunday UTC weeks. To avoid introducing bias from partial weeks, a week enters the sample only when all seven daily transit observations and all seven daily precipitation observations are present, total weekly transits are strictly positive, and at least three positive Brent spot prints appear in that week. The weekly Brent level $P_w$ is taken as the last reported print of the week, and weekly transit volume $T_w$ is the seven-day call sum.

From these clean weekly series we construct three predictors measured strictly inside the feature week $w$:

$$\text{shipping\_shock}_w = -\ln\!\left(\frac{T_w}{T_{w-1}}\right), \qquad \text{rainfall\_100mm}_w = \frac{\text{precipitation\_sum}_w}{100}, \qquad \text{brent\_return}_w = \ln\!\left(\frac{P_w}{P_{w-1}}\right)$$

The negative sign in `shipping_shock` ensures that a drop in vessel transits produces a positive shock value. The dependent variable is the following week's Brent log return, $\text{next\_brent\_return}_w = \ln(P_{w+1}/P_w)$. Each row is anchored by `event_time` (the Monday opening the outcome week) and `label_end` (the following Monday), keeping every feature strictly prior to the outcome window.

#### Estimation and holdout protocol

The resulting 103 consecutive weekly observations are split chronologically into 51 training weeks in 2023 (requiring `label_end` on or before the 2024 holdout start) and 52 untouched holdout weeks in 2024. Both the baseline specification (`brent_return`) and the augmented specification (`brent_return`, `shipping_shock`, `rainfall_100mm`) include an intercept and are estimated by ordinary least squares on 2023 alone, using Newey-West HAC covariance with 4 lags and small-sample degrees-of-freedom adjustment to accommodate weekly serial correlation. Training coefficients are then frozen and scored on 2024. The primary verdict combines frozen holdout RMSE, the Clark-West (2007) nested forecast test with 4 HAC lags ($\alpha = 0.05$), and the sign of the fitted shipping coefficient.

### Results

| Metric (52 held-out 2024 weeks) | Lagged-oil baseline | Augmented (shipping + rainfall) | Verdict |
| --- | --- | --- | --- |
| Holdout RMSE (decimal return) | `0.037737` | `0.038537` | Worse (`+2.12%` error) |
| $R^2$ versus a zero forecast | `+0.49%` | `-3.78%` | Augmented underperforms predicting 0 |
| $R^2$ versus holdout sample mean | `+0.42%` | `-3.85%` | Diagnostic only (mean unknown ex ante) |
| Directional accuracy | `50.00%` | `51.92%` | Indistinguishable from a coin toss |
| Pearson correlation with outcome | `+0.202` | `+0.094` | Added features weaken correlation |
| Fitted `shipping_shock` $\beta$ | — | `-0.136275` | Contradicts prespecified positive sign |
| Hypothesis supported (`edge_supported`) | — | `False` | 🔴 Rejected |

![Weekly Brent spot and the 2024 holdout error increase after adding shipping and rainfall](images/study-shipping-results.png)

![Panama transit shock vs. next-week Brent return (wrong fitted sign) and 2024 holdout standalone R² vs. zero](images/study-shipping-diagnostics.png)

![Installed Panama shipping workflow](images/study-shipping-workflow.jpg)

### Implementation

Follow these steps from a blank **Research** canvas to build and execute this study end to end:

1. **Fetch the three raw data sources.**
   - Open the left **Node Library** and expand **Data Sources → Shipping & trade**. Drag **IMF PortWatch global ports and chokepoints** onto the canvas twice: set `portid` to `chokepoint2`, `metric` to `n_total`, and request `2022-12-19` to `2023-12-31` in the first node and `2024-01-01` to `2024-12-29` in the second.
   - Expand **Data Sources → Weather & climate** and drag **Open-Meteo forecast / reanalysis** twice for the same two date windows with `latitude = 9.12`, `longitude = -79.72`, and `daily = precipitation_sum`.
   - Expand **Data Sources → Economics & demographics**, add **FRED**, and set `series_id = DCOILBRENTEU` across `2022-12-19` to `2024-12-29` (ensure `FRED_API_KEY` is configured under **Setup → Connections**).
   - Expand **Data Engineering → Join & Group**, add two **Stack Tables** nodes to append the 2023 and 2024 fetches for PortWatch and Open-Meteo respectively, and click **Save & run** to snapshot the raw inputs.
2. **Aggregate to complete UTC weeks and compute features.**
   - Because incomplete weeks (fewer than seven transit or precipitation days, or fewer than three Brent quotes) must be dropped rather than summed short, expand **Code & Custom → Scripting**, add a **Python / SQL / C++ Script** node (set `language = python`), wire the three stacked datasets into `dataset_ids.0`, `dataset_ids.1`, and `dataset_ids.2`, and output weekly Monday-anchored rows with columns `event_time`, `label_end`, `transit_calls`, `rainfall_mm`, and `brent_usd_per_barrel`.
   - From **Data Engineering → Feature Engineering**, wire the weekly table through:
     - **Log Return** (`column = transit_calls`, `periods = 1`, `output = transit_log_ret`) → **Column Math** (`operator = mul`, `column_a = transit_log_ret`, `scalar = -1`, `output = shipping_shock`) so transit declines become positive shocks.
     - **Column Math** (`operator = div`, `column_a = rainfall_mm`, `scalar = 100`, `output = rainfall_100mm`).
     - **Log Return** (`column = brent_usd_per_barrel`, `periods = 1`, `output = brent_return`) and a second **Log Return** (`periods = 1`, `lag = -1`, `output = next_brent_return`) for the forward target.
   - If you keep the three weekly tables separate, align them on `event_time` using **Data Engineering → Join & Group → Observation Join** (`keys = ["event_time"]`, `how = inner`).
3. **Create strict chronological train and holdout tables.**
   - Add two **Data Engineering → Transform & Clean → Filter Rows** (or `Prepare`) nodes connected to the feature table.
   - Name the first `Train (2023)` and filter `event_time <= 2023-12-31` and `label_end <= 2024-01-01`.
   - Name the second `Holdout (2024)` and filter `event_time >= 2024-01-01`.
4. **Estimate the baseline and augmented factor models.**
   - Expand **Quantitative Finance → Statistics & econometrics** and place two **Multifactor regression with Newey-West inference** nodes (`factor_model`).
   - On both nodes, click **Use a saved research dataset** in the Inspector, wire `Train (2023) → research_selection.dataset_id`, set `target_field = next_brent_return`, `decision_time_field = event_time`, `label_end_field = label_end`, `intercept = true`, `hac_lags = 4`, and `small_sample = true`.
   - In the first node (`Baseline Fit`), set `feature_fields = ["brent_return"]`. In the second (`Augmented Fit`), set `feature_fields = ["brent_return", "shipping_shock", "rainfall_100mm"]`.
5. **Score frozen coefficients and run the Clark-West test.**
   - Expand **Quantitative Finance → Research validation** and place two **Frozen linear prediction and price contributions** nodes (`linear_prediction`). Wire `Holdout (2024)` into each node's `research_selection.dataset_id`, and wire each fit's `result → coefficients` (using the result-path picker) so training weights stay strictly frozen.
   - Add **Out-of-sample forecast edge comparison (Clark-West & Diebold-Mariano)** (`forecast_comparison`), set `hac_lags = 4` and `alpha = 0.05`, and wire both frozen prediction outputs and residual series into its inputs.
6. **Add live visual inspection and companion technical analysis.**
   - To inspect Brent trend dynamics right on the canvas, add **Data Engineering → Series & OHLCV → Series Extract** (`column = brent_usd_per_barrel`, `timestamp_column = event_time`).
   - Expand **Technical Analysis** and wire the extracted `Series` into **EMA** (`period = 6`), a second **EMA** (`period = 16`), and **RSI** (`period = 14`). Optionally drop an **Integer Variable** from **Data & Variables → Typed Variables**, set it to `6`, and wire its `Int` socket into the fast EMA's `Period` port so you can sweep the lookback dynamically.
   - Wire both EMAs into **Logic & Control Flow → Comparisons & Crossovers → Crosses Above**, and wire the fast EMA `Series` into **Visualizations → Interactive Displays → Interactive Plot Display** (toggle **Trendline** and hover data-tips directly on the node after running).
   - Click **Check** on the toolbar to verify all port types, then click **Save & run** and inspect the Clark-West receipt under **Runs** and the live chart card on the canvas.

*Reference check:* You can compare your canvas build against the pre-wired bundled copy at any time via **Projects → Bundled end-to-end studies → Panama Canal shipping, weather and Brent**.

### Conclusion

The hypothesis is **not supported (🔴)**. On the untouched 2024 holdout, adding Panama Canal transit shocks and Gatun rainfall degraded Brent forecast RMSE from `0.037737` to `0.038537` and produced a negative shipping coefficient (`-0.136275`) opposite the hypothesized disruption direction. Neither specification is a meaningful standalone predictor ($R^2$ versus zero is `+0.49%` for the baseline and `-3.78%` for the augmented model), demonstrating the value of retaining honest null results rather than tuning lags after seeing the holdout.

## 2. Treasury ETF Returns, Interest Rates, and Federal Reserve Statements 🔴

### Aim

Separate two empirical questions that are frequently conflated in bond research on the iShares 20+ Year Treasury Bond ETF (`TLT`): first, how precisely same-session Treasury yield movements explain contemporaneous `TLT` returns (duration attribution); and second, whether literal policy-term counts from Federal Reserve FOMC statements improve *next-session* `TLT` return forecasts beyond market controls.

### Hypothesis

- **Contemporaneous attribution benchmark (non-forecast):** Same-session changes in the 20-year Treasury yield associate strongly and negatively with same-session `TLT` total returns ($\beta_{\Delta y_{20}} < 0$), consistent with bond duration mechanics.
- **Predictive null ($H_0$) vs. alternative ($H_1$):** Adding FOMC statement occurrence and literal term counts (`statement_flag`, `inflation_count`, `restrictive_count`, `uncertainty_count`) reduces next-session holdout RMSE for `TLT` returns in 2024 relative to a baseline containing only prior-day return and Treasury yield changes.

### Procedure

#### Data and sample

Daily adjusted closing prices and unadjusted OHLCV bars for `TLT` are obtained from Tiingo over January 1, 2022 through December 31, 2024, paired with FRED daily Constant Maturity Treasury yields (`DGS10`, `DGS20`, and `DGS30`) and the Bank of Canada Valet daily USD/CAD series for currency-translation checks. The text corpus consists of all 24 scheduled Federal Reserve FOMC policy statements issued across 2022–2024 (eight per year). Sessions where any of the three Treasury yields is missing on either day $t$ or day $t-1$ are omitted rather than forward-filled.

#### Feature and target construction

Let $P_t$ denote the Tiingo distribution-adjusted close of `TLT`. The simple total return is $R_t = P_t/P_{t-1} - 1$. In the attribution experiment, the dependent variable is the contemporaneous return $R_t$; in the forecasting experiment, the dependent variable is the next-session return $R_{t+1}$, while $R_{t-1}$ (`lag_tlt_return`) serves as a lagged market control. Daily rate controls are the percentage-point change in the 20-year yield (`change_20y_pp`) and the daily change in the 30-year minus 10-year slope (`change_curve_pp`), both observed at the decision close.

Each FOMC statement is scanned deterministically for literal mentions of `inflation`, `restrictive`, `increase`, `reduce`, and `uncertainty`, alongside a binary release-day indicator (`statement_flag`). In a separate human-review pass over the 24 statements, candidate numeric phrases such as `"0 to 1/4 percent"` are inspected in full sentence context before publication so fractional bounds (`0.25%`) are never misparsed as integers (`4%`).

#### Estimation and holdout protocol

Both experiments share an identical chronological split: 494 training sessions across 2022–2023 (dropping any boundary row whose target matures in 2024) and 247 untouched holdout sessions in 2024. The attribution baseline regresses $R_t$ on `change_20y_pp`, while the augmented attribution adds `change_curve_pp`. The forecast baseline regresses $R_{t+1}$ on `change_20y_pp`, `change_curve_pp`, and `lag_tlt_return`, while the augmented forecast adds `statement_flag`, `inflation_count`, `restrictive_count`, and `uncertainty_count`. Both regressions include an intercept and are estimated by ordinary least squares (`hac_lags = 0`, small-sample covariance) on 2022–2023, then scored with frozen weights on 2024.

### Results

| Experiment (494 train 2022–2023 / 247 holdout 2024) | Baseline RMSE | Augmented RMSE | $R^2$ vs. zero forecast | Verdict |
| --- | --- | --- | --- | --- |
| Contemporaneous rate attribution (non-forecast) | `0.002209` | `0.002156` | `+93.87%` → `+94.16%` | Strong same-session duration identity |
| **Next-session FOMC statement forecast** | **`0.008928`** | **`0.008939`** | **`-0.69%` → `-0.92%`** | 🔴 **Worse than predicting zero** |

In the attribution fit, the training 20-year yield coefficient is `-0.176771` per percentage point (`R² = 0.9261`), and the frozen 2024 fit achieves `91.1%` same-day directional agreement (`Pearson r = +0.973`). In sharp contrast, next-session forecasting shows virtually no predictive signal: directional accuracy falls from `47.4%` (market controls) to `45.7%` (with statement counts), Pearson correlation sits near `+0.06`, and both models lose to a constant zero forecast.

![Same-session 20-year yield change against the TLT return, and holdout skill versus predicting zero](images/study-tlt-attribution-results.png)

![Next-session statement counts fail to beat a zero return](images/study-tlt-news-results.png)

![TLT price vs. 20-year Treasury yield regime (2022–2024) and next-session FOMC forecast scatter](images/study-tlt-fomc-diagnostics.png)

### Implementation

Build the attribution and forecasting experiments as two separate **Research** graphs so same-day yield changes can never accidentally enter a forward forecast:

1. **Fetch prices, yields, and FOMC statements.**
   - Under **Data Sources → Market prices & trading**, add **Tiingo daily prices** (`ticker = TLT`, `2022-01-01` to `2024-12-31`).
   - Under **Data Sources → Economics & demographics**, add three **FRED** nodes for `DGS10`, `DGS20`, and `DGS30` over the same dates.
   - Import your saved FOMC statement CSV/JSON file via **Import file** at the bottom of the left library (or add a **Saved Dataset** node from **Data Sources → Local & Saved**).
2. **Extract text counts and compute rate changes.**
   - Expand **Natural Language & Text → Extraction & Summary**, add **Structured Text Features** (`action = preview`), wire the statements dataset into `dataset_ids.0`, set `text_fields = ["text"]`, and enter `terms = ["inflation", "restrictive", "increase", "reduce", "uncertainty"]`. Run the preview to inspect candidate numbers (such as `0 to 1/4 percent` → `0.25%`) before publishing.
   - From **Data Engineering → Feature Engineering**, use **Lag & Returns** (`mode = pct_change`, `column = adjClose`, `periods = 1`) for `tlt_total_return` and `lag_tlt_return`, and **Lag & Returns** (`mode = diff`, `periods = 1`) on `DGS20` and on `(DGS30 - DGS10)` (via **Column Math**) for `change_20y_pp` and `change_curve_pp`.
   - Combine the price, yield, and statement tables on `event_time` using **Data Engineering → Join & Group → Observation Join** (`keys = ["event_time"]`, `how = inner`).
3. **Split chronologically into 2022–2023 training and 2024 holdout.**
   - Wire the joined table into two **Filter Rows** (`Prepare`) nodes: `Train (2022–2023)` keeping `label_end <= 2024-01-01` (494 rows), and `Holdout (2024)` keeping `event_time >= 2024-01-01` (247 rows).
4. **Configure the two separate regressions.**
   - Add two **Quantitative Finance → Statistics & econometrics → Multifactor regression with Newey-West inference** nodes (`hac_lags = 0`, `intercept = true`, `small_sample = true`) wired to `Train (2022–2023)`:
     - **Attribution graph:** `target_field = tlt_total_return`; baseline `feature_fields = ["change_20y_pp"]`; augmented `feature_fields = ["change_20y_pp", "change_curve_pp"]`.
     - **Forecast graph:** `target_field = next_tlt_total_return`; baseline `feature_fields = ["change_20y_pp", "change_curve_pp", "lag_tlt_return"]`; augmented adds `statement_flag`, `inflation_count`, `restrictive_count`, and `uncertainty_count`.
5. **Score holdout predictions and compare errors.**
   - Wire each model's `result.coefficients` and `Holdout (2024)` into **Frozen linear prediction and price contributions**, then connect both pairs of predictions and residuals into **Out-of-sample forecast edge comparison (Clark-West & Diebold-Mariano)** (`alpha = 0.05`).
6. **Build the live candlestick and NLP inspection view.**
   - Wire the unadjusted `TLT` dataset into **Data Engineering → Series & OHLCV → OHLCV Extract**, then connect its `OHLCV` socket to **Visualizations → Interactive Displays → Candlestick Display** to inspect price bars and volume directly inside the workspace.
   - Connect `Series Extract` (`column = close`) into **Technical Analysis → EMA** (`period = 12` driven by an **Integer Variable** node), a second **EMA** (`period = 26`), and **RSI** (`period = 14`), and wire the FOMC statements dataset into **Natural Language & Text → Corpus Analysis → TF-IDF Keywords**.
   - Click **Check**, then **Save & run**.

*Reference check:* Compare your finished graphs with **Projects → Bundled end-to-end studies → TLT rates, Fed statements and currency**.

### Conclusion

The predictive FOMC keyword-count hypothesis is **not supported (🔴)**. Contemporaneous 20-year yield changes tightly describe same-day `TLT` returns (`holdout R² = +94.16%` versus zero), confirming bond duration arithmetic, but neither market controls nor raw statement word counts forecast the next session (`R² = -0.69%` and `-0.92%` versus zero). Keeping attribution and forecasting in separate workflows prevents a strong contemporaneous identity from being misread as predictive alpha.

## 3. CFTC Wheat Positioning, Plains Weather, and WEAT Returns 🟢

### Aim

Investigate whether extreme speculative positioning by Managed Money funds in CBOT Soft Red Winter (SRW) Wheat futures predicts subsequent four-week returns of the Teucrium Wheat ETF (`WEAT`) out-of-sample, and verify whether the signal survives autocorrelation-adjusted testing and purged nested walk-forward cross-validation.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding standardized Managed Money crowding (`managed_money_crowding_z`) does not reduce four-week `WEAT` forecast error relative to a lagged-return baseline (`lag_weat_return`).
- **Alternative hypothesis ($H_1$):** Because speculative funds do not take physical grain delivery, crowded one-sided long positioning creates mean-reverting unwind pressure over the following four weeks ($\beta_{\text{crowding}} < 0$), lowering frozen holdout RMSE (`Clark-West HAC(4) p < 0.05`) and purged nested Ridge CV error.

### Procedure

#### Data and sample

Three complementary datasets cover December 2013 through December 2025: weekly CFTC Disaggregated Commitments of Traders reports for `WHEAT-SRW - CHICAGO BOARD OF TRADE` (retaining the larger open-interest record whenever a report date is revised), daily adjusted closing prices for `WEAT` from Tiingo, and daily Open-Meteo ERA5 weather (`temperature_2m_max`, `precipitation_sum`, and `et0_fao_evapotranspiration`) at a central Kansas Plains grid cell (`38.5°N, 98.5°W`). After the 52-week standardization warm-up, 566 valid weekly decision points span 2015 through 2025.

#### Feature and target construction

For every Tuesday COT report $i$, net Managed Money exposure is scaled by total open interest, $s_i = (\text{MM\_Long}_i - \text{MM\_Short}_i)/\text{OI}_i$. Crucially, the crowding z-score is computed on the **complete, unfiltered** weekly COT series before any price or weather exclusions are applied, using strictly causal trailing windows of the preceding 52 reports ($i-52$ through $i-1$, excluding report $i$ itself):

$$\text{managed\_money\_crowding\_z}_i = \frac{s_i - \bar{s}_{i-52:i-1}}{\hat{\sigma}_{i-52:i-1}}$$

Using sample standard deviation ($n-1$ denominator) and omitting any degenerate window with $\hat{\sigma} \le 10^{-12}$ ensures zero lookahead. Because CFTC reports reflect Tuesday positions and are released Friday afternoon, each decision is anchored to the Friday on or after the report date (three calendar days later). The decision price $P_t$ is the latest strictly positive `WEAT` adjusted close on or before the decision date (looking back at most three calendar days for market holidays). The baseline feature is the trailing one-week log return (`lag_weat_return`), and the dependent variable is the four-week (28-calendar-day) forward log return (`next_4w_weat_return`). A 28-day Kansas drought anomaly (`plains_drought_anomaly`, defined as evapotranspiration minus precipitation scaled by 100 relative to the same calendar window one to four years earlier) is retained alongside the panel for companion machine-learning and anomaly checks, while the frozen factor model tests `lag_weat_return` and `managed_money_crowding_z`.

#### Estimation and holdout protocol

Weekly sampling of four-week forward returns induces a three-week overlap across consecutive observations. Accordingly, both the in-sample coefficient covariance (`factor_model`) and the out-of-sample Clark-West test (`forecast_comparison`) employ Newey-West HAC standard errors with 4 lags and small-sample correction. The primary chronological split trains on 465 weeks from 2015–2023 (closing all training labels prior to 2024) and evaluates frozen coefficients on 101 untouched weeks across 2024–2025. As a secondary robustness check, a purged nested walk-forward Ridge protocol (`nested_research`) refits rolling windows with a 4-row purge gap so no four-week label spans adjacent train and validation folds.

### Results

| Metric | Baseline (`lag_weat_return`) | Augmented (lag + crowding) | Significance / change |
| --- | --- | --- | --- |
| Training `managed_money_crowding_z` $\beta$ (HAC 4) | — | `-0.01441` | $t = -3.211, \; p = 0.00132$ |
| 2024–2025 Holdout RMSE (`n = 101`) | `0.056905` | **`0.052865`** | **`-7.10%` error reduction** |
| Holdout $R^2$ versus lagged baseline | `0.00%` | **`+13.70%`** | Clark-West HAC(4) **$p = 0.03077$** |
| $R^2$ versus a zero forecast | `+2.90%` | **`+16.20%`** | Zero-forecast RMSE `0.05775` |
| $R^2$ versus holdout sample mean | `-3.11%` | **`+11.01%`** | Mean-forecast RMSE `0.05604` |
| Pearson correlation with outcome | `-0.013` | **`+0.3345`** | Directional accuracy `60.40% → 65.35%` |
| Purged Nested Ridge CV MSE | `0.005349` | **`0.005319`** | Lower rolling OOS CV error |
| Hypothesis supported (`edge_supported`) | — | **`True`** | 🟢 **Supported** |

![CFTC Managed-Money Crowding Z-Score vs 4-Week WEAT Return and 2024–2025 Holdout Error Reduction](images/study-wheat-crowding-results.png)

![CFTC wheat crowding regime history (2015–2025), 2024–2025 holdout return tracking, and purged nested walk-forward Ridge CV MSE by fold](images/study-wheat-diagnostics.png)

### Implementation

Follow these steps to construct the full wheat crowding study on a blank **Research** canvas:

1. **Acquire the positioning, price, and weather datasets.**
   - Under **Data Sources → Market prices & trading**, add **CFTC Commitments of Traders** (filter `market = WHEAT-SRW - CHICAGO BOARD OF TRADE`, `2013-12-01` to `2025-12-31`) and **Tiingo daily prices** (`ticker = WEAT`, same range).
   - Under **Data Sources → Weather & climate**, add **Open-Meteo forecast / reanalysis** at `latitude = 38.5`, `longitude = -98.5` for `temperature_2m_max`, `precipitation_sum`, and `et0_fao_evapotranspiration` (split into 366-day blocks and combined via **Stack Tables**).
2. **Compute causal crowding on the full COT history before joining.**
   - Wire the CFTC dataset into **Data Engineering → Feature Engineering → Column Math** to compute net share `(mm_long - mm_short) / open_interest` into `managed_money_net_oi`.
   - Wire that output into **Data Engineering → Feature Engineering → Lagged Window Standardize** with `column = managed_money_net_oi`, `time_column = report_date`, `window = 52`, `lag = 1`, `min_std = 1e-12`, and `output = managed_money_crowding_z`. (Do not substitute **Rolling Z-Score**, which includes the current observation inside the normalization window.)
   - Anchor each report to the following Friday, attach the latest `WEAT` close on or before each anchor and 28 days forward (using **Log Return** on aligned weekly prices or a short alignment script for holiday lookbacks), and align the tables on `event_time` via **Observation Join**.
3. **Split chronologically and fit the frozen factor comparison.**
   - Connect two **Filter Rows** (`Prepare`) nodes: `Train (2015–2023)` keeping `label_end <= 2024-01-01` (465 rows), and `Holdout (2024–2025)` keeping `event_time >= 2024-01-01` (101 rows).
   - Add two **Quantitative Finance → Statistics & econometrics → Multifactor regression with Newey-West inference** nodes (`hac_lags = 4`, `intercept = true`, `small_sample = true`), both targeting `next_4w_weat_return`: set `feature_fields = ["lag_weat_return"]` in the baseline and `["lag_weat_return", "managed_money_crowding_z"]` in the augmented model.
   - Connect both models and `Holdout (2024–2025)` to two **Frozen linear prediction and price contributions** nodes, then wire both outputs into **Out-of-sample forecast edge comparison (Clark-West & Diebold-Mariano)** (`hac_lags = 4`, `alpha = 0.05`).
4. **Build the purged nested walk-forward check.**
   - On a companion graph (or separate branch), wire the full 2015–2025 table into two **Quantitative Finance → Research validation → Nested purged ridge research protocol** nodes (`purge_gap = 4`), comparing `["lag_weat_return"]` against `["lag_weat_return", "managed_money_crowding_z"]`.
5. **Build the live interactive monitoring and ML canvas.**
   - Add **Series Extract** on `weat_adjusted_close` → **Technical Analysis → RSI** (`period = 14`), and wire a **Float Variable** (`literal = 45.0` from **Data & Variables → Typed Variables**) into **Logic & Control Flow → Compare** (`operator = lt`) to flag oversold weeks.
   - Add a second **Series Extract** on `managed_money_crowding_z` → **Compare** (`operator = lt`, `scalar = -0.5`), combine both booleans with **Logic & Control Flow → Boolean Logic → AND**, and wire `managed_money_crowding_z` directly into **Visualizations → Interactive Displays → Interactive Plot Display** (enabling **±1σ** bands right on the card).
   - Optionally branch the joined table through **Train / Test Split** (`test_size = 0.3`, `shuffle = false`) → **Machine Learning & AI → LightGBM Regressor** and **Anomaly Detection** (`contamination = 0.05`).
   - Click **Check**, then **Save & run**.

*Reference check:* Compare your graphs with **Projects → Bundled end-to-end studies → CFTC Wheat crowding, Kansas weather and WEAT**.

### Conclusion

The hypothesis is **supported out-of-sample (🟢)**. Managed Money crowding carries the prespecified negative unwind sign in training (`t = -3.211, p = 0.00132`), cuts frozen 2024–2025 holdout RMSE by `7.10%` (`Clark-West HAC(4) p = 0.03077`), achieves genuine standalone skill (`R² = +16.20%` vs. zero, `+11.01%` vs. the holdout mean, `IC = +0.3345`, `65.35%` directional accuracy), and lowers purged nested Ridge CV error. Including the retained Kansas drought feature in the same linear regression adds no incremental explanatory power (`p = 0.97`), confirming that speculative positioning drives the signal.

## 4. Financial News Polarity and Long-Duration Treasury Returns 🟢

### Aim

Test whether separating macroeconomic business articles into directional positive versus negative lexicons (`news_polarity_28d`) improves two-week `TLT` return forecasts beyond lagged returns and 20-year Treasury yield changes—and use a strict unsegregated keyword-count ablation to verify whether directional sign separation, rather than raw headline attention, is responsible for any gain.

### Hypothesis

- **Null hypothesis ($H_0$):** Trailing 28-day directional news polarity (`news_polarity_28d`) does not reduce two-week `TLT` forecast error beyond lagged `TLT` return (`lag_tlt_return`) and trailing 20-year yield change (`change_20y_pp`).
- **Alternative hypothesis ($H_1$):** Directional news polarity lowers frozen holdout RMSE (`Clark-West HAC(2) p < 0.05`), while an unsegregated lexicon-volume placebo (`unsegregated_term_rate_28d`) built from the identical articles fails to improve on the baseline.

### Procedure

#### Data and sample

Article text is collected from The Guardian business section across January 1, 2015 through December 31, 2025 using the fixed query `recession OR crisis OR inflation OR federal reserve OR markets OR economy`, capped at 400 relevance-ranked articles per calendar year (4,400 articles total). Market controls and targets combine Tiingo daily adjusted `TLT` closes with FRED 20-year Treasury yields (`DGS20`). Weekly Friday decision dates run from August 21, 2015 through November 1, 2025, yielding 531 eligible decision points.

#### Feature and target construction

At each Friday anchor $t$, decision prices and yields use the latest observation on or before day $t$ (looking back at most three calendar days). The baseline controls are the trailing seven-day `TLT` log return (`lag_tlt_return`) and the trailing seven-day percentage-point change in `DGS20` (`change_20y_pp`). The target is the 14-calendar-day forward `TLT` log return (`next_2w_tlt_return`).

Across the trailing 28 calendar days ending on and including day $t$, total positive-lexicon hits $P_t$, total negative-lexicon hits $N_t$, and total retrieved articles $A_t$ are summed across the full corpus (days without articles contribute zero). Both text features are computed as ratios of those 28-day totals—never as averages of individual article scores:

$$\text{news\_polarity\_28d}_t = \frac{P_t - N_t}{P_t + N_t + 1}, \qquad \text{unsegregated\_term\_rate\_28d}_t = \frac{P_t + N_t}{A_t + 1}$$

#### Estimation and holdout protocol

Observations are split chronologically into 435 training weeks (2015–2023, closing all labels before 2024) and 96 untouched holdout weeks (2024–2025). Because weekly two-week returns overlap by one week, both in-sample inference and out-of-sample Clark-West testing use Newey-West HAC covariance with 2 lags. Two parallel augmented specifications—one adding `news_polarity_28d`, the other substituting the placebo `unsegregated_term_rate_28d`—are estimated on 2015–2023 and evaluated with frozen coefficients against the shared baseline on 2024–2025.

### Results

| Specification (`435 train / 96 holdout`) | Baseline RMSE | Augmented RMSE | $R^2$ vs. baseline | $R^2$ vs. zero | Pearson IC | Clark-West HAC(2) $p$ | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Segregated polarity (`news_polarity_28d`)** | `0.024261` | **`0.023761`** (`-2.06%`) | **`+4.08%`** | **`+4.63%`** | **`+0.2416`** | **`0.04425`** | 🟢 Relative edge (modest standalone) |
| Unsegregated count control (ablation) | `0.024261` | `0.024354` (`+0.39%`) | `-0.77%` | `-0.19%` | `+0.029` | `0.87175` | 🔴 Fails (worse than zero) |

In training, `news_polarity_28d` carries $\beta = +0.00974$ (HAC(2) $t = +2.175, p = 0.02962$). Holdout directional accuracy rises from `56.25%` (baseline) to `59.38%` for segregated polarity, while the shared baseline itself explains only `+0.57%` versus a zero forecast.

![Holdout cumulative error gain for segregated polarity and the unsegregated control](images/study-news-polarity-results.png)

![The Guardian 28-day segregated macro polarity vs. unsegregated volume (2015–2025) and relative vs. standalone holdout R² reality check](images/study-news-polarity-diagnostics.png)

### Implementation

Follow these steps on a blank **Research** canvas to build both the primary polarity study and its unsegregated ablation:

1. **Fetch news, yields, and `TLT` prices.**
   - Under **Data Sources → News & intelligence**, add **The Guardian article text** (`section = business`, query `recession OR crisis OR inflation OR federal reserve OR markets OR economy`, fetched year-by-year across 2015–2025 and stacked with **Stack Tables**; configure `GUARDIAN_API_KEY` under **Setup → Connections**).
   - Under **Data Sources → Economics & demographics**, add **FRED** (`series_id = DGS20`), and under **Data Sources → Market prices & trading**, add **Tiingo daily prices** (`ticker = TLT`).
2. **Score directional hits and aggregate 28-day calendar windows.**
   - Wire the stacked Guardian corpus into **Natural Language & Text → Extraction & Summary → Structured Text Features**, populating `positive_terms` (bond-supportive / disinflationary terms) and `negative_terms` (hawkish / inflationary terms) so each article receives `positive_hits` and `negative_hits`.
   - Wire that table into three **Data Engineering → Feature Engineering → Calendar Sum** nodes (`window_days = 28`, `time_column = event_time`) to sum `positive_hits`, `negative_hits`, and `article_count` over true calendar windows including day $t$. (Avoid **Rolling Feature**, whose row-based lag skips day $t$ and ignores zero-article calendar days.)
   - Use **Column Math** nodes to compute `news_polarity_28d = (pos_28d - neg_28d) / (pos_28d + neg_28d + 1)` and `unsegregated_term_rate_28d = (pos_28d + neg_28d) / (articles_28d + 1)`.
   - Align Friday anchors with 7-day `TLT` lag, 7-day `DGS20` change, and 14-day forward `TLT` log return via **Observation Join** (`keys = ["event_time"]`).
3. **Split chronologically and run primary vs. ablation comparisons.**
   - Add `Train (2015–2023)` (`label_end <= 2024-01-01`, 435 rows) and `Holdout (2024–2025)` (`event_time >= 2024-01-01`, 96 rows) using **Filter Rows**.
   - Place **Multifactor regression with Newey-West inference** (`hac_lags = 2`, `intercept = true`, `target_field = next_2w_tlt_return`) for three specs: Baseline (`lag_tlt_return`, `change_20y_pp`), Polarity (adding `news_polarity_28d`), and Unsegregated Control (adding `unsegregated_term_rate_28d`).
   - Score all three on `Holdout (2024–2025)` using **Frozen linear prediction and price contributions**, and wire Polarity vs. Baseline and Unsegregated vs. Baseline into separate **Out-of-sample forecast edge comparison** nodes (`hac_lags = 2`, `alpha = 0.05`).
4. **Add live trigger and bar visualization.**
   - Wire `news_polarity_28d` through **Series Extract** into **Visualizations → Interactive Displays → Interactive Plot Display** (switch the display card's mode tab to **Bar** and toggle **±1σ**).
   - Wire a **Float Variable** (`literal = 0.10`) into **Threshold Trigger** (`operator = gt`) to see how the same polarity stream drives a live signal listener.
   - Click **Check**, then **Save & run**.

*Reference check:* Compare your graphs with **Projects → Bundled end-to-end studies → Guardian macro-news polarity and TLT**.

### Conclusion

The relative comparison is **supported (🟢)**: segregated news polarity beats the lag-and-yield baseline (`-2.06%` RMSE, `Clark-West HAC(2) p = 0.04425`, `IC = +0.2416`), whereas removing directional segregation on the exact same articles degrades forecasts (`OOS R² = -0.77%`, `p = 0.872`). Even so, standalone predictability remains modest (`R²` versus zero is `+4.63%`, directional accuracy `59.38%`), showing why both relative and standalone metrics must always be inspected together.

## 5. Short-Term Moving Average, RSI, and MACD Stock Signals 🔴

### Aim

Test whether three textbook retail technical-analysis rules—`EMA(9)/EMA(21)` crossovers, `RSI(14)` 30/70 overbought/oversold triggers, and `MACD(12,26,9)` histogram sign—deliver statistically significant cross-sectional stock-selection skill on liquid US equities using only daily OHLCV bars.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding binary retail indicator states (`ema9_21_cross`, `rsi14_30_70`, `macd_sign`) does not improve out-of-sample forecasts of market-neutral 60-trading-day stock returns (`next_60d_rel_return`) relative to lagged relative returns (`lag_rel_return`).
- **Alternative hypothesis ($H_1$):** Retail crossover and oscillator triggers positively predict cross-sectional equity outperformance across 2020–2025 (`Clark-West HAC(3) p < 0.05`, positive OOS $R^2$).

### Procedure

#### Data and sample

The universe consists of 30 liquid blue-chip Dow-30 US equities (`AAPL`, `MSFT`, `JPM`, `XOM`, `JNJ`, `WMT`, `PG`, `KO`, `CVX`, `CAT`, `HD`, `UNH`, `BAC`, `DIS`, `INTC`, `CSCO`, `VZ`, `PFE`, `MRK`, `IBM`, `NVDA`, `GS`, `AMGN`, `HON`, `MMM`, `BA`, `NKE`, `CRM`, `AXP`, and `TRV`), using split- and dividend-adjusted daily OHLCV bars from January 3, 2011 through December 31, 2025. Membership is fixed across the sample rather than dynamically reconstituted, and no fundamental, macro, or news inputs are used.

#### Feature and target construction

All indicators are computed per symbol on the complete daily history starting in 2011 so moving averages and oscillators warm up cleanly before the 2012 evaluation start. Each indicator is mapped into its standard discrete retail rule:

- `ema9_21_cross`: $+1$ when $\text{EMA}_9 > \text{EMA}_{21}$, else $-1$.
- `rsi14_30_70`: $+1$ when $\text{RSI}_{14} < 30$ (oversold), $-1$ when $\text{RSI}_{14} > 70$ (overbought), and $0$ in between.
- `macd_sign`: $+1$ when the $\text{MACD}(12,26,9)$ histogram is strictly positive, else $-1$.

Rebalance dates are sampled every 20 trading days starting at index 260 of the shared 30-stock trading calendar (requiring at least 20 stocks with finite indicators and a valid session 60 trading days ahead). To strip out broad equity-market beta and isolate pure stock selection, both the forward 60-trading-day log return and the trailing 60-trading-day log return are cross-sectionally demeaned on each rebalance date $t$ across only the stocks present on date $t$, yielding `next_60d_rel_return` and `lag_rel_return`.

#### Estimation and holdout protocol

The panel is split chronologically into 2,940 stock-date rows from 2012–2019 (all labels closed prior to 2020) and 2,160 untouched holdout rows from 2020–2025—a holdout spanning the 2020 pandemic crash, the 2022 tightening bear market, and the 2023–2025 expansion. Baseline (`lag_rel_return`) and augmented (`lag_rel_return` + three retail rules) models are estimated via ordinary least squares (`hac_lags = 0`, small-sample covariance) on 2012–2019 and scored frozen on 2020–2025 using Clark-West HAC(3) to match the 60-day label overlap. A companion purged nested Ridge walk-forward check (`outer_train = 2400`, `outer_test = 600`, 3 inner splits, `purge_gap = 90`, $\alpha \in \{50, 250, 1000, 3000, 10000\}$) evaluates rolling regularized performance.

### Results

| Metric (30 Dow-30 stocks, 2020–2025 holdout, `n = 2,160`) | Baseline | Retail EMA 9/21 + RSI 14 + MACD | Verdict |
| --- | --- | --- | --- |
| Training individual indicator $p$-values | — | `0.49` to `0.53` | Indistinguishable from noise |
| Holdout RMSE | `0.12003` | `0.12007` | Worse |
| $R^2$ versus lagged baseline | `0.000%` | **`-0.077%`** | Negative relative skill |
| $R^2$ versus zero forecast / holdout mean | `+0.004%` | `-0.074%` | No standalone predictive skill |
| Clark-West (2007) HAC(3) $p$-value | — | **`0.646`** | Cannot reject null |
| Pearson IC / directional accuracy | `+0.007` / `48.0%` | `-0.008` / `48.8%` | Wrong sign, below 50% |
| Purged Nested Ridge CV MSE | `0.013327` | `0.013342` (`+0.11%`) | Worsens CV error |
| 20-day net-of-cost long/short Sharpe | — | **`-0.26`** | Negative net return |
| Hypothesis supported (`edge_supported`) | — | **`False`** | 🔴 **Not supported** |

![Retail EMA(9)/EMA(21) whipsaws and RSI(14) 30/70 thresholds on retained AAPL bars, plus out-of-sample failure across 2018, 2020, and 2022 splits](images/study-ta-beginner-results.png)

*(See also the direct side-by-side equity curves against the 6-indicator ensemble in Chapter 6.)*

### Implementation

Build the 30-stock panel and hypothesis test directly on the **Research** canvas:

1. **Fetch and stack the 30 equity histories.**
   - Under **Data Sources → Market prices & trading**, fetch adjusted daily bars (e.g., via **Tiingo daily prices** or **Yahoo Finance (unofficial personal research)**, splitting 15-year ranges into two windows if needed) for each of the 30 symbols.
   - Combine all symbols into one long table with columns `symbol`, `session_date`, `open`, `high`, `low`, `close`, and `volume` using **Data Engineering → Join & Group → Stack Tables** (use **Stack Tables** to append rows vertically—not **Join Tables**).
2. **Compute indicators inside each symbol without cross-stock bleed.**
   - From **Data Engineering → Feature Engineering**, chain four **Grouped Indicator** nodes (`group_column = symbol`, `time_column = session_date`, `value_column = close`):
     1. `indicator = ema`, `period = 9`, `output = ema_9`
     2. `indicator = ema`, `period = 21`, `output = ema_21`
     3. `indicator = rsi`, `period = 14`, `output = rsi_14`
     4. `indicator = macd`, `fast = 12`, `slow = 26`, `signal = 9`, `output_key = histogram`, `output = macd_hist`
3. **Convert indicators into discrete retail rule codes and compute returns.**
   - Chain three **Data Engineering → Feature Engineering → Threshold Code** nodes:
     1. `rule = above`, `column = ema_9`, `other_column = ema_21`, `output = ema9_21_cross` (`+1 / -1`)
     2. `rule = bands`, `column = rsi_14`, `low = 30`, `high = 70`, `output = rsi14_30_70` (`+1 / 0 / -1`)
     3. `rule = sign`, `column = macd_hist`, `output = macd_sign` (`+1 / -1`)
   - Add two **Log Return** nodes (`group_column = symbol`, `time_column = session_date`, `column = close`): `periods = 60, lag = 0` for trailing 60-day return and `periods = 60, lag = -60` for the forward 60-day target.
4. **Sample rebalance dates and remove cross-sectional market beta.**
   - Wire the table into **Data Engineering → Transform & Clean → Sample Dates** (`time_column = session_date`, `step = 20`, `offset = 260`, `horizon = 60`) and filter `session_date >= 2012-01-01` (dropping any date with fewer than 20 complete symbols).
   - Wire the filtered table into two **Data Engineering → Feature Engineering → Group Demean** nodes (`group_column = session_date`) to demean the trailing and forward 60-day returns into `lag_rel_return` and `next_60d_rel_return`. Always run **Group Demean** *after* filtering incomplete rows so the daily mean reflects the exact active cross-section.
5. **Run the frozen holdout test and purged nested CV.**
   - Split via **Filter Rows** into `Train (2012–2019)` (`label_end <= 2020-01-01`, 2,940 rows) and `Holdout (2020–2025)` (`session_date >= 2020-01-01`, 2,160 rows).
   - Wire `Train` into two **Multifactor regression with Newey-West inference** nodes (`hac_lags = 0`, `intercept = true`, `target_field = next_60d_rel_return`): baseline `["lag_rel_return"]` vs. augmented `["lag_rel_return", "ema9_21_cross", "rsi14_30_70", "macd_sign"]`.
   - Score both on `Holdout` via **Frozen linear prediction and price contributions** and connect into **Out-of-sample forecast edge comparison** (`hac_lags = 3`, `alpha = 0.05`).
   - Optionally wire the full panel into **Nested purged ridge research protocol** (`purge_gap = 90`, `ridge_alphas = [50, 250, 1000, 3000, 10000]`).
6. **Build a live single-stock Candlestick & indicator inspection view.**
   - Drop a **Saved Dataset** of daily `AAPL` bars, wire **OHLCV Extract** → **Visualizations → Interactive Displays → Candlestick Display**, and wire **Series Extract** (`close`) → **EMA(9)** (period driven by an **Integer Variable** set to `9`), **EMA(21)**, **RSI(14)** → **Interactive Plot Display**, and **MACD(12,26,9)** (`output_key = histogram`).
   - Click **Check**, then **Save & run**.

*Reference check:* Compare your finished workflows against **Projects → Bundled end-to-end studies → Stocks TA · Beginner EMA 9/21 + RSI 14 + MACD Disproved**.

### Conclusion

The hypothesis is **not supported (🔴)**. Across 30 real Dow-30 stocks and a six-year untouched holdout, binary retail crossover and oscillator rules fail in-sample (`p > 0.48`), worsen frozen holdout error (`OOS R² = -0.077%`, `Clark-West p = 0.646`), degrade purged nested Ridge CV (`+0.11%` MSE), and produce negative net long/short Sharpe (`-0.26`). Discretizing continuous price series into fixed `±1` thresholds destroys volatility context and cross-sectional rank information.

## 6. Multi-Indicator Technical Stock Selection 🟢

### Aim

Evaluate whether replacing binary retail triggers with six continuous, volatility-aware, cross-sectionally standardized pure-OHLCV technical indicators—tested on the exact same 30 Dow-30 US stocks, calendar, and 2020–2025 holdout as Chapter 5—produces a statistically robust out-of-sample stock-selection edge.

### Hypothesis

- **Null hypothesis ($H_0$):** The six standardized technical indicators add no out-of-sample accuracy for `next_60d_rel_return` beyond `lag_rel_return`.
- **Alternative hypothesis ($H_1$):** Continuous price-anchoring, volatility-scaled momentum, path-continuity, trend-separation, and volatility-dispersion indicators reduce frozen holdout error (`Clark-West HAC(3) p < 0.05`), remain significant on strictly non-overlapping quarterly rebalances (`step = 60`), improve purged nested Ridge CV MSE, and hold across independent split years (`2018`, `2020`, `2022`).

### Procedure

#### Data, universe, and shared baseline

To guarantee an exact apples-to-apples comparison against Chapter 5, this study holds constant the 30-stock Dow-30 universe, the 2011–2025 adjusted daily OHLCV bars, the shared trading calendar, the 20-day rebalance grid, the cross-sectionally demeaned 60-trading-day target (`next_60d_rel_return`), the lagged baseline (`lag_rel_return`), and the 2012–2019 (`n = 2,940`) versus 2020–2025 (`n = 2,160`) split. Only the technical predictors change.

#### Six continuous OHLCV predictors

Each indicator is grounded in documented behavioral or risk-dispersion mechanisms and computed strictly from OHLCV data through day $t$:

1. **52-Week High Ratio (`high52w_ratio`):** Current adjusted close divided by the 252-day Donchian upper channel, capturing investor anchoring near annual highs (George & Hwang, 2004).
2. **Volatility-Scaled 12–1 Month Momentum (`mom_12_1_vol`):** $\ln(C_{t-21}/C_{t-252})$ divided by `NATR(14)` in percent, capturing medium-term momentum while skipping short-term reversal and normalizing by realized volatility (Barroso & Santa-Clara, 2015).
3. **Frog-in-the-Pan Continuity (`fip_12`):** $\operatorname{sign}(\ln(C_{t-21}/C_{t-252})) \times (\text{up} - \text{down})/(\text{up} + \text{down})$ over the 231 daily close-to-close changes from $t-252$ to $t-21$, separating smooth information arrival from choppy jumps (Da, Gurun & Warachka, 2014).
4. **Continuous Trend Spread (`ema50_200_spread`):** $(\text{EMA}_{50} - \text{EMA}_{200})/\text{EMA}_{200}$, preserving full trend magnitude rather than collapsing it to $\pm 1$.
5. **Bollinger Bandwidth (`bb_bw`):** 20-day, $2\sigma$ Bollinger Band width measuring volatility compression versus expansion.
6. **Normalized Average True Range (`natr14`):** 14-day ATR as a percentage of close, capturing cross-sectional range risk.

On each rebalance date $t$, every raw indicator is standardized *strictly within that day's active cross-section* (subtracting day $t$'s cross-sectional mean and dividing by day $t$'s sample standard deviation), yielding `high52w_ratio_cs`, `mom_12_1_vol_cs`, `fip_12_cs`, `ema50_200_spread_cs`, `bb_bw_cs`, and `natr14_cs`. Same-day cross-sectional scaling eliminates regime drift without touching future dates.

#### Four independent validation tests

1. **Primary monthly-step holdout (`step = 20`, `n = 2,160`):** Frozen 2012–2019 OLS weights evaluated on 2020–2025 with Clark-West HAC(3).
2. **Strictly non-overlapping quarterly check (`step = 60`, `n = 720`):** Eliminates all label overlap to confirm significance is not an artifact of overlapping windows.
3. **Purged nested Ridge walk-forward CV:** Same rolling protocol and 90-row purge gap as Chapter 5.
4. **Three independent split years (`2018`, `2020`, `2022`):** Confirms the signal is not specific to a single crisis start date.

### Results

| Verification test | Baseline | 6-Indicator Pure TA Ensemble | Statistical / economic readout |
| --- | --- | --- | --- |
| Primary holdout (`2020–2025, n = 2,160`) RMSE | `0.12003` | **`0.11951`** (`-0.44%`) | Relative OOS $R^2 = +0.872\%$, Clark-West $p = 0.00151$ |
| Primary $R^2$ vs. zero forecast / holdout mean | `+0.004%` | **`+0.876%`** | Demeaned target centers near zero |
| Primary Pearson IC & directional accuracy | `+0.007` / `48.0%` | **`+0.095`** / **`52.2%`** | Portfolio L/S Sharpe **`+0.56`**, Top-6 Long alpha **`+7.65%/yr`** |
| **Non-overlapping quarterly (`step = 60, n = 720`)** | RMSE `0.12048` | **`0.11967`** (`-0.67%`) | Relative $R^2 = +1.341\%$, $R^2$ vs. zero **`+0.926%`**, CW $p = 0.0117$, IC `+0.097` |
| **Purged Nested Ridge CV MSE** | `0.013327` | **`0.013303`** (`-0.18%`) | Strictly improves rolling CV error |
| **3-Split Robustness (`2018`, `2020`, `2022`)** | — | Passes all 3 splits | `edge_supported = True` across every regime split |
| Hypothesis supported (`edge_supported`) | — | **`True`** | 🟢 **Supported** |

![30 Dow-30 US Stocks: Short-Term Retail Rules vs 6-Indicator Pure TA Ensemble and 3-Split Robustness](images/study-stocks-ta-comparison.png)

![Holdout realized annualized returns across predicted quintiles (Q1 to Q5), training indicator t-statistics, and monthly vs. zero-overlap quarterly verification](images/study-stocks-ta-quintiles.png)

![OHLCV indicator mechanics on retained AAPL daily bars (2020–2025)](images/study-stocks-ta-indicators.png)

### Implementation

Start from the stacked 30-symbol OHLCV table built in Step 1 of Chapter 5:

1. **Compute the five library indicators per symbol.**
   - Chain five **Data Engineering → Feature Engineering → Grouped Indicator** nodes (`group_column = symbol`, `time_column = session_date`):
     1. `indicator = donchian_channels`, `period = 252`, `output_key = upper`, `output = donch_252_hi`
     2. `indicator = ema`, `period = 50`, `output = ema_50`
     3. `indicator = ema`, `period = 200`, `output = ema_200`
     4. `indicator = bollinger_bandwidth`, `period = 20`, `std_mult = 2`, `output = bb_bw`
     5. `indicator = natr`, `period = 14`, `output = natr14` (reads `open`, `high`, `low`, `close`)
2. **Derive the continuous ratios, 12–1m momentum, and path continuity.**
   - Add **Column Math** (`operator = div`, `column_a = close`, `column_b = donch_252_hi`, `output = high52w_ratio`).
   - Add **Column Math** nodes to compute `ema50_200_spread = (ema_50 - ema_200) / ema_200`.
   - Add **Log Return** (`group_column = symbol`, `column = close`, `periods = 231`, `lag = 21`, `output = mom_12_1`), then divide by `natr14` via **Column Math** to produce `mom_12_1_vol`.
   - Add a **Code & Custom → Python / SQL / C++ Script** node (`language = python`) to compute `fip_12` over the 231 daily close-to-close changes from $t-252$ to $t-21$.
3. **Sample rebalance dates and apply strictly same-day cross-sectional scaling.**
   - Wire into **Sample Dates** (`time_column = session_date`, `step = 20`, `offset = 260`, `horizon = 60`; duplicate the branch with `step = 60` for the strictly non-overlapping quarterly check) and filter `session_date >= 2012-01-01` with at least 20 complete stocks.
   - Wire into **Data Engineering → Feature Engineering → Group Standardize** (`group_column = session_date`, `columns = high52w_ratio,mom_12_1_vol,fip_12,ema50_200_spread,bb_bw,natr14`, `suffix = _cs`). Do not use **Normalize & Scale**, which standardizes across the entire date column and would leak future dates.
   - Run **Group Demean** (`group_column = session_date`) on the trailing and forward 60-day returns to form `lag_rel_return` and `next_60d_rel_return`.
4. **Run the frozen holdout, quarterly check, and purged nested CV.**
   - Follow Steps 5–6 of Chapter 5 using `feature_fields = ["lag_rel_return", "high52w_ratio_cs", "mom_12_1_vol_cs", "fip_12_cs", "ema50_200_spread_cs", "bb_bw_cs", "natr14_cs"]`.
5. **Inspect live candlesticks, indicators, and searchable stock rankings on the canvas.**
   - Wire `AAPL` bars into **OHLCV Extract → Candlestick Display** (`Visualizations → Interactive Displays`) and feed `EMA(50)` (with an **Integer Variable** set to `50` wired into `Period`), `EMA(200)`, `Bollinger Bandwidth`, `NATR(14)`, and `Donchian Channels` (`output_key = upper`).
   - Wire the finished 30-stock panel table into **Interactive Table Display** so you can search tickers, sort by any indicator z-score, and filter regimes interactively inside the canvas.
   - Click **Check**, then **Save & run**.

*Reference check:* Compare your workflows against **Projects → Bundled end-to-end studies → Stocks TA · 6-Indicator Pure Technical Ensemble**.

### Conclusion

The hypothesis is **supported out-of-sample (🟢)**. On the exact same 30 stocks where binary retail rules fail (Chapter 5), six continuous, cross-sectionally standardized OHLCV indicators outperform the baseline across every test (`relative OOS R² = +0.872%`, `Clark-West p = 0.00151`, quarterly `OOS R² = +1.341%`, `CW p = 0.0117`, improved purged nested CV, and positive passes across 2018, 2020, and 2022 splits). Standalone point-return $R^2$ (`+0.88%`) is modest—typical of noisy 60-day individual equity returns—so the practical value comes from cross-sectional ranking (`IC = +0.095`, Top-6 Long alpha `+7.65%/yr`, net L/S Sharpe `+0.56` monthly / `+0.59` quarterly) rather than precise single-stock point forecasting.

## 7. Crude Oil Realized Volatility, Physical Inventories, and Credit Stress 🟢

### Aim

Evaluate whether combining physical crude oil inventory anomalies from the U.S. Energy Information Administration, options-implied oil volatility and corporate credit spreads from FRED, intraday range technicals from Tiingo `USO` bars, and CFTC WTI futures positioning produces a genuinely accurate standalone out-of-sample predictor of forward 21-trading-day crude oil realized volatility—strong enough to explain roughly 40% of held-out variance on its own while decisively outperforming both Corsi's (2009) HAR-RV benchmark and a stricter `HAR-RV + OVX` options-implied referee model.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding physical U.S. commercial and Cushing hub inventory anomalies (`abs_crude_anom`, `abs_cush_anom`), CBOE crude oil implied volatility (`lovx`), corporate credit spreads (`baa10y`), and 5-day intraday Parkinson range volatility (`lpk5`) does not reduce frozen holdout forecast error for forward 21-trading-day log realized `USO` volatility (`fwd_lrv21`) relative to Corsi's HAR-RV baseline (`lrv1`, `lrv5`, `lrv21`), nor relative to an options-augmented `HAR-RV + OVX` benchmark.
- **Alternative hypothesis ($H_1$):** Forward realized crude oil volatility rises with options-implied volatility ($\beta_{\text{lovx}} > 0$), intraday trading range ($\beta_{\text{lpk5}} > 0$), tighter corporate credit conditions ($\beta_{\text{baa10y}} > 0$), and storage imbalances at the Cushing, Oklahoma NYMEX WTI physical delivery hub ($\beta_{\text{abs\_cush}} > 0$), while broader national commercial stockpiles outside Cushing act as a conditional system-wide buffer ($\beta_{\text{abs\_crude}} < 0$), delivering high standalone out-of-sample $R^2$ and significant Clark-West reductions against both benchmarks across multiple split years.

### Procedure

#### Data and sample

Unlike the earlier studies that rely primarily on free single-provider series, this study integrates four authenticated institutional data feeds configured via environment variables in QuantLab2 (`EIA_API_KEY`, `FRED_API_KEY`, `TIINGO_API_KEY`, and `CFTC_API_KEY`) over more than sixteen years of real observations (`2010-01-01` through `2026-03-27`):

- **Tiingo End-of-Day API (`TIINGO_API_KEY`):** Split-adjusted daily OHLCV bars for `USO` (United States Oil Fund LP, 4,086 sessions), accounting for the April 2020 1-for-8 reverse split so log returns and high-low ratios remain continuous.
- **U.S. Energy Information Administration API v2 (`EIA_API_KEY`):** Weekly Petroleum Status Report ending stocks for U.S. Commercial Crude Oil excluding the Strategic Petroleum Reserve (`WCESTUS1`) and Cushing, Oklahoma NYMEX delivery-hub stocks (`W_EPC0_SAX_YCUOK_MBBL`), covering 848 weekly reports each.
- **FRED API (`FRED_API_KEY`):** Daily CBOE Crude Oil ETF Volatility Index (`OVXCLS`, 4,088 observations) and Moody's Seasoned Baa Corporate Bond Yield Relative to 10-Year Treasury Constant Maturity (`BAA10Y`, 4,059 observations).
- **CFTC Public Reporting API (`CFTC_API_KEY`):** Weekly Disaggregated Futures-Only Commitments of Traders reports for NYMEX WTI Light Sweet Crude Oil (contract code `067651`, 883 weekly reports), retained on the unified panel for the companion C++20 LightGBM and anomaly-detection workflow.

The full `2010–2014` pre-sample is used exclusively to warm up strictly causal five-year seasonal inventory baselines and 52-week CFTC positioning z-scores. The evaluation sample begins on the first Friday of 2015 (`2015-01-02`) and runs through `2026-02-20`, yielding `N = 582` consecutive, strictly seven-day-spaced weekly Friday decision anchors with complete multi-source coverage and fully matured 21-trading-day outcomes.

#### Feature and target construction

Every series is aligned to its real-world release calendar before binding to each Friday decision date $t$ (`event_time`):

1. **Baseline HAR-RV and forward volatility target (`uso_har_ta`):** From daily split-adjusted `USO` log returns $r_d = \ln(C_d / C_{d-1})$, we compute annualized realized volatilities across the three heterogeneous horizons of Corsi (2009)—daily ($RV^{(1)}_d = \max(|r_d|\sqrt{252},\; 0.005)$, flooring the five unchanged closes in 2015–2017 at 0.5% annualized so strict seven-day HAC spacing is preserved without dropping weeks), weekly ($RV^{(5)}_d = \sqrt{\frac{252}{5}\sum_{j=0}^{4} r_{d-j}^2}$), and monthly ($RV^{(21)}_d = \sqrt{\frac{252}{21}\sum_{j=0}^{20} r_{d-j}^2}$)—and transform them to natural logs (`lrv1`, `lrv5`, `lrv21`) to stabilize variance and prevent negative volatility forecasts. The dependent variable is the forward 21-trading-day log realized volatility measured strictly over the next 21 trading sessions:

$$\text{fwd\_lrv21}_t = \ln\!\left(\sqrt{\frac{252}{21}\sum_{k=1}^{21} r_{d(t)+k}^2}\right)$$

where `label_end` is recorded as the exact 21st forward trading date $d(t)+21$.

2. **Intraday range technicals (`uso_har_ta`):** Close-to-close squared returns miss large intraday whipsaws that leave the closing price near the open. We therefore compute five-day average annualized Parkinson (1980) high-low range volatility alongside native C++20 TA-Lib `NATR(14)` and `Bollinger Bandwidth(20)`:

$$\text{lpk5}_t = \ln\!\left(\frac{1}{5}\sum_{j=0}^{4} \sqrt{\frac{252}{4\ln 2}\left[\ln\!\left(\frac{H_{d-j}}{L_{d-j}}\right)\right]^2}\right)$$

3. **Physical EIA inventory anomalies (`eia_inventories`):** EIA weekly petroleum report periods end on Fridays and are published the following Wednesday at 10:30 ET. Each EIA observation date is shifted forward by `+5` calendar days to its Wednesday release anchor so a Friday decision never reads unreleased inventories. For both national commercial crude (`WCESTUS1`) and Cushing hub crude (`W_EPC0_SAX_YCUOK_MBBL`), we measure the absolute fractional deviation from the strictly causal trailing five-year same-calendar-week mean ($y \in \{1,2,3,4,5\}$ years prior):

$$\text{abs\_anom}_t = \left|\frac{S_t - \bar{S}^{(5\text{y})}_t}{\bar{S}^{(5\text{y})}_t}\right|$$

Using the absolute deviation captures both sides of physical storage instability: severe stockouts trigger convenience-yield spikes and backwardation jumps, while extreme tank-top gluts at Cushing threaten physical delivery capacity (as occurred in spring 2020).

4. **Implied volatility, credit stress, and positioning (`fred_oil_macro`, `cftc_wti_positioning`):** FRED `OVXCLS` enters as $\text{lovx}_t = \ln(\text{OVX}_t / 100)$ and `BAA10Y` enters in percentage points (`baa10y`), each matched as-of the latest print on or before Friday $t$. CFTC Tuesday COT reports are shifted forward `+3` calendar days to Friday 15:30 ET publication and standardized causally over the preceding 52 weekly reports to form `cftc_wti_crowding_z`.

#### Estimation, referee ablations, and holdout protocol

The primary chronological boundary splits the 582 weekly rows at `2022-01-01T00:00:00Z`: 361 training weeks from `2015–2021` (strictly filtering `label_end <= 2022-01-01` so no training target overlaps 2022) and 216 untouched holdout weeks spanning `2022-01-07` through `2026-02-20`—more than four full years covering the 2022 energy shock, the 2023–2024 range-bound regime, and the 2025–2026 volatility resurgence. Both models include an intercept and are estimated by ordinary least squares with Newey-West HAC(4) standard errors and small-sample adjustment; coefficients are then frozen and scored on `2022–2026` with one-sided Clark-West and two-sided Diebold-Mariano tests (`hac_lags = 4`).

To rule out the possibility that options-implied `OVX` alone does all the work or that overlapping weekly horizons inflate significance, four companion verification checks accompany the primary split:

1. **Five-split chronological stability (`2020`–`2024`):** Re-freeze and re-evaluate the entire model at every annual boundary from `2020-01-01` through `2024-01-01`.
2. **Referee ablation against `HAR-RV + OVX`:** Give the baseline full access to CBOE `OVX` (`lrv1`, `lrv5`, `lrv21`, `lovx`) and test whether adding EIA physical inventories, `BAA10Y` credit spreads, and Parkinson range volatility still delivers statistically significant out-of-sample gains across all five split years. A second sub-ablation tests the incremental contribution of EIA physical inventories alone on top of `HAR-RV + OVX + BAA10Y + lpk5`.
3. **Strictly non-overlapping 5-week test (`step = 5` weeks, `N = 117`):** Because four calendar weeks contain at most 20 trading days (18–19 with US holidays), stepping every fourth week still leaves a 1–3 trading-day overlap on a 21-trading-day target. Subsampling every **fifth** Friday (35 calendar days $\ge$ 21 trading days even across holiday weeks) guarantees **zero overlapping target pairs (`0/116`)**, yielding 73 training rows and 43 holdout rows evaluated with `HAC(0)` (and checked across all five starting phases `k = 0..4`).
4. **Purged nested walk-forward Ridge CV & economic utility:** Run native C++20 `nested_research` across 14 chronological outer folds (`outer_train_size = 240`, `outer_test_size = 26`, `inner_splits = 3`, `gap = 5`, Ridge $\alpha \in \{0.1, 1, 5, 20, 100\}$), and test practical risk-management value via a Moreira-Muir (2017) volatility-managed `USO` overlay targeting 25% annualized volatility ($w_t = \min(1.5,\; 0.25 / \max(0.10, \exp(\hat{y}_t)))$) on subsequent weekly `USO` returns (`fwd_ret5`).

### Results

| Metric (216 held-out weeks, 2022–2026) | HAR-RV baseline | Referee: HAR-RV + OVX | Full Multi-Source | Verdict |
| --- | --- | --- | --- | --- |
| Training $R^2$ (361 weeks, 2015–2021) | `0.3423` | `0.4690` | `0.5218` | Substantially stronger structural fit |
| Holdout RMSE (log realized vol) | `0.2939` | `0.2589` | `0.2480` | `-15.6%` vs. HAR-RV; `-4.2%` vs. HAR+OVX |
| **Standalone $R^2$ vs. holdout sample mean** | `+16.78%` | `+35.43%` | **`+40.72%`** | **2.4× HAR-RV's explained variance** |
| **Standalone $R^2$ vs. zero forecast** | `+94.20%` | `+95.50%` | **`+95.87%`** | High absolute forecast accuracy |
| Relative OOS $R^2$ vs. HAR-RV | — | `+22.41%` | **`+28.77%`** | Strong multi-source reduction in MSE |
| Relative OOS $R^2$ vs. HAR-RV + OVX | — | — | **`+8.20%`** | Beats implied-vol referee cleanly |
| Holdout Pearson / Spearman IC | `+0.433 / +0.459` | `+0.627 / +0.602` | **`+0.645 / +0.618`** | High linear and rank correlation |
| Clark-West one-sided $p$ vs. HAR-RV (`HAC 4`) | — | — | **`0.00230`** | Highly significant (`< 0.005`) |
| Clark-West one-sided $p$ vs. HAR-RV + OVX | — | — | **`0.00189`** | Highly significant beyond implied vol |
| Hypothesis supported (`edge_supported`) | — | — | **`True`** | 🟢 Supported against both benchmarks |

#### Training-sample parameter estimates (`2015–2021`, `361` rows, Newey-West HAC 4)

| Predictor | API Source | Coef. $\hat{\beta}$ | HAC SE | HAC $t$ ($p$) | Economic interpretation |
| --- | --- | --- | --- | --- | --- |
| `intercept` | — | `-0.8995` | `0.2789` | `-3.23` (`0.0013`) | Baseline log-vol level |
| `lrv1` | Tiingo (`TIINGO`) | `+0.0197` | `0.0145` | `+1.36` (`0.1742`) | Short-horizon shock persistence |
| `lrv5` | Tiingo (`TIINGO`) | `+0.0312` | `0.0432` | `+0.72` (`0.4708`) | Absorbed by `lpk5` and `lovx` |
| `lrv21` | Tiingo (`TIINGO`) | `-0.2469` | `0.0900` | `-2.74` (`0.0061`) | Mean reversion given OVX |
| `lovx` | FRED (`FRED`) | `+0.7279` | `0.1827` | **`+3.98`** (`0.0001`) | Forward options implied vol |
| `lpk5` | Tiingo TA (`TIINGO`) | `+0.1586` | `0.0869` | `+1.83` (`0.0678`) | Intraday high-low turbulence |
| `baa10y` | FRED (`FRED`) | `+0.2172` | `0.0852` | **`+2.55`** (`0.0108`) | Corporate credit stress |
| `abs_crude_anom` | EIA (`EIA`) | `-0.9517` | `0.2771` | **`-3.44`** (`0.0006`) | National stockpile buffer |
| `abs_cush_anom` | EIA (`EIA`) | `+0.4643` | `0.1770` | **`+2.62`** (`0.0087`) | Cushing delivery bottleneck |

The opposite signs on the two EIA inventory variables reflect physical oil market microstructure: once options-implied volatility and broad national stockpiles are controlled for, localized inventory deviations at the **Cushing, Oklahoma** pipeline hub (`+0.464`, $p = 0.0087$) amplify front-month WTI delivery volatility, whereas broad national commercial inventory imbalances outside Cushing (`-0.952`, $p = 0.0006$) act as a dampening system buffer.

#### Five-split chronological stability and referee ablation (`2020–2024`)

| Split year | Train / Holdout | HAR-RV $R^2_{\mu}$ | HAR+OVX $R^2_{\mu}$ | **Full Multi-Source $R^2_{\mu}$** | Rel. $R^2$ vs. HAR-RV (`CW p`) | Rel. $R^2$ vs. HAR+OVX (`CW p`) | Both supported? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `2020` | `257 / 321` | `+25.88%` | `+34.24%` | **`+42.53%`** | `+22.47%` (`0.00014`) | `+12.62%` (`< 0.00001`) | 🟢 / 🟢 |
| `2021` | `309 / 269` | `+4.87%` | `+24.36%` | **`+30.97%`** | `+27.44%` (`0.00020`) | `+8.75%` (`0.00020`) | 🟢 / 🟢 |
| `2022` | `361 / 216` | `+16.78%` | `+35.43%` | **`+40.72%`** | `+28.77%` (`0.00230`) | `+8.20%` (`0.00189`) | 🟢 / 🟢 |
| `2023` | `413 / 164` | `+4.20%` | `+15.30%` | **`+23.13%`** | `+19.75%` (`0.00001`) | `+9.25%` (`0.00363`) | 🟢 / 🟢 |
| `2024` | `465 / 112` | `+5.49%` | `+14.20%` | **`+25.37%`** | `+21.03%` (`0.00018`) | `+13.02%` (`0.00429`) | 🟢 / 🟢 |

Every single chronological split year from 2020 through 2024 passes `edge_supported = true` against **both** HAR-RV and the stricter `HAR-RV + OVX` referee. In the narrowest sub-ablation (adding only the two EIA inventory terms on top of `HAR-RV + OVX + BAA10Y + lpk5`), EIA inventories pass `edge_supported = true` on `2022` (`+1.23%`, `CW p = 0.0292`) and `2023` (`+5.06%`, `CW p = 0.0067`), while remaining borderline (`CW p = 0.07–0.20`) on the `2020`, `2021`, and `2024` splits; the combined physical-plus-credit-plus-range block is what delivers consistent significance across every regime.

#### Non-overlapping 5-week check, purged nested CV, and volatility-managed `USO` utility

- **Strictly non-overlapping 5-week test (`N = 117`, `73` train / `43` holdout, `0/116` overlapping pairs, `HAC 0`):** Holdout RMSE drops from `0.2573` (HAR-RV) to **`0.2431`**, lifting standalone $R^2$ versus the holdout mean from `+36.61%` to **`+43.43%`**, relative $R^2$ vs. HAR-RV to **`+10.77%`**, Pearson IC to **`+0.695`** (Spearman **`+0.718`**), and `Clark-West p = 0.00647` (`edge_supported = true`). Checking all five starting phases (`k = 0..4`) confirms beats over HAR-RV in **5/5 phases** on both `2020–2026` and `2022–2026`, and beats over `HAR-RV + OVX` in **5/5 phases** on `2020–2026` (`3/5` on the smaller 43-observation `2022–2026` slice).
- **Purged nested walk-forward Ridge CV (`14` chronological outer folds, `gap = 5`):** Out-of-sample MSE falls from `0.142618` (`RMSE 0.3776`) for HAR-RV and `0.118461` (`RMSE 0.3442`) for `HAR-RV + OVX` to **`0.110965`** (`RMSE 0.3331`, `-22.2%` MSE vs. HAR-RV and `-6.3%` vs. `HAR-RV + OVX`) for the full multi-source specification.
- **25%-target volatility-managed `USO` overlay (`2022–2026` holdout):**

| Strategy (216 weekly holdout periods, 2022–2026) | Realized Ann. Vol | Target Tracking Error | Max Drawdown | Weekly Return Kurtosis |
| --- | --- | --- | --- | --- |
| Buy & Hold `USO` | `32.97%` | `+7.97 pp` | `-34.95%` | `4.10` |
| HAR-RV Volatility-Managed (25% target) | `27.13%` | `+2.13 pp` | `-29.02%` | `5.71` (heavy tails) |
| `HAR-RV + OVX` Volatility-Managed (25% target) | `24.13%` | `-0.87 pp` | `-27.42%` | `3.29` |
| **Full Multi-Source Volatility-Managed (25% target)** | **`24.91%`** | **`-0.09 pp`** | **`-27.93%`** | **`3.03` (Gaussian)** |

Lagged HAR-RV reacts too slowly to sudden energy volatility spikes, overshooting its 25% volatility target (`27.13%`) and inflating return kurtosis to `5.71`. By incorporating forward-looking implied volatility, credit spreads, intraday range, and physical Cushing imbalances, the multi-source overlay hits its 25.0% risk budget within nine basis points (`24.91%`), cuts maximum drawdown by `7.02` percentage points relative to Buy & Hold, and compresses return kurtosis all the way down to `3.03`.

![Multi-source crude oil volatility holdout forecast, five-split stability, and squared-error advantage](images/study-oil-volatility-results.png)

![Volatility-managed USO weekly return distribution (Gaussian kurtosis shift from 5.71 to 3.03), 2022–2026 drawdown curves, and 25% target volatility precision](images/study-oil-volatility-risk-control.png)

![EIA physical crude inventory 5-year anomalies (Cushing bottleneck vs. national buffer), training HAC(4) t-statistics, and 14-fold purged nested walk-forward CV](images/study-oil-volatility-microstructure.png)

### Implementation

Follow these steps from a blank **Research** canvas to build, verify, and extend this four-source study yourself:

1. **Verify your four API keys in Setup.**
   - Open **Setup → Connections** and confirm that `EIA_API_KEY`, `FRED_API_KEY`, `TIINGO_API_KEY`, and `CFTC_API_KEY` are loaded (either from your workspace `.env` file or saved directly in the connections panel).
2. **Fetch all four real datasets across 2010–2026.**
   - Open the left **Node Library** and expand **Data Sources → Market prices & trading**. Drag **Tiingo daily prices** onto the canvas, set `symbol = USO`, `startDate = 2010-01-01`, and request adjusted OHLCV (`adjOpen`, `adjHigh`, `adjLow`, `adjClose`, `adjVolume`).
   - Expand **Data Sources → Energy & agriculture** and drag **US Energy Information Administration** onto the canvas twice (or pass both series facets on `petroleum/stoc/wstk`): fetch weekly `WCESTUS1` (U.S. Commercial Crude ex-SPR) and `W_EPC0_SAX_YCUOK_MBBL` (Cushing, OK Crude Stocks) from `2010-01-01`.
   - Expand **Data Sources → Economics & demographics** and add two **FRED** nodes: `series_id = OVXCLS` and `series_id = BAA10Y` starting `2010-01-01`.
   - Expand **Data Sources → Market prices & trading** and add **CFTC Commitments of Traders** for NYMEX WTI Light Sweet Crude (`contract = 067651`, disaggregated futures-only) from `2010-01-01`.
   - Click **Save & run** to snapshot all four raw provider feeds locally before feature engineering.
3. **Align publication schedules and compute multi-source features.**
   - Expand **Code & Custom → Scripting**, place a **Python / SQL / C++ Script** node (`language = python`), and connect the four raw datasets into `dataset_ids.0` through `dataset_ids.3`.
   - Inside the script, compute daily `USO` log returns, HAR-RV components (`lrv1`, `lrv5`, `lrv21`), five-day Parkinson high-low volatility (`lpk5`), and forward 21-trading-day log volatility (`fwd_lrv21`) with `label_end` set to the exact 21st forward trading session; shift EIA report dates forward by `+5` days and compute strictly causal trailing five-year same-week percentage anomaly magnitudes (`abs_crude_anom`, `abs_cush_anom`); map `lovx = log(OVXCLS / 100)` and `baa10y` as-of each Friday from `2015-01-02` onward; and shift CFTC Tuesday reports forward by `+3` days to compute the 52-week lagged crowding z-score (`cftc_wti_crowding_z`).
   - Alternatively, keep the four weekly feature tables separate and join them explicitly on the canvas using three **Data Engineering → Join & Group → Observation Join** nodes (`keys = ["event_time"]`, `how = inner`, prefixes `eia_inventories`, `fred_oil_macro`, and `cftc_wti_positioning`).
4. **Enforce the frozen chronological split (`2022-01-01`).**
   - Connect two **Data Engineering → Transform & Clean → Filter Rows** (`prepare`) nodes to the joined weekly panel.
   - Configure `Train (2015–2021)` with `event_time <= 2021-12-31T23:59:59Z` and `label_end <= 2022-01-01T00:00:00Z` (361 matured rows).
   - Configure `Holdout (2022–2026)` with `event_time >= 2022-01-01T00:00:00Z` (216 untouched rows).
5. **Fit HAR-RV, the `HAR-RV + OVX` referee, and the full multi-source model.**
   - Expand **Quantitative Finance → Statistics & econometrics** and place two **Multifactor regression with Newey-West inference** (`factor_model`) nodes wired to `Train (2015–2021)`. Set `target_field = fwd_lrv21`, `decision_time_field = event_time`, `label_end_field = label_end`, `intercept = true`, `hac_lags = 4`, and `small_sample = true`.
   - Set the baseline node's `feature_fields` to `["lrv1", "lrv5", "lrv21"]` (or add `["fred_oil_macro", "lovx"]` for the `HAR-RV + OVX` referee graph), and set the augmented node's `feature_fields` to all eight predictors (`lrv1`, `lrv5`, `lrv21`, `lovx`, `lpk5`, `baa10y`, `abs_crude_anom`, `abs_cush_anom`).
   - Expand **Quantitative Finance → Research validation**, place two **Frozen linear prediction and price contributions** (`linear_prediction`) nodes wired to `Holdout (2022–2026)` with each training node's `result → coefficients` linked to `params.coefficients`, and connect both prediction and residual outputs into **Out-of-sample forecast edge comparison (Clark-West & Diebold-Mariano)** (`hac_lags = 4`, `alpha = 0.05`).
6. **Build the non-overlapping 5-week and purged nested walk-forward companions.**
   - For the strict zero-overlap check, subsample every fifth weekly row (`N = 117`, verified `0/116` overlapping 21-trading-day pairs) into a separate dataset, apply the exact same `2022-01-01` split and `factor_model` → `linear_prediction` → `forecast_comparison` chain with `hac_lags = 0`.
   - For purged walk-forward validation, wire the full 582-row joined table into two **Quantitative Finance → Research validation → Purged nested walk-forward Ridge cross-validation** (`nested_research`) nodes (`outer_train_size = 240`, `outer_test_size = 26`, `inner_splits = 3`, `gap = 5`, `ridge_alphas = [0.1, 1.0, 5.0, 20.0, 100.0]`) comparing HAR-RV against the eight-predictor model.
7. **Build the native C++20 technical analysis, anomaly, and LightGBM companion canvas.**
   - Wire the daily `USO` OHLCV dataset through **Logic & Control Flow → Extraction → Extract OHLCV** into **Visualizations → Interactive Displays → Display Node** (`chart_type = candlestick`, 20-day MA overlay) to inspect live oil candles on the canvas.
   - Add **Data & Variables → Typed Variables → Data Value** (`data_type = integer`, `literal = 20`) and wire its `value` socket directly into the `params.period` slider port of **Technical Analysis → Moving averages → EMA**, alongside **EMA(60)**, **Technical Analysis → Volatility → NATR(14)**, **Technical Analysis → Channels & stops → Bollinger Bandwidth(20)**, and **Statistics & Econometrics → Descriptive Statistics**.
   - Wire `abs_cush_anom` (`> 0.25` via a typed float **Data Value** slider port) and `ovx_level` (`> 40.0`) through **Logic & Control Flow → Comparisons & Boolean → OR** into a **Log Event** action to flag live energy stress regimes.
   - Finally, pass the four-source joined table into **Machine Learning & AI → Unsupervised → Anomaly Detection** (monitoring EIA inventory and CFTC crowding extremes), an interactive searchable **Table Display**, and **Data Engineering → Split & Sample → Train / Test Split** (`test_size = 0.37`, `shuffle = false`) → **Machine Learning & AI → Supervised Regression → Gradient Boosting Regressor (LightGBM)** (`n_estimators = 60`, `max_depth = 3`, all nine predictors including `cftc_wti_crowding_z`) → **Predict** → **Display Node**.
   - *Shortcut for verification:* Open **Projects → Bundled end-to-end studies → Crude Oil Realized Volatility, Physical Inventories, and Credit Stress** (`oil_volatility_multisource`) and click **Install & open study** to inspect all five pre-wired workflows and their retained hash-locked snapshots offline.

### Conclusion

The hypothesis is **strongly supported out-of-sample (🟢)**—not just as a modest lift over a noisy mean, but as a genuinely accurate standalone volatility predictor built directly from four authenticated API feeds. On more than four untouched holdout years (`2022–2026`), the multi-source specification explains **40.72%** of forward 21-trading-day crude oil volatility variance relative to the holdout sample mean (`+95.87%` versus zero, Pearson IC `+0.645`, Spearman `+0.618`), cuts RMSE by `15.6%` relative to Corsi's HAR-RV (`relative OOS R² = +28.77%`, `CW p = 0.0023`), beats the stricter `HAR-RV + OVX` implied-volatility referee on all five independent chronological split years `2020–2024` (`+8.20%` to `+13.02%`, `CW p <= 0.0043`), passes strictly non-overlapping 5-week sampling (`0/116` overlapping pairs, `R² vs. mean = +43.43%`, `CW p = 0.00647`, `5/5` starting phases), lowers purged nested walk-forward Ridge MSE by `22.2%` (`-6.3%` vs. `HAR-RV + OVX`), and delivers near-exact `24.91%` volatility targeting with Gaussian (`3.03`) kurtosis in a volatility-managed `USO` overlay. Two empirical caveats remain: incremental significance from EIA physical inventories alone varies across split years (`2022–2023` significant, `2020–2021/2024` weaker), and retained historical observations remain retrospective current-vintage series without audited live vendor revision timestamps.

## 8. Nasdaq-100 (QQQ) Risk Regimes, Implied-Volatility Term Structure, and Cash-Account Defense 🟢

### Aim

Build and validate a high-accuracy, multi-source risk-regime model on liquid retail ETFs that any self-directed investor on **Questrade or Interactive Brokers can hold inside a standard non-margin cash, TFSA, RRSP, or IRA account**—using strictly long-only positions in the Invesco Nasdaq-100 ETF (`QQQ`) and the iShares 1–3 Year Treasury Bond ETF (`SHY`), with zero margin, zero shorting, and zero leverage. Beyond establishing an unusually strong standalone volatility forecast (`+43.36%` OOS $R^2$ versus the holdout mean across `2022–2026`, passing 6 out of 6 independent split years against both HAR-RV and a `HAR-RV + VXN` referee), this chapter demonstrates how to wire a validated research model directly into QuantLab2's live **Signal Notification** (`"QQQ is Bullish"` / `"QQQ is Hold"` / `"QQQ is Bearish"`) and **Metric Notification** (`"QQQ · 21d Predicted Volatility"`) listener engine with native Windows notifications.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding the CBOE Nasdaq-100 implied volatility index (`lvxn`), the S&P 500 implied-volatility term-structure slope (`vts = ln(VIX / VXV)`), the Nasdaq-versus-S&P implied-volatility spread (`vxn_vix = ln(VXN / VIX)`), and five-day intraday Parkinson range volatility (`lpk5`) does not reduce frozen holdout forecast error for forward 21-trading-day log realized `QQQ` volatility (`fwd_lrv21`) relative to Corsi's (2009) HAR-RV baseline (`lrv1`, `lrv5`, `lrv21`), nor relative to an options-augmented `HAR-RV + VXN` referee benchmark.
- **Alternative hypothesis ($H_1$):** Forward `QQQ` volatility rises with Nasdaq-100 implied volatility ($\beta_{\text{lvxn}} > 0$), near-term options term-structure inversion ($\beta_{\text{vts}} > 0$, capturing acute hedging demand when 30-day VIX exceeds 3-month VIX3M), cross-index technology risk premia ($\beta_{\text{vxn\_vix}} > 0$), and intraday range turbulence ($\beta_{\text{lpk5}} > 0$), outperforming both HAR-RV and `HAR-RV + VXN` across six consecutive split years (`2019–2024`), strictly non-overlapping monthly horizons, and 25-fold purged nested walk-forward CV—and enabling a zero-margin `QQQ`/`SHY` cash-account regime rule that substantially cuts maximum drawdown.

### Procedure

#### Data and sample

Two authenticated institutional API feeds configured via `.env` (`TIINGO_API_KEY` and `FRED_API_KEY`) span nearly nineteen years of real daily market history (`2007-12-01` through `2026-12-09`):

- **Tiingo End-of-Day API (`TIINGO_API_KEY`):** Split- and dividend-adjusted daily OHLCV bars for `QQQ` (Invesco QQQ Trust) and `SHY` (iShares 1–3 Year Treasury Bond ETF), covering more than 4,700 trading sessions per ETF. Both funds are standard, commission-free or low-commission retail ETFs eligible in non-margin cash and registered accounts on Questrade and IBKR.
- **FRED API (`FRED_API_KEY`):** Three daily CBOE implied-volatility indices—`VXNCLS` (CBOE Nasdaq-100 Volatility Index), `VIXCLS` (CBOE S&P 500 30-Day Volatility Index), and `VXVCLS` (CBOE S&P 500 3-Month Volatility Index, VIX3M).

The entire `2008` calendar year serves solely to warm up long-horizon technical indicators—particularly `EMA(200)`—so no cold-start artifacts enter the research panel. Evaluation begins on the first Friday of 2009 (`2009-01-02`) and runs through `2026-10-30` (ensuring every row's forward 21-trading-day outcome has fully matured), producing **`N = 931` consecutive, strictly seven-day-spaced weekly Friday decision anchors** with zero missing weeks or spacing gaps.

#### Feature and target construction

All inputs are matched strictly on or before each Friday decision date $t$ (`event_time`, looking back at most three calendar days for market holidays on `QQQ`/`SHY` and four calendar days on FRED volatility quotes):

1. **HAR-RV baseline and forward target (`qqq_har_ta`):** From daily split- and dividend-adjusted `QQQ` log returns $r_d = \ln(C_d / C_{d-1})$, we compute annualized realized volatilities over 1, 5, and 21 trading sessions and transform them into logs (`lrv1`, `lrv5`, `lrv21`, flooring rare unchanged closes at `0.5%` annualized). The target is the strictly forward 21-trading-day log realized volatility:

$$\text{fwd\_lrv21}_t = \ln\!\left(\sqrt{\frac{252}{21}\sum_{k=1}^{21} r_{d(t)+k}^2}\right)$$

with `label_end` stamped at the exact 21st forward trading date $d(t)+21$. Trailing 5-day log returns for `QQQ` and `SHY` (`qqq_fwd_ret5`, `shy_fwd_ret5`) are recorded exclusively for out-of-sample cash-account portfolio evaluation and never enter any regression feature set.

2. **Intraday range and trend technicals (`qqq_har_ta`):** Five-day average annualized Parkinson high-low range volatility enters the volatility regression in logs (`lpk5`). Native C++20 TA-Lib `EMA(50)`, `EMA(200)`, `NATR(14)`, and `Bollinger Bandwidth(20)` are computed causally across the full `QQQ` series; the continuous trend spread $(\text{EMA}_{50} - \text{EMA}_{200}) / \text{EMA}_{200}$ (`ema50_200_spread`) combines with the volatility forecast inside the retail cash-account Signal Listener.
3. **Cross-index implied-volatility term structure (`fred_vol_term`):** Rather than relying on a single implied-volatility index, we decompose equity options pricing into three orthogonal components:

$$\text{lvxn}_t = \ln\!\left(\frac{\text{VXN}_t}{100}\right), \qquad \text{vts}_t = \ln\!\left(\frac{\text{VIX}_t}{\text{VXV}_t}\right), \qquad \text{vxn\_vix}_t = \ln\!\left(\frac{\text{VXN}_t}{\text{VIX}_t}\right)$$

Here `lvxn` captures the headline level of 30-day Nasdaq-100 option risk; `vts` captures whether the S&P 500 volatility curve is in calm contango (`vts < 0`, 30-day below 3-month) or acute stress backwardation (`vts > 0`, immediate hedging panic); and `vxn_vix` measures how much extra implied turbulence options dealers are pricing into Nasdaq-100 growth stocks relative to the broader S&P 500.

#### Estimation, referee tests, and non-margin cash-account rules

The primary chronological boundary splits the 931 weekly observations at `2022-01-01T00:00:00Z`: **674 training weeks** across `2009–2021` (strictly requiring `label_end <= 2022-01-01` so no training outcome overlaps the holdout) and **252 untouched holdout weeks** across `2022–2026` (covering the 2022 technology bear market, the 2023–2024 rally, and the 2025–2026 volatility cycles). Models include an intercept and are estimated via OLS with Newey-West HAC(4) standard errors and small-sample correction, then frozen and evaluated with one-sided Clark-West tests (`hac_lags = 4`, $\alpha = 0.05$).

Four validation layers guard against overfitting, overlapping windows, and implied-vol dominance:

1. **Six-split chronological stability (`2019–2024`):** Re-estimate and freeze the entire model at every annual cutoff from `2019-01-01` through `2024-01-01`, testing against both HAR-RV and the `HAR-RV + VXN` referee.
2. **Strictly non-overlapping 5-week check (`step = 5` weeks, `N = 187`, `0/186` overlapping pairs):** Because four calendar weeks span at most 20 trading days (leaving 1–3 days of residual overlap on a 21-trading-day target), stepping every **fifth** Friday (35 calendar days $\ge$ 21 trading days even across US holiday weeks) guarantees strictly zero overlap between consecutive target windows, evaluated with `HAC(0)` across `2022–2026` (`135` train / `51` holdout) and audited across all five starting phases (`k = 0..4`).
3. **25-fold purged nested walk-forward Ridge CV (`gap = 5`):** Native C++20 `nested_research` (`outer_train_size = 300`, `outer_test_size = 26`, `inner_splits = 3`, `ridge_alphas = [0.1, 1.0, 5.0, 20.0, 100.0]`) across 25 chronological outer folds spanning 2014–2026.
4. **100% cash-account portfolio evaluation (net of 5 bps turnover cost):** Two strictly non-margin, long-only rules that hold only `QQQ` and `SHY` ($0 \le w_{\text{QQQ}} \le 1$, $w_{\text{SHY}} = 1 - w_{\text{QQQ}}$):
   - **Cash-Account Volatility-Managed (`16%` target):** $w_{\text{QQQ}, t} = \min(1.0,\; 0.16 / \max(0.08,\; \exp(\hat{y}_t)))$, parking unallocated cash in `SHY`.
   - **3-State Signal Listener Rule:** Maps directly to QuantLab2's `Signal Notification` classifications using predicted 21-day annualized volatility $\hat{\sigma}_t = \exp(\hat{y}_t)$ and `EMA(50/200)` trend:
     - **`"QQQ is Bullish"`** ($\hat{\sigma}_t \le 20\%$ AND $\text{EMA}_{50} > \text{EMA}_{200}$) → **100% `QQQ`**.
     - **`"QQQ is Bearish"`** ($\hat{\sigma}_t \ge 28\%$) → **100% `SHY`** (full defensive cash/T-bills).
     - **`"QQQ is Hold"`** (transitional regime between calm uptrend and high-vol stress) → **50% `QQQ` / 50% `SHY`**.

### Results

| Metric (252 held-out weeks, 2022–2026) | HAR-RV baseline | Referee: HAR-RV + VXN | Full Multi-Source | Verdict |
| --- | --- | --- | --- | --- |
| Training $R^2$ (674 weeks, 2009–2021) | `0.3096` | `0.4625` | **`0.4848`** | Strong structural fit across 13 training years |
| Holdout RMSE (log realized vol) | `0.3146` | `0.2943` | **`0.2828`** | `-10.1%` vs. HAR-RV; `-3.9%` vs. HAR+VXN |
| **Standalone $R^2$ vs. holdout sample mean** | `+29.89%` | `+38.63%` | **`+43.36%`** | **Explains 43.4% of untouched holdout variance** |
| **Standalone $R^2$ vs. zero forecast** | `+96.38%` | `+96.83%` | **`+97.07%`** | Very high absolute forecast accuracy |
| Relative OOS $R^2$ vs. HAR-RV | — | `+12.46%` | **`+19.21%`** | Decisive variance reduction |
| Relative OOS $R^2$ vs. HAR-RV + VXN | — | — | **`+7.71%`** | Clearly beats options-implied referee |
| Holdout Pearson / Spearman IC | `+0.613 / +0.628` | `+0.684 / +0.686` | **`+0.688 / +0.692`** | Nearly `0.70` rank correlation out-of-sample |
| Clark-West one-sided $p$ vs. HAR-RV (`HAC 4`) | — | — | **`< 0.00001`** | Overwhelming statistical significance |
| Clark-West one-sided $p$ vs. HAR-RV + VXN | — | — | **`0.00326`** | Highly significant beyond VXN (`p < 0.005`) |
| Hypothesis supported (`edge_supported`) | — | — | **`True`** | 🟢 Supported against both benchmarks |

#### Training-sample parameter estimates (`2009–2021`, `674` rows, Newey-West HAC 4)

| Predictor | API Source | Coef. $\hat{\beta}$ | HAC SE | HAC $t$ ($p$) | Economic interpretation |
| --- | --- | --- | --- | --- | --- |
| `intercept` | — | `-0.4606` | `0.0845` | `-5.45` (`< 0.0001`) | Baseline variance risk-premium adjustment |
| `lrv1` | Tiingo (`TIINGO`) | `-0.0008` | `0.0119` | `-0.07` (`0.9432`) | Absorbed once options curve enters |
| `lrv5` | Tiingo (`TIINGO`) | `+0.0138` | `0.0348` | `+0.40` (`0.6908`) | Absorbed by `lpk5` and `lvxn` |
| `lrv21` | Tiingo (`TIINGO`) | `-0.1000` | `0.0680` | `-1.47` (`0.1414`) | Mild mean reversion conditional on VXN |
| `lvxn` | FRED (`FRED`) | `+0.8320` | `0.1100` | **`+7.57`** (`< 0.0001`) | Dominant 30-day Nasdaq-100 implied vol |
| `vts` | FRED (`FRED`) | `+0.9520` | `0.3634` | **`+2.62`** (`0.0088`) | VIX/VXV term inversion signals acute stress |
| `vxn_vix` | FRED (`FRED`) | `+0.4572` | `0.2387` | `+1.91` (`0.0555`) | Tech-vs-broad-market risk premium |
| `lpk5` | Tiingo TA (`TIINGO`) | `+0.0670` | `0.0670` | `+1.00` (`0.3172`) | Intraday high-low range confirmation |

Every economic driver carries the exact prespecified positive sign: higher Nasdaq-100 implied volatility (`+0.832`, $t = +7.57$), steeper near-term volatility backwardation (`+0.952`, $t = +2.62$), wider tech-over-S&P implied spread (`+0.457`, $t = +1.91$), and wider intraday Parkinson range (`+0.067`) all forecast elevated forward realized `QQQ` volatility.

#### Six-split chronological stability and referee ablation (`2019–2024`)

| Split year | Train / Holdout | HAR-RV $R^2_{\mu}$ | HAR+VXN $R^2_{\mu}$ | **Full Multi-Source $R^2_{\mu}$** | Rel. $R^2$ vs. HAR-RV (`CW p`) | Rel. $R^2$ vs. HAR+VXN (`CW p`) | Both supported? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `2019` | `517 / 409` | `+24.02%` | `+38.31%` | **`+42.68%`** | `+24.56%` (`< 0.00001`) | `+7.09%` (`0.00132`) | 🟢 / 🟢 |
| `2020` | `570 / 357` | `+18.74%` | `+34.43%` | **`+38.87%`** | `+24.77%` (`< 0.00001`) | `+6.78%` (`0.00138`) | 🟢 / 🟢 |
| `2021` | `622 / 305` | `+29.11%` | `+38.89%` | **`+43.34%`** | `+20.08%` (`< 0.00001`) | `+7.28%` (`0.00198`) | 🟢 / 🟢 |
| `2022` | `674 / 252` | `+29.89%` | `+38.63%` | **`+43.36%`** | `+19.21%` (`< 0.00001`) | `+7.71%` (`0.00326`) | 🟢 / 🟢 |
| `2023` | `726 / 200` | `+15.13%` | `+24.00%` | **`+28.65%`** | `+15.92%` (`0.00002`) | `+6.11%` (`0.01965`) | 🟢 / 🟢 |
| `2024` | `778 / 148` | `+15.55%` | `+21.84%` | **`+27.74%`** | `+14.43%` (`0.00016`) | `+7.55%` (`0.01667`) | 🟢 / 🟢 |

Six out of six independent annual splits (`2019` through `2024`) pass `edge_supported = true` against **both** HAR-RV (`p <= 0.00016`) and the stricter `HAR-RV + VXN` referee (`+6.11%` to `+7.71%` relative OOS $R^2$, `p <= 0.01965`), confirming that the VIX/VXV term slope and VXN/VIX spread provide persistent predictive structure beyond `VXN` alone.

![QQQ untouched 2022–2026 volatility forecast vs. realized volatility, six-split stability (2019–2024), and cumulative squared-error gain against both benchmarks](images/study-qqq-volatility-results.png)

#### Non-overlapping 5-week check, 25-fold purged CV, and zero-margin retail cash-account utility

- **Strictly non-overlapping 5-week test (`step = 5`, `0/186` overlapping pairs, `HAC 0`):**
  - `2022–2026` primary phase (`k = 0`, `135` train / `51` holdout): Holdout RMSE falls from `0.3308` (HAR-RV) to **`0.3167`**, lifting standalone $R^2$ vs. mean from `+36.01%` to **`+41.34%`** (Pearson IC **`+0.700`**, Spearman **`+0.707`**), beating HAR-RV by **`+8.33%`** (`CW p = 0.00286`, `HAC(1) p = 0.00233`, `edge_supported = true`) and beating `HAR-RV + VXN` by **`+6.10%`** (`CW p = 0.02172`, `HAC(1) p = 0.01455`, `edge_supported = true`).
  - **All five starting phases (`k = 0..4`, `2022–2026`, `50–51` holdout blocks each):** Beats HAR-RV in **4/5 phases** (`k = 0, 2, 3, 4`, with the 5th phase still rejecting the Clark-West null at `p = 0.0111`) and beats the stricter `HAR-RV + VXN` referee in **4/5 phases** (`+3.83%` to `+15.76%`, `p = 0.0037–0.0237`, mean standalone $R^2$ vs. mean **`+42.08%`** across all five zero-overlap grids).
- **25-fold purged nested walk-forward Ridge CV (`gap = 5`, `outer_train = 300`, `outer_test = 26`):** Out-of-sample MSE falls from `0.143630` (`RMSE 0.3790`) for HAR-RV and `0.114585` (`RMSE 0.3385`) for `HAR-RV + VXN` down to **`0.112954`** (`RMSE 0.3361`, **`-21.4%` MSE vs. HAR-RV**).
- **100% Non-Margin Retail Cash Account (`QQQ + SHY`, zero shorting, zero leverage, net of 5 bps turnover, `2022–2026`, `n = 252` weeks):**

| Strategy (Questrade / IBKR cash account, 2022–2026) | Ann. Return | Ann. Volatility | Excess Sharpe (over `SHY`) | Max Drawdown | Calmar Ratio | Return Kurtosis |
| --- | --- | --- | --- | --- | --- | --- |
| Buy & Hold `QQQ` (`100% QQQ`) | `+11.53%` | `21.71%` | `+0.43` | `-31.43%` | `0.37` | `3.13` |
| Cash Vol-Managed `QQQ / SHY` (`16%` target, $w \le 1$) | `+10.22%` | `16.97%` | **`+0.47`** | `-25.75%` | `0.40` | **`2.82`** |
| **3-State Signal Listener Cash Account (`Bullish / Hold / Bearish`)** | `+9.06%` | **`14.72%`** | `+0.46` | **`-18.20%`** | **`0.50`** | `2.98` |

Across the 2022–2026 holdout, the 3-State Signal Listener spent 143 weeks in **`"QQQ is Bullish"`** (`100% QQQ`), 97 weeks in **`"QQQ is Hold"`** (`50% QQQ / 50% SHY`), and 12 high-stress weeks in **`"QQQ is Bearish"`** (`100% SHY`). Without touching margin, derivatives, or short sales, it compressed realized annualized volatility from `21.71%` down to `14.72%`, cut maximum drawdown nearly in half—from **`-31.43%` to `-18.20%`**—and raised the Calmar ratio by **+35%** (`0.37 → 0.50`) while improving Excess Sharpe over T-bills (`+0.43 → +0.46`). On the wider `2020–2026` holdout (`n = 357` weeks, including the 2020 crash), Cash Vol-Managed lifts Excess Sharpe to `+0.69` (`17.28%` vol, kurtosis cut from `3.96` to `3.29`) and the 3-State Signal Listener trims maximum drawdown from `-34.50%` to `-23.08%`.

![100% non-margin cash account cumulative returns (QQQ + SHY), drawdown defense (−31.4% to −18.2%), and strictly non-overlapping 5-week plus 25-fold purged CV proof](images/study-qqq-cash-account.png)

![Live QuantLab2 Signal Listener regimes (Bullish / Hold / Bearish) overlaid on QQQ, FRED VIX/VXV and VXN/VIX drivers, and training HAC(4) t-statistics](images/study-qqq-listener-regimes.png)

### Implementation

This tutorial has two parts: **Part A** builds and verifies the multi-source `QQQ` volatility study on the **Research** canvas; **Part B** turns that validated model into a live **Signal Notification** (`"QQQ is Bullish / Bearish / Hold"`) and **Metric Notification** (`"QQQ · 21d Predicted Volatility"`) listener running natively in the background on Windows.

#### Part A — Build and verify the study on the Research canvas

1. **Confirm your API keys in Setup.**
   - Open **Setup → Connections** and verify that `TIINGO_API_KEY` and `FRED_API_KEY` are loaded (either via your workspace `.env` file or saved directly in **Setup**).
2. **Fetch `QQQ`, `SHY`, and the three CBOE implied-volatility series.**
   - Open the left **Node Library** in **Research**. Under **Data Sources → Market prices & trading**, drag two **Tiingo daily prices** nodes onto the canvas: one with `symbol = QQQ` and one with `symbol = SHY`, both from `2007-12-01` onward.
   - Under **Data Sources → Economics & demographics**, drag three **FRED** nodes onto the canvas for `VXNCLS`, `VIXCLS`, and `VXVCLS` over the same date range.
   - Click **Save & run** to snapshot all five raw series locally.
3. **Compute HAR-RV, Parkinson range, TA-Lib trend spread, and implied-volatility ratios.**
   - Expand **Code & Custom → Scripting**, place a **Python / SQL / C++ Script** node (`language = python`), and connect the five raw snapshots into `dataset_ids.0` through `dataset_ids.4`.
   - Inside the script, compute daily adjusted `QQQ` log returns, HAR-RV log volatilities (`lrv1`, `lrv5`, `lrv21`), five-day log Parkinson range (`lpk5`), causal `EMA(50)` and `EMA(200)` (`ema50_200_spread = (EMA50 - EMA200) / EMA200`), and the forward 21-trading-day target (`fwd_lrv21` with `label_end` stamped on the 21st forward trading date); align weekly Friday anchors starting `2009-01-02` with `lvxn = ln(VXNCLS / 100)`, `vts = ln(VIXCLS / VXVCLS)`, and `vxn_vix = ln(VXNCLS / VIXCLS)`.
   - Alternatively, output two clean weekly datasets (`qqq_har_ta` and `fred_vol_term`) and merge them explicitly on the canvas via **Data Engineering → Join & Group → Observation Join** (`keys = ["event_time"]`, `prefix = fred_vol_term`, `how = inner`).
4. **Split chronologically and run the primary + `HAR-RV + VXN` referee tests.**
   - Wire the joined table into two **Data Engineering → Transform & Clean → Filter Rows** (`prepare`) nodes: `Train (2009–2021)` with `event_time <= 2021-12-31T23:59:59Z` and `label_end <= 2022-01-01T00:00:00Z` (674 rows), and `Holdout (2022–2026)` with `event_time >= 2022-01-01T00:00:00Z` (252 rows).
   - Expand **Quantitative Finance → Statistics & econometrics** and place two **Multifactor regression with Newey-West inference** (`factor_model`) nodes wired to `Train (2009–2021)` with `target_field = fwd_lrv21`, `decision_time_field = event_time`, `label_end_field = label_end`, `intercept = true`, `hac_lags = 4`, and `small_sample = true`.
   - Set the baseline's `feature_fields` to `["lrv1", "lrv5", "lrv21"]` (or add `["fred_vol_term", "lvxn"]` on a second graph for the stricter `HAR-RV + VXN` referee check), and set the augmented model's `feature_fields` to all seven predictors (`lrv1`, `lrv5`, `lrv21`, `fred_vol_term.lvxn`, `fred_vol_term.vts`, `fred_vol_term.vxn_vix`, `lpk5`).
   - Under **Quantitative Finance → Research validation**, wire both fitted models and `Holdout (2022–2026)` into two **Frozen linear prediction and price contributions** (`linear_prediction`) nodes, then connect both prediction and residual series into **Out-of-sample forecast edge comparison (Clark-West & Diebold-Mariano)** (`hac_lags = 4`, `alpha = 0.05`).
   - Add the companion strict zero-overlap 5-week branch (`step = 5` weeks, verified `0/186` overlapping pairs, `hac_lags = 0`) and two **Nested purged ridge research protocol** (`nested_research`, `outer_train_size = 300`, `outer_test_size = 26`, `inner_splits = 3`, `gap = 5`) nodes to reproduce the 25-fold walk-forward proof.

#### Part B — Build and deploy the live Signal & Metric Listener

QuantLab2's Listener system uses the exact same typed node-graph architecture as **Research**, adding two dedicated notification types under **Listener Actions → Notifications**:

- **Signal Notification (Bullish / Bearish / Hold):** Evaluates your upstream calculations (volatility, return forecasts, or technical rules) and classifies a product as **Bullish**, **Bearish**, or **Hold**, emitting native Windows notifications titled `"QQQ is Bullish"`, `"QQQ is Hold"`, or `"QQQ is Bearish"`.
- **Metric Notification (Value Threshold):** Monitors any scalar or time-series metric you compute and alerts when it crosses your configured threshold or range (for example, `"QQQ · 21d Predicted Volatility"` reaching `>= 0.280`).

Follow these steps to wire and deploy the live listener for `QQQ`:

1. **Open the Listeners workspace.**
   - Click **Listeners** in the left sidebar (directly beneath **Research**) and select **Signal Studio**. You can start from a blank Listener canvas or click the **Signal Notification (Bullish / Bearish / Hold)** starter button to inspect a minimal layout first.
2. **Compute the live 21-day volatility forecast and trend indicator.**
   - Place the two weekly datasets (`Tiingo · QQQ & SHY Panel` and `FRED · VXN, VIX & VIX3M`) and join them with **Data Engineering → Join & Group → Observation Join** (`keys = ["event_time"]`, `prefix = fred_vol_term`, `how = inner`).
   - Wire the joined table into **Data Engineering → Feature Engineering → Train / Test Split** (`test_size = 0.27`, `shuffle = false`).
   - Wire the `train` port into **Machine Learning & AI → Supervised Regression → LightGBM Regressor** (`n_estimators = 60`, `max_depth = 3`, `target = fwd_lrv21`, `features = ["lrv1", "lrv5", "lrv21", "lpk5", "fred_vol_term.lvxn", "fred_vol_term.vts", "fred_vol_term.vxn_vix"]`).
   - Wire the fitted `model` and the split's `test` table into **Machine Learning & AI → Inference & Evaluation → Model Predict** to obtain the latest log-volatility series, then pass its `series` output into **Logic & Control Flow → Values & Math → Math Transform** (`function = exp`) to convert log volatility back into annualized volatility ($\hat{\sigma}_t$, e.g. `0.185` = `18.5%`).
   - From the `Tiingo · QQQ & SHY Panel` node, branch into **Data Engineering → Series & OHLCV → Series Extract** (`column = ema50_200_spread`, `timestamp_column = event_time`).
3. **Wire typed threshold sliders and boolean regime logic.**
   - Open **Data & Variables → Typed Variables** and drop two **Float Variable** nodes onto the canvas: name the first `Bullish Vol Cap (20%)` (`literal = 0.20`) and the second `Bearish Vol Floor (28%)` (`literal = 0.28`).
   - Under **Logic & Control Flow → Comparisons & Crossovers**, add three **Compare** nodes:
     - `Predicted Vol <= 20%`: wire `Math Transform (exp) → a`, wire `Bullish Vol Cap (20%) → params.scalar`, and set `operator = lte`.
     - `EMA(50) > EMA(200)`: wire `Series Extract → a` and set `operator = gt`, `scalar = 0.0`.
     - `Bearish: Predicted Vol >= 28%`: wire `Math Transform (exp) → a`, wire `Bearish Vol Floor (28%) → params.scalar`, and set `operator = gte`.
   - Under **Logic & Control Flow → Boolean Logic**, place an **AND** node (`Bullish: Calm Vol AND Uptrend`) and wire `Predicted Vol <= 20% → a` and `EMA(50) > EMA(200) → b`.
4. **Attach both the Signal Notification and Metric Notification nodes.**
   - Expand **Listener Actions → Notifications** and drag **Signal Notification (Bullish / Bearish / Hold)** onto the canvas. Set `product = QQQ`, `focus = 21d Volatility + EMA(50/200) Cash Regime`, `direction = lower_is_bullish`, `bullish_threshold = 0.20`, `bearish_threshold = 0.28`, `decimals = 3`, `notify_on_hold = false` (or `true` if you also want alerts when transitioning to 50/50 Hold), and `send_notification = true`. Wire `Math Transform (exp) → value`, `Bullish: Calm Vol AND Uptrend → bullish_condition`, and `Bearish: Predicted Vol >= 28% → bearish_condition`.
   - From the same folder, drag **Metric Notification (Value Threshold)** onto the canvas. Set `product = QQQ`, `metric_name = 21d Predicted Volatility`, `operator = gte`, `threshold = 0.28`, `decimals = 3`, `severity = warning`, and `send_notification = true`. Wire `Math Transform (exp) → value` and wire `Bearish Vol Floor (28%) → params.threshold` so editing the float variable updates both nodes simultaneously.
5. **Validate, test-run, and deploy the listener.**
   - Click **Check** to confirm every typed port (`Table`, `Model`, `Series`, `Float`, `Bool`) matches cleanly, then click **Save & run**. The node result inspector prints the exact live classification (`"QQQ is Bullish"`, `"QQQ is Hold"`, or `"QQQ is Bearish"`) along with the latest predicted annualized volatility.
   - Enter a listener name (e.g., `QQQ Cash-Account Regime Monitor`), pick your polling interval (such as `15 min` or `60 min`), keep **Notify only on state changes** checked so you receive alerts on regime transitions without duplicate spam, and click **Deploy listener**.
6. **Confirm native QuantLab2 notifications and Windows startup.**
   - Open **Listeners → Service & History** (or **Setup → Signal Listener Engine & Windows Startup**).
   - Click **Start Listener Engine** if it is not already running, and check **Start listener engine at Windows sign-in** (this updates the same Windows Run key offered during installation and can be toggled on or off anytime).
   - Click **Test now** on your deployed listener: a native Windows toast notification delivered directly by **QuantLab2** (via the C++20 `quantlab-listener.exe` WinRT notifier—never PowerShell) appears in Windows Action Center and logs a color-coded `BULLISH`, `HOLD`, `BEARISH`, or `METRIC` badge in **History**.

*Reference check:* Open **Projects → Bundled end-to-end studies → QQQ Risk Regimes, Volatility Term Structure, and Cash-Account Defense** (`qqq_cash_regime`) and click **Install & open study** to inspect all six pre-wired graphs—including the deploy-ready **QQQ Cash Account · Signal & Metric Listener** workflow—directly inside your workspace.

### Conclusion

The hypothesis is **strongly supported out-of-sample (🟢)** on retail ETFs accessible in any standard non-margin Questrade or Interactive Brokers cash account. Across 931 consecutive weekly observations from 2009 through 2026 (`252` untouched holdout weeks in `2022–2026`), combining Tiingo `QQQ` realized and Parkinson range volatilities with FRED's CBOE implied-volatility curve (`VXN`, `VIX/VXV` term slope, and `VXN/VIX` tech spread) explains **`43.36%`** of held-out volatility variance relative to the holdout sample mean (`+97.07%` vs. zero, Spearman IC `+0.692`), beats Corsi's HAR-RV by `+19.21%` (`CW p < 0.00001`), beats the stricter `HAR-RV + VXN` referee across **all six annual splits `2019–2024`** (`+6.11%` to `+7.71%`, `CW p <= 0.0197`), passes strictly non-overlapping 5-week sampling (`0/186` overlapping pairs, `R² vs. mean = +41.34%`, Pearson IC `+0.700`, beating `HAR-RV + VXN` at `p = 0.0217` and passing 4/5 starting phases), and cuts 25-fold purged nested walk-forward Ridge MSE by `21.4%`. Translated into a zero-margin `QQQ`/`SHY` cash-account regime rule and deployed as a live QuantLab2 Signal Listener (`"QQQ is Bullish / Hold / Bearish"`), the model slashes maximum drawdown from **`-31.43%` to `-18.20%`** and lifts Calmar ratio by 35% (`0.37 → 0.50`) without borrowing a dollar or shorting a single share.
