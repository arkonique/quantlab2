# QuantLab2 case studies

Each chapter in this notebook documents one bundled real-data empirical study shipped inside QuantLab2. Installing or replaying a study reads the retained files and does not call a provider, so that run does not ask for a key. Collecting or refreshing the original series is separate. Guardian, FRED, and Tiingo required a free registered key. IMF PortWatch, Open-Meteo, Bank of Canada, CFTC public files, Federal Reserve statement pages, and the unofficial Yahoo chart used for the retained stock bars did not. A retained file is not permission to redistribute Guardian or Tiingo content.

The procedure is the methods section for that study: the estimand, the sample, the construction and timing of each measure, and the estimator, covariance, and holdout rule that produced the published numbers. The implementation is that design on the canvas. Every node named there is a general library node. A Python step is a **Python / SQL / C++ Script** node with the language set to Python.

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

The estimand is the one-week-ahead log change in the Brent spot price. The baseline specification projects that change on the log change over the preceding week. The augmented specification adds two physical measures dated in the feature week: the decline in Panama Canal transit calls, and precipitation at one ERA5 cell near Gatun Lake. The shipping coefficient is restricted, before any holdout week is scored, to be positive when traffic falls. Coefficients are estimated on 2023 and then held fixed. The 2024 weeks score those frozen forecasts.

Transit calls are IMF PortWatch chokepoint activity for `chokepoint2`, metric `n_total`. Precipitation is ERA5 daily `precipitation_sum` from the Open-Meteo archive at latitude `9.12` and longitude `-79.72`. The spot series is FRED `DCOILBRENTEU`, from 19 December 2022 through 29 December 2024, so that the first lag and the last lead are inside the raw window. PortWatch and the archive each return at most 366 days, so 2023 and 2024 are requested separately and the returned rows are stacked. A missing day stays missing. FRED requires a free key. The other two sources do not.

The sampling frequency is the Monday-to-Sunday UTC week. A week is eligible when all seven transit observations and all seven precipitation observations are present, the transit sum is positive, and the week contains at least three strictly positive Brent prints. The Brent level for the week is the last of those prints. Let $T_w$ be the transit sum and $P_w$ the week's Brent level. The constructed series are $\text{shipping shock}_w = -\ln(T_w/T_{w-1})$, $\text{rainfall}_w = (\text{precipitation sum}_w)/100$, and $\text{brent return}_w = \ln(P_w/P_{w-1})$. The dependent variable is $\ln(P_{w+1}/P_w)$. The feature week ends before the outcome week opens: `event_time` is the Monday that starts the outcome week, and `label_end` is the following Monday. The dependent variable is withheld from the regressor list.

The training sample is the 51 eligible weeks with `event_time` on or before the end of 2023 and `label_end` on or before the 2024 holdout start. The holdout is the 52 eligible weeks with `event_time` on or after 1 January 2024. Both specifications include an intercept and are estimated by least squares on the training weeks only. Weekly spot changes can be serially correlated, so the coefficient covariance uses Newey-West HAC with 4 lags and the small-sample adjustment. The baseline regressor is `brent_return`. The augmented regressors are `brent_return`, `shipping_shock`, and `rainfall_100mm`. The published verdict is the comparison of frozen 2024 root-mean-square errors, together with the sign of the shipping coefficient. The Clark-West rule in the legend, applied to the same frozen forecasts, uses the same 4 lags.

The spot path is reported separately from that test. The series is one price, so the figure is the level with a 6-week average, a 16-week average, the cross of those averages, and a 14-week RSI. A gradient-boosting regression on a chronological split with test size 0.3 and shuffle off is a companion fit. The hypothesis is the frozen least-squares comparison.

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

Build the regression from library nodes.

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

Two regressions share the session panel and are estimated separately. The attribution regression projects the same-session TLT total return on Treasury yield changes realized in that session, and describes duration. The forecast regression projects the next session's TLT total return on variables dated on or before the decision session. A yield change enters the forecast as a control known at the decision close, for a return that has not yet been realized.

The return is the simple adjusted total return, $R_t = P_t/P_{t-1} - 1$, with $P$ the Tiingo adjusted close. The attribution target is $R_t$. The forecast target is $R_{t+1}$. The lagged forecast control is $R_{t-1}$. Yields are FRED `DGS10`, `DGS20`, and `DGS30`, in percent. The 20-year change is the decision session's yield minus the previous session's yield, in percentage points. The curve change is the change in the 30-year minus 10-year spread. A session is dropped when any of the three yields is missing on the decision day or the previous session. The panel is eligible sessions from 1 January 2022 through 31 December 2024. Tiingo and FRED require free keys.

The text sample is the 24 published FOMC statements, eight in each of 2022, 2023, and 2024. Literal counts are taken for inflation, restrictive, increase, reduce, and uncertainty. A printed phrase such as "0 to 1/4 percent" is checked in the statement before a parsed number is accepted. The attribution baseline regressor is `change_20y_pp`. The augmented attribution adds `change_curve_pp`. The forecast baseline regressors are `change_20y_pp`, `change_curve_pp`, and `lag_tlt_return`. The augmented forecast adds `statement_flag`, `inflation_count`, `restrictive_count`, and `uncertainty_count`. `increase_count` and `reduce_count` remain on the statement record. The Bank of Canada Valet USD/CAD series enters the same-session Canadian-dollar decomposition check.

Training is the 494 sessions in 2022–2023 whose `label_end` falls on or before the 2024 holdout start. The holdout is the 247 sessions from 2024. Both fits include an intercept. The published coefficient covariance is the small-sample ordinary least-squares covariance: the factor model is called with zero HAC lags. Training coefficients are frozen before the 2024 sessions are scored. The attribution fit is reported beside the forecast. The forecast verdict is whether the augmented frozen forecast has a lower 2024 root-mean-square error than the market-control forecast.

Unadjusted TLT open, high, low, and close are plotted as a candlestick, with 12-session and 26-session averages and a 14-session RSI. The forecast uses the adjusted total return. The cross of the two averages is a chart mark.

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

Keep the attribution graph and the forecast graph separate. Both use the same library nodes.

1. Fetch **Tiingo daily prices** (`TLT`) and **FRED** (`DGS10`, `DGS20`, `DGS30`). Save the statement texts you already have as a dataset. **Structured Text Features** counts the five words. **Document Text Extract** is the node that reads a saved statement file when the text is in a document rather than a column.
2. **Observation Join** prices, yields, and counts on `event_time`.
3. On the attribution graph, the target is `tlt_total_return`. The baseline factor is `change_20y_pp`. The augmented factors are `change_20y_pp` and `change_curve_pp`. On the forecast graph, the target is `next_tlt_total_return`. The baseline factors are `change_20y_pp`, `change_curve_pp`, and `lag_tlt_return`. The augmented factors add `statement_flag`, `inflation_count`, `restrictive_count`, and `uncertainty_count`. Use **Prepare** so training `label_end` is on or before the 2024 holdout start.
4. On each graph, add **Multifactor regression with Newey-West inference** with HAC lags `0`, then **Frozen linear prediction and price contributions**, then **Out-of-sample forecast edge comparison**. The published coefficient covariance is the small-sample covariance from those zero lags. Wire the coefficient and residual ports the same way as Chapter 1.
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

The dependent variable is the log return of WEAT from the decision price to the price observed on or before 28 calendar days after the decision. Each price is the latest strictly positive adjusted close on or before the as-of date, searching back at most three calendar days. The horizon is that as-of lookup. The baseline regressor is the log change from the price on or before seven calendar days earlier to the decision price. The augmented regressor is Managed Money crowding, with a prespecified negative sign. The Kansas drought anomaly is constructed and stored, and the companion anomaly and gradient-boosting checks use it. The frozen factor model contains `lag_weat_return` and `managed_money_crowding_z`.

Positioning is the CFTC disaggregated Commitments of Traders file for the market `WHEAT-SRW - CHICAGO BOARD OF TRADE`, from 1 December 2013 through 31 December 2025. No key is required. Duplicate report dates keep the row with the larger open interest. Managed Money net exposure is $(\text{long} - \text{short}) / \text{open interest}$. Weather is the Open-Meteo archive at latitude `38.5` and longitude `-98.5`, daily `temperature_2m_max`, `precipitation_sum`, and `et0_fao_evapotranspiration`, requested in blocks of at most 366 days. WEAT prices are Tiingo daily adjusted closes and require a free key.

The crowding score is computed on the full report series, before a weather or price filter removes a week. At report $i$ the window is the preceding 52 values of the Managed Money share, reports $i-52$ through $i-1$. The current report is excluded. The score is the current share minus the mean of that window, divided by the sample standard deviation with divisor $n-1$. A report whose window standard deviation is at most $10^{-12}$ is dropped. The decision date is the Friday on or after the report date, three calendar days after a Tuesday report. Drought is the 28-day sum of evapotranspiration minus precipitation, divided by 100, minus the mean of the same calculation one to four years earlier. That sum requires at least 25 observed days. A week that fails the drought rule or the price rule is removed after the score has been attached to the unfiltered report index. Scoring the retained rows instead would place a different 52 reports in the early windows.

Four-week labels sampled every week overlap by three weeks. Least squares includes an intercept. The coefficient covariance and the Clark-West comparison both use Newey-West HAC with 4 lags and the small-sample adjustment. The primary sample has 465 training weeks, 2015–2023, and 101 holdout weeks, 2024–2025. A training label is closed before the holdout start. Training coefficients are frozen. The second design is nested ridge walk-forward with a purge gap of 4 weekly rows, so a four-week label does not fall in two adjacent folds.

The crowding series is a standardized exposure, so the inspection figure is a line, with a 14-period RSI and a gate at crowding below $-0.5$ and RSI below 45. Those marks leave the regressor unchanged.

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

The dependent variable is the log return of TLT from the Friday decision price to the price on or before 14 calendar days later. The baseline regressors are the log return against the price on or before seven calendar days earlier, and the change in the FRED 20-year yield over that same seven-day gap, in percentage points. Each price and yield is the latest observation on or before the anchor, searching back at most three calendar days. The treatment is directional polarity of Guardian business articles over the trailing 28 calendar days, including the anchor day. The placebo is the lexicon hit rate on the same articles, the same days, and the same word lists.

Articles are drawn from the Guardian business section from 1 January 2015 through 31 December 2025, with the query `recession OR crisis OR inflation OR federal reserve OR markets OR economy`, and at most 400 relevance-ranked articles in each calendar year. The draw is a bounded search sample and requires a free key. `DGS20` and Tiingo TLT require free keys. Decision dates run every seventh day from Friday 21 August 2015, the first anchor with a full trailing window, through 1 November 2025.

Positive hits $P$, negative hits $N$, and the article count $A$ are summed over those 28 days. A day with no article contributes zero. The two text measures are $\text{polarity} = (P - N)/(P + N + 1)$ and $\text{unsegregated} = (P + N)/(A + 1)$. The ratio is taken after the sums. An article-level ratio is a different statistic and is not averaged into the weekly feature. The review table contains 200 holdout articles. A trailing sum computed on those 200 articles is a different object from the feature, which is built from the full retrieved sample.

The training sample is 435 Friday windows in 2015–2023. The holdout is 96 windows in 2024–2025. A training label is closed before the holdout. Both specifications include an intercept. Overlapping two-week returns are reflected in Newey-West HAC with 2 lags, in the coefficient covariance and in the Clark-West comparison. The shared baseline regressors are `lag_tlt_return` and `change_20y_pp`. One augmented model adds `news_polarity_28d`. The other adds `unsegregated_term_rate_28d` in its place. The dependent variable is `next_2w_tlt_return`. Coefficients are frozen before the holdout is scored. `edge_supported` requires a lower augmented mean squared error, a positive Pearson correlation with the outcome, and a one-sided Clark-West $p$-value at or below 0.05.

Polarity is a weekly scalar, so the series is drawn as bars. The 9-session and 21-session averages of the TLT close, their cross, and the keyword list are inspections.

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

The question is whether three binary functions of the adjusted close have cross-sectional selection skill at a 60-trading-day horizon. The information set is price and volume. The universe is fixed for the whole sample: `AAPL`, `MSFT`, `JPM`, `XOM`, `JNJ`, `WMT`, `PG`, `KO`, `CVX`, `CAT`, `HD`, `UNH`, `BAC`, `DIS`, `INTC`, `CSCO`, `VZ`, `PFE`, `MRK`, `IBM`, `NVDA`, `GS`, `AMGN`, `HON`, `MMM`, `BA`, `NKE`, `CRM`, `AXP`, and `TRV`. Membership does not follow historical index reconstitution. `AMZN` and `V` are outside the file.

The bars are split- and dividend-adjusted daily open, high, low, close, and volume from the unofficial Yahoo chart endpoint, retrieved 9 December 2026. One request returns one symbol. The start date is inclusive, the end date is exclusive, and a request covers at most ten years. The window from 3 January 2011 through 31 December 2025 is two requests per symbol, `2011-01-03` to `2020-01-03` and `2020-01-03` to `2026-01-01`, stacked on `session_date`. No key is required. Log returns use the adjusted close.

The calendar is the intersection of sessions on which every name has a bar. Rebalance dates are index 260 of that sorted calendar and every 20 trading days thereafter, provided the session 60 trading days ahead is still in the calendar. Dates before 1 January 2012 are dropped. A date is dropped when fewer than 20 names have all three signals finite. On a remaining date $t$, the dependent variable for name $i$ is the forward 60-trading-day log return minus the equal-weight mean of those forward returns across the names still present on $t$. The subtraction imposes a unit common factor. The baseline regressor is the same demeaning of the trailing 60-trading-day log return. Both relative returns are rounded to eight decimal places. The mean uses only names that remain after the signal filter.

The signals are state codes of the adjusted close, with the indicators seeded on the 2011 bars. The moving-average code is $+1$ when the 9-day exponential average is above the 21-day average and $-1$ otherwise. The RSI code is $+1$ when 14-day RSI is below 30, $-1$ when it is above 70, and $0$ otherwise. The MACD code is $+1$ when the histogram of MACD(12, 26, 9) is strictly positive and $-1$ otherwise, including when the histogram is zero. A name-day with a missing code is removed before the cross-sectional mean is computed.

The training sample is 2,940 name-dates with rebalance dates from 2012 through 2019 and labels closed before 2020. The holdout is 2,160 name-dates from 2020 through 2025. The baseline specification contains `lag_rel_return`. The augmented specification adds `ema9_21_cross`, `rsi14_30_70`, and `macd_sign`. Both include an intercept. Published training $p$-values use the small-sample ordinary least-squares covariance, which is this factor model called with zero HAC lags. The point estimates do not depend on that lag count. The Clark-West comparison of the frozen forecasts uses Newey-West HAC with 3 lags, matching the overlap in the 60-day labels. The second design is nested ridge with outer training size 2,400, outer test size 600, three inner splits, a purge gap of 90 rows, and penalty values 50, 250, 1000, 3000, and 10000. The reported long-short Sharpe is a portfolio formed from the scores. The regression criterion is the frozen forecast comparison.

The candlestick, the 9-day and 21-day averages, RSI, and the MACD histogram are shown on AAPL daily bars from 2018 onward. That figure is seeded in 2018. The `macd_sign` column in the regression is seeded on the 2011 bars.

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

The first node on the regression graph is an ordinary **Saved Dataset**. It is the finished table: one row per stock per rebalance date, with `lag_rel_return`, `next_60d_rel_return`, `ema9_21_cross`, `rsi14_30_70`, and `macd_sign`. You build that table from the Yahoo fetches.

1. For each symbol, add **Yahoo Finance (unofficial personal research)** with the two date windows in the procedure. Save the bars. **Stack Tables** appends the second date window under the first, then appends the thirty symbols into one table with a `symbol` column and a `session_date` column. **Join Tables** matches rows that share a key. It does not append a second fetch.
2. **Grouped Indicator** runs one library indicator inside each symbol, in `session_date` order. Set `group_column` to `symbol` and `value_column` to the adjusted close. Use one node for EMA period `9`, one for EMA period `21`, one for RSI period `14`, and one for MACD with `fast` `12`, `slow` `26`, `signal` `9`, and `output_key` `histogram`. **Series Extract**, **EMA**, **RSI**, and **MACD** are the same calculations on the single-name chart. An **Integer Variable** can drive that chart's period port. Those chart nodes do not loop over a stacked table.
3. **Threshold Code** writes the rule columns. Rule `above` compares the 9-day average in `column` with the 21-day average in `other_column` and writes `+1` or `-1`. Rule `bands` on RSI, low `30` and high `70`, writes `+1`, `0`, or `-1`. Rule `sign` on the MACD histogram writes `+1` when it is positive and `-1` otherwise, including when it is zero. **Compare** returns a boolean for the chart. It does not write these codes. **Log Return** with `periods` `60` is the prior 60-session log change. **Log Return** with `periods` `60` and `lag` `-60` is the forward 60-session log change, and that column is the target, not a feature. **Group Demean** subtracts the same-day mean of the names still in the table. Do not use **Normalize & Scale**. That z-score uses the whole column, including later dates.
4. **Sample Dates** keeps every 20th shared session. Set `time_column` to `session_date`, `step` to `20`, `offset` to `260`, and `horizon` to `60`. The offset and the horizon are positions in the sorted dates of this table. Use the sessions that every symbol has, or the index will not be the shared calendar. Then drop a date before 2012-01-01 and a date with fewer than 20 symbols that have all three rules. Set `label_end` to the session 60 trading days ahead. Group Demean after that filter. Demeaning a different set of names changes the relative return.
5. **Prepare** training through 2019-12-31 with `label_end` on or before the holdout start, and holdout from 2020-01-01. Two **Multifactor regression with Newey-West inference** nodes, HAC lags `0`. That covariance is the one behind the published training $p$-values. Baseline feature `lag_rel_return`. Augmented features `lag_rel_return`, `ema9_21_cross`, `rsi14_30_70`, and `macd_sign`. Target `next_60d_rel_return`. Then **Frozen linear prediction and price contributions** and **Out-of-sample forecast edge comparison** with HAC lags `3`.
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

The universe, the adjusted bars, the intersection calendar, the 60-trading-day demeaned log return, the lagged demeaned log return, the minimum of 20 names, the 2012 start, the 2012–2019 training sample of 2,940 rows, the 2020–2025 holdout of 2,160 rows, and the covariance conventions are those of Chapter 5. The signals are replaced. Changing the universe or the dependent variable would make the two chapters different experiments.

Six transformations of price and volume are fixed before the holdout is opened. Each is evaluated at the rebalance date $t$ from information through $t$.

- Distance to the high: the adjusted close divided by the upper band of a 252-day Donchian channel.
- Volatility-scaled momentum: $\ln(C_{t-21}/C_{t-252})$, divided by the 14-day normalized true range expressed in percent, for $t \ge 255$, and only when both closes are positive and the range is positive. The return omits the most recent month.
- Path continuity: the sign of that twelve-minus-one log return, with a zero return taking the positive sign, multiplied by $(\text{up} - \text{down})/(\text{up} + \text{down})$. Up and down days are the 231 close-to-close comparisons from 252 sessions before $t$ through 21 sessions before $t$. The denominator is at least 1. The quantity is an identity in the daily closes.
- Trend magnitude: $(\text{EMA}_{50} - \text{EMA}_{200})/\text{EMA}_{200}$, retained as a real number.
- Range width: Bollinger bandwidth with period 20 and two standard deviations.
- Range level: 14-day normalized average true range, from open, high, low, close, and volume.

On each rebalance date, and only across names still in the filtered cross-section, each raw value is standardized by subtracting that day's mean and dividing by that day's sample standard deviation, or by 1 when the deviation is zero. The result is rounded to eight decimal places. Later dates stay out of the mean and the deviation. The dependent variable and the lag remain demeaned returns. They do not pass through this standardization. The augmented regressors are `lag_rel_return` and the six standardized columns `high52w_ratio_cs`, `mom_12_1_vol_cs`, `fip_12_cs`, `ema50_200_spread_cs`, `bb_bw_cs`, and `natr14_cs`.

Four evaluations are reported as separate tests. The primary sample steps every 20 trading days and compares frozen forecasts with Clark-West Newey-West HAC and 3 lags. The quarterly sample uses the same horizon and the same standardization with step 60, so successive 60-day labels do not overlap ($n = 720$). The quarterly probability printed in the results table is that HAC(3) test. Nested ridge uses the Chapter 5 penalties and the 90-row purge. The split-year checks repeat the primary comparison with holdout starts in 2018, 2020, and 2022. Each test stands on its own result.

The single-name figure uses AAPL bars from 2018 and shows the candlestick, the 50-day and 200-day averages, bandwidth, normalized true range, the 252-day upper channel, and a 126-day rate of change. The regression's momentum column is the return from 252 sessions back to 21 sessions back. The chart series are seeded in 2018. The regression columns are seeded on the 2011 bars.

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

Start from the same Yahoo fetches and the same thirty symbols as Chapter 5. The first node of the regression is again a **Saved Dataset** of the finished table. The columns the model reads are `lag_rel_return`, `next_60d_rel_return`, and the six same-day z-scores `high52w_ratio_cs`, `mom_12_1_vol_cs`, `fip_12_cs`, `ema50_200_spread_cs`, `bb_bw_cs`, and `natr14_cs`.

1. **Grouped Indicator** on the stacked table, one node for each library indicator, with `group_column` `symbol` and `time_column` `session_date`. **Donchian Channels** period `252` and `output_key` `upper`. **EMA** period `50` and period `200`. **Bollinger Bandwidth** period `20` and `std_mult` `2`. **Normalized ATR** period `14`. That one reads open, high, low, close, and volume. On the single-name chart the same indicators are **Donchian Channels**, **EMA**, **Bollinger Bandwidth**, and **Normalized ATR**, fed by **OHLCV Extract** or **Series Extract**. An **Integer Variable** can feed the 50-day period there. Those chart nodes do not loop over the stacked table.
2. **Column Math** divides close by the Donchian upper band, and computes `(EMA 50 − EMA 200) / EMA 200`. The 12-minus-1 return is the log close 21 sessions ago minus the log close 252 sessions ago. **Log Return** with `periods` `231` and `lag` `21`, grouped by symbol, is that change: 231 sessions is the gap from 252 back to 21, and the lag of 21 leaves the most recent month out. **Column Math** divides it by the same day's normalized ATR. The path-continuity score is the close identity in the procedure. Add **Python / SQL / C++ Script**, language Python, titled as a Python script, and compute the sign of that return times `(up days − down days) / (up days + down days)` from 251 sessions ago through 21 sessions ago. Title the node for the calculation, not for this study.
3. On each `session_date`, **Group Standardize** the six raw measurements. Set the group column to `session_date`, the columns to those six fields, and the suffix to `_z` or rename to the `_cs` names above. The node uses only the rows in that date. Do not use **Normalize & Scale**, which uses the whole column. **Group Demean** the 60-day forward log return and the lagged 60-day log return after **Sample Dates**, the same filter as Chapter 5. Demean only the names that remain on that date.
4. Sample every 20 trading days for the main graph and every 60 for the non-overlapping graph. **Prepare**, **Multifactor regression with Newey-West inference** with HAC lags `0`, **Frozen linear prediction and price contributions**, and **Out-of-sample forecast edge comparison** with HAC lags `3` follow Chapter 5. The probabilities printed in the results table, including the quarterly sample, are that HAC(3) comparison. The baseline feature is only `lag_rel_return`. The other model adds the six `_cs` columns.
5. The walk-forward graph is **Nested purged ridge research protocol** with the alphas and the 90-row purge from the procedure. The 2018, 2020, and 2022 checks are the same regression with those dates as the holdout start.
6. **Python / SQL / C++ Script**, language Python, titled `Python · format predictions`, only formats the frozen forecasts for the charts.
7. The AAPL graph's **Saved Dataset** is that symbol's daily bars. **Candlestick Display** takes **OHLCV Extract**. **Interactive Table Display** takes the finished thirty-name table. **Compare** asks whether EMA 50 is above EMA 200. **Descriptive Statistics** reads normalized ATR. **Rate of Change** at 126 days is on this chart so you can see a medium horizon; the regression's momentum column is the 252-to-21 return, not this 126-day rate. The chart Donchian series is the upper band. Bollinger bandwidth on that chart passes `std_mult` 2. The sample starts in 2018, so those lines are not the 2011-seeded regression columns.

Installing the bundled study saves the finished tables and wires the main regression, the quarterly regression, the purged ridge graph, and the AAPL chart. Those regressions do not recompute the six scores. A new score is a new table.

### Conclusion

The relative hypothesis is **supported (🟢)**. On the same 30 stocks where the binary retail rules fail, the six-indicator model beats the lagged relative return (`relative OOS R² = +0.872%`, Clark-West `p = 0.00151`). Its standalone skill is small: holdout $R^2$ versus a zero forecast is `+0.876%`, directional accuracy is `52.2%`, and Pearson IC is `+0.095`. The quarterly check is the same kind of result (`relative OOS R² = +1.341%`, $R^2$ versus zero `+0.926%`, Clark-West HAC(3) `p = 0.0117`). Those figures say the scores rank names slightly. They do not say each stock's 60-day relative return is accurately predicted. The reported long-short Sharpe and top-6 results are portfolio constructions on the scores.
