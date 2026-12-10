# QuantLab2 case studies

Each chapter in this notebook documents one bundled real-data empirical study shipped inside QuantLab2. Installing or replaying a study reads the retained files and does not call a provider, so that run does not ask for a key. Collecting or refreshing the original series is separate. Guardian, FRED, and Tiingo required a free registered key. IMF PortWatch, Open-Meteo, Bank of Canada, CFTC public files, Federal Reserve statement pages, and the unofficial Yahoo chart used for the retained stock bars did not. A retained file is not permission to redistribute Guardian or Tiingo content.

**Outcome indicator legend:** 🟢 The augmented model beat its baseline under the prespecified Clark-West rule (`edge_supported = true`) · 🔴 It did not (`edge_supported = false`). That flag is not a statement that the forecast is accurate on its own. Each results table also reports $R^2$ versus a forecast of zero and versus the holdout sample mean.

| Chapter | Study | Bundle ID | Universe & horizon | Outcome |
| --- | --- | --- | --- | --- |
| 1 | Panama Canal Shipping, Rainfall, and Brent Crude | `shipping_brent` | Weekly Brent crude (2023–2024) | 🔴 Not supported |
| 2 | Treasury ETF Returns, Interest Rates, and Federal Reserve Statements | `tlt_news` | Daily TLT & FOMC statements (2022–2024) | 🔴 Not supported (forecast) |
| 3 | CFTC Wheat Positioning, Plains Weather, and WEAT Returns | `wheat_positioning` | Weekly CBOT Wheat / WEAT (2015–2025) | 🟢 Supported |
| 4 | Financial News Polarity and Long-Duration Treasury Returns | `news_treasury_polarity` | Weekly Friday TLT anchors, 2-week forward return, 4,400 Guardian articles (2015–2025) | 🟢 Supported |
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
| $R^2$ versus a zero forecast | `+0.49%` | `-3.78%` | Augmented is worse than predicting 0 |
| $R^2$ versus this holdout's own mean | `+0.42%` | `-3.85%` | That mean is a diagnostic constant, not a forecast known in advance |
| Directional accuracy | `50.00%` | `51.92%` | Near a coin toss |
| Pearson correlation with the outcome | `+0.202` | `+0.094` | The added features weaken the correlation |
| Fitted `shipping_shock` coefficient | — | `-0.136275` | Opposite of prespecified positive sign |
| Hypothesis supported (`edge_supported`) | — | `False` | 🔴 Rejected |

![Weekly Brent spot and the 2024 holdout error increase after adding shipping and rainfall](images/study-shipping-results.png)

![Installed Panama shipping workflow](images/study-shipping-workflow.jpg)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Panama shipping disruption and subsequent Brent prices** (`shipping_brent`).
2. Open the saved graph **Panama Brent · C++20 TA-Lib, Crossover & LightGBM**. It runs on the native core with no Docker and does not call a provider. The canvas includes the Brent EMA and holdout-prediction displays. Brent in this study is a single spot series, so this graph does not draw candlesticks.
3. Open **Panama shipping disruption and subsequent Brent prices** for the frozen train and holdout errors.

### Conclusion

The prespecified hypothesis is **not supported (🔴)**. On the untouched 2024 holdout, adding Panama Canal transit shocks and Gatun rainfall degraded Brent forecast RMSE (`0.037737 → 0.038537`) and produced a negative shipping coefficient (`-0.136275`), opposite the hypothesized physical-disruption direction. Neither specification is a useful predictor on its own. The lagged-oil baseline explains `0.49%` of holdout squared returns versus a forecast of zero, and the shipping model is worse than predicting zero (`R^2 = -3.78%`). Directional accuracy stays near `50%`. Retaining this null result prevents survivorship bias and illustrates proper falsification without post-hoc lag or feature tuning.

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

| Experiment (494 train 2022–2023 / 247 holdout 2024) | Baseline RMSE | Augmented RMSE | $R^2$ versus a zero return | Verdict |
| --- | --- | --- | --- | --- |
| Contemporaneous rate attribution (non-forecast) | `0.002209` | `0.002156` | `+93.87%` → `+94.16%` | Strong same-session description |
| **Next-session FOMC statement forecast** | **`0.008928`** | **`0.008939`** | **`-0.69%` → `-0.92%`** | 🔴 **Not a useful forecast** |

The attribution $R^2$ uses the same session's yield change to describe that session's return. Holdout direction is `91.1%` and Pearson correlation is `+0.973` for the two-rate model. Skill versus this holdout's own mean is `+94.15%`, almost the same as skill versus zero, because the mean session return is small beside the day-to-day move. That fit is not a prediction of the next session.

The next-session market-control model and the statement-count model are both worse than predicting a zero return. Directional accuracy is `47.4%` for the market controls and `45.7%` after the statement counts. Pearson correlation with the next session is about `+0.06`.

![Same-session 20-year yield change against the TLT return, and holdout skill versus predicting zero](images/study-tlt-attribution-results.png)

![Next-session statement counts fail to beat a zero return](images/study-tlt-news-results.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **TLT: Treasury-rate attribution and incremental Fed-statement features** (`tlt_news`).
2. Open **TLT · rate and price attribution** for the same-session duration fit, then **TLT · incremental news prediction** for the next-session text test.
3. Open **TLT · review original Fed statements** for the retained passages and numeric spans.
4. Open **TLT & FOMC · C++20 TA-Lib, Crossover & NLP**. It runs on the native core with no Docker and does not call a provider. The attribution graph already includes a candlestick view of unadjusted TLT prices.

### Conclusion

The predictive FOMC keyword-count hypothesis is **not supported (🔴)**. Contemporaneous 20-year yield changes explain `92.6%` of same-session `TLT` return variance in the training window (`-1.77%` modeled return per `+10 bps`), and the frozen two-rate description still has holdout $R^2$ of `+94.16%` versus a zero return. That is a same-session identity, not a forecast. Raw statement term counts do not predict the next session: both the market-control forecast and the statement-count forecast have negative $R^2$ versus predicting zero.

## 3. CFTC Wheat Positioning, Plains Weather, and WEAT Returns 🟢

### Aim

Test whether extreme speculative crowding by Managed Money accounts in CBOT Soft Red Winter (SRW) Wheat futures—combined with Kansas Plains drought anomalies—predicts subsequent 4-week returns of the Teucrium Wheat ETF (`WEAT`) out-of-sample.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding CFTC Managed-Money crowding (`managed_money_crowding_z`) does not reduce 4-week `WEAT` forecast error relative to a lagged-return baseline (`lag_weat_return`).
- **Alternative hypothesis ($H_1$):** Because non-commercial funds do not take physical delivery, crowded net-long positioning creates subsequent unwind pressure ($\beta_{\text{crowding}} < 0$), reducing out-of-sample forecast error with statistical significance under Newey-West HAC(4) Clark-West testing and purged nested Ridge cross-validation. Kansas drought is retained on the dataset and used by the companion anomaly and LightGBM nodes. It is not a regressor in the frozen factor model.

### Procedure

1. **Datasets:** Weekly CFTC Disaggregated Commitments of Traders (CBOT SRW Wheat), Open-Meteo ERA5 Kansas Plains drought/evapotranspiration anomaly, and Tiingo `WEAT` adjusted ETF prices spanning **2015–2025**.
2. **Feature engineering:** `managed_money_crowding_z` is the causal rolling z-score of net Managed Money open interest as a share of total open interest; `plains_drought_anomaly` captures standardized regional moisture stress; target is `next_4w_weat_return`.
3. **Statistical rigor:** Because weekly 4-week forward returns overlap by 3 weeks, all training inference and holdout Clark-West (2007) tests apply **Newey-West HAC(4)** autocorrelation-consistent standard errors.
4. **Chronological & walk-forward verification:**
   - Primary holdout split: **465 training weeks (2015–2023)** and **101 untouched holdout weeks (2024–2025)**.
   - Companion **Purged Nested Ridge Walk-Forward CV** (`nested_research`) refits Ridge penalties chronologically with a purge gap so overlapping 4-week labels cannot leak across folds.
   - Companion **C++20 workbench graph** wires a typed `Float` RSI threshold variable (`45.0`) into TA-Lib `RSI(14w)` comparison + boolean `AND` + `If/Else` routing, Eigen Anomaly Detection, LightGBM regression, and a live `Display Crowding Z` chart.

### Results

| Metric | Baseline (`lag_weat_return`) | Augmented (lag + crowding) | Significance / change |
| --- | --- | --- | --- |
| Training `managed_money_crowding_z` $\beta$ (HAC 4) | — | `-0.01441` | $t = -3.211, \; p = 0.00132$ |
| 2024–2025 Holdout RMSE (`n = 101`) | `0.056905` | `0.052865` | **`-7.10%` error reduction** |
| Holdout $R^2$ versus the lagged baseline | `0.00%` | **`+13.70%`** | Clark-West HAC(4) **$p = 0.03077$** |
| $R^2$ versus a zero forecast | `+2.90%` | **`+16.20%`** | Zero-forecast RMSE `0.05775` |
| $R^2$ versus this holdout's own mean | `-3.11%` | **`+11.01%`** | Mean-forecast RMSE `0.05604`. The mean is a diagnostic constant, not a forecast known in advance |
| Pearson correlation with the outcome | `-0.013` | **`+0.3345`** | Directional accuracy `60.40% → 65.35%` |
| Purged Nested Ridge CV MSE | `0.005349` | **`0.005319`** | Lower OOS CV error |
| Hypothesis supported (`edge_supported`) | — | **`True`** | 🟢 **Supported** |

![CFTC Managed-Money Crowding Z-Score vs 4-Week WEAT Return and 2024–2025 Holdout Error Reduction](images/study-wheat-crowding-results.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **CBOT wheat positioning crowding and subsequent WEAT prices** (`wheat_positioning`).
2. Open **Wheat Crowding · C++20 TA-Lib, Boolean Gate & LightGBM**. It runs on the native core with no Docker and does not call a provider. The crowding series is not an OHLC bar, so this graph does not draw candlesticks.
3. Open **CBOT wheat positioning crowding and subsequent WEAT prices** and **CBOT wheat positioning crowding and subsequent WEAT prices · purged nested Ridge walk-forward** for the Clark-West and nested-CV receipts.

### Conclusion

The hypothesis is **supported out-of-sample (🟢)**. Speculative Managed Money crowding has the prespecified negative sign (`t = -3.211, p = 0.00132`), cuts frozen 2024–2025 holdout RMSE by `7.10%` relative to the lag, and has standalone skill on this sample: holdout $R^2$ is `+16.20%` versus a zero forecast and `+11.01%` versus the holdout's own mean. Directional accuracy is `65.35%` and Pearson correlation is `+0.3345`. RMSE remains `0.0529` in decimal 4-week return, so the model is a moderate statistical predictor, not a precise one. Adding the retained drought series to this regression leaves the crowding coefficient unchanged and the drought term itself is indistinguishable from zero (`p = 0.97`).

## 4. Financial News Polarity and Long-Duration Treasury Returns 🟢

### Aim

Evaluate whether separating macroeconomic business-news headlines into explicit directional positive versus negative lexicons (`news_polarity_28d`) improves 2-week `TLT` return forecasts beyond lagged returns and 20-year Treasury yield changes—and test whether removing directional segregation (an unsegregated keyword-count ablation) destroys the edge.

### Hypothesis

- **Null hypothesis ($H_0$):** Directional news polarity (`news_polarity_28d`) adds no out-of-sample forecasting accuracy for `next_2w_tlt_return` beyond lagged `TLT` return and `DGS20` yield change.
- **Alternative hypothesis ($H_1$):** Segregated directional news polarity improves 2-week `TLT` holdout forecasts (`Clark-West HAC(2) p < 0.05`), whereas an unsegregated volume/keyword-count control on the exact same articles and dates fails (`OOS R² ≤ 0`).

### Procedure

1. **Datasets:** 4,400 dated Guardian business articles searched from 2015-01-01 through 2025-12-31 (up to 400 relevance-ranked business articles per year, not a complete archive), FRED 20-year Treasury yields (`DGS20`), and Tiingo `TLT` adjusted daily prices. The review graph shows 200 holdout articles, not all 4,400.
2. **Directional segregation vs. ablation control:**
   - Primary feature (`news_polarity_28d`): `(positive_hits - negative_hits) / (positive_hits + negative_hits + 1)` over 28 days.
   - Negative control (`unsegregated_term_rate_28d`): `(positive_hits + negative_hits) / (articles + 1)` on the exact same articles and dates. It is a rate, not a raw count named `news_volume_28d`.
3. **Chronological split & estimation:** Weekly Friday anchors with a 2-week forward return. The first usable feature week is 2015-08-21. **435 training windows (2015–2023)** and **96 untouched holdout windows (2024–2025)** are evaluated with Newey-West **HAC(2)** standard errors and Clark-West (2007) nested forecast tests.
4. **Companion C++20 workbench pipeline:** Runs TA-Lib `EMA(9w)`/`EMA(21w)` crossovers on `TLT`, wires a typed `Float` variable (`0.10`) into a `Threshold Trigger` node on `news_polarity_28d`, extracts Eigen TF-IDF keywords on 200 retained Guardian articles, fits a C++20 LightGBM regressor, and plots `28d Guardian News Polarity` in an interactive `Display` node.

### Results

| Specification (`435 train / 96 holdout`) | Baseline RMSE | Augmented RMSE | $R^2$ vs baseline | $R^2$ vs zero | Pearson IC | Clark-West HAC(2) $p$ | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Segregated polarity (`news_polarity_28d`)** | `0.024261` | **`0.023761`** (`-2.06%`) | **`+4.08%`** | **`+4.63%`** | **`+0.2416`** | **`0.04425`** | Relative edge only |
| Unsegregated count control (ablation) | `0.024261` | `0.024354` (`+0.39%`) | `-0.77%` | `-0.19%` | `+0.029` | `0.87175` | Worse than predicting zero |

The shared lag-and-yield baseline has holdout $R^2$ of `+0.57%` versus a zero forecast. Skill versus this holdout's own mean is the same at two decimals, because the mean two-week return is about zero. That mean is a diagnostic constant, not a forecast known in advance. Training `news_polarity_28d` coefficient: $\beta = +0.00974$ (HAC(2) $t = +2.175, \; p = 0.02962$). Holdout directional accuracy moves from `56.25%` to `59.38%` for polarity and to `57.29%` for the unsegregated control.

![Holdout cumulative error gain for segregated polarity and the unsegregated control](images/study-news-polarity-results.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Segregated macro-news polarity and subsequent TLT returns** (`news_treasury_polarity`).
2. Open **Guardian Macro News · C++20 NLP, TA-Lib & LightGBM**. It runs on the native core with no Docker and does not call a provider. Polarity is a weekly series, so this graph does not draw candlesticks.
3. Open **Segregated macro-news polarity and subsequent TLT returns**, **TLT · unsegregated keyword-count control**, and **Guardian · review segregated macro-news polarity**.

### Conclusion

The relative comparison is **supported (🟢)**: segregated polarity beats the lag-and-yield baseline (`RMSE -2.06%`, $R^2$ versus that baseline `+4.08%`, Clark-West `p = 0.04425`, Pearson IC `+0.2416`), and the unsegregated control on the same articles does not. Polarity is still a weak predictor of the return itself. Its holdout $R^2$ versus a zero forecast is only `+4.63%`, directional accuracy is `59.38%`, and the unsegregated control is worse than predicting zero. Beating the other specification does not make the polarity model a useful standalone forecast of two-week TLT returns.

## 5. Short-Term Moving Average, RSI, and MACD Stock Signals 🔴

### Aim

Rigorously test whether popular retail technical-analysis rules—short-term `EMA(9)/EMA(21)` crossovers, `RSI(14)` 30/70 overbought/oversold zones, and `MACD(12,26,9)` sign flips—generate statistically significant stock-selection skill on real US equities using pure OHLCV price data.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding binary retail indicator rules (`ema9_21_cross`, `rsi14_30_70`, `macd_sign`) does not improve out-of-sample prediction of market-neutral 60-day stock returns (`next_60d_rel_return`) relative to a lagged relative-return baseline.
- **Alternative hypothesis ($H_1$):** Retail crossover and oscillator signals positively predict subsequent cross-sectional stock outperformance on the 2020–2025 holdout (`Clark-West p < 0.05`, `OOS R² > 0`).

### Procedure

1. **Universe & data (pure stocks, OHLCV only):** 30 real Dow-30 blue-chip US stocks (`AAPL`, `MSFT`, `AMZN`, `JPM`, `UNH`, `GS`, `HD`, `CAT`, `V`, `CVX`, etc.) spanning **2011–2025** (`dow30-ohlcv.json`), strictly daily Open/High/Low/Close/Volume bars with zero fundamental, macro, or news inputs.
2. **Target:** On each monthly rebalance date $t$, each stock's forward 60-trading-day return minus that date's equal-weight 30-stock average (`next_60d_rel_return`). This removes the common equal-weight move. It is an implicit beta of 1 against that cross-section, not a fitted market beta. The 30 names are the current Dow constituents held fixed over 2011–2025, not a survivorship-free historical membership list.
3. **Retail rule construction:**
   - `ema9_21_cross`: `+1` if `EMA(9) > EMA(21)`, else `-1`.
   - `rsi14_30_70`: `+1` if `RSI(14) < 30` (oversold), `-1` if `RSI(14) > 70` (overbought), else `0`.
   - `macd_sign`: `+1` if `MACD(12,26) > Signal(9)`, else `-1`.
4. **Chronological & walk-forward protocol:**
   - Primary split: **2,940 training rows (2012–2019)** and **2,160 untouched holdout rows (2020–2025)** spanning COVID-19, the 2022 bear market, and the 2023–2025 rally.
   - Evaluated via C++20 `factor_model`, `forecast_comparison` (Clark-West HAC(3)), **Purged Nested Ridge Walk-Forward CV** (`nested_research`, 90-row purge gap), and 20-day net-of-cost long/short Sharpe.
   - Companion **C++20 TA-Lib graph** wires a typed `Int` variable (`9`) into live TA-Lib `EMA(9)`, `EMA(21)`, `RSI(14)`, and `MACD(12,26,9)` on retained AAPL daily bars, evaluates `EMA(9) crosses above EMA(21) AND RSI(14) < 30`, and renders **Display AAPL RSI(14)** plus **Display AAPL Candles**.

### Results

| Metric (30 Dow-30 stocks, 2020–2025 holdout, `n = 2,160`) | Baseline | Retail EMA 9/21 + RSI 14 + MACD | Verdict |
| --- | --- | --- | --- |
| Training individual indicator $p$-values | — | `0.49` to `0.53` | No coefficient rejected the null at 5% |
| Holdout RMSE | `0.12003` | `0.12007` | Worse |
| $R^2$ versus the lagged baseline | `0.000%` | **`-0.077%`** | Negative relative skill |
| $R^2$ versus a zero forecast | `+0.004%` | `-0.074%` | Neither predicts the relative return |
| $R^2$ versus this holdout's own mean | `+0.004%` | `-0.074%` | The demeaned target has a holdout mean of about zero |
| Clark-West (2007) HAC(3) $p$-value | — | **`0.646`** | Cannot reject null |
| Pearson correlation with the outcome | `+0.007` | `-0.008` | Directional accuracy `48.0%` → `48.8%` |
| Purged Nested Ridge CV MSE | `0.013327` | `0.013342` (`+0.11%`) | Worsens CV error |
| 20-day net-of-cost L/S Sharpe | — | **`-0.26`** | Loses money net of costs |
| Hypothesis supported (`edge_supported`) | — | **`False`** | 🔴 **Not supported** |

*(See comparative equity curves and 3-split robustness chart in Chapter 6 alongside the multi-indicator ensemble.)*

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Short-Term Moving Average, RSI, and MACD Stock Signals** (`ta_beginner_crossover_disproved`).
2. Open **Stocks TA · C++20 TA-Lib Beginner Rule Disproof**. It runs on the native core with no Docker and does not call a provider. The canvas includes the AAPL candlestick display.
3. Open **Short-Term Moving Average, RSI, and MACD Stock Signals** and **Short-Term Moving Average, RSI, and MACD Stock Signals · purged nested Ridge walk-forward**.

### Conclusion

The hypothesis is **not supported (🔴)**. The prespecified retail rules do not beat the lagged-return baseline on the frozen holdout, the purged nested CV, or the reported split years (`2018`, `2020`, `2022`). They are also not useful on their own: holdout $R^2$ versus a zero forecast is `-0.074%`, and directional accuracy stays under `50%`. Training coefficients in the reported band do not reject a zero effect at 5%.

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
| Primary holdout (`2020–2025, n = 2,160`) RMSE | `0.12003` | **`0.11951`** (`-0.44%`) | Relative OOS $R^2 = +0.872\%$, Clark-West $p = 0.00151$ |
| Primary $R^2$ versus a zero forecast | `+0.004%` | **`+0.876%`** | Skill versus the holdout mean matches this, because the demeaned target averages about zero |
| Primary direction and Pearson IC | `48.0%`, IC `+0.007` | **`52.2%`**, IC **`+0.095`** | Net L/S Sharpe **`+0.56`**, Top-6 Long alpha **`+7.65%/yr`** are portfolio constructions on these scores, not the regression $R^2$ |
| **Non-overlapping quarterly (`step = 60`, `n = 720`)** | RMSE `0.12048` | RMSE **`0.11967`** (`-0.67%`) | Relative OOS $R^2 = +1.341\%$, $R^2$ vs zero **`+0.926%`**, Clark-West HAC(3) $p = 0.0117$, IC `+0.097` |
| **Purged Nested Ridge CV MSE** | `0.013327` | **`0.013303`** (`-0.18%`) | Strictly beats baseline across rolling folds |
| **3-Split Robustness (`2018`, `2020`, `2022`)** | — | Passes all 3 splits | `edge_supported = True` across every regime split |
| Hypothesis supported (`edge_supported`) | — | **`True`** | 🟢 **Supported** |

![30 Dow-30 US Stocks: Short-Term Retail Rules vs 6-Indicator Pure TA Ensemble and 3-Split Robustness](images/study-stocks-ta-comparison.png)

![OHLCV indicator mechanics on retained AAPL daily bars (2020–2025)](images/study-stocks-ta-indicators.png)

### Implementation

1. Open **Projects → Bundled end-to-end studies** and install **Multi-Indicator Technical Stock Selection** (`ta_multi_indicator_stock_edge`).
2. Open **Stocks TA · C++20 6-Indicator Pure Technical Ensemble**. It runs on the native core with no Docker and does not call a provider. The canvas includes the AAPL candlestick display.
3. Open **Multi-Indicator Technical Stock Selection**, **Stocks TA · 6-Indicator Pure Technical (Non-Overlapping Quarterly)**, and **Multi-Indicator Technical Stock Selection · purged nested Ridge walk-forward**.

### Conclusion

The relative hypothesis is **supported (🟢)**. On the same 30 stocks where the binary retail rules fail, the six-indicator model beats the lagged relative return (`relative OOS R² = +0.872%`, Clark-West `p = 0.00151`). Its standalone skill is small: holdout $R^2$ versus a zero forecast is `+0.876%`, directional accuracy is `52.2%`, and Pearson IC is `+0.095`. The quarterly check is the same kind of result (`relative OOS R² = +1.341%`, $R^2$ versus zero `+0.926%`, Clark-West HAC(3) `p = 0.0117`). Those figures say the scores rank names slightly. They do not say each stock's 60-day relative return is accurately predicted. The reported long-short Sharpe and top-6 results are portfolio constructions on the scores.
