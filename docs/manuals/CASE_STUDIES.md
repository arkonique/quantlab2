# QuantLab2 case studies

Each chapter in this notebook documents one bundled real-data empirical study shipped inside QuantLab2. All six studies use retained public datasets and execute locally with zero API keys required.

**Outcome indicator legend:** 🟢 Hypothesis supported out-of-sample (`edge_supported = true`) · 🔴 Hypothesis not supported out-of-sample (`edge_supported = false`).

| Chapter | Study | Bundle ID | Universe & horizon | Outcome |
| --- | --- | --- | --- | --- |
| 1 | Panama Canal Shipping, Rainfall, and Brent Crude | `shipping_brent` | Weekly Brent crude (2023–2024) | 🔴 Not supported |
| 2 | Treasury ETF Returns, Interest Rates, and Federal Reserve Statements | `tlt_news` | Daily TLT & FOMC statements (2022–2024) | 🔴 Not supported (forecast) |
| 3 | CFTC Wheat Positioning, Plains Weather, and WEAT Returns | `wheat_positioning` | Weekly CBOT Wheat / WEAT (2015–2025) | 🟢 Supported |
| 4 | Financial News Polarity and Long-Duration Treasury Returns | `news_treasury_polarity` | Bi-weekly TLT & 4,400 Guardian articles (2016–2025) | 🟢 Supported |
| 5 | Short-Term Moving Average, RSI, and MACD Stock Signals | `ta_beginner_crossover_disproved` | 30 Dow-30 US stocks OHLCV (2012–2025) | 🔴 Not supported |
| 6 | Multi-Indicator Technical Stock Selection | `ta_multi_indicator_stock_edge` | 30 Dow-30 US stocks OHLCV (2012–2025) | 🟢 Supported |

## 1. Panama Canal Shipping, Rainfall, and Brent Crude 🔴

### Aim

Determine whether physical chokepoint disruption signals—weekly declines in Panama Canal vessel transits and precipitation near Gatun Lake—improve out-of-sample forecasts of next-week Brent crude spot returns beyond an autoregressive lagged-oil baseline.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding weekly Panama Canal transit shocks (`shipping_shock`) and Gatun-area rainfall (`rainfall_100mm`) does not reduce out-of-sample forecast error for `next_brent_return` relative to the lagged-return baseline (`brent_return` only).
- **Alternative hypothesis ($H_1$):** Falling vessel transits (`shipping_shock > 0`) and drought stress associate positively with subsequent weekly Brent returns ($\beta_{\text{shipping}} > 0$) and lower frozen holdout RMSE on 2024 outcomes.

### Procedure

1. **Datasets:** IMF PortWatch daily Panama Canal transits (`chokepoint2`), Open-Meteo ERA5 daily precipitation at the Gatun Lake grid cell, and EIA/FRED daily Brent spot price (`DCOILBRENTEU`).
2. **Feature construction:**
   - `transit_calls`: sum of 7 daily `n_total` AIS-derived vessel calls per UTC week (weeks with missing days are rejected, never filled).
   - `shipping_shock`: $-\ln(\text{transit\_calls}_t / \text{transit\_calls}_{t-1})$, so positive values represent declining transits.
   - `rainfall_100mm`: 7-day precipitation sum divided by 100.
   - `brent_return`: weekly log change of the last reported Brent price; `next_brent_return` is the following week's log return.
3. **Chronological split & estimation:** 103 consecutive weekly observations split cleanly into **51 training weeks (2023)** and **52 holdout weeks (2024)**. Both baseline (`brent_return`) and augmented (`brent_return + shipping_shock + rainfall_100mm`) models are fit with Newey-West HAC(4) standard errors in C++20 `factor_model`, then scored with frozen coefficients on the untouched 2024 holdout.
4. **Companion C++20 workbench pipeline:** Extracts Brent spot prices, computes TA-Lib `EMA(6w)`, `EMA(16w)`, and `RSI(14w)` (with a typed `Int` Data node driving `EMA(6w)`'s period port), evaluates `EMA(6) crosses above EMA(16)`, logs the signal, trains a chronological 70/30 C++20 LightGBM regressor, and renders live interactive charts via `Interactive Display` nodes.

### Results

| Metric (52 held-out 2024 weeks) | Lagged-oil baseline | Augmented (shipping + rainfall) | Verdict |
| --- | --- | --- | --- |
| Holdout RMSE (decimal return) | `0.037737` | `0.038537` | Worse (`+2.12%` error) |
| Directional accuracy | `50.00%` | `51.92%` | Insufficient to overcome RMSE loss |
| Fitted `shipping_shock` coefficient | — | `-0.136275` | Opposite of prespecified positive sign |
| Hypothesis supported (`edge_supported`) | — | `False` | 🔴 Rejected |

![Panama Canal transits, ERA5 rainfall, and 52-week Brent holdout error comparison](images/study-shipping-results.png)

![Installed Panama shipping workflow and 52-observation holdout scatter](images/study-shipping-workflow.jpg)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Panama shipping disruption and subsequent Brent prices** (`shipping_brent`).
2. Open **C++20 TA-Lib, Crossover & LightGBM**. It runs on the native core with no Docker. The canvas includes the Brent EMA and holdout-prediction displays.
3. Open **Shipping return prediction** for the frozen train and holdout errors.

### Conclusion

The prespecified hypothesis is **not supported (🔴)**. On the untouched 2024 holdout, adding Panama Canal transit shocks and Gatun rainfall degraded Brent forecast RMSE (`0.037737 → 0.038537`) and produced a negative shipping coefficient (`-0.136275`), opposite the hypothesized physical-disruption direction. Retaining this null result prevents survivorship bias and illustrates proper falsification without post-hoc lag or feature tuning.

## 2. Treasury ETF Returns, Interest Rates, and Federal Reserve Statements 🔴

### Aim

Separate two distinct empirical questions on the long-duration US Treasury ETF (`TLT`): (a) how tightly same-session Treasury yield changes explain contemporaneous `TLT` returns (attribution), and (b) whether fixed literal keyword counts extracted from Federal Reserve FOMC policy statements improve *next-session* `TLT` return forecasts beyond market controls.

### Hypothesis

- **Attribution check (contemporaneous, non-forecast):** Same-session 20-year Treasury yield changes associate strongly and negatively with contemporaneous `TLT` returns ($\beta_{\Delta y_{20}} < 0$), reflecting duration mechanics.
- **Predictive null ($H_0$) vs. alternative ($H_1$):** Adding unsegregated FOMC statement term counts (`inflation`, `restrictive`, `increase`, `reduce`, `uncertainty`) reduces next-session holdout RMSE for `TLT` returns on 2024 sessions relative to a market-control baseline.

### Procedure

1. **Datasets:** Tiingo `TLT` adjusted daily prices/distributions, FRED daily Constant Maturity Treasury yields (`DGS10`, `DGS20`, `DGS30`), 24 original Federal Reserve FOMC statements, and Bank of Canada daily USD/CAD rates for currency-conversion accounting.
2. **Design discipline:** Attribution (`TLT · rate and price attribution`) and next-session forecasting (`TLT · incremental news prediction`) are separated into independent graphs so same-day yield changes are never mistaken for tradeable forecasts. Cross-year boundary rows are excluded so 2023 training targets mature strictly before the 2024 holdout.
3. **Human text review:** A dedicated extraction graph (`TLT · review original Fed statements`) previews 145 numeric candidates across the 24 statements—demonstrating why fractional passages like `"0 to 1/4 percent"` (`0.25%`, not `4%`) require explicit human confirmation before publication.
4. **Companion C++20 workbench pipeline:** Runs TA-Lib `EMA(12d)` (driven by a typed `Int` variable), `EMA(26d)`, and `RSI(14d)` with crossover gating, Boost.Math descriptive statistics, Eigen TF-IDF keyword extraction on the 24 FOMC statements, and an interactive `Display TLT Series` chart.

### Results

| Experiment (494 train 2022–2023 / 247 holdout 2024) | Baseline RMSE | Augmented RMSE | Key statistic | Verdict |
| --- | --- | --- | --- | --- |
| Contemporaneous rate attribution (non-forecast) | `0.002209` | `0.002156` | Train $R^2 = 0.9261$, $\beta_{20\text{y}} = -0.1768$ / pp | Expected duration identity |
| **Next-session FOMC statement forecast** | **`0.008928`** | **`0.008939`** | Error worsens (`+0.12%`) | 🔴 **Not supported** |

![TLT rate attribution across 247 held-out 2024 sessions](images/study-tlt-attribution-results.png)

![Next-session Fed statement feature holdout error comparison](images/study-tlt-news-results.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **TLT: Treasury-rate attribution and incremental Fed-statement features** (`tlt_news`).
2. Open **Rate attribution** for the same-session duration fit, then **News prediction** for the next-session text test.
3. Open **Review original Fed statements** for the retained passages and numeric spans.
4. Open **C++20 TA-Lib, Crossover & NLP**. It runs on the native core with no Docker.

### Conclusion

The predictive FOMC keyword-count hypothesis is **not supported (🔴)**. While contemporaneous 20-year yield changes explain `92.6%` of same-session `TLT` return variance (`-1.77%` modeled return per `+10 bps`), high contemporaneous attribution does not translate into next-session forecasting power: raw unsegregated statement term counts degraded 2024 holdout RMSE.

## 3. CFTC Wheat Positioning, Plains Weather, and WEAT Returns 🟢

### Aim

Test whether extreme speculative crowding by Managed Money accounts in CBOT Soft Red Winter (SRW) Wheat futures—combined with Kansas Plains drought anomalies—predicts subsequent 4-week returns of the Teucrium Wheat ETF (`WEAT`) out-of-sample.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding CFTC Managed-Money crowding (`managed_money_crowding_z`) and Kansas weather (`plains_drought_anomaly`) does not reduce 4-week `WEAT` forecast error relative to a lagged-return baseline (`lag_weat_return`).
- **Alternative hypothesis ($H_1$):** Because non-commercial funds do not take physical delivery, crowded net-long positioning creates subsequent unwind pressure ($\beta_{\text{crowding}} < 0$), reducing out-of-sample forecast error with statistical significance under Newey-West HAC(4) Clark-West testing and purged nested Ridge cross-validation.

### Procedure

1. **Datasets:** Weekly CFTC Disaggregated Commitments of Traders (CBOT SRW Wheat), Open-Meteo ERA5 Kansas Plains drought/evapotranspiration anomaly, and Tiingo `WEAT` adjusted ETF prices spanning **2015–2025**.
2. **Feature engineering:** `managed_money_crowding_z` is the causal rolling z-score of net Managed Money open interest as a share of total open interest; `plains_drought_anomaly` captures standardized regional moisture stress; target is `next_4w_weat_return`.
3. **Statistical rigor:** Because weekly 4-week forward returns overlap by 3 weeks, all training inference and holdout Clark-West (2007) tests apply **Newey-West HAC(4)** autocorrelation-consistent standard errors.
4. **Chronological & walk-forward verification:**
   - Primary holdout split: **465 training weeks (2015–2023)** and **101 untouched holdout weeks (2024–2025)**.
   - Companion **Purged Nested Ridge Walk-Forward CV** (`nested_research`) refits Ridge penalties chronologically with a purge gap so overlapping 4-week labels cannot leak across folds.
   - Companion **C++20 workbench graph** wires a typed `Float` RSI threshold variable (`45.0`) into TA-Lib `RSI(14w)` comparison + boolean `AND` + `If/Else` routing, Eigen Anomaly Detection, LightGBM regression, and a live `Display Crowding Z` chart.

### Results

| Metric | Baseline (`lag_weat_return`) | Augmented (crowding + weather) | Significance / change |
| --- | --- | --- | --- |
| Training `managed_money_crowding_z` $\beta$ (HAC 4) | — | `-0.01441` | $t = -3.211, \; p = 0.00132$ |
| 2024–2025 Holdout RMSE (`n = 101`) | `0.056905` | `0.052865` | **`-7.10%` error reduction** |
| Holdout Out-of-Sample $R^2$ | `0.00%` | **`+13.70%`** | Clark-West HAC(4) **$p = 0.0308$** |
| Holdout Information Coefficient (IC) | — | **`+0.3345`** | Directional accuracy `60.4% → 65.4%` |
| Purged Nested Ridge CV MSE | `0.005349` | **`0.005319`** | Lower OOS CV error |
| Hypothesis supported (`edge_supported`) | — | **`True`** | 🟢 **Supported** |

![CFTC Managed-Money Crowding Z-Score vs 4-Week WEAT Return and 2024–2025 Holdout Error Reduction](images/study-wheat-crowding-results.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **CBOT wheat positioning crowding and subsequent WEAT prices** (`wheat_positioning`).
2. Open **C++20 TA-Lib, Boolean Gate & LightGBM**. It runs on the native core with no Docker.
3. Open **CFTC wheat crowding prediction** and **Purged nested Ridge walk-forward** for the Clark-West and nested-CV receipts.

### Conclusion

The hypothesis is **supported out-of-sample (🟢)**. Speculative Managed Money crowding exhibits the exact prespecified negative sign (`t = -3.21, p = 0.0013`), reduces frozen 2024–2025 holdout RMSE by `7.10%` (`OOS R² = +13.70%`, `Clark-West HAC(4) p = 0.0308`, `IC = +0.3345`), and lowers purged nested Ridge walk-forward MSE without lookahead leakage.

## 4. Financial News Polarity and Long-Duration Treasury Returns 🟢

### Aim

Evaluate whether separating macroeconomic business-news headlines into explicit directional positive versus negative lexicons (`news_polarity_28d`) improves 2-week `TLT` return forecasts beyond lagged returns and 20-year Treasury yield changes—and test whether removing directional segregation (an unsegregated keyword-count ablation) destroys the edge.

### Hypothesis

- **Null hypothesis ($H_0$):** Directional news polarity (`news_polarity_28d`) adds no out-of-sample forecasting accuracy for `next_2w_tlt_return` beyond lagged `TLT` return and `DGS20` yield change.
- **Alternative hypothesis ($H_1$):** Segregated directional news polarity improves 2-week `TLT` holdout forecasts (`Clark-West HAC(2) p < 0.05`), whereas an unsegregated volume/keyword-count control on the exact same articles and dates fails (`OOS R² ≤ 0`).

### Procedure

1. **Datasets:** 4,400 dated Guardian business articles (2016–2025), FRED 20-year Treasury yields (`DGS20`), and Tiingo `TLT` adjusted daily prices.
2. **Directional segregation vs. ablation control:**
   - Primary feature (`news_polarity_28d`): 28-day rolling difference between bond-supportive (growth slowdown / dovish) and bond-negative (inflation surge / hawkish) lexicon counts.
   - Negative control (`unsegregated_control` companion graph): uses the exact same 4,400 articles, dates, and baseline controls, but collapses the lexicon into an unsegregated total keyword count (`news_volume_28d`) to isolate whether directional segregation—not mere headline attention—drives predictability.
3. **Chronological split & estimation:** **435 training windows (2016–2023)** and **96 untouched holdout windows (2024–2025)** evaluated with Newey-West **HAC(2)** standard errors and Clark-West (2007) nested forecast tests.
4. **Companion C++20 workbench pipeline:** Runs TA-Lib `EMA(9w)`/`EMA(21w)` crossovers on `TLT`, wires a typed `Float` variable (`0.10`) into a `Threshold Trigger` node on `news_polarity_28d`, extracts Eigen TF-IDF keywords on 200 retained Guardian articles, fits a C++20 LightGBM regressor, and plots `28d Guardian News Polarity` in an interactive `Display` node.

### Results

| Specification (`435 train / 96 holdout`) | Baseline RMSE | Augmented RMSE | OOS $R^2$ | IC | Clark-West HAC(2) $p$ | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| **Segregated polarity (`news_polarity_28d`)** | `0.024261` | **`0.023761`** (`-2.06%`) | **`+4.08%`** | **`+0.2416`** | **`0.04425`** | 🟢 **Supported** |
| Unsegregated count control (ablation) | `0.024261` | `0.024354` (`+0.38%`) | `-0.77%` | — | `> 0.50` | 🔴 Fails (as expected) |

Training `news_polarity_28d` coefficient: $\beta = +0.00974$ (HAC(2) $t = +2.175, \; p = 0.02962$); holdout directional accuracy rises from `56.3%` to `59.4%`.

![4,400 Guardian Articles vs TLT: Holdout Cumulative Error Gain and Segregated vs Unsegregated Ablation](images/study-news-polarity-results.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Segregated macro-news polarity and subsequent TLT returns** (`news_treasury_polarity`).
2. Open **C++20 NLP, TA-Lib & LightGBM**. It runs on the native core with no Docker.
3. Open **Segregated macro-news polarity prediction** and **Unsegregated keyword-count control** on the same articles and dates.

### Conclusion

The directional news-polarity hypothesis is **supported out-of-sample (🟢)**. Segregated macro-news polarity reduces holdout RMSE by `2.06%` (`OOS R² = +4.08%`, `Clark-West p = 0.0443`, `IC = +0.2416`). Crucially, the companion unsegregated ablation fails on the identical sample (`OOS R² = -0.77%`), confirming that separating opposing directional signals—rather than counting headline volume—is essential.

## 5. Short-Term Moving Average, RSI, and MACD Stock Signals 🔴

### Aim

Rigorously test whether popular retail technical-analysis rules—short-term `EMA(9)/EMA(21)` crossovers, `RSI(14)` 30/70 overbought/oversold zones, and `MACD(12,26,9)` sign flips—generate statistically significant stock-selection skill on real US equities using pure OHLCV price data.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding binary retail indicator rules (`ema9_21_cross`, `rsi14_30_70`, `macd_sign`) does not improve out-of-sample prediction of market-neutral 60-day stock returns (`next_60d_rel_return`) relative to a lagged relative-return baseline.
- **Alternative hypothesis ($H_1$):** Retail crossover and oscillator signals positively predict subsequent cross-sectional stock outperformance on the 2020–2025 holdout (`Clark-West p < 0.05`, `OOS R² > 0`).

### Procedure

1. **Universe & data (pure stocks, OHLCV only):** 30 real Dow-30 blue-chip US stocks (`AAPL`, `MSFT`, `AMZN`, `JPM`, `UNH`, `GS`, `HD`, `CAT`, `V`, `CVX`, etc.) spanning **2011–2025** (`dow30-ohlcv.json`), strictly daily Open/High/Low/Close/Volume bars with zero fundamental, macro, or news inputs.
2. **Target (market-neutral stock selection):** On each monthly rebalance date $t$, each stock's forward 60-trading-day return minus the equal-weight 30-stock average (`next_60d_rel_return`). Subtracting cross-sectional market beta prevents a bull market from masquerading as indicator skill.
3. **Retail rule construction:**
   - `ema9_21_cross`: `+1` if `EMA(9) > EMA(21)`, else `-1`.
   - `rsi14_30_70`: `+1` if `RSI(14) < 30` (oversold), `-1` if `RSI(14) > 70` (overbought), else `0`.
   - `macd_sign`: `+1` if `MACD(12,26) > Signal(9)`, else `-1`.
4. **Chronological & walk-forward protocol:**
   - Primary split: **2,940 training rows (2012–2019)** and **2,160 untouched holdout rows (2020–2025)** spanning COVID-19, the 2022 bear market, and the 2023–2025 rally.
   - Evaluated via C++20 `factor_model`, `forecast_comparison` (Clark-West HAC(3)), **Purged Nested Ridge Walk-Forward CV** (`nested_research`, 90-row purge gap), and 20-day net-of-cost long/short Sharpe.
   - Companion **C++20 TA-Lib graph** wires a typed `Int` variable (`9`) into live TA-Lib `EMA(9)`, `EMA(21)`, `RSI(14)`, and `MACD(12,26,9)` on retained AAPL daily bars, evaluates `EMA(9) crosses above EMA(21) AND RSI(14) < 30`, and renders an interactive `Display AAPL RSI(14)` chart.

### Results

| Metric (30 Dow-30 stocks, 2020–2025 holdout, `n = 2,160`) | Baseline | Retail EMA 9/21 + RSI 14 + MACD | Verdict |
| --- | --- | --- | --- |
| Training individual indicator $p$-values | — | `0.49` to `0.53` (all noise) | No in-sample signal |
| Holdout RMSE | `0.12003` | `0.12007` | Worse |
| Holdout Out-of-Sample $R^2$ | `0.000%` | **`-0.077%`** | Negative OOS skill |
| Clark-West (2007) HAC(3) $p$-value | — | **`0.646`** | Cannot reject null |
| Holdout Information Coefficient (IC) | — | `-0.007` | Slightly negative |
| Purged Nested Ridge CV MSE | `0.013327` | `0.013342` (`+0.11%`) | Worsens CV error |
| 20-day net-of-cost L/S Sharpe | — | **`-0.26`** | Loses money net of costs |
| Hypothesis supported (`edge_supported`) | — | **`False`** | 🔴 **Not supported** |

*(See comparative equity curves and 3-split robustness chart in Chapter 6 alongside the multi-indicator ensemble.)*

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Short-Term Moving Average, RSI, and MACD Stock Signals** (`ta_beginner_crossover_disproved`).
2. Open **C++20 TA-Lib EMA, RSI, and MACD**. It runs on the native core with no Docker.
3. Open **Short-term moving average, RSI, and MACD test** and **Purged nested Ridge walk-forward**.

### Conclusion

The hypothesis is **not supported (🔴)**. Popular binary retail rules (`EMA 9/21`, `RSI 14` 30/70, `MACD` sign) exhibit zero statistically significant predictive power on real Dow-30 US stocks across in-sample fits, frozen holdouts, purged nested CV, and all tested split years (`2018`, `2020`, `2022`). Collapsing continuous price dynamics into arbitrary binary thresholds discards volatility scaling, regime context, and cross-sectional rank.

## 6. Multi-Indicator Technical Stock Selection 🟢

### Aim

Test whether a continuous, volatility-aware, cross-sectionally standardized ensemble of six pure OHLCV technical indicators—computed on the exact same 30 Dow-30 US stocks and 2012–2025 period as Chapter 5—delivers a statistically verified out-of-sample stock-selection edge without any fundamental, macro, or news data.

### Hypothesis

- **Null hypothesis ($H_0$):** The 6-indicator pure-OHLCV technical ensemble adds no out-of-sample accuracy for `next_60d_rel_return` relative to the lagged relative-return baseline.
- **Alternative hypothesis ($H_1$):** Combining continuous trend, anchoring, volatility-scaled momentum, path-continuity, and volatility-dispersion indicators—cross-sectionally z-scored on day $t$—reduces out-of-sample forecast error (`Clark-West p < 0.05`), survives strictly non-overlapping quarterly testing, improves purged nested Ridge CV MSE, and holds across independent split years (`2018`, `2020`, `2022`).

### Procedure

1. **Universe & target:** Identical 30 Dow-30 US stocks (`dow30-ohlcv.json`, OHLCV only) and identical market-neutral target (`next_60d_rel_return`) as Chapter 5 for an exact apples-to-apples comparison.
2. **Six pure-OHLCV indicators (cross-sectionally z-scored on day $t$ using only day-$t$ cross-section, zero lookahead):**
   1. **Donchian 252-Day High Ratio (`Close / Donchian252_High`)**: Captures 52-week high anchoring underreaction.
   2. **Volatility-Scaled 12–1m Momentum (`ROC(252→21) / NATR(14)`)**: Medium-term momentum skipping short-term reversal, normalized by realized volatility.
   3. **Frog-in-the-Pan Continuity (`FIP`)**: Distinguishes smooth multi-month trend persistence from choppy single-day spikes.
   4. **Continuous `EMA(50)/EMA(200)` Spread (`(EMA50 - EMA200) / EMA200`)**: Preserves continuous trend separation magnitude rather than a binary `±1` step.
   5. **Bollinger Bandwidth (20, 2σ)**: Measures volatility compression versus expansion regimes.
   6. **Normalized Average True Range (`NATR(14)`)**: Captures cross-sectional realized range volatility.
3. **Four independent validation tests:**
   - **Primary chronological holdout (2012–2019 train, `n = 2,940` → 2020–2025 holdout, `n = 2,160`)**: C++20 `factor_model` + `forecast_comparison` (Clark-West HAC(3)).
   - **Strictly non-overlapping quarterly companion (`step = 60`, zero overlap)**: Eliminates any possibility that overlapping monthly returns inflated $t$-statistics.
   - **Purged Nested Ridge Walk-Forward CV (`nested_research`)**: Chronological rolling Ridge regularization (`alphas = [50, 250, 1000, 3000, 10000]`) with a 90-row purge gap.
   - **Split-year stability check**: Independent train/holdout splits at `2018`, `2020`, and `2022`.
4. **Companion C++20 workbench pipeline:** Computes all six TA-Lib/Eigen indicators (`EMA(50)` driven by a typed `Int` Data node, `EMA(200)`, `Bollinger Bandwidth`, `NATR(14)`, `Donchian 252`, `ROC(126)`), Boost.Math regime statistics, C++20 LightGBM regression, an interactive candlestick chart (`Display AAPL Chart`), and a searchable/sortable stock-panel table (`Display Stock Panel`).

### Results

| Verification test | Baseline | 6-Indicator Pure TA Ensemble | Statistical / economic readout |
| --- | --- | --- | --- |
| Primary holdout (`2020–2025, n = 2,160`) RMSE | `0.12003` | **`0.11951`** (`-0.44%`) | **OOS $R^2 = +0.872\%$**, **Clark-West $p = 0.00151$** |
| Primary holdout IC & directional accuracy | `48.0%` dir | **`52.3%` dir**, **IC `+0.095`** | Net L/S Sharpe **`+0.56`**, Top-6 Long alpha **`+7.65%/yr`** |
| **Non-overlapping quarterly (`step = 60`, zero overlap)** | — | **OOS $R^2 = +1.341\%$** | **Clark-West $p = 0.0101$**, IC `+0.097`, L/S Sharpe **`+0.59`**, Top-6 alpha **`+10.28%/yr`** |
| **Purged Nested Ridge CV MSE** | `0.013327` | **`0.013303`** (`-0.18%`) | Strictly beats baseline across rolling folds |
| **3-Split Robustness (`2018`, `2020`, `2022`)** | — | Passes all 3 splits | `edge_supported = True` across every regime split |
| Hypothesis supported (`edge_supported`) | — | **`True`** | 🟢 **Supported** |

![30 Dow-30 US Stocks: Short-Term Retail Rules vs 6-Indicator Pure TA Ensemble and 3-Split Robustness](images/study-stocks-ta-comparison.png)

![Live TA-Lib Pure OHLCV Indicator Mechanics on Retained Real AAPL Daily Bars (2020–2025)](images/study-stocks-ta-indicators.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Multi-Indicator Technical Stock Selection** (`ta_multi_indicator_stock_edge`).
2. Open **C++20 Multi-Indicator TA-Lib & LightGBM**. It runs on the native core with no Docker.
3. Open **6-Indicator Pure TA stock selection**, **Strictly non-overlapping quarterly test**, and **Purged nested Ridge walk-forward**.

### Conclusion

The hypothesis is **supported out-of-sample (🟢)**. On the exact same 30 Dow-30 stocks where binary retail crossover/oscillator rules fail (Chapter 5), a continuous, volatility-scaled, cross-sectionally standardized 6-indicator pure-OHLCV technical ensemble delivers positive out-of-sample $R^2$ (`+0.872%`, `Clark-West p = 0.00151`), strengthens under strictly non-overlapping quarterly evaluation (`OOS R² = +1.341%`, `CW p = 0.0101`), lowers purged nested Ridge CV error, and passes across `2018`, `2020`, and `2022` holdout splits.
