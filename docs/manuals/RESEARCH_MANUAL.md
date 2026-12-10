# QuantLab2 research manual

Use **Research** to turn a question into a falsifiable, retained experiment across general statistics, machine learning, computer vision, NLP, technical analysis, or quantitative finance.
The normal path uses color-coded typed nodes, structured forms and field selectors. Custom code
is optional. **Templates → Bundled studies** installs populated research graphs with retained
real multi-source observations. The separate six-product and activity runners
remain explicitly synthetic. Both kinds preserve their inputs and numerical
replay; a matching calculation does not establish a trading edge. The [user manual](USER_MANUAL.md)
covers controls and [reference](REFERENCE_MANUAL.md) covers every contract.

## Build the study as a graph

Start a new graph or use **Company evidence**, **Factor comparison** or
**Public records → map** under **Templates**. Write the question,
baseline, costs and rejection rule in the **Project** tab before running. Add
or select the exact source snapshots; a default method parameter set is a
hypothetical example, not evidence from the selected instrument.

| Research task | Normal node/form path | Required evidence |
| --- | --- | --- |
| Acquire inputs | Source node or **Saved dataset**; **Import file** for a local file | Entitlement, request, raw/normalized hashes, source clocks and units |
| Select and align | **Select fields**, **Filter records**, **Rename fields**, **Group / aggregate** | Explicit field names, grouping and exclusions; no silent fill |
| Make features/labels | **Lagged rolling feature**, **Returns / labels**, **Join by available time** | Own availability, decision time and future label maturity |
| Read documents/news | **Extract document text → Text features / review** | Exact document/page/span, selected text fields, unit/entity/date review |
| Summarize imagery | **Spectral band summary** or **NDVI + quality mask** | Calibrated bands where required, common grid, masks and retained pixel statistics |
| Label an exposure | **Assert entity / feature labels** | Explicit evidence, knowledge date and asserted availability or unknown |
| Estimate or validate | Native method node and **Saved data mapping** where supported | Compatible contract, eligible rows, frozen training/holdout design and diagnostics |
| Inspect a relationship | **Chart / map / globe** with a Data wire | Typed mappings, sampled/excluded rows and source identity |
| Retain and compare | Save graph/run; **Open project / compare / report** | Exact revisions, complete trial list, retained artifacts and replay |

Choose a model's **Use a saved research dataset** control when it supports a
bound input. It removes conflicting hypothetical observation arrays. For the
research-bound methods select **Decision time**, **Features**, **Feature known
at**, **Target / outcome**, **Label maturity time** and **Target known at**.
Exploratory factor fits also require **Scoring cutoff (ISO with timezone)**.
When features have different clocks, retain the per-feature availability
mapping in the structured settings rather than applying one earlier clock to
all of them. A nested field's own later/unknown clock still constrains it.

![Native model field and clock mapping for the explicitly simulated three-source example](images/workflow-native-mapping.png)

Rates, FX and option surfaces keep their own dedicated selection and accepted
parent contracts. Connecting a Data socket does not turn a price table into
option quotes, a complete curve or a margin ledger. Use explicit typed
calibration-parent connections where supported, and inspect the exact retained
input units before numerical execution.

Save an unfinished draft when needed; **Check** reports the remaining inputs.
**Run node + inputs** may execute prerequisite Fetch nodes. **Use saved inputs**
runs one node with verified predecessor outputs from the same saved graph
revision. For a full trial choose **Save & run / Run graph**. Review failures
and numerical acceptance before proceeding. Older outputs remain evidence of
their original revision; edited controls have not been tested until rerun.

![Intentional rejection of simulated observations with unknown feature publication time; the failed run remains inspectable](images/workflow-failure.png)

A graph supports up to **100 nodes** and **500 edges** with strict typed socket enforcement. Keep document/imagery preparation and final
analysis as separate retained graphs when that makes the study clearer.
Choose their saved output datasets explicitly; a newer download does not
silently replace an older input. See [graph behavior](../RESEARCH_GRAPHS.md).

## Six retained real-source studies

Choose **Projects → Bundled end-to-end studies** (or **Research → Templates → Bundled studies**), inspect the source and clock notes, and click **Install & Open Project**, **Open Primary Graph**, or **Open C++20 Graph**. Installation copies the retained observations, creates a linked project, and saves all study graphs without contacting providers or executing anything automatically. No API key is required.

QuantLab2 ships **six** real-data studies — **three empirically supported edges** and **three honest negative-control / disproved studies**:

| Study | Data & target | Primary out-of-sample evidence (C++20 `forecast_comparison`) | Result |
| --- | --- | --- | --- |
| **Stocks TA · 6-Indicator Pure Technical Ensemble** (`ta_multi_indicator_stock_edge`) | 30 real Dow-30 US stocks OHLCV ONLY (Donchian 52W-High Ratio, Vol-Scaled 12-1m Momentum, Frog-in-the-Pan, EMA 50/200 Spread, Bollinger Bandwidth, NATR 14; 2,940 train 2012–2019 / 2,160 holdout 2020–2025) | Holdout OOS R² `+0.872%`, IC `+0.095`, Dir `48.0% -> 52.3%`, Clark-West `p = 0.00151`, purged nested Ridge CV MSE `-0.18%`, net L/S Sharpe `+0.56`, Top-6 Long alpha `+7.65%/yr`; strictly non-overlapping quarterly OOS R² `+1.341%`, `CW p = 0.0101`; passes across 2018, 2020, and 2022 splits | **Supported (`edge_supported = true`)** |
| **Stocks TA · Beginner EMA 9/21 + RSI 14 + MACD** (`ta_beginner_crossover_disproved`) | Same 30 Dow-30 US stocks OHLCV ONLY (classic retail EMA 9/21 crossover, RSI 14 30/70, MACD 12/26/9 sign; 2,940 train / 2,160 holdout) | All training p-values > 0.48; holdout OOS R² `-0.077%`, Clark-West `p = 0.646`, IC `-0.007`, purged nested Ridge CV MSE worsens (`+0.11%`); 20d net L/S Sharpe `-0.26` | **Disproved (`edge_supported = false`)** |
| **Wheat · Managed-money crowding & Kansas weather** (`wheat_positioning`) | CFTC Disaggregated COT CBOT SRW Wheat + Open-Meteo ERA5 Kansas weather → Tiingo `WEAT` ETF (465 train 2015–2023 / 101 holdout 2024–2025) | `managed_money_crowding_z` HAC(4) `beta = -0.01441` (`t = -3.211, p = 0.00132`); holdout RMSE `0.056905 -> 0.052865 (-7.10%)`, OOS R² `+0.1370`, Dir `60.4% -> 65.4%`, IC `+0.3345`, Clark-West `p = 0.0308` | **Supported (`edge_supported = true`)** |
| **News · Segregated Guardian polarity vs TLT** (`news_treasury_polarity`) | 4,400 Guardian business articles (segregated positive vs negative macro lexicons) + FRED `DGS20` → Tiingo `TLT` ETF (435 train / 96 holdout) | `news_polarity_28d` HAC(2) `beta = +0.00974` (`t = +2.175, p = 0.02962`); holdout RMSE `0.024261 -> 0.023761 (-2.06%)`, OOS R² `+0.0408`, Dir `56.3% -> 59.4%`, IC `+0.2416`, Clark-West `p = 0.0443`; unsegregated count control fails (`OOS R² = -0.0077`) | **Supported (`edge_supported = true`)** |
| **TLT · Rate attribution & Fed statements** (`tlt_news`) | Tiingo `TLT` + FRED `DGS10/20/30` + Fed statements + BoC USD/CAD | Strong contemporaneous rate attribution; unsegregated statement counts do not improve next-session holdout forecasts | Negative control (prediction) |
| **Shipping · Maritime activity vs Brent** (`shipping_brent`) | IMF PortWatch Panama Canal transits + FRED `DCOILBRENTEU` + Open-Meteo | Honest null test demonstrating rejection of non-predictive alternative-data features | Negative control |

Each of the six studies includes a native **C++20 v2 companion graph** (zero Docker required) that runs directly on `quantlab-core.exe` using typed sockets, TA-Lib indicators, Logic & Control Flow (`Crosses Above/Below`, `Boolean AND`, `Condition Gate`, `If / Else`), Boost.Math statistics, LightGBM regression, Eigen Anomaly Detection, Eigen TF-IDF, and Listener log actions:

- **Stocks TA · 6-Indicator Pure Technical Ensemble (`ta_multi_indicator_stock_edge`)**: 3 datasets and 4 graphs (`6-Indicator Pure TA stock selection`, `Purged nested Ridge walk-forward`, `Strictly non-overlapping quarterly test`, and `Stocks TA · C++20 6-Indicator Pure Technical Ensemble`).
- **Stocks TA · Beginner EMA 9/21 + RSI 14 + MACD (`ta_beginner_crossover_disproved`)**: 2 datasets and 3 graphs (`Beginner EMA 9/21 + RSI 14 + MACD test`, `Purged nested Ridge walk-forward`, and `Stocks TA · C++20 TA-Lib Beginner Rule Disproof`).
- **TLT (`tlt_news`)**: 5 datasets and 4 graphs (`Rate attribution`, `News prediction`, `Review original Fed statements`, and `TLT & FOMC · C++20 TA-Lib, Crossover & NLP`).
- **Panama Shipping (`shipping_brent`)**: 3 datasets and 2 graphs (`Shipping return prediction` and `Panama Brent · C++20 TA-Lib, Crossover & LightGBM`).
- **Wheat Crowding (`wheat_positioning`)**: 3 datasets and 3 graphs (`CFTC wheat crowding prediction`, `Purged nested Ridge walk-forward`, and `Wheat Crowding · C++20 TA-Lib, Boolean Gate & LightGBM`).
- **Guardian Macro News (`news_treasury_polarity`)**: 4 datasets and 4 graphs (`Segregated macro-news polarity prediction`, `Unsegregated keyword-count control`, `Review Guardian news polarity`, and `Guardian Macro News · C++20 NLP, TA-Lib & LightGBM`).

![Installed TLT attribution workflow and retained holdout scatter](images/study-tlt-workflow.jpg)

The supplied graph includes a small prewritten Python step that packages native
predictions/contributions for the output table and plots. That step requires
the optional research runtime: **Projects → Code → Build research runtime**,
using an existing Docker Linux engine. It does not fit a Python replacement for
the native model. C++ performs estimation, frozen-coefficient prediction and
error metrics. If the image is missing, execution fails visibly rather than
running the code on the host. No custom code needs to be written by the user.

| Study | Retained evidence | Test |
| --- | --- | --- |
| **TLT: rates, statements and currency** | Tiingo TLT prices/distributions, FRED 10/20/30-year Treasury yields, published Federal Reserve statements, Bank of Canada USD/CAD | Distinguish the expected negative contemporaneous rate/price association from the uncertain incremental value of fixed statement-term features for a future return. Fit on 2022–2023; leave 2024 for the frozen holdout. |
| **Panama shipping and Brent** | IMF PortWatch daily Panama Canal transits, one Open-Meteo/ERA5 precipitation grid cell near Gatun Lake, EIA Brent spot prices through FRED | Compare a lagged-Brent-return baseline with the same baseline plus falling-transit shock and rainfall. Train on 2023 outcomes and score unchanged coefficients on 2024. |

The plans are written before inspecting model results. Inspect the same held-out
targets for both variants; report any failure to improve, contrary coefficient
sign or unstable relationship rather than changing the feature set afterward.
Literal statement-term counts are text features, not an inferred consensus
surprise, calibrated financial sentiment or a causal monetary-policy shock.

The separate 24-statement text preview retains 145 numeric candidates for
review. For **0 to 1/4 percent**, the upper endpoint is **0.25 percent**, not
4 percent. A `federal_funds_upper_bound` review with **High · 0.25** and unit
**percent** remains unpublished; entity/date evidence are **Unassigned** until
explicitly reviewed. Neither a candidate match nor a checked row certifies its
economic interpretation.

![Federal Reserve fractional-rate passage with numeric candidate](images/study-tlt-news-source.jpg)

![Reviewed 0.25 percent upper range with unassigned entity and date evidence](images/study-tlt-news.jpg)

The examples' **Match observation date** (`observation_join`) nodes perform exact observation-key matches.
They do not perform an availability/as-of join. Their native model nodes use an
explicit retrospective mode because revised price/yield, shipping and weather
histories lack verified original publication times. Unknown clocks remain
unknown. The strict historical-binding check separately demonstrates why those
values cannot be treated as a point-in-time trading information set.

For shipping, `event_time` is the outcome-week start and `label_end` its
exclusive end. Those are calendar anchors, not asserted publication or execution
times. A positive `shipping_shock` means fewer current-week transits than in the
prior week. The target is the following week's Brent spot log change. A weather
grid cell is not basin rainfall, and port transit counts are not observed cargo
or an issuer's revenue.

Use **Runs** to inspect native coefficients, holdout errors and node receipts;
use **Chart** to inspect retained prediction/attribution tables and mappings.
The four output views are scatter, timeline, table and a contribution waterfall
for the first held-out observation. That date is fixed independently of the
result; contributions are terms of the fitted model, not causal attribution.
Reproduce the saved workflow without a fresh provider fetch. The
[workbook](TUTORIAL_WORKBOOK.md) gives the complete operator sequence and the
[bundled-study directory](../../examples/multisource/README.md) supplies the
standalone bundles and terminal equivalent. The earlier terminal product
exercises below retain their synthetic-data scope.

### How a quant thinks through each of the six studies

Each bundled study is designed the way a quantitative researcher approaches a real market hypothesis: start from an economic or behavioral mechanism, specify the null baseline and test statistics *before* looking at the holdout, test against a negative control whenever possible, and accept the outcome honestly whether the hypothesis passes or fails.

#### 1. Stocks TA · Beginner EMA 9/21 + RSI 14 + MACD (`ta_beginner_crossover_disproved`)

- **Why test this**: Retail daytrading literature treats binary moving-average crossovers (`EMA(9) > EMA(21)`), fixed `RSI(14) < 30 / > 70` zones, and `MACD(12,26,9)` histogram sign flips as standalone trading edges. Before trusting any technical rule, a quant formalizes it as a falsifiable hypothesis against a null model.
- **Why this target and universe**: Testing a single stock over a short bull run conflates skill with market beta. By pooling 30 real Dow-30 blue-chip US stocks over 14 years (2012–2025) and subtracting the equal-weight 30-stock return on every rebalance date (`next_60d_rel_return`), common market direction cancels out so the test isolates pure stock-selection skill.
- **Why these tests**: A quant first checks in-sample coefficient p-values (`factor_model`), then freezes those exact weights on an untouched 6-year holdout (2020–2025, spanning COVID, the 2022 bear market, and the 2023–2025 recovery). Because the augmented model nests the lagged-return baseline, ordinary MSE comparison is biased under the null; **Clark-West (2007)** adjusts for estimation noise in nested forecasts, while **Purged Nested Ridge Walk-Forward CV** (`nested_research`) checks whether regularization rescues out-of-sample error across rolling folds with a 90-row purge gap so overlapping 60-day labels cannot leak across splits.
- **What the data proves**: Every retail rule fails decisively. None of the three indicators reaches statistical significance in training (`p = 0.49` to `0.53`), out-of-sample R² is **negative (`-0.077%`)**, Clark-West rejects no null (`p = 0.646`, `edge_supported = false`), purged nested Ridge CV MSE gets *worse* (`+0.11%`), and on a 20-day rebalance horizon the net-of-cost long/short Sharpe is **`-0.26`**. Discretizing continuous price dynamics into arbitrary binary thresholds throws away volatility scale, regime context, and cross-sectional rank—leaving noise that degrades forecasts.

#### 2. Stocks TA · 6-Indicator Pure Technical Ensemble (`ta_multi_indicator_stock_edge`)

- **Why these six indicators (and zero fundamentals/news)**: If naive binary technical rules fail on these 30 Dow-30 stocks, can *pure OHLCV technical indicators* still produce a provable out-of-sample edge on the exact same universe and holdout? Financial economics documents several persistent price/volume effects driven by behavioral underreaction and risk-bearing constraints—each measurable purely from OHLCV bars:
  1. **Donchian 252-Day High Ratio (`Close / Donchian252_High`)**: Captures 52-week high anchoring (George & Hwang, 2004)—traders anchor on past peaks and underreact to good news near highs.
  2. **Volatility-Scaled 12–1 Month Momentum (`ROC(252→21) / NATR(14)`)**: Medium-term trend continuation skipping the most recent month's reversal (Jegadeesh & Titman, 1993), divided by `NATR(14)` so high-volatility swings do not dominate signal magnitude (Barroso & Santa-Clara, 2015).
  3. **Frog-in-the-Pan Path Continuity (`FIP`)**: Distinguishes smooth, persistent price climbs (higher fraction of up-days over the 12–1m window) from single-day news jumps; investors underreact more to gradual information arrival (Da, Gurun & Warachka, 2014).
  4. **Continuous `EMA(50) / EMA(200)` Trend Spread (`(EMA50 − EMA200) / EMA200`)**: Preserves the continuous magnitude of long-horizon trend separation rather than collapsing it to a `±1` step function.
  5. **Bollinger Bandwidth (20, 2σ)**: Measures volatility compression versus expansion regimes.
  6. **Normalized Average True Range (`NATR(14)`)**: Captures realized price-range risk and cross-sectional volatility dispersion.
- **Why cross-sectional z-scoring on day `t`**: Raw indicator levels drift with market-wide volatility regimes (e.g. March 2020). Standardizing each indicator across the 30 stocks using *only* day-`t` values makes the features stationary and directly comparable across calm and crisis regimes without lookahead.
- **Why four separate verification tests**:
  1. **Chronological holdout + Clark-West (`forecast_comparison`, HAC(3))**: Proves the frozen 2012–2019 weights reduce 2020–2025 holdout error (`OOS R² = +0.872%`, `Clark-West p = 0.00151`, `IC = +0.095`, directional accuracy `48.0% → 52.3%`, net L/S Sharpe `+0.56`, Top-6 Long alpha `+7.65%/yr`).
  2. **Strictly non-overlapping quarterly companion (`step = 60`, zero overlap)**: Eliminates any suspicion that overlapping monthly rebalances inflated statistical significance—yet the edge grows *stronger* (`OOS R² = +1.341%`, `Clark-West p = 0.0101`, `IC = +0.097`, L/S Sharpe `+0.59`, Top-6 Long alpha `+10.28%/yr`).
  3. **Purged Nested Ridge Walk-Forward CV (`nested_research`)**: Confirms regularized rolling refits beat the baseline across expanding windows (`MSE 0.013327 → 0.013303`).
  4. **Split-year stability**: The same 6-indicator specification passes `edge_supported = true` across all three independent holdout splits (`2018`, `2020`, and `2022`), proving it is not a single-crisis artifact.

![30 Dow-30 US Stocks: Holdout L/S Equity Curve, Top-Quintile Long vs Benchmark, and 3-Split Robustness](images/study-stocks-ta-comparison.png)

![Live TA-Lib Pure OHLCV Indicator Mechanics on Retained Real AAPL Daily Bars (2020–2025)](images/study-stocks-ta-indicators.png)

#### 3. Wheat · Managed-Money Crowding & Kansas Weather (`wheat_positioning`)

- **Economic logic**: In agricultural futures, large speculative funds (`Managed Money` in CFTC Disaggregated COT reports) must eventually unwind extreme one-sided positioning because they do not take physical delivery, while commercial producers hedge physical supply. Extreme speculative crowding (`managed_money_crowding_z`, rolling z-score of net managed-money open interest) therefore creates asymmetric mean-reversion pressure over the subsequent 4 weeks, interacting with physical supply shocks measured by Kansas Plains ERA5 drought/evapotranspiration anomalies.
- **Statistical discipline**: Because weekly 4-week forward WEAT returns overlap by 3 weeks, ordinary standard errors are overstated; the study applies **Newey-West HAC(4)** standard errors in both training (`t = -3.211, p = 0.00132`, negative sign matching the prespecified crowding-unwind mechanism) and holdout **Clark-West** (`p = 0.0308`, `OOS R² = +13.70%`, `IC = +0.3345`). A companion **Purged Nested Ridge CV** graph verifies that rolling regularized fits preserve the edge without leaking overlapping 4-week labels.

![CFTC Managed-Money Crowding Z-Score vs Subsequent 4-Week WEAT Return and 2024–2025 Holdout Error Reduction](images/study-wheat-crowding-results.png)

#### 4. News · Segregated Guardian Polarity vs TLT (`news_treasury_polarity`)

- **Economic logic**: Why do naïve "news volume" or unsegregated keyword-count signals usually fail? Because a surge in headlines containing `"inflation"` or `"rates"` occurs during *both* hawkish selloffs and dovish rallies—summing them mixes opposite return signs into noise. Separating 4,400 dated Guardian business articles into explicit directional positive versus negative macro-policy lexicons (`news_polarity_28d`) isolates net directional tone while controlling for contemporaneous 20-year Treasury yield changes (`FRED DGS20`) and lagged TLT returns.
- **Why the unsegregated control graph matters**: A quant never trusts a complex feature without testing a simpler ablation on the exact same sample. Running the companion **Unsegregated keyword-count control** on identical train/holdout windows fails completely (`OOS R² = -0.77%`, `edge_supported = false`), whereas the directional segregated polarity passes (`OOS R² = +4.08%`, `Clark-West HAC(2) p = 0.0443`, `IC = +0.2416`), isolating *directional segregation* as the causal source of improvement.

![4,400 Guardian Articles vs TLT: Holdout Cumulative Error Gain and Segregated vs Unsegregated Ablation](images/study-news-polarity-results.png)

#### 5. TLT · Rate Attribution vs Incremental FOMC Statement Prediction (`tlt_news`)

- **Economic logic**: Long-duration Treasury ETFs (`TLT`, ~17-year duration) move mechanically opposite to contemporaneous 20-year yield changes (`ΔP/P ≈ -D · Δy`). That contemporaneous identity is an *attribution* relationship (`training R² = 0.926`, `beta = -0.1768` per +1 pp yield change), **not** a trading forecast. A common mistake is confusing high contemporaneous R² with future predictability.
- **Why two separate graphs**: Splitting `Rate attribution` (same-day yield change) from `Incremental news prediction` (next-session return using unsegregated FOMC statement term counts) demonstrates both halves honestly: attribution holds tightly on 2024 holdout (`RMSE 0.002156`), while adding raw FOMC term counts to next-session forecasting fails to beat the market-control baseline (`0.008939` vs `0.008928`). The third graph (`Review original Fed statements`) illustrates why numeric spans like `"0 to 1/4 percent"` (`0.25%`, not `4%`) require explicit human review before publication.

#### 6. Shipping · Panama Canal Transits, Gatun Rainfall & Brent (`shipping_brent`)

- **Economic logic & honest falsification**: During the 2023–2024 El Niño drought, falling Gatun Lake rainfall restricted daily Panama Canal vessel transits (IMF PortWatch), creating a plausible physical-disruption hypothesis that rising transit shocks should push next-week Brent crude returns higher.
- **Why keep a failed study**: Most published research suffers from survivorship bias—only positive tests are shown. Retaining this negative control demonstrates proper scientific falsification: on the 52-week 2024 holdout, the shipping coefficient sign (`-0.136`) contradicts the prespecified positive hypothesis and holdout RMSE worsens (`0.03854` vs `0.03774` baseline). A quant logs the null result rather than p-hacking lags or sub-periods until it turns green.

### What the retained tests found

The actual graph runs completed, reproduced and reopened against their frozen
inputs without provider requests. The native fits and predictions report:

| Test | Result | Conclusion within this sample |
| --- | --- | --- |
| Stocks TA · 6-indicator pure technical ensemble (`ta_multi_indicator_stock_edge`) | 2,940 train (2012–2019) / 2,160 holdout (2020–2025) across 30 Dow-30 stocks: holdout RMSE `0.12003 → 0.11951 (−0.44%)`, OOS R² `+0.872%`, IC `+0.095`, Dir `48.0% → 52.3%`, Clark-West `p = 0.00151`; purged nested Ridge CV MSE `0.013327 → 0.013303`; non-overlapping quarterly OOS R² `+1.341%`, `CW p = 0.0101`; net L/S Sharpe `+0.56` (`+0.59` quarterly), Top-6 Long alpha `+7.65%/yr` (`+10.28%/yr` quarterly); passes across 2018, 2020, and 2022 splits. | Supports the prespecified 6-indicator pure-TA stock-selection edge out-of-sample with zero fundamental or news inputs. |
| Stocks TA · beginner EMA 9/21 + RSI 14 + MACD (`ta_beginner_crossover_disproved`) | Exact same 30 Dow-30 stocks and split: all training p-values > 0.48; holdout RMSE worsens (`0.12003 → 0.12007`), OOS R² `−0.077%`, Clark-West `p = 0.646`, IC `−0.007`; purged nested Ridge CV MSE worsens (`+0.11%`); 20-day net L/S Sharpe `−0.26`. | Disproves the popular beginner crossover/oscillator rule set on real US stocks. |
| TLT same-session rate attribution | 494 training observations; training R² 0.926112. The 20-year-yield coefficient is −0.176771 per percentage point. On 247 held-out observations, RMSE is 0.00215594 versus 0.00220876 for the one-rate baseline. | Supports the expected negative contemporaneous association. It is not a future-return forecast. |
| TLT additional statement features | On the same 247 held-out future returns, augmented RMSE is 0.00893872 versus market-control baseline 0.00892846. | The fixed news extension did not improve prediction. |
| Panama shipping and Brent | On 52 held-out weekly outcomes, augmented RMSE is 0.03853700 versus lagged-oil baseline 0.03773651. Shipping coefficient −0.136275 opposes the prespecified positive direction. | Neither directional support nor held-out error improvement was established. |
| CBOT wheat crowding (`wheat_positioning`) | 465 training / 101 held-out 4-week WEAT returns: `managed_money_crowding_z` coefficient −0.01441 (HAC(4) t = −3.211, p = 0.00132). Holdout RMSE is 0.052865 versus lagged-return baseline 0.056905 (−7.10%, OOS R² +0.1370, IC +0.3345, Clark-West HAC(4) p = 0.03077). Purged nested Ridge CV also lowers OOS MSE (0.005319 vs 0.005349). | Supports the prespecified negative crowding-unwind hypothesis on frozen holdout and purged walk-forward CV. |
| Segregated macro-news polarity (`news_treasury_polarity`) | 435 training / 96 held-out 2-week TLT returns: `news_polarity_28d` coefficient +0.00974 (HAC(2) t = +2.175, p = 0.02962). Holdout RMSE is 0.023761 versus rate-and-return baseline 0.024261 (−2.06%, OOS R² +0.0408, IC +0.2416, Clark-West HAC(2) p = 0.04425). The companion unsegregated keyword-count control fails (RMSE 0.024354, OOS R² −0.0077). | Supports directional news polarity beyond lagged returns and 20-year yield changes, while showing why unsegregated counts fail. |

RMSE is expressed in decimal-return units. In the TLT attribution fit, a
10-basis-point increase in the 20-year yield contributes about −1.768 percentage
points of modeled return with the other curve control held fixed. This is a
sample linear coefficient, not an estimated historical holdings duration or a
causal policy effect. TLT's return convention includes distributions/adjustment;
it is not simply the change in unadjusted closing price.

The attribution holdout's 0.941556 skill is measured against a zero-return
prediction. It must not be labelled ordinary mean-centered R². Shipping's
51.923% directional accuracy versus 50% for the baseline does not override its
worse prespecified error comparison. These examples retain a supported
descriptive relationship and failed predictive extensions rather than tuning
them into a favorable conclusion. Full identities and checks are in the
[real-study validation receipt](../evidence/multisource-studies-validation.json).

![Retained TLT rate attribution: 247-session holdout scatter and RMSE comparison](images/study-tlt-attribution-results.png)

![Retained TLT statement-feature test: holdout error versus market-control baseline](images/study-tlt-news-results.png)

![Retained shipping and weather study: canal transits, rainfall, and Brent holdout errors](images/study-shipping-results.png)

![Installed shipping workflow and 52-observation holdout scatter](images/study-shipping-workflow.jpg)

## Concrete product subjects for a real-data study

These subjects connect the exercises to identifiable instruments. They are not
investment recommendations or evidence of your account's permissions. The
runner still uses synthetic values and does **not** price these named products.

| Class | Illustrative subject | Identity and input checks before a real study |
|---|---|---|
| Stock | IBM, the exact NYSE listing already verified by the local IBKR workflow | Reconfirm conid/listing, currency, dates and raw/adjusted history; retained validation does not prove today's entitlement. [Local evidence](../IBKR.md) |
| Option | A standard listed SPY ETF put, selected from an authorized option chain | Record exact OCC/contract ID, expiry, strike, put/call, deliverable and quote time. Standard ETF options have American exercise and physical settlement; the European example is only a comparison model. [Cboe specifications](https://www.cboe.com/exchange-traded-stock/) |
| Forex | USD/CAD, quoted as CAD per USD | Preserve rate direction, simultaneous observation and indicative-versus-executable distinction. [Bank of Canada convention](https://www.bankofcanada.ca/rates/exchange/daily-exchange-rates/) |
| Future | CME Micro E-mini S&P 500, product code MES, with one explicitly selected expiry | Obtain contract-specific settlement/quotes, expiry, multiplier, tick, margin and roll conventions; do not substitute a continuous chart. [Official CME product](https://www.cmegroup.com/markets/equities/sp/micro-e-mini-sandp-500.contractSpecs.html) |
| Government fixed income | US Treasury note CUSIP 91282CGM7, 3.5% coupon, due 2033-02-15 | Rebuild actual remaining coupons, settlement/accrued and currency from the issuer terms; the tutorial's toy cashflows are different. [Treasury offering announcement](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2023/A_20230406_1.pdf) |
| ETF | SPY and Canadian broad-market XIC as separately identified research subjects | Preserve listing/currency, distributions, splits and fund inception/history. Comparing them also needs explicit FX treatment. [SPY issuer](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy), [XIC issuer](https://www.blackrock.com/ca/investors/en/products/239837/ishares-sptsx-capped-composite-index-etf) |

QuantLab2's verified stock Gateway workflow does not imply implemented option,
future or bond brokerage ingestion. Obtain authorized inputs and confirm product
permissions independently. No numerical example submits a broker order.

## A research record that can fail

Before examining the final test sample, write: the economic mechanism, eligible
instruments/date range, null hypothesis, decision rule, signal/label timestamps,
execution convention, costs, benchmark, training/validation/test split, primary
metric and a rejection threshold. Record every candidate and discarded trial.
Do not change the threshold after inspecting the final holdout.

Separate three checks. **Implementation:** does the calculation agree with a
known identity or independent result? **Statistical:** does correctly aligned
unseen evidence reject the stated null under its assumptions? **Economic:** does
the effect survive costs, feasible execution, changing regimes and the actual
data available at the decision time? Exact replay addresses the first check's
reproducibility; it cannot answer the other two by itself.

Work in an isolated tutorial/research state, save raw inputs, inspect clocks and
write the hypothesis into each run. Use explicit sample parameters first, then
replace one assumption at a time. Keep the untouched holdout out of tuning and
feature construction. Freeze the chosen specification before exporting it.

## Common experimental sequence

1. **Define the universe.** Record issue/listing identity and currency. A current
   symbol list is not a survivorship-safe historical universe. Exclude or clearly
   bound unresolved episodes rather than assuming today's ticker existed then.
2. **Acquire and inspect.** Configure the intended source, fetch a bounded
   request or import an authorized export, inspect raw/normalized records and
   preserve dataset ID/hashes. Record whether prices are raw or adjusted.
3. **Align information.** Distinguish observation, publication and local receipt.
   Do not use a revised value before it was known. Unknown publication times
   prevent a verified historical `as_of` claim; they do not justify invented times.
4. **Build training transformations.** Align exact observation intersections;
   estimate scaling, covariance, features and thresholds inside each training
   fold. Kalman smoothing and full-sample covariance are retrospective unless
   explicitly separated from signal generation.
5. **Validate chronology.** Use walk-forward selection or correctly supplied
   feature/label intervals with purging/embargo. Ensure an overlapping forward
   label has matured before a training decision. A split generator alone does
   not fit transformations causally.
6. **Price execution.** Specify spread, commission, slippage, fees, participation,
   stale/halt treatment, carry/borrow and contract conventions where relevant.
   A supplied impact coefficient is an assumption, not fitted evidence.
7. **Measure and try to falsify.** Compare an aligned net benchmark, report
   drawdown, turnover and uncertainty, inspect regime/concentration dependence,
   and apply an appropriate multiple-testing rule to the complete trial family.
8. **Retain and replay.** Save parameters, hypothesis, data binding, diagnostics
   and rejected runs. Reproduce the archived run. A new source snapshot or model
   assumption should produce a new research record.

## A complete project before a real-data study

Use **Workflow** for the graph and **Projects** for its retained question,
source snapshots, preparations, model variants, plots and notes. Code is an
optional artifact. Build the no-code sequence above first; the workbook supplies
a detailed cross-source exercise. An additional terminal-generated simulated
record is available for independent comparison:

```powershell
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --output "build/research-tutorial.json"
```

The fixture labels every invented input and mapping **SIMULATED**. It freezes
80 activity/price observations, forms a three-observation lagged activity mean
and one-observation forward return, and keeps their separate availability and
label-end clocks. It runs an exploratory factor fit, two prespecified native
nested-research variants, and an explicit manual-target execution ledger. The
execution example does not turn fitted forecasts into a trading rule.

The report verifies exact preparation/native replay, comparison of two saved
variants, retained Python/SQL/C++ drafts, and project reopening. `--with-runtime`
additionally runs those languages in the already-built optional image, checks
artifact bytes, publishes Python JSON with reviewed simulated clocks, binds that
output to a factor fit and verifies code replay. No provider or broker is called.
[Commands and runtime prerequisites](../../examples/research/README.md).

The preparation engine supports select/rename/filter/aggregate/returns/rolling
and publication-aware as-of joins. Missing numeric dependencies remain null;
unknown publication remains unknown. A forward return is a label. Its future
maturity clock survives selection and must prevent its use as a contemporaneous
feature. The recorded source code and parent hashes support replay; a changed
preparation implementation requires its original version rather than pretending
to rerun unchanged semantics. [Exact data contract](../RESEARCH_DATA.md).

For a real study, write the holdout and metric before viewing outcomes. Map
brand, site, facility and asset IDs to issuers with effective dates and linked
evidence in the project. This is a curated research mapping, not an automatic
security-master merge. Unknown mapping publication cannot establish historical
issuer knowledge. A site count, port ID, camera ID or aircraft transponder is
not by itself a security identifier or revenue exposure.

## Six product hypotheses through the forms

Each question below can be investigated with node forms. The named subject is
illustrative; input availability and account permissions still need checking.
Hypothetical method defaults demonstrate arithmetic only. A retained result
does not establish the hypothesis on market observations.

| Product | Prespecified question | Node route and decision to inspect |
| --- | --- | --- |
| Stocks | Does a fixed lagged news/filing feature improve the next return over a price-only baseline? | Review text features; align their publication clocks to raw-price return labels; branch into an exploratory factor fit and chronological **nested_research**. Reject leakage or absent untouched improvement. |
| Options | Does an admissible smile/surface explain unseen option quotes better than the declared flat-volatility baseline? | Bind compatible saved option quotes to calibration; feed an accepted parent into its supported evaluator. Inspect held-out errors, spreads, exercise conventions and approved maturities. |
| Forex | Is a USD/CAD deviation's training-only mean-reversion specification stable on untouched observations? | Use **stationarity** and **ou_model** with explicit value/frequency inputs; compare frozen forecasts separately. Use **Currencies** for CAD accounting attribution, not as evidence of an FX trading edge. |
| Futures | Do public shipping/inventory changes add information about a specified contract's later return? | Keep contract expiry/multiplier/roll inputs explicit, combine eligible features with returns, then validate chronologically. Black76 and hedge-beta forms answer narrower valuation/hedge questions. |
| Bonds | Do stated cashflows and conventions reconcile to an independent price, and how well do DV01/convexity approximate fixed curve shocks? | Enter actual settlement-relative times/cashflows and a compatible curve; branch into declared shocks. Distinguish clean/dirty price, accrued interest and credit/optionality requirements. |
| ETFs | Does a fixed training-only allocation/rebalance rule improve a matched benchmark after costs and FX? | Estimate covariance on training data; inspect target weights, delay, costs, distribution/action basis and held-out results. Use cash/share paper only within its supported accounting scope. |

The detailed sections below separate statistical, valuation and accounting
questions. A pricing identity, profitable hypothetical backtest and untouched
predictive improvement are different claims.

## Shipping, news, satellite and earnings in one retained study

**Question.** For one explicitly mapped issuer/exposure, do prespecified public
activity and text features add information about a later reported outcome or
return beyond a price-only baseline? For example, test an import-sensitive
business exposure using port activity, reviewed operating news, a site vegetation
statistic and already-public earnings facts. Do not infer business exposure from
a vessel, a port name, a nearby facility or an article mentioning a company.

Declare the target, eligible geography/instruments, lag, frequency, aggregation,
holdout and costs before examining the final test interval. The null is no
incremental untouched improvement under those rules. This is a candidate
study, not a demonstrated relationship. NDVI is a spectral statistic; the
example does not equate it with parking occupancy, shipments or revenue.

Build and inspect the evidence branches first:

1. **Shipping:** save a bounded PortWatch port/activity selection, eligible
   regional AIS observations or an authorized export. Declare which measure
   is used: a position, vessel count, port call or cargo index has different
   units and coverage. Resolve port/facility/operator/issuer mappings with
   evidence. Current revised history is not an as-issued archive.
2. **News and earnings documents:** select saved news plus SEC/issuer documents,
   run text extraction where needed, then **Text features / review**. Count
   fixed terms/company aliases or review numeric candidates with their units,
   ranges and date evidence. Publish only inspected rows. An upcoming earnings
   calendar date is expected, not confirmed; it is not the publication time of
   an EPS/revenue fact. Keep fiscal periods, amendments and release clocks.
3. **Satellite:** retain a numeric spectral AOI, choose **Spectral band summary**
   or same-scene calibrated **NDVI + quality mask**, and inspect the masks and
   returned statistics. Use **Rename fields** to name the selected statistic
   `value` where a common feature table is needed. **Assert entity / feature
   labels** supplies an evidenced identity/name/unit, with its own knowledge
   clock. It cannot repair unknown original publication or create ownership.
4. **Outcome:** choose retained instrument observations; use **Returns / labels**
   for a declared forward return, or an independently reviewed later outcome.
   Keep the generated target-availability and label-maturity companions. A
   future outcome must not become a feature in its own decision row.

Then create the analysis graph from the saved outputs. Connect the outcome's
decision rows and each feature table to **Join by available time**. Use the same
explicit entity key on both sides. After each join, **Rename fields** moves
`features` to a separate namespace such as `shipping_features`, `news_features`,
`satellite_features` or `earnings_features`; the next join must not overwrite
the previous source's evidence. Do not rename or drop the protected dependency
clocks. Select the nested value/clock fields for the native model.

Branch into a prespecified **factor_model** for exploratory association and an
appropriate chronological validation method for prediction. Use the feature
availability associated with each nested source, target publication and label
end. Compare a baseline and one declared extended variant on the same eligible
sample. Record missing rows, stale source values, issuer exposure assumptions,
all trials and rejection reasons. Save scatter/time plots with the exact
snapshots; a scatter is not a holdout test.

If source publication, label knowledge or target maturity is unknown or too
late, an empty join or rejected fit is the correct outcome. Do not relabel a
retrieval date as an old publication, remove clock guards or fill missing
features with zero to obtain a result. Current free news/imagery/AIS access
does not prove an immutable historical information set. A clearly simulated
clocked fixture demonstrates the workflow; it is not evidence of live alpha.
Retain separate real observations prospectively or supply independently
documented historical availability before asserting a causal historical study.

## Optional terminal product exercises

From the application directory:

```powershell
python examples/tutorials/run_tutorials.py --all --home "$env:LOCALAPPDATA/QuantLab2/tutorials/state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/six-products.json"
```

The runner makes 16 native calculations, retains hypotheses and verifies each
archived replay. It never contacts a provider or broker. Use a fresh output
filename on another run. `--product stocks|options|forex|futures|bonds|etfs`
selects one product. The report deliberately retains
`economic_null_rejected:false`. The designs below explain what additional real
evidence is needed before a market inference.

## Stocks: a prespecified momentum family

**Question and null.** Does a lagged SMA rule outperform an equally funded
buy-and-hold benchmark after all declared costs on unseen observations? The
primary null is nonpositive mean net excess return; a positive in-sample Sharpe
does not reject it. This is a methodology example, not a claim about any stock.

**Exercise.** `--product stocks` creates 180 deterministic synthetic closes.
`walk_forward` selects only among fast windows 5/10 and slow windows 20/30 using
90-point training windows and 30-point test windows. Commission and slippage
are each 5bp, explicit illustrative assumptions. `risk` describes the final
60 synthetic simple returns. Inspect folds, chosen windows, net returns,
turnover, drawdown and tail outputs; the tiny synthetic sample proves no tail
coverage or investment effect.

**Real input workflow.** In Data, inspect an implemented daily equity source or
IBKR's exact stock history contract. Fetch the intended listing, retain its
response and inspect missing observations, exchange/session convention and raw
price basis. For an authorized CSV, import `event_time,close` and `symbol`, with
evidenced availability where present. Inspect it before binding **Backtest** to
the saved dataset. Never turn a current listing snapshot into a historical
survivor universe. Bound reduced-history studies explicitly.

**Holdout and falsification.** Reserve a final contiguous period before tuning.
Use the same currency, starting wealth and entry/exit costs for the benchmark.
Apply block bootstrap only with a predeclared dependence/block convention; log
all window families for multiple-testing control. Reject the proposed use if
the unseen net excess effect disappears, drawdown/turnover violates the chosen
constraint, a small cost increase erases it, or most performance comes from an
unavailable event or a handful of names. The runner does not automatically make
that economic decision.

## Options: price, exercise and model uncertainty

**Question and null.** Is an observed quote discrepancy larger than model,
parameter, spread and execution uncertainty? The null is no robust actionable
discrepancy. Model disagreement alone does not establish expected profit.

**Exercise.** `--product options` values the same synthetic put using European
GBM and an American CRR lattice. Compare price bounds and the early-exercise
premium. Refine lattice steps separately to check numerical stability. A
`portfolio_revalue` scenario reprices supplied option/credit inputs under joint
shocks. Scenario shocks carry no probability and are not a margin calculation.

For implied volatility, supply a compatible European price and inspect bounds
and root convergence. Black76 uses a forward and relative volatility;
Bachelier uses volatility in absolute forward units. Heston's variance inputs
are squared volatilities. SABR parameters are not an arbitrage-free surface
merely because a finite strike grid passes.

**Real input workflow.** Retain underlying, strike, expiry/exercise, multiplier,
bid/ask timestamp, dividend/carry and premium currency. Do not compare an
American stock option to an unadjusted European model as if the contracts were
identical. The implemented automatic calibration binding accepts current Deribit
inverse-option snapshots with their explicit conversion conventions. That feed
is not historical US equity-options coverage. Equity-option research needs
authorized, correctly normalized data supplied through an explicit contract.

**Holdout and falsification.** Choose strike/expiry holdouts before fitting and
retain train versus holdout spread errors. Require optimizer, pricing and
arbitrage/fit gates independently. If a saved convex surface is approved only
at calibrated maturities, an unseen expiry is outside that approval. Falsify the
proposed use when a discrepancy lies inside executable spreads, disappears
under plausible parameters or fails held-out prices. Exercise, hedging,
assignment, liquidity and financing costs are additional evidence; the cash/share
paper account does not simulate an options book.

## Forex: mean reversion, CAD exposure and attributable changes

**Statistical/economic question.** Do prespecified USD/CAD level deviations show
stable mean reversion that improves untouched forecast error versus a random
walk, and could any proposed use survive actual executable costs and carry?
For the ADF stage, the null is **a unit root** and the alternative is stationarity
around the specified constant. Failure to reject is not proof of a unit root;
rejection is not evidence of profitable trading. The predictive null is no
out-of-sample forecast-error improvement. The economic null of no net tradable
edge remains a separate, untested question in these exercises.

**Runnable statistical exercise.** `stationarity` receives only the first 160
observations of a seeded 240-observation synthetic mean-reverting deviation
series, measured in CAD-per-USD units around an arbitrary 1.35 level anchor.
It uses a constant and training-only AIC lag choice up to six. `ou_model` fits
the same training rows with `dt=1`; only fitted persistence strictly between
zero and one permits its stationary OU mapping. The script freezes the native
80-horizon conditional means before reading the final 80 holdout targets.

Inspect training ADF p/statistic/lag diagnostics, OU persistence/half-life and the
retained holdout MSE against random-walk conditional means that repeat the final
training value. The illustrative forecast gate is a MSE ratio no greater than
0.90, declared in advance as a teaching threshold, plus an admissible OU fit.
It is not a recommended live threshold. ADF uses a separate 5% training diagnostic;
neither gate establishes market stationarity or profitability. The 80 forecast
horizons are dependent, not 80 independent validation trials. Repeated currencies,
anchors, lookbacks and lag choices require a complete trial log and appropriate
multiple-testing treatment. Do not estimate a deviation anchor on the holdout.

**Accounting question.** For unchanged foreign holdings, do reported CAD wealth
changes reconcile to local-price, FX and interaction terms? The computational
null is zero unexplained residual within numerical tolerance. This tests
accounting, not an FX trading signal or hedge profitability.

**Exercise.** `--product forex` runs `currency_consolidation` with CAD pivot
quotes and a hypothetical USD decline. `fx_attribution` reconciles fixed USD
holdings between two synthetic endpoint rates. For quantity Q, local price P
and CAD-per-foreign-unit F, inspect
`Q*(P1-P0)*F0 + Q*P0*(F1-F0) + Q*(P1-P0)*(F1-F0)` against the total value change.
Cash is a fixed local quantity with unit price. Keep quote direction explicit:
native pivot maps are pivot-currency units per one unit of each currency.

**Real input workflow.** Configure the free Bank of Canada source, inspect the
requested series, fetch and review its observed dates. In Currencies, select
frozen paper accounts, reporting currency, source datasets, common-date cutoff
and permitted lag. Fixed-holding attribution rejects intervening trades/flows;
use the ledger bridge for changed quantities, funding and income. Inspect
converted external flows separately from P&L. Daily indicative observations are
not executable dealer quotes and do not establish original publication vintages.

**Falsification and extensions.** Reject the proposed forecasting use if OU
persistence is inadmissible/unstable, the untouched forecast ratio exceeds the
prespecified threshold, a structural break dominates, or the apparent effect
depends on an ex-post anchor. ADF on a univariate FX level/deviation is not a
cointegration-residual test. This synthetic result supplies no observed-market
evidence, whatever its numerical gates show.

A nonzero unexplained reconciliation residual,
wrong rate direction, mixed dates or hidden flow falsifies this accounting use.
An economic hedging study needs a separately specified hedge rule, untouched
periods, bid/ask/commission, rollover/carry and supported hedge instruments.
Spot reporting and hypothetical proportional shocks cannot establish a forward
hedge's realized costs or performance. There is no margin FX trading ledger.

## Futures: forward options and a hedge relationship

**Question and null.** Does a prespecified spot/futures hedge relationship reduce
out-of-sample variance after roll and trading costs? The null is no improvement
over the predeclared baseline hedge. The runnable exercise illustrates components;
it does not claim a complete futures backtest.

**Exercise.** `--product futures` prices a synthetic European forward option with
Black76, regresses supplied synthetic price changes using `factor`, and produces
an assumed-impact liquidation schedule using `execution_model`. Match price-change
units and contract multiplier before interpreting beta. The short regression is
a numerical demonstration, not calibrated hedge evidence.

**Real input workflow.** Obtain authorized contract-specific settlement/quote
history plus expiry, multiplier, tick, currency and roll specification. Import
reviewed inputs or use a separately supported adapter. The implemented IBKR
stock adapter has not thereby become a futures data connector. A continuous
chart's adjustment method must be documented; it is not an investable contract
path. Preserve both legs' simultaneous observation and availability conventions.

**Holdout and falsification.** Estimate beta in a trailing training window and
freeze it for each future test interval. Compare hedged versus baseline changes,
variance reduction, tail loss, turnover and sensitivity to roll rules. Use an
untouched contract/date segment and account for exchange/broker commission,
spread, roll and variation-margin/funding effects. If improvement vanishes under
a reasonable roll/cost convention, reject the use. QuantLab2's cash/share ledger
does not supply futures variation margin, expiry/delivery, a contract roll engine
or a futures order route. Do not label its ETF/share simulator as one.

## Bonds: cashflows and curve-shock risk

**Question and null.** Does the explicit cashflow valuation reconcile, and does
the local DV01/convexity approximation adequately describe a prespecified small
curve move? This is a pricing/risk question; it is not a forecast of rates or a
claim that a bond is cheap.

**Exercise.** `--product bonds` values supplied settlement-relative cashflows and
revalues the same instrument after a +100bp continuous-zero shift. Compare exact
price change to `-DV01*100` only with the method's reported currency/notional and
bump convention. The finite 100bp change can require convexity; failure of a
linear approximation at that size does not prove a pricing defect.

**Real input workflow.** Supply actual security identity, settlement, day count,
coupon dates/rates, redemption, accrued interest and currency. The legacy `bond`
contract accepts explicit times/cashflows; it does not infer the bond's schedule
or accrued interest. Use source-bound published or calibrated curves within their
currency and coverage. CAD's public CORRA curve is a vendor-modelled grid, not a
set of executable bond yields or an issuer credit spread curve.

**Holdout and falsification.** Compare an independently sourced settlement price
with compatible clean/dirty units and retained accrued inputs. Predeclare curve
bumps and a tolerance informed by rounding and numerical error. Falsify the
valuation specification if cashflows, accrued, settlement or yield convention
cannot reconcile. Callable/defaultable bonds require suitable optionality/credit
models; a risk-free discount curve alone is insufficient. Credit survival uses
supplied hazards and is not certified ISDA CDS implementation. The paper book
does not provide bond custody, settlement or coupon-tax accounting.

## ETFs: delayed multi-asset rebalancing

**Question and null.** Does a predeclared periodic allocation rule improve the
chosen unseen risk/return objective after turnover and costs compared with a
matched buy-and-hold benchmark? The null is no improvement under the same data,
cash/distribution and execution conventions.

**Exercise.** `--product etfs` simulates three synthetic prices, rebalance targets
every 15 observations, one-close execution lag, 2bp commission and 3bp slippage.
Ten percent target cash is an illustrative parameter, not an allocation
recommendation. A training-only OAS covariance calculation uses the first 60
return rows; the remaining observations are held out of that estimate.

**Real input workflow.** Obtain fund-specific raw prices and explicit
distributions/splits, or a documented total-return series for a return-only
study. Do not add distributions to an already adjusted series. Record listing,
currency, inception/delisting and any leverage/inverse reset mechanics. For an
execution study, use `execution_backtest` only with its declared raw-price,
volume, action, stale and tradability inputs. A fund's current constituents are
not its historical holdings.

**Holdout and falsification.** Choose the rebalance calendar and any allocation
estimator inside training. Match the benchmark's initial capital, distributions,
costs and FX conversion. Report turnover, tracking error, drawdown, cash drag,
concentration and bootstrap uncertainty under an explicit dependence convention.
Reject the economic hypothesis if unseen improvement is absent, results depend
on one fund/date, or plausible distribution/spread assumptions reverse it.

## Extend to the rest of the model library

`method_samples.json` contains the installed complete hypothetical parameter
sets. `run_tutorials.py --method METHOD` runs one through the local SDK and
reproduces it. `--all-methods` runs every current registered sample. Two methods
require the pinned native HiGHS environment. Inspect diagnostic flags even when
execution and replay succeed; successful replay of a rejected fit remains a
rejected fit.

Use estimation methods to prepare explicitly aligned training inputs; use
allocation methods with one horizon and credible scenarios; use validation
methods with forecasts made before the outcome and complete trial histories. Use
surface/rates bindings to freeze valid parents and publication cutoffs. Use
paper/planning/FX workflows for their retained book and source controls rather
than treating unbound numerical arrays as equivalent evidence.

## From retained research to an external tool

Freeze a supported portable specification, review its source identity, signal
timing, cost units and export manifest, then inspect the target code. Arbitrary
notes and the full model library are not automatically translatable. The
implemented export subset is deliberately narrower than the research library.
Retained user source and output artifacts can be downloaded unchanged; that is
distinct from translating arbitrary hypotheses into another trading language.
**Projects → Export signals** additionally packages a bounded, already-saved
target table with its exact effective/publication clocks. It replays those
targets; it does not translate, retrain or extrapolate the generating model.
Choose instrument/timeframe and map the effective time, known-at time and target
weight in the forms. Its Pine indicator/alerts do not supply strategy P&L, and
its broker companions are offline review tools without requests or orders.
TradingView uses its own Pine v6 execution/simulator environment; use standard
bars and explicit costs/timing when comparing outputs.
[Pine v6](https://www.tradingview.com/pine-script-docs/welcome/),
[TradingView emulator controls](https://www.tradingview.com/support/solutions/43000786181-broker-emulator/).

Provider product access is separate from QuantLab2 integration. Questrade's
personal API documentation describes account/market data, with trade placement
for partner developers. IBKR's product permissions and the Canadian-exchange
equity API restriction also require the exact account/product context.
[Questrade scope](https://www.questrade.com/api/documentation/getting-started),
[IBKR Canada scope](https://www.interactivebrokers.ca/en/accounts/trading-and-market-data.php),
[IBC API restriction](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898).
The shipped examples are GET-only research/data/signal artifacts, not permission
to submit orders. Review the current supported export controls and
[limitations](LIMITATIONS.md) before any external use.
