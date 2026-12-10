# QuantLab2 case studies

Each chapter in this notebook documents one bundled real-data empirical study shipped inside QuantLab2. Installing or replaying a study reads the retained files and does not call a provider, so that run does not ask for a key. Collecting or refreshing the original series is separate. Guardian, FRED, and Tiingo required a free registered key. IMF PortWatch, Open-Meteo, Bank of Canada, CFTC public files, Federal Reserve statement pages, and the unofficial Yahoo chart used for the retained stock bars did not. A retained file is not permission to redistribute Guardian or Tiingo content.

The procedure is the order of decisions: what you are predicting, where each series comes from, which measurements you commit to before seeing the holdout, and how later dates stay out of the fit. The implementation is that same work on the canvas. Every node named there is a general library node. A Python step is a **Python / SQL / C++ Script** node with the language set to Python. There is no loader named for one study.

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

1. **Decide what a better forecast would mean.** The outcome is next week's Brent log return. The plain forecast is this week's Brent log return alone. The claim you are testing is that a fall in Panama Canal traffic, and dry weather near Gatun Lake, reduces the error of that forecast on weeks that were not used to fit it.

2. **Go get the three series.** Add the library source **IMF PortWatch global ports and chokepoints**, mode `chokepoint_activity`, chokepoint `chokepoint2`, metric `n_total`. Add **Open-Meteo forecast / reanalysis** in archive mode at latitude `9.12`, longitude `-79.72`, daily `precipitation_sum`, model `era5`. Add **FRED** series `DCOILBRENTEU`. A PortWatch or Open-Meteo request covers at most 366 days, so request 2023 and 2024 separately and keep every returned row. Do not fill a missing day. FRED needs a free key. The other two do not.

3. **Turn days into one row per week, and write the rule down before you fit.** Sum the seven daily transit counts. If any day in that week is missing, drop the week. The shipping measurement is the negative log change in that weekly total, so less traffic is a positive number. Rainfall is the seven-day precipitation sum divided by 100. Brent's feature is the log change of the last price in the week. The target is the next week's log return. That target is not an input.

4. **Fit on 2023 and score 2024 with the coefficients frozen.** There are 51 training weeks and 52 holdout weeks. The baseline model receives only the lagged Brent return. The other model receives that lag, the shipping change, and the rainfall total. Both use Newey-West standard errors with 4 lags, because a weekly series can still be autocorrelated. Compare the two frozen forecasts on the same 2024 weeks.

5. **Look at the Brent path separately from the test.** This series is one price, not an open-high-low-close bar, so it is not a candlestick. Smooth it with a 6-week and a 16-week average, mark where the fast average crosses above the slow one, and read a 14-week RSI. A gradient-boosting fit on a chronological 70/30 split is a companion check, not a replacement for the frozen regression.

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

Build the regression from library nodes. There is no Panama loader.

1. Place the three source nodes from the procedure and save each fetch. Join the weekly rows with **Observation Join** on `event_time`.
2. Build the week with **Group & Aggregate** (sum). A week that is missing a day has to be dropped rather than summed short. **Group & Aggregate** adds the rows you give it. It does not know that a week is short. Where that rule is easier in code, add **Python / SQL / C++ Script**, set the language to Python, and title the node so it says it is a Python script. The script only aggregates rows you already fetched. It does not fit the model. **Log Return** on the weekly transit total is the log change. **Math Transform** `neg` turns that into the shipping measurement, so less traffic is positive. Rainfall divided by 100 is **Column Math**. The Brent feature is **Log Return** on the weekly price.
3. Add two **Prepare** nodes. Training keeps `event_time` on or before the end of 2023, and drops any row whose label is still open. Holdout keeps `event_time` on or after the start of 2024.
4. Add two **Multifactor regression with Newey-West inference** nodes on the training table. Intercept on. HAC lags `4`. The baseline factor is `brent_return`. The other factors are `brent_return`, `shipping_shock`, and `rainfall_100mm`. The target is `next_brent_return`.
5. Add two **Frozen linear prediction and price contributions** nodes on the holdout table. Connect each fit's coefficients into the matching prediction node.
6. Add **Out-of-sample forecast edge comparison**. HAC lags `4`. Alpha `0.05`. Connect both prediction outputs and both residual outputs.
7. Add another **Python / SQL / C++ Script** node, language Python, titled `Python · format predictions`. It copies the frozen predictions onto the holdout rows so the charts can read them. It does not estimate a coefficient. Connect its table to **Chart / Map / Globe** nodes for the scatter, the timeline, the table, and the contribution waterfall.
8. For the price chart, **Series Extract** the Brent price, then **EMA** at 6 and at 16 and **RSI** at 14. An **Integer Variable** set to `6` wires into the fast EMA period. **Crosses Above** compares the two averages. **Log Event** records the cross. **Train / Test Split** uses test size `0.3` and shuffle off, then **LightGBM Regressor** and **Model Predict**. **Interactive Plot Display** draws the average. Do not add **Candlestick Display**: this series has no open, high, or low.

Installing the bundled study saves the retained weekly table and wires this same regression. The inspection graph also runs **Log Return** on the retained weekly Brent price and on weekly transit calls. **Column Math** multiplies that transit change by -1 and divides rainfall by 100. The first retained week was measured from the week before that table, and the last next-week return uses the following week, so each of those rebuilt series is empty on one row. The regression keeps the saved `shipping_shock`, `brent_return`, and `next_brent_return`. The install does not call the providers again, and it is not a different model.

### Conclusion

The prespecified hypothesis is **not supported (🔴)**. On the untouched 2024 holdout, adding Panama Canal transit shocks and Gatun rainfall degraded Brent forecast RMSE (`0.037737 → 0.038537`) and produced a negative shipping coefficient (`-0.136275`), opposite the hypothesized physical-disruption direction. Neither specification is a useful predictor on its own. The lagged-oil baseline explains `0.49%` of holdout squared returns versus a forecast of zero, and the shipping model is worse than predicting zero (`R^2 = -3.78%`). Directional accuracy stays near `50%`. Retaining this null result prevents survivorship bias and illustrates proper falsification without post-hoc lag or feature tuning.

## 2. Treasury ETF Returns, Interest Rates, and Federal Reserve Statements 🔴

### Aim

Separate two distinct empirical questions on the long-duration US Treasury ETF (`TLT`): (a) how tightly same-session Treasury yield changes explain contemporaneous `TLT` returns (attribution), and (b) whether fixed literal keyword counts extracted from Federal Reserve FOMC policy statements improve *next-session* `TLT` return forecasts beyond market controls.

### Hypothesis

- **Attribution check (contemporaneous, non-forecast):** Same-session 20-year Treasury yield changes associate strongly and negatively with contemporaneous `TLT` returns ($\beta_{\Delta y_{20}} < 0$), reflecting duration mechanics.
- **Predictive null ($H_0$) vs. alternative ($H_1$):** Adding unsegregated FOMC statement term counts (`inflation`, `restrictive`, `increase`, `reduce`, `uncertainty`) reduces next-session holdout RMSE for `TLT` returns on 2024 sessions relative to a market-control baseline.

### Procedure

1. **Separate the two questions before you touch a model.** One question is descriptive: on the same day, how much of the TLT move is the Treasury yield move. The other question is a forecast: do word counts from that day's FOMC statement tell you the next session's TLT return. They are different graphs. A same-day yield change is not a forecast.

2. **Get the market series.** Add **Tiingo daily prices** for `TLT`. That source needs a free key. Add **FRED** for `DGS10`, `DGS20`, and `DGS30`. FRED needs a free key. Add **Bank of Canada Valet** for the USD/CAD rate you use when a currency conversion has to be checked. It is not a predictor in the forecast.

3. **Get the statements as text you can read.** There is no Federal Reserve downloader node. Save the 24 published FOMC statement texts, then count the words `inflation`, `restrictive`, `increase`, `reduce`, and `uncertainty` with **Structured Text Features**. Read a passage such as "0 to 1/4 percent" yourself before you accept a parsed number. The review graph is there so that check stays visible.

4. **Keep 2023 labels out of 2024.** Training is 2022–2023. Holdout is 2024. Drop any training row whose outcome is not finished before the holdout starts. Fit the attribution on the same session's yield changes. Fit the forecast using only information that existed before the next session, with the lagged return and the yield changes as the baseline and the statement counts as the extra features.

5. **Chart TLT from its bars, not from the forecast table.** The unadjusted prices have open, high, low, and close, so the chart is a candlestick. The forecast test still uses the adjusted return.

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

Keep the attribution graph and the forecast graph separate. Both use the same library nodes. There is no FOMC loader.

1. Fetch **Tiingo daily prices** (`TLT`) and **FRED** (`DGS10`, `DGS20`, `DGS30`). Save the statement texts you already have as a dataset. **Structured Text Features** counts the five words. **Document Text Extract** is the node that reads a saved statement file when the text is in a document rather than a column.
2. **Observation Join** prices, yields, and counts on `event_time`.
3. On the attribution graph, the target is the same session's TLT return and the factors are the same session's yield changes. On the forecast graph, the target is the next session's return and the statement counts are extra factors on top of the lag and the yield changes. Use **Prepare** so training `label_end` is on or before the 2024 holdout start.
4. On each graph, add **Multifactor regression with Newey-West inference**, then **Frozen linear prediction and price contributions**, then **Out-of-sample forecast edge comparison**. Wire coefficients and residuals the same way as Chapter 1.
5. Add **Python / SQL / C++ Script**, language Python, titled `Python · format predictions`, only to line the frozen predictions up with the holdout rows for **Chart / Map / Globe**.
6. For the price picture, **OHLCV Extract** the unadjusted bars and connect them to **Candlestick Display**. **Series Extract** the close into **EMA** (12 and 26) and **RSI** (14). An **Integer Variable** supplies the fast period. The inspection graph uses **Crosses Below** on those two averages. That cross is not a forecast factor. **TF-IDF Keywords** reads the statement table. **Descriptive Statistics** reads a series you want summarized.

Installing the bundled study saves the retained tables and wires these graphs. Replaying them does not call Tiingo or FRED.

### Conclusion

The predictive FOMC keyword-count hypothesis is **not supported (🔴)**. Contemporaneous 20-year yield changes explain `92.6%` of same-session `TLT` return variance in the training window (`-1.77%` modeled return per `+10 bps`), and the frozen two-rate description still has holdout $R^2$ of `+94.16%` versus a zero return. That is a same-session identity, not a forecast. Raw statement term counts do not predict the next session: both the market-control forecast and the statement-count forecast have negative $R^2$ versus predicting zero.

## 3. CFTC Wheat Positioning, Plains Weather, and WEAT Returns 🟢

### Aim

Test whether extreme speculative crowding by Managed Money accounts in CBOT Soft Red Winter (SRW) Wheat futures—combined with Kansas Plains drought anomalies—predicts subsequent 4-week returns of the Teucrium Wheat ETF (`WEAT`) out-of-sample.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding CFTC Managed-Money crowding (`managed_money_crowding_z`) does not reduce 4-week `WEAT` forecast error relative to a lagged-return baseline (`lag_weat_return`).
- **Alternative hypothesis ($H_1$):** Because non-commercial funds do not take physical delivery, crowded net-long positioning creates subsequent unwind pressure ($\beta_{\text{crowding}} < 0$), reducing out-of-sample forecast error with statistical significance under Newey-West HAC(4) Clark-West testing and purged nested Ridge cross-validation. Kansas drought is retained on the dataset and used by the companion anomaly and LightGBM nodes. It is not a regressor in the frozen factor model.

### Procedure

1. **Decide the bet.** Managed Money does not take delivery of wheat. If those accounts are crowded long, the claim is that the later unwind shows up as a lower WEAT return over the next four weeks. The plain forecast is the lagged WEAT return. Drought is kept on the table for the chart and the boosting check. It is not a regressor in the frozen factor model.

2. **Get the three series.** Add **CFTC Commitments of Traders**, disaggregated, market `WHEAT-SRW - CHICAGO BOARD OF TRADE`. No key is required. Add **Open-Meteo forecast / reanalysis** in archive mode at latitude `38.5`, longitude `-98.5`, daily `temperature_2m_max`, `precipitation_sum`, and `et0_fao_evapotranspiration`. Split that history into requests of at most 366 days. Add **Tiingo daily prices** for `WEAT`. Tiingo needs a free key.

3. **Define the crowding score before you see 2024.** Net Managed Money open interest, divided by total open interest. Subtract the mean of the previous 52 reports and divide by the sample standard deviation of those same 52 reports. The current report is not in that window. Compute this on the complete report series, and only then drop a week that fails the weather or price rule. Dropping first would change which 52 reports are in the window. The target is the next four-week WEAT log return. Because those four-week returns overlap by three weeks, the regression and the Clark-West test both use Newey-West standard errors with 4 lags.

4. **Hold out 2024–2025, then repeat the test with a purge.** The primary fit uses 465 training weeks (2015–2023) and 101 holdout weeks. The second check is a nested ridge walk-forward whose purge gap is wide enough that a four-week label cannot sit in two folds.

5. **Read the crowding series on its own chart.** It is a z-score, not an OHLC bar, so it is a line. The RSI and the boolean gate are a separate inspection of the same weeks, not a second definition of the regression.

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

1. Fetch the three sources above and save them. **Lagged Window Standardize** builds the crowding column from the Managed Money share of open interest. Set `window` to `52` and `lag` to `1`, so the window is the previous 52 reports and the current report is outside it. Run that node on the complete report series before you drop weeks. The library indicator **Rolling Z-Score** includes the current point, so it is a different number. Do not substitute it. The lagged WEAT return is the log change from the prior week's price to the decision-day price. The target is the log change from the decision-day price to the price on or before 28 calendar days later. **Log Return** does that when both prices are already on the same row spacing. A weekend as-of lookup is not a fixed row lag. **Observation Join** lines the weeks up on `event_time`. The installed regression reads the saved `managed_money_crowding_z` column, including the first 52 retained weeks. Those weeks were scored from reports that are not in the saved table, so **Lagged Window Standardize** on the saved table is empty there and matches the saved score after that. The inspection graph runs that node on the retained `managed_money_net_oi` column with window 52 and lag 1.
2. **Prepare** the training window through 2023 and the holdout from 2024, with training labels closed before the holdout.
3. **Multifactor regression with Newey-West inference**, HAC lags `4`. Baseline factor `lag_weat_return`. Augmented factors `lag_weat_return` and `managed_money_crowding_z`. Target `next_4w_weat_return`. Then **Frozen linear prediction and price contributions** and **Out-of-sample forecast edge comparison** with the same 4 lags.
4. The nested check is a separate graph whose model is **Nested purged ridge research protocol**. The purge gap has to cover the four-week label. Do not add the drought column to this regression.
5. **Python / SQL / C++ Script**, language Python, titled `Python · format predictions`, only formats the frozen forecasts for **Chart / Map / Globe**.
6. On the inspection graph, **Series Extract** the WEAT close and the crowding column. **RSI** uses period `14`. A **Float Variable** set to `45` wires into **Compare** (`less than`). **AND** combines that with crowding below `-0.5`. **If / Else** routes the two branches. **Anomaly Detection** and **LightGBM Regressor** are the companion fits. **Interactive Plot Display** draws the crowding z-score as a line. Do not use **Candlestick Display** for that series.

Installing the bundled study saves the retained weeks and wires these graphs. It does not call CFTC, Open-Meteo, or Tiingo again.

### Conclusion

The hypothesis is **supported out-of-sample (🟢)**. Speculative Managed Money crowding has the prespecified negative sign (`t = -3.211, p = 0.00132`), cuts frozen 2024–2025 holdout RMSE by `7.10%` relative to the lag, and has standalone skill on this sample: holdout $R^2$ is `+16.20%` versus a zero forecast and `+11.01%` versus the holdout's own mean. Directional accuracy is `65.35%` and Pearson correlation is `+0.3345`. RMSE remains `0.0529` in decimal 4-week return, so the model is a moderate statistical predictor, not a precise one. Adding the retained drought series to this regression leaves the crowding coefficient unchanged and the drought term itself is indistinguishable from zero (`p = 0.97`).

## 4. Financial News Polarity and Long-Duration Treasury Returns 🟢

### Aim

Evaluate whether separating macroeconomic business-news headlines into explicit directional positive versus negative lexicons (`news_polarity_28d`) improves 2-week `TLT` return forecasts beyond lagged returns and 20-year Treasury yield changes—and test whether removing directional segregation (an unsegregated keyword-count ablation) destroys the edge.

### Hypothesis

- **Null hypothesis ($H_0$):** Directional news polarity (`news_polarity_28d`) adds no out-of-sample forecasting accuracy for `next_2w_tlt_return` beyond lagged `TLT` return and `DGS20` yield change.
- **Alternative hypothesis ($H_1$):** Segregated directional news polarity improves 2-week `TLT` holdout forecasts (`Clark-West HAC(2) p < 0.05`), whereas an unsegregated volume/keyword-count control on the exact same articles and dates fails (`OOS R² ≤ 0`).

### Procedure

1. **Decide what "polarity" is allowed to mean.** You want a two-week TLT forecast. The plain forecast uses the lagged TLT return and the change in the 20-year yield. The claim is that the tone of recent business articles improves that forecast. The check on that claim is a second model that sees the same articles but only how many lexicon words appeared, not whether they were positive or negative. If the count model works and the tone model does not, you do not have a polarity result.

2. **Get the articles and the two market series.** Add **The Guardian article text**. It needs a free key. Search the business section from 2015-01-01 through 2025-12-31 with `recession OR crisis OR inflation OR federal reserve OR markets OR economy`, up to 400 articles a year. That is not the whole archive. Add **FRED** series `DGS20` and **Tiingo daily prices** for `TLT`. Both need free keys.

3. **Score the trailing 28 days, then anchor on Friday.** Count positive lexicon hits and negative lexicon hits. Polarity is `(positive − negative) / (positive + negative + 1)`. The control is `(positive + negative) / (articles + 1)` on the same articles and the same dates. The first week with a full trailing window is 2015-08-21. The target is the TLT log return over the next two weeks.

4. **Fit 2015–2023 and leave 2024–2025 untouched.** That is 435 training windows and 96 holdout windows. The returns overlap, so use Newey-West standard errors with 2 lags in both the fit and the Clark-West comparison. Run the polarity model and the count model as two graphs that share the same baseline.

5. **Look at the polarity series as a bar chart.** It is not an OHLC bar. The EMA cross on TLT and the keyword list are inspections, not extra regressors.

### Results

| Specification (`435 train / 96 holdout`) | Baseline RMSE | Augmented RMSE | $R^2$ vs baseline | $R^2$ vs zero | Pearson IC | Clark-West HAC(2) $p$ | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Segregated polarity (`news_polarity_28d`)** | `0.024261` | **`0.023761`** (`-2.06%`) | **`+4.08%`** | **`+4.63%`** | **`+0.2416`** | **`0.04425`** | Relative edge only |
| Unsegregated count control (ablation) | `0.024261` | `0.024354` (`+0.39%`) | `-0.77%` | `-0.19%` | `+0.029` | `0.87175` | Worse than predicting zero |

The shared lag-and-yield baseline has holdout $R^2$ of `+0.57%` versus a zero forecast. Skill versus this holdout's own mean is the same at two decimals, because the mean two-week return is about zero. That mean is a diagnostic constant, not a forecast known in advance. Training `news_polarity_28d` coefficient: $\beta = +0.00974$ (HAC(2) $t = +2.175, \; p = 0.02962$). Holdout directional accuracy moves from `56.25%` to `59.38%` for polarity and to `57.29%` for the unsegregated control.

![Holdout cumulative error gain for segregated polarity and the unsegregated control](images/study-news-polarity-results.png)

### Implementation

1. Fetch **The Guardian article text**, **FRED** `DGS20`, and **Tiingo daily prices** `TLT`. **Structured Text Features**, with the positive terms and the negative terms filled in, writes `positive_hits`, `negative_hits`, and `net_polarity` on each article. `net_polarity` is `(positive − negative) / (positive + negative + 1)` for that article alone. The weekly feature is not the average of those article ratios. **Calendar Sum** adds `positive_hits` over 28 calendar days including the anchor day, and does the same for `negative_hits` and for the article count. A day with no article adds nothing, which is the same as adding zero. **Column Math** then builds `(positive sum − negative sum) / (positive sum + negative sum + 1)` and `(positive sum + negative sum) / (article sum + 1)`. Do not use **Rolling Feature** for this window. Its default lag skips the current row, and a missing day is a missing row rather than a zero.
2. Keep the Friday rows, set the two-week forward return, and **Observation Join** on `event_time`. The review graph's article table is the 200 holdout articles, not all 4,400. A 28-day sum on those 200 articles is not the feature in the regression.
3. Two regression graphs share the baseline factors `lag_tlt_return` and `change_20y_pp`. One adds `news_polarity_28d`. The other adds `unsegregated_term_rate_28d` instead. Target `next_2w_tlt_return`. **Prepare** the 2015–2023 train and the 2024–2025 holdout. **Multifactor regression with Newey-West inference**, HAC lags `2`, then **Frozen linear prediction and price contributions**, then **Out-of-sample forecast edge comparison** with the same 2 lags.
4. **Python / SQL / C++ Script**, language Python, titled `Python · format predictions`, only attaches those frozen forecasts to the holdout rows for **Chart / Map / Globe**.
5. **Series Extract** the TLT close into **EMA** at 9 and 21, then **Crosses Above**. **Series Extract** `news_polarity_28d`. A **Float Variable** set to `0.10` wires into **Threshold Trigger**. **TF-IDF Keywords** reads the article table. **Interactive Plot Display** draws the polarity series as bars. Do not use **Candlestick Display** for that series.

Installing the bundled study saves the retained weeks and wires the polarity graph, the count-control graph, and the review graph. The inspection graph rebuilds both ratios with **Column Math** from the saved 28-day hit sums. Those sums already include the trailing window, so **Calendar Sum** is not applied again on this weekly table. Replaying the graphs does not call the Guardian, FRED, or Tiingo.

### Conclusion

The relative comparison is **supported (🟢)**: segregated polarity beats the lag-and-yield baseline (`RMSE -2.06%`, $R^2$ versus that baseline `+4.08%`, Clark-West `p = 0.04425`, Pearson IC `+0.2416`), and the unsegregated control on the same articles does not. Polarity is still a weak predictor of the return itself. Its holdout $R^2$ versus a zero forecast is only `+4.63%`, directional accuracy is `59.38%`, and the unsegregated control is worse than predicting zero. Beating the other specification does not make the polarity model a useful standalone forecast of two-week TLT returns.

## 5. Short-Term Moving Average, RSI, and MACD Stock Signals 🔴

### Aim

Rigorously test whether popular retail technical-analysis rules—short-term `EMA(9)/EMA(21)` crossovers, `RSI(14)` 30/70 overbought/oversold zones, and `MACD(12,26,9)` sign flips—generate statistically significant stock-selection skill on real US equities using pure OHLCV price data.

### Hypothesis

- **Null hypothesis ($H_0$):** Adding binary retail indicator rules (`ema9_21_cross`, `rsi14_30_70`, `macd_sign`) does not improve out-of-sample prediction of market-neutral 60-day stock returns (`next_60d_rel_return`) relative to a lagged relative-return baseline.
- **Alternative hypothesis ($H_1$):** Retail crossover and oscillator signals positively predict subsequent cross-sectional stock outperformance on the 2020–2025 holdout (`Clark-West p < 0.05`, `OOS R² > 0`).

### Procedure

1. **Write down the question first.** You are asking whether three retail rules pick stocks that beat the other names over the next 60 trading days. The rules are a short moving-average cross, an RSI extreme, and the sign of MACD. The plain forecast is each stock's own lagged relative return. No fundamentals, no macro series, and no news.

2. **Get the daily bars. There is no Dow 30 node.** Add the library source **Yahoo Finance (unofficial personal research)** once for each symbol. One fetch is one symbol, daily bars, start inclusive and end exclusive, and at most ten years. To cover 2011-01-03 through 2025-12-31, fetch `2011-01-03` to `2020-01-03` and `2020-01-03` to `2026-01-01`, then append the rows. Use the adjusted close for the return. Keep open, high, low, close, and volume for the candlestick. No key is required. The endpoint is unofficial. The thirty symbols in the retained file are `AAPL`, `MSFT`, `JPM`, `XOM`, `JNJ`, `WMT`, `PG`, `KO`, `CVX`, `CAT`, `HD`, `UNH`, `BAC`, `DIS`, `INTC`, `CSCO`, `VZ`, `PFE`, `MRK`, `IBM`, `NVDA`, `GS`, `AMGN`, `HON`, `MMM`, `BA`, `NKE`, `CRM`, `AXP`, and `TRV`. That list is fixed for the whole sample. It is not the Dow's historical membership, and it is not a claim that these thirty names are today's index. `AMZN` and `V` are not in it.

3. **Decide the outcome on each rebalance date before you look at the indicators.** Every 20 trading days from 2012 on, each stock's next 60 trading days of log return, minus the equal-weight average of those returns on that same date. That removes the move shared by the list. It is not a fitted beta. The lag is the previous 60 trading days, demeaned the same way.

4. **Turn each rule into a number, and stop there.** `+1` when the 9-day average is above the 21-day average, otherwise `-1`. `+1` when 14-day RSI is below 30, `-1` when it is above 70, otherwise `0`. `+1` when the MACD histogram (12, 26, 9) is positive, otherwise `-1`. Drop a stock-day that does not have all three numbers.

5. **Fit 2012–2019 and leave 2020–2025 alone.** That is 2,940 training rows and 2,160 holdout rows. The baseline model gets only the lagged relative return. The other model adds the three rule columns. Overlapping 60-day returns need Newey-West standard errors with 3 lags, in the fit and in the Clark-West comparison. Then repeat with a purged nested ridge walk-forward whose gap is 90 rows, so a label cannot leak into the next fold. The reported long-short Sharpe is a portfolio built from the scores, not the regression itself.

6. **Use one symbol when you want to see the bars.** AAPL's daily bars from 2018 are enough to draw the candlestick and to watch the 9-day average, the 21-day average, RSI, and MACD. That chart is not the 30-name regression.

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

The first node on the regression graph is an ordinary **Saved Dataset**. It is the finished table: one row per stock per rebalance date, with `lag_rel_return`, `next_60d_rel_return`, `ema9_21_cross`, `rsi14_30_70`, and `macd_sign`. You build that table from the Yahoo fetches. Nothing in the library is called a Dow 30 loader.

1. For each symbol, add **Yahoo Finance (unofficial personal research)** with the two date windows in the procedure. Save the bars. **Stack Tables** appends the second date window under the first, then appends the thirty symbols into one table with a `symbol` column and a `session_date` column. **Join Tables** matches rows that share a key. It does not append a second fetch.
2. **Grouped Indicator** runs one library indicator inside each symbol, in `session_date` order. Set `group_column` to `symbol` and `value_column` to the adjusted close. Use one node for EMA period `9`, one for EMA period `21`, one for RSI period `14`, and one for MACD with `fast` `12`, `slow` `26`, `signal` `9`, and `output_key` `histogram`. **Series Extract**, **EMA**, **RSI**, and **MACD** are the same calculations on the single-name chart. An **Integer Variable** can drive that chart's period port. Those chart nodes do not loop over a stacked table.
3. **Threshold Code** writes the rule columns. Rule `above` compares the 9-day average in `column` with the 21-day average in `other_column` and writes `+1` or `-1`. Rule `bands` on RSI, low `30` and high `70`, writes `+1`, `0`, or `-1`. Rule `sign` on the MACD histogram writes `+1` when it is positive and `-1` otherwise, including when it is zero. **Compare** returns a boolean for the chart. It does not write these codes. **Log Return** with `periods` `60` is the prior 60-session log change. **Log Return** with `periods` `60` and `lag` `-60` is the forward 60-session log change, and that column is the target, not a feature. **Group Demean** subtracts the same-day mean of the names still in the table. Do not use **Normalize & Scale**. That z-score uses the whole column, including later dates.
4. **Sample Dates** keeps every 20th shared session. Set `time_column` to `session_date`, `step` to `20`, `offset` to `260`, and `horizon` to `60`. The offset and the horizon are positions in the sorted dates of this table. Use the sessions that every symbol has, or the index will not be the shared calendar. Then drop a date before 2012-01-01 and a date with fewer than 20 symbols that have all three rules. Set `label_end` to the session 60 trading days ahead. Group Demean after that filter. Demeaning a different set of names changes the relative return.
5. **Prepare** training through 2019-12-31 with `label_end` on or before the holdout start, and holdout from 2020-01-01. Two **Multifactor regression with Newey-West inference** nodes, HAC lags `3`. Baseline feature `lag_rel_return`. Augmented features `lag_rel_return`, `ema9_21_cross`, `rsi14_30_70`, and `macd_sign`. Target `next_60d_rel_return`. Then **Frozen linear prediction and price contributions** and **Out-of-sample forecast edge comparison** with the same 3 lags.
6. The walk-forward graph is **Nested purged ridge research protocol** on the same columns, with a purge gap of 90 rows.
7. **Python / SQL / C++ Script**, language Python, titled `Python · format predictions`, only copies the frozen predictions onto the holdout rows for **Chart / Map / Globe**.
8. The AAPL chart is a second graph. Its **Saved Dataset** is AAPL daily bars from 2018, which are the AAPL rows of the same Yahoo file, not a separate vendor. **OHLCV Extract** feeds **Candlestick Display**. **Series Extract** on `close` feeds **EMA**, **RSI**, and **MACD**. The MACD node passes `fast` 12, `slow` 26, and `signal` 9, and the series it draws is the histogram. That sample starts in 2018, so this histogram is not the 2011-seeded `macd_sign` column. **Crosses Above** and **AND** with RSI below 30 are the inspection rule. **Interactive Plot Display** draws RSI.

Installing the bundled study saves this finished table and wires the regression, the purged ridge graph, and the AAPL chart. The regression does not recompute the indicators. If you change a rule, build a new table and a new graph. Do not refit this one and call it the same study.

### Conclusion

The hypothesis is **not supported (🔴)**. The prespecified retail rules do not beat the lagged-return baseline on the frozen holdout, the purged nested CV, or the reported split years (`2018`, `2020`, `2022`). They are also not useful on their own: holdout $R^2$ versus a zero forecast is `-0.074%`, and directional accuracy stays under `50%`. Training coefficients in the reported band do not reject a zero effect at 5%.

## 6. Multi-Indicator Technical Stock Selection 🟢

### Aim

Test whether a continuous, volatility-aware, cross-sectionally standardized ensemble of six pure OHLCV technical indicators—computed on the exact same 30 Dow-30 US stocks and 2012–2025 period as Chapter 5—delivers a statistically verified out-of-sample stock-selection edge without any fundamental, macro, or news data.

### Hypothesis

- **Null hypothesis ($H_0$):** The 6-indicator pure-OHLCV technical ensemble adds no out-of-sample accuracy for `next_60d_rel_return` relative to the lagged relative-return baseline.
- **Alternative hypothesis ($H_1$):** Combining continuous trend, anchoring, volatility-scaled momentum, path-continuity, and volatility-dispersion indicators—cross-sectionally z-scored on day $t$—reduces out-of-sample forecast error (`Clark-West p < 0.05`), survives strictly non-overlapping quarterly testing, improves purged nested Ridge CV MSE, and holds across independent split years (`2018`, `2020`, `2022`).

### Procedure

1. **Keep Chapter 5's question and change only the signals.** Same thirty symbols, same Yahoo daily bars, same next-60-trading-day return minus that day's equal-weight average, same lagged relative return as the plain forecast. If you change the outcome or the names, you are no longer comparing the two studies.

2. **Choose the six measurements before you see 2020.** You want the level of the trend, how close the price is to a long high, whether that trend was smooth, and how wide the recent range is. Commit to these six, and no others:
   - Close divided by the 252-day Donchian upper band.
   - Log return from 252 sessions ago to 21 sessions ago, divided by 14-day normalized true range. The most recent month is left out on purpose.
   - Frog-in-the-pan: the sign of that 12-minus-1 return, times the share of up days minus the share of down days over that same span. There is no frog-in-the-pan indicator. This is a formula on the close.
   - `(EMA 50 − EMA 200) / EMA 200`, kept as a size, not turned into +1 or −1.
   - Bollinger bandwidth, 20 days, 2 standard deviations.
   - Normalized ATR, 14 days.

3. **Put each measurement on that day's scale only.** On each rebalance date, subtract the mean of the names present that day and divide by their sample standard deviation. Use only that day's values. A later day must not enter the mean or the deviation.

4. **Run four checks that can fail separately.** The main split is still 2012–2019 against 2020–2025, every 20 trading days, with Newey-West lags of 3. The second graph samples every 60 trading days so the 60-day returns do not overlap. The third is the purged nested ridge walk-forward, alphas `50`, `250`, `1000`, `3000`, and `10000`, purge gap 90 rows. The fourth refits the same comparison at split years 2018, 2020, and 2022. A pass on one of these is not a pass on the others.

5. **Look at AAPL when you want the bars.** The candlestick, the two averages, bandwidth, normalized ATR, the 252-day channel, and a 126-day rate of change are how you see the calculations on one name. The regression is the thirty-name table, not that chart.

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

Start from the same Yahoo fetches and the same thirty symbols as Chapter 5. The first node of the regression is again a **Saved Dataset** of the finished table, not a Dow 30 loader. The columns the model reads are `lag_rel_return`, `next_60d_rel_return`, and the six same-day z-scores `high52w_ratio_cs`, `mom_12_1_vol_cs`, `fip_12_cs`, `ema50_200_spread_cs`, `bb_bw_cs`, and `natr14_cs`.

1. **Grouped Indicator** on the stacked table, one node for each library indicator, with `group_column` `symbol` and `time_column` `session_date`. **Donchian Channels** period `252` and `output_key` `upper`. **EMA** period `50` and period `200`. **Bollinger Bandwidth** period `20` and `std_mult` `2`. **Normalized ATR** period `14`. That one reads open, high, low, close, and volume. On the single-name chart the same indicators are **Donchian Channels**, **EMA**, **Bollinger Bandwidth**, and **Normalized ATR**, fed by **OHLCV Extract** or **Series Extract**. An **Integer Variable** can feed the 50-day period there. Those chart nodes do not loop over the stacked table.
2. **Column Math** divides close by the Donchian upper band, and computes `(EMA 50 − EMA 200) / EMA 200`. The 12-minus-1 return is the log close 21 sessions ago minus the log close 252 sessions ago. **Log Return** with `periods` `231` and `lag` `21`, grouped by symbol, is that change: 231 sessions is the gap from 252 back to 21, and the lag of 21 leaves the most recent month out. **Column Math** divides it by the same day's normalized ATR. The frog-in-the-pan score is not an indicator node. Add **Python / SQL / C++ Script**, language Python, titled as a Python script, and compute the sign of that return times `(up days − down days) / (up days + down days)` from 251 sessions ago through 21 sessions ago. Do not name that node after this study.
3. On each `session_date`, **Group Standardize** the six raw measurements. Set the group column to `session_date`, the columns to those six fields, and the suffix to `_z` or rename to the `_cs` names above. The node uses only the rows in that date. Do not use **Normalize & Scale**, which uses the whole column. **Group Demean** the 60-day forward log return and the lagged 60-day log return after **Sample Dates**, the same filter as Chapter 5. Demean only the names that remain on that date.
4. Sample every 20 trading days for the main graph and every 60 for the non-overlapping graph. **Prepare**, **Multifactor regression with Newey-West inference** with HAC lags `3`, **Frozen linear prediction and price contributions**, and **Out-of-sample forecast edge comparison** are the same wiring as Chapter 5. The baseline feature is only `lag_rel_return`. The other model adds the six `_cs` columns.
5. The walk-forward graph is **Nested purged ridge research protocol** with the alphas and the 90-row purge from the procedure. The 2018, 2020, and 2022 checks are the same regression with those dates as the holdout start.
6. **Python / SQL / C++ Script**, language Python, titled `Python · format predictions`, only formats the frozen forecasts for the charts.
7. The AAPL graph's **Saved Dataset** is that symbol's daily bars. **Candlestick Display** takes **OHLCV Extract**. **Interactive Table Display** takes the finished thirty-name table. **Compare** asks whether EMA 50 is above EMA 200. **Descriptive Statistics** reads normalized ATR. **Rate of Change** at 126 days is on this chart so you can see a medium horizon; the regression's momentum column is the 252-to-21 return, not this 126-day rate. The chart Donchian series is the upper band. Bollinger bandwidth on that chart passes `std_mult` 2. The sample starts in 2018, so those lines are not the 2011-seeded regression columns.

Installing the bundled study saves the finished tables and wires the main regression, the quarterly regression, the purged ridge graph, and the AAPL chart. Those regressions do not recompute the six scores. A new score is a new table.

### Conclusion

The relative hypothesis is **supported (🟢)**. On the same 30 stocks where the binary retail rules fail, the six-indicator model beats the lagged relative return (`relative OOS R² = +0.872%`, Clark-West `p = 0.00151`). Its standalone skill is small: holdout $R^2$ versus a zero forecast is `+0.876%`, directional accuracy is `52.2%`, and Pearson IC is `+0.095`. The quarterly check is the same kind of result (`relative OOS R² = +1.341%`, $R^2$ versus zero `+0.926%`, Clark-West HAC(3) `p = 0.0117`). Those figures say the scores rank names slightly. They do not say each stock's 60-day relative return is accurately predicted. The reported long-short Sharpe and top-6 results are portfolio constructions on the scores.
