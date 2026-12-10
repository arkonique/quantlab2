# QuantLab2 tutorial workbook

Use an isolated tutorial workspace and keep the original input files.
**Research** is the primary interface: choose nodes across Data Sources, Data Engineering,
Logic & Control Flow, Technical Analysis, Statistics, Machine Learning, Computer Vision,
NLP, and Quantitative Finance, connect color-coded typed ports, and edit the structured inspector.
These exercises need no custom Python, SQL or C++.
The **four bundled studies** below use retained real-source observations —
including **two empirically supported edges** (`wheat_positioning` and
`news_treasury_polarity`) and two negative-control studies (`tlt_news` and
`shipping_brent`). Optional six-product and activity runners separately provide
synthetic comparisons.

## Six real-source studies: install, test and inspect

1. Open **Projects** in the navigation rail and locate **Bundled end-to-end studies** at the top of the page (or open **Research → Templates → Bundled studies**). Select one of the six real-data studies:
   - **Stocks TA · 6-Indicator Pure Technical Ensemble** (`ta_multi_indicator_stock_edge`): 30 real Dow-30 US stocks OHLCV only (Donchian 52W-High Ratio, Vol-Scaled 12-1m Momentum, Frog-in-the-Pan Continuity, EMA 50/200 Spread, Bollinger Bandwidth, NATR 14), holdout OOS R² `+0.872%`, Clark-West `p = 0.00151`, `edge_supported = true` (non-overlapping quarterly OOS R² `+1.341%`, `CW p = 0.0101`), purged nested Ridge CV, and a live C++20 TA-Lib + LightGBM graph.
   - **Stocks TA · Beginner EMA 9/21 + RSI 14 + MACD Disproved** (`ta_beginner_crossover_disproved`): same 30 real Dow-30 US stocks proving classic retail crossover/oscillator rules fail out-of-sample (`OOS R² = -0.077%`, `CW p = 0.646`, `edge_supported = false`), plus purged nested Ridge CV and a live C++20 TA-Lib graph.
   - **Wheat · Managed-money crowding & Kansas weather vs WEAT** (`wheat_positioning`): CFTC COT + Open-Meteo ERA5 + Tiingo `WEAT`, holdout OOS R² `+13.70%`, Clark-West `p = 0.0308`, `edge_supported = true`, plus purged nested Ridge CV and a 17-node C++20 TA-Lib/Boolean Gate/LightGBM graph.
   - **News · Segregated Guardian polarity vs TLT** (`news_treasury_polarity`): 4,400 Guardian articles with segregated positive/negative lexicons + FRED `DGS20` + Tiingo `TLT`, holdout OOS R² `+4.08%`, Clark-West `p = 0.0443`, `edge_supported = true`, plus an unsegregated keyword-count negative control, 200-article review, and a 17-node C++20 NLP/TA-Lib/LightGBM graph.
   - **TLT · Rate attribution & Fed statements** (`tlt_news`): contemporaneous rate attribution, negative-control next-session statement count, FOMC statement review, and a 17-node C++20 TA-Lib/Crossover/NLP graph.
   - **Shipping · Maritime activity vs Brent** (`shipping_brent`): negative-control maritime study plus a 15-node C++20 TA-Lib/Crossover/LightGBM graph.
2. Click **Install & Open Project** to install all datasets, create the linked project, and display every linked graph under **Linked Research graphs** with one-click **Open on Canvas** buttons (or click **Open C++20 Graph** directly to run the native C++20 graph immediately without Docker). Installation never fetches providers or executes graphs automatically.
3. For the included output-formatting Python node, build the optional image in
   **Projects → Code → Build research runtime** using an existing Docker Linux
   engine. The supplied code only packages native prediction/contribution output
   for publication and plotting; no code authoring is required. The app does
   not substitute host execution if this runtime is missing.
4. Return to the graph. Select each source, **Match observation date**, native model,
   frozen prediction and output node. Read the fields and controls. **Match
   observation date** is an exact match on the declared observation key, without
   filling missing dates or asserting historical availability.
5. Choose **Run graph**. Under **Runs**, inspect completion or the exact failure
   for every node. Native C++ fits the declared models and scores unchanged
   coefficients. Read train/holdout row counts and compare the same targets.
6. Inspect the output **Data** table and **Chart**. Reopen its saved run, verify
   source hashes, then **Reproduce** the retained workflow. Opening or replaying
   the study does not fetch fresher sources.
7. Preserve this original run. To investigate a new lag, term set or date split,
   save a separate revision and record it as another trial; do not rewrite the
   original test after seeing the holdout.

![TLT workflow and saved holdout scatter after execution](images/study-tlt-workflow.jpg)

## Signal listeners and Windows notifications

1. Open **Listeners** in the navigation rail directly beneath **Research**.
2. Wire any source, indicator, model, statistics, vision, or logic nodes into a **Threshold Trigger** or **Condition Gate** and a **Windows Notification** node (or choose a starter graph from **Starter templates…**).
3. Click **Deploy Listener** on the toolbar to configure polling interval and alert cooldown, then start the background service under **Service & History**. Notifications are dispatched natively under the **QuantLab2** Windows AppUserModelID.
4. Click **Evaluate now** on any active listener card to run its node graph immediately and inspect the trigger status and alert history.

## Compute engine, GPU, and Python-to-C++20 configuration

1. Open **Setup** (`#settings`) and inspect the **Compute Engine, GPU & C++20 Compiler** card.
2. Adjust **Max CPU threads (OpenMP)**, **Max allowed memory (MB)**, and **GPU acceleration**
   (`Auto`, specific DXGI GPU adapter, or `CPU Only`), and keep automatic Python-to-C++20
   compilation enabled.
3. Click **Save compute budget**, then click **Run GPU vs CPU Benchmark** to measure
   1,000,000-path GBM simulation speed on your GPU versus multi-threaded CPU OpenMP.

### Pure-stock Technical Analysis pair: disproving beginner rules vs proving a 6-indicator ensemble

Install **both** `ta_beginner_crossover_disproved` and `ta_multi_indicator_stock_edge` from **Projects → Bundled end-to-end studies** to compare them apples-to-apples on the exact same 30 Dow-30 blue-chip US stocks (2012–2025, OHLCV only):

1. **Why subtract the 30-stock cross-sectional mean return?** Individual US stocks move heavily with broad market beta. Measuring each stock's 60-day return *relative* to the equal-weight 30-stock average removes market direction so the hypothesis test evaluates pure stock selection rather than rewarding a bull market.
2. **Run Study 5 (`ta_beginner_crossover_disproved`)**: Open the primary graph and inspect `compare_forecasts` (Clark-West & Diebold-Mariano) and `nested_walk_forward` (purged nested Ridge CV). Notice that all three textbook retail rules (`EMA 9/21` crossover, `RSI 14` 30/70, `MACD` sign) have training `p > 0.48`, produce negative out-of-sample R² (`-0.077%`, `Clark-West p = 0.646`, `edge_supported = false`), and worsen purged nested CV MSE (`+0.11%`). Open the companion **C++20 TA-Lib Beginner Rule Disproof** graph to see those exact indicators computed live on retained AAPL daily bars.
3. **Run Study 6 (`ta_multi_indicator_stock_edge`)**: Instead of binary triggers, this study combines six continuous, cross-sectionally z-scored OHLCV technical indicators grounded in behavioral finance and risk premia: **Donchian 52W-High Ratio** (anchoring), **Vol-Scaled 12–1m Momentum** (`ROC / NATR`), **Frog-in-the-Pan Path Continuity**, **Continuous EMA(50)/EMA(200) Spread**, **Bollinger Bandwidth (20)**, and **NATR(14)**.
   - Run the primary graph: frozen 2012–2019 coefficients deliver `OOS R² = +0.872%`, `Clark-West p = 0.00151`, `IC = +0.095`, directional accuracy `48.0% → 52.3%`, net L/S Sharpe `+0.56`, and Top-6 Long alpha `+7.65%/yr` on the untouched 2020–2025 holdout.
   - Run the **Strictly non-overlapping quarterly test** (`step = 60`, zero overlap): confirms the edge is not an overlapping-return artifact (`OOS R² = +1.341%`, `CW p = 0.0101`, `edge_supported = true`).
   - Run **Purged nested Ridge walk-forward** (`nested_research`): confirms rolling regularized refits beat baseline (`MSE 0.013327 → 0.013303`).
   - Run **C++20 6-Indicator Pure Technical Ensemble**: computes all six TA-Lib/Eigen indicators, Boost.Math regime statistics, and LightGBM regression natively without Docker.

![30 Dow-30 US Stocks: Beginner Retail Rules Disproved vs 6-Indicator Pure TA Proven Edge](images/study-stocks-ta-comparison.png)

![Pure OHLCV Indicator Mechanics on Retained Real AAPL Daily Bars (2020–2025)](images/study-stocks-ta-indicators.png)

![CFTC Wheat Crowding Empirical Scatter and 2024–2025 Holdout Forecast-Error Reduction](images/study-wheat-crowding-results.png)

![Guardian Macro News Polarity: Segregated Polarity vs Unsegregated Keyword-Count Control](images/study-news-polarity-results.png)

### TLT: rate attribution, published text and a CAD reporting lens

The stronger economic question is whether changes in long Treasury yields
associate negatively with contemporaneous TLT returns. The separate uncertain
question is whether fixed literal Federal Reserve statement features improve
next-session return prediction beyond the declared price/rate controls.

| Branch | Retained source and role | Inspect |
| --- | --- | --- |
| ETF | Tiingo TLT prices, adjusted prices, distributions and split fields | Distinguish price and distribution-adjusted return conventions; retain the input series definition. |
| Rates | FRED DGS10, DGS20 and DGS30 Treasury yields | Changes in yield units, alignment and unknown original publication clocks. |
| Published text | Federal Reserve policy statements | Original release evidence, literal count rules and retained source text; a term count is not consensus surprise or causal sentiment. |
| Currency | Bank of Canada USD/CAD | Quote direction and the separate conversion/attribution of a USD investment into CAD. |

The fixed plan trains on 2022–2023 and reserves 2024. Inspect the native fit's
coefficient signs and uncertainty, then the frozen holdout's baseline and
extended prediction errors. Attribution and prediction answer different
questions. Neither an expected negative rate coefficient nor a small forecast
error demonstrates a profitable future rule.

Use the initial **TLT · rate and price attribution** graph for the stronger
contemporaneous question. Its return target belongs to the same observation as
the rate change, so that fit must not be described as a forecast. Choose **TLT ·
incremental news prediction** separately for the uncertain next-session target.
Its training labels must mature before the 2024 holdout; the cross-year boundary
row is excluded rather than trained on a future holdout return.

On the text branch, inspect the fixed terms `inflation`, `restrictive`,
`increase`, `reduce` and `uncertainty` against the retained statement. Repeated
mentions do not have a calibrated economic magnitude. On the currency branch,
keep the USD result separate from the CAD conversion rather than calling an FX
move security-selection skill.

Open **TLT · review original Fed statements**. Select its 24-document source,
then **Extract terms and numbers** and **Run graph**. Inspect the actual source
text, document date, counted terms and number spans. This preview does not
automatically publish a reviewed financial quantity or treat the counts as a
trained sentiment model.

The retained extraction produces 145 numeric candidates across the 24
statements. For the source passage **0 to 1/4 percent**, select the candidate,
name the reviewed feature `federal_funds_upper_bound`, choose unit **percent**
and range value **High · 0.25**. One quarter of one percent is **0.25 percent**,
not 4 percent. Inspect the complete sentence before interpreting it. Entity
and date evidence remain **Unassigned** until you explicitly review them;
selecting the candidate does not publish it.

![Federal Reserve passage showing 0 to 1/4 percent selected for review](images/study-tlt-news-source.jpg)

![Reviewed High 0.25 percent range with unassigned entity and date evidence](images/study-tlt-news.jpg)

Record: source IDs/raw hashes ___; statement date/text ___; term rules ___;
training rows ___; holdout rows ___; attribution coefficient ___; baseline and
extended holdout errors ___; CAD conversion convention ___; replay ___ .

**Retained result.** The contemporaneous native graph trains on 494 observations
and evaluates 247 in 2024. Its training R² is 0.926112; the 20-year-yield
coefficient is −0.176771 per percentage point. The holdout RMSE is 0.00215594,
compared with 0.00220876 for the one-rate baseline. This supports the expected
same-session association in this sample. Its 0.941556 zero-return-baseline skill
is not ordinary mean-centered R², and the fit does not demonstrate a forecast.

The separate next-session news graph scores the same 247 held-out targets:
news-augmented RMSE 0.00893872 versus market-control baseline 0.00892846.
The extension is worse. Keep that negative result and the original term rules;
do not choose replacement words after reading the holdout.

![First-date TLT model contribution waterfall](images/study-tlt-contributions.jpg)

![TLT candlestick chart from retained OHLC fields](images/study-tlt-candles.jpg)

![TLT attribution results across 247 held-out 2024 sessions](images/study-tlt-attribution-results.png)

![Next-session Fed statement feature holdout error comparison](images/study-tlt-news-results.png)

For the CAD arithmetic, `r_CAD = r_USD + r_FX + r_USD × r_FX`, using the
Bank of Canada indicative daily-average CAD-per-USD series. It is not a
simultaneous executable closing FX rate. The 34 observations lacking an exact
date-matched FX pair remain missing rather than forward-filled.

### Panama Canal: shipping and weather against subsequent Brent prices

The uncertain directional hypothesis is that fewer Panama Canal transits
associate with a higher following-week Brent spot-price log return. The
comparison asks whether shipping and rainfall improve the declared lagged-oil
baseline on a frozen 2024 holdout, after fitting only 2023 outcomes.

![17-node Panama shipping study workflow and holdout scatter](images/study-shipping-workflow.jpg)

| Input or derived field | Construction and units |
| --- | --- |
| `transit_calls` | Sum seven reported daily IMF PortWatch `n_total` observations for Panama Canal `chokepoint2`; AIS-derived calls per UTC week. |
| `shipping_shock` | Negative log of current/prior weekly transit calls. A positive value denotes a decline in calls. |
| `rainfall_mm` / `rainfall_100mm` | Sum seven daily ERA5 precipitation values at the retained grid cell near Gatun Lake; model feature is that sum divided by 100. This is not a rain gauge or basin-average rainfall. |
| `brent_usd_per_barrel` | Last positive reported EIA/FRED Brent daily price within the week; require at least three reported prices. Holidays are not filled. |
| `brent_return` | Log of current/prior weekly Brent endpoint prices; baseline feature. |
| `next_brent_return` | Log of following/current weekly endpoints; future target, not a contemporaneous feature. |

There are 103 consecutive weekly study rows: 51 training and 52 holdout. Each
shipping/weather week requires all seven observations; missing days reject
rather than silently fill or discard weeks. The predeclared augmented fit uses
`brent_return`, `shipping_shock` and `rainfall_100mm`, an intercept and four HAC
lags. No alternative feature or lag is selected after inspecting the scores.

Select the joined source table and inspect a row's feature-week boundary,
`event_time` and `label_end`. `event_time` is the following/outcome-week start;
`label_end` is its exclusive end. The training outcomes end no later than the
first holdout start. These are calendar anchors, not invented information or
execution timestamps. Compare the baseline/augmented holdout MSE and MAE on the
same 52 targets, and read the fitted shipping coefficient sign. A contrary sign
or no holdout improvement is an admissible result.

Plot the saved holdout observations and both frozen predictions against time,
and inspect a predicted-versus-observed scatter on the same sample. The source
plot can show canal calls and rainfall separately; their different units should
not be mistaken for directly comparable magnitudes. Brent spot changes are not
the return of a futures contract, ETF or executed portfolio.

The supplied plot nodes provide a prediction scatter, prediction timeline,
complete holdout table and contribution waterfall. The table retains actual,
baseline and augmented predictions and the named model terms. The waterfall
uses the first holdout observation, fixed before inspecting performance;
its terms explain the fitted linear prediction, not an economic causal effect.

Record: raw file hashes ___; exact weekly rules ___; train/holdout boundaries
___; shipping coefficient and HAC uncertainty ___; baseline MSE/MAE ___;
augmented MSE/MAE ___; exclusions ___; replay ___ .

**Retained result.** On the 52 held-out weekly outcomes, the augmented RMSE is
0.03853700 versus lagged-oil baseline 0.03773651. The fitted shipping coefficient
is −0.136275, contrary to the predeclared positive direction. Directional
accuracy is 51.923% versus 50%, but the main error comparison is worse. This
fixed study does not support the hypothesis or its claimed predictive
improvement. It does not prove that every shipping feature or route is useless.

![Expanded 52-observation shipping holdout scatter](images/study-shipping-holdout.jpg)

![Panama canal transits, ERA5 rainfall, and 52-week Brent holdout error comparison](images/study-shipping-results.png)

### Publication checks and standalone copies

Both studies retain original capture times and unknown publication rather than
backdating current revised histories. Their explicit retrospective model mode
supports descriptive analysis; the strict historical-binding check must still
exclude or reject those observations. Even published statement release evidence
does not establish an immutable text-vintage archive for all other inputs.

The four saved workflows completed, reproduced and reopened with matching
retained results. Model-input strict historical checks remained blocked, and
the actual graph runs made no provider requests. See the
[validation receipt](../evidence/multisource-studies-validation.json) for source,
graph, native calculation and runtime bindings. Passing these software checks
does not turn the failed predictive extensions into accepted hypotheses.

The standalone bundles are
[`tlt_news.study.json`](../../examples/multisource/workflows/tlt_news.study.json),
[`shipping_brent.study.json`](../../examples/multisource/workflows/shipping_brent.study.json),
[`wheat_positioning.study.json`](../../examples/multisource/workflows/wheat_positioning.study.json)
and [`news_treasury_polarity.study.json`](../../examples/multisource/workflows/news_treasury_polarity.study.json).
The equivalent terminal command is:

```powershell
python -m quantlab `
  --home "build/real-study-state" `
  research-runtime --build

python examples/multisource/run_studies.py `
  --home "build/real-study-state" `
  --study shipping_brent `
  --run `
  --output "build/real-shipping-report.json"

python -m quantlab `
  --home "build/real-file-study" `
  research-runtime --build

python examples/multisource/run_studies.py `
  --home "build/real-file-study" `
  --workflow "examples/multisource/workflows/tlt_news.study.json" `
  --run `
  --output "build/real-tlt-report.json"
```

Omit `--run` to install without executing. Use either `--study` or `--workflow`,
not both; keep a separate home/report for each study. The build commands require an existing,
running Docker Linux engine and save a runtime receipt in the exact `--home`
used by the next run; a receipt in another workspace is not sufficient. File loading checks
the embedded checksum and exact version's retained inputs/controls before
creating state. With `--run`, the command executes all installed companion
graphs, checks actual replay, strict eligibility and cold reopening, then saves
the native metrics and project-linked evidence in its report. See the
[example instructions](../../examples/multisource/README.md). The synthetic
exercises later in this workbook retain their original scope.

## First canvas: retained data to a visible result

1. Open **Research → New** and enter a graph name beginning **SIMULATED** when
   using invented inputs. In **Project**, write the question and rejection rule.
2. Add **Saved dataset** and select a retained table, or **Import file**.
   Keep publication unknown unless the source supplies evidence. A
   source node can fetch fresh data later, but opening the graph does not fetch.
3. Add **Select fields**. Drag the dataset's **Data** socket to its dataset
   input. Choose actual columns in the inspector. **Check** identifies missing
   required selections before execution.
4. Add **Chart / map / globe** and connect the preparation's Data output to its
   Data input. Choose **Table** initially, then a compatible scatter/line/map
   and explicit field mappings. The single connection carries source hashes.
5. Choose **Save & run**, inspect **Runs**, then select the output node and
   inspect **Data / Chart**. Read exclusions and source clocks. Save the exact
   graph revision and reopen it from **Saved graphs…**.
6. Change one preparation setting. Its old output remains a labelled prior
   result, not a calculation under the changed controls. Save/run a new
   revision, then reopen either saved run to inspect its actual evidence.

Record: graph/revision ___; input/raw/record identities ___; selected fields
___; excluded rows ___; saved plot ___; original and changed run ___ .

## Add a native model without observation arrays

Search for **factor** or **factor_model** in **Add nodes**. Select **Use a saved
research dataset** and connect the prepared Data output. This removes the
hypothetical observation arrays. Complete **Saved data mapping**:

| Control | Choose from the retained table |
| --- | --- |
| Decision time | Qualified observation/decision timestamp |
| Feature / Features | Numeric values that could be known at that decision |
| Feature known at | Evidenced availability; preserve separate per-feature clocks where needed |
| Target / outcome | A separately defined realized outcome |
| Label maturity time | End of the forward outcome interval |
| Target known at | Publication/observation time of that realized outcome |
| Scoring cutoff | A qualified cutoff for an exploratory factor fit |

Keep the original nested/derived clocks; an earlier mapping cannot erase their
later or unknown dependencies. **factor** accepts one feature; **factor_model**
accepts several and checks equally spaced eligible observations for HAC
inference. Both are exploratory fits. Choose **nested_research** with declared
chronological inner/outer settings when testing predictive improvement.

Run **Check**, save and run the model. Inspect eligible counts, coefficient
units, residual diagnostics and acceptance. Repeat after deliberately using
unknown feature publication, features published after the decision, or fewer
than three mature factor-fit rows. A visible eligibility rejection is the
expected result; do not substitute zeros or relax clocks to make it pass.

**Run node + inputs** executes prerequisites, including any explicit Fetch
nodes. **Use saved inputs** executes one node against completed predecessor
outputs from the same graph revision. Open the intended **Runs → Saved runs…** entry
first. **Reproduce** checks its frozen workflow without collecting newer data.

## Start with a complete research record

Write one question before collecting data. Identify the product, exact listing
or contract, currency, observation frequency, decision time and execution time.
State the null hypothesis, training/holdout split, costs and rejection rule in
advance. Record every parameter trial, including failures.

| Record | Fill in before running |
| --- | --- |
| Hypothesis | What measurable relationship could be false? |
| Product | Symbol plus exchange/contract, multiplier, currency and dates |
| Source | Adapter ID, entitlement, raw snapshot and input hashes |
| Information clock | Observation date, evidenced availability and local receipt |
| Experimental rule | Features, parameters, baseline and validation windows |
| Rejection rule | Data failures, convergence failure, holdout failure or unstable result |
| Outcome | Receipt ID, warnings, archived replay and next investigation |

In the interface, use **Workflow** forms and Data wires for the study,
**Sources** to configure providers, **Projects** to compare/report retained
evidence, and **Tools → Runs** to inspect standalone calculations. Use
**Paper portfolios** only after a separately reviewed cash/share allocation.
The native IBKR connector currently supplies stock market data; it does not
download every option, futures or bond product used in these exercises.

## Shipping + news + satellite + earnings: a guided combined study

Prespecify one exposure and a later outcome. For example: do public port
activity, reviewed operating-news measures, a declared site statistic and
already-public earnings information improve a future-return baseline? Treat
that as an untested hypothesis. Port calls are not issuer revenue; NDVI is not
parking occupancy; a mentioned company is not an evidenced owner/operator.

Use separate preparation and analysis graphs if the branches would exceed the
20-node limit. Retained dataset outputs connect those graphs explicitly.

| Branch | Forms and controls | Check before joining |
| --- | --- | --- |
| Shipping | Save a bounded source selection or authorized export; select the actual activity measure, area and period | Units, regional/receiver coverage, revisions, observed known-from and public availability |
| News / filing | **Extract document text** where needed, then **Text features / review** with chosen text fields, company aliases and counted terms | Source document/page/span, duplicates, currency/unit/range, entity/date evidence; publish only reviewed selections |
| Satellite | Retain numeric AOI; **Spectral band summary** or **NDVI + quality mask** on calibrated same-scene/grid B04/B08 | Acquisition, scale/offset, masks, valid/excluded pixels and publication; no vehicle-count claim |
| Earnings | Select actual financial facts or review text evidence; preserve period/unit/amendment and release evidence | Upcoming calendar dates stay expected; fiscal period end is not release time |
| Outcome | Raw prices and **Returns / labels** with explicit forward direction/horizon, or a reviewed later outcome | Decision time, target publication and generated label end; no same-close look-ahead |

For each feature, use **Rename fields** to give the intended numeric measure
the common `value` name when needed. Use **Assert entity / feature labels** to
add a missing `entity_id` or `symbol`, a unique feature name and its reviewed
unit. Enter the evidence, when that assignment was known, and its publication
availability or unknown. Existing non-null labels cannot be silently replaced;
numeric data and source clocks cannot be assigned by this tool.

In the analysis graph:

1. Put the outcome's decision rows on the left of **Join by available time**.
   Connect the shipping feature table to its feature-table input and choose
   the same entity key on both sides.
2. Follow with **Rename fields**, mapping `features` to `shipping_features`.
   This preserves the complete nested values and clock evidence.
3. Repeat join → rename for `news_features`, `satellite_features` and
   `earnings_features`. Keep the protected source/assertion clock fields.
4. Connect the combined table to **factor_model** and map each nested feature
   value and its own availability, plus outcome/label clocks. Add a separate
   prespecified baseline or chronological validation branch.
5. Connect the same combined Data to a scatter/time chart. Map named fields;
   inspect the counts and masks. A visual association is not statistical or
   economic validation.
6. Save the graph/run, link its datasets/plots/workflow/model variants in
   **Projects**, save the project revision, compare and download its report.

An unknown-publication feature is excluded rather than treated as zero. A
future economic observation cannot join merely because it was pre-announced.
A later label assertion cannot make a feature eligible before that knowledge.
The free source history may not provide enough evidenced observations to fit a
causal historical model. Use explicitly simulated clocks for an arithmetic
exercise; do not call that result a real-data prediction. Preserve prospective
observations or documented as-issued evidence before making that claim.

Worksheet: issuer/exposure evidence ___; shipping measure/unit ___; article
deduplication ___; band/grid/mask ___; earnings fact/release ___; each feature's
clock ___; forward-label end ___; baseline/holdout ___; missing/ineligible rows
___; rejection decision ___ .

## Optional terminal companion: one retained project

Run the complete **SIMULATED** project from the application folder:

```powershell
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --output "build/research-tutorial.json"
```

1. Open **Projects** and reopen the report's `project_id`. The hypothesis, notes,
   invented site-to-issuer mapping and original dataset are retained together.
2. Inspect the prepared dataset: a three-row rolling activity mean excludes the
   current row; a one-row forward return is the future label. The leading
   warmup and trailing unavailable label are explicitly filtered, not zero-filled.
3. Inspect these bindings in the saved model runs:

   | Role | Fixture field |
   | --- | --- |
   | Decision | `event_time` |
   | Feature | `demand_mean` |
   | Feature publication | `demand_mean_available_at` |
   | Target | `future_return` |
   | Target publication | `future_return_available_at` |
   | Label maturity | `future_return_label_end` |

4. Compare the two `nested_research` receipts in the project. Each retains its
   prespecified regularization candidates, inner folds, training-only fitted
   transforms and outer predictions. The exploratory `factor` fit and manual
   half-cash `execution_backtest` are separate exercises; no synthetic result
   is evidence of alpha.
5. Open the saved Python, SQL and C++ drafts. They refer only to selected frozen
   inputs. The default runner does not execute Docker or publish an output.
6. Read every `checks` result in the report. Reopen the project and reproduce
   its preparation and native runs. The report keeps
   `economic_null_rejected:false`.

To execute code as well, explicitly build the optional image using an existing
Docker Linux engine, then run the same tutorial with `--with-runtime`:

```powershell
python -m quantlab --home "build/research-tutorial-state" research-runtime --build
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --with-runtime --output "build/research-tutorial-runtime.json"
```

This path executes all three languages without network access, checks artifact
bytes, publishes Python JSON and binds its new feature to a native factor fit.
Its `user_asserted` publication policy is deliberate because the fixture's
clocks are invented and reviewed. Use unknown publication for real outputs
without evidence. CSV publication needs explicit numeric/boolean column types;
it must not convert identifiers such as postal codes automatically.
The runner verifies code replay against its original image/recipe; a missing or
changed runtime rejects instead of falling back to host execution.

Worksheet: project ___; source/record hashes ___; preparation receipt ___;
feature clock ___; label end ___; holdout ___; compared variants ___;
source/artifact replay ___; rejected economic claim ___ .

## Optional terminal companion: six product exercises

The shipped runner creates hypothetical inputs, calls the registered native
models, saves receipts and replays them. It does not fetch a provider or submit
an order. Run from the application folder:

```powershell
python examples/tutorials/run_tutorials.py --all --home "build/tutorial-products-state" --output "build/tutorial-products.json"
```

For one product, replace `--all` with `--product stocks`, `options`, `forex`,
`futures`, `bonds` or `etfs`. Use a new report filename for each run. Read
`errors`, `runs` and `replay_matches` before interpreting the calculation.

## Stocks: does a fixed momentum rule survive a holdout?

Hypothesis: a prespecified moving-average family improves subsequent net returns
over a declared baseline. The synthetic exercise calls **walk_forward** and
**risk**; a positive synthetic result is not evidence for a real stock.

1. In **Workflow**, add **walk_forward** and **risk** from the model palette.
   Inspect the hypothetical windows, costs and units. For compatible retained
   prices choose **Use a saved research dataset** and connect Data; do not
   leave sample arrays active. The optional runner uses `--product stocks`.
2. Open its receipt IDs in **Runs**. Inspect training/test sizes, candidate
   windows, commission, slippage, price basis and the saved hypothesis.
3. Reproduce each receipt. Review drawdowns and the number of observations,
   including periods in which the rule did not hold shares.
4. For a real study, use an exact exchange/listing and reviewed adjusted history.
   Retain delisting/action limitations. Keep the feature observation before the
   execution price; do not assume a closing value was tradable before that close.
5. Freeze the candidate family before the holdout. Reject conclusions that
   depend on tuning the holdout, a surviving-stock-only universe or omitted costs.

Worksheet: baseline ___; training end ___; holdout end ___; total trials ___;
largest drawdown ___; cost assumptions ___; rejection decision ___ .

## Options: what changes when exercise and model assumptions change?

Hypothesis: early exercise and input uncertainty explain the difference between
two model values. The synthetic exercise compares **pricing**, **binomial** and
**portfolio_revalue** contracts.

1. In **Workflow**, add **pricing**, **binomial** and **portfolio_revalue**.
   Enter the same hypothetical contract and carry conventions in their forms.
   The optional runner uses `--product options` for a repeatable comparison.
2. In **Options**, load the same European pricing sample and save a new receipt.
   Keep option side, strike, spot, maturity, volatility, dividend and rate units
   identical when comparing methods.
3. Change only the exercise treatment in the tree. Refine the step count and
   inspect numerical stability before attributing a difference to early exercise.
4. A real option study needs the exact expiry, strike, call/put, multiplier,
   exercise style, timestamped bid/ask and underlying quote. Do not compare a
   European model value to an American premium without the convention review.
5. Reject an apparent mispricing that falls inside spread/input/model uncertainty
   or depends on a stale quote. This exercise does not book an option paper ledger.

Worksheet: contract ___; quote time ___; bid/ask ___; exercise convention ___;
input sensitivity ___; refinement result ___; interpretation ___ .

## Forex: distinguish mean reversion from a CAD reporting effect

Hypothesis: a training-window stationary deviation has better held-out forecast
error than the prespecified random-walk baseline. The synthetic exercise uses
**stationarity**, **ou_model**, currency consolidation and FX attribution.

1. In **Workflow**, add **stationarity** and **ou_model** with compatible saved
   data or explicit hypothetical values. Read the quote direction: CAD per USD.
   The optional runner uses `--product forex`.
2. Inspect the training-only stationarity test, its null and lag selection.
3. Inspect the frozen OU fit and holdout forecast errors; do not refit its
   parameters or choose a new cutoff after viewing that holdout.
4. In **Currencies**, distinguish local asset P&L, translation P&L and their
   interaction. A CAD reporting gain is not automatically an FX trading signal.
5. For real FX data, align timestamps, calendars and the direction of every rate.
   Indicative central-bank rates are not executable broker quotes. Include spread
   and financing assumptions in any subsequent trading simulation.

Worksheet: rate direction ___; stationarity null ___; lag rule ___;
training cutoff ___; holdout baseline ___; currency attribution ___ .

## Futures: do a forward-option calculation and a hedge calculation agree in units?

The runnable futures exercise prices a hypothetical European forward option with
**option_models / Black76**, estimates a **factor** hedge relationship and
examines a supplied **execution_model** contract.

1. In **Workflow**, add **option_models** with Black76 selected, **factor** and
   **execution_model**. Inspect forward, discount factor, maturity and units.
   The optional runner uses `--product futures`.
2. In the hedge regression, align spot/futures changes in compatible monetary
   units. Inspect whether the returned coefficient is per price point or per
   unit of cash exposure before multiplying by a contract count.
3. For actual contracts, record the exchange, expiry, multiplier, tick value,
   settlement currency and roll rule. A continuous history is a constructed
   series; document every adjustment and avoid trading a synthetic roll price.
4. Evaluate a frozen hedge on a later period and stress basis instability.
   Reject a conclusion that ignores rolls, gaps, costs or contract multipliers.
5. The cash/share paper ledger does not implement daily futures variation margin.
   These are model/research exercises, not a futures custody or broker-order flow.

Worksheet: contract ___; point value ___; roll rule ___; hedge units ___;
holdout period ___; basis risk ___; margin limitation acknowledged ___ .

## Bonds: reconcile cashflows, discounting and curve-shock risk

The runnable bond exercise values supplied cashflows with **bond**, then reprices
the same cashflows under a +100 bp continuous-zero curve shift.

1. In **Workflow**, add **bond**; inspect payment amounts, settlement-relative
   times, discount factors and supplied accrued interest. Retain a separately
   declared shifted variant. The optional runner uses `--product bonds`.
2. Reproduce the baseline and shifted receipts. Compare the full price change
   with the baseline DV01 approximation, including its sign and unit scale.
3. For a real bond, verify identifier, currency, settlement, coupon schedule,
   day count, business-day treatment, redemption and clean/dirty quote convention.
4. Choose a curve consistent with the question. Government zero curves are not
   silently interchangeable with an OIS or issuer-credit discount curve.
5. Reject comparisons that mix percentage-of-par and cash prices, omit accrued
   interest or invent a missing historical fixing. Bond custody, accrued coupon
   books and broker balances are outside the cash/share paper ledger.

Worksheet: identifier ___; settlement ___; par basis ___; accrued ___;
curve source/date ___; full repricing change ___; DV01 approximation ___ .

## ETFs: test delayed rebalancing and estimate covariance on training data

The runnable ETF exercise uses **multi_asset_backtest** with an explicit
one-observation execution lag and **covariance_model** on training returns.

1. In **Workflow**, add **multi_asset_backtest** and **covariance_model**.
   Inspect target weights, cash allocation, availability indices, execution lag,
   fees and final liquidation. The optional runner uses `--product etfs`.
2. Confirm each target decision precedes its execution. Reproduce the receipt.
3. For actual ETFs, retain fund identity and distributions, splits, currencies,
   inception/closure dates and price adjustments. A modern fund list is not a
   survivorship-free historical universe.
4. Fit covariance/shrinkage on training observations only. Evaluate allocation
   sensitivity and holdout turnover without optimizing the final test window.
5. A reviewed long-only cash/share allocation can be entered into **Paper
   portfolios**. Inspect the exact frozen rebalance preview before committing;
   a paper event does not send a broker order.

Worksheet: fund universe/date ___; price basis ___; lag ___; costs ___;
cash weight ___; training covariance window ___; paper receipt ___ .

## Shipping: connect source clocks to the return being tested

The separate [shipping exercise](../../examples/shipping/README.md) builds 48
simulated decision/return intervals, fits native C++ regression on 32 periods,
scores 16 holdout periods and verifies archived replay:

```powershell
python examples/shipping/run_shipping_tutorial.py --home "build/shipping-tutorial-state" --output "build/shipping-tutorial.json"
```

For actual observations, configure `imf_portwatch` in **Sources** and inspect this
bounded catalog request before fetching:

```json
{"port_id":"port1350","start":"2026-11-20","end":"2026-11-27","metric":"portcalls_cargo"}
```

Save the returned snapshot and link it to the project. The Vancouver port series
measures the selected PortWatch activity metric, not a transport issuer's
revenues. A current revised history pull has no demonstrated historical release
vintage; it cannot be inserted into earlier trading decisions. Keep the port,
facility, operator and issuer mappings explicit and evaluate a later outcome
only after the retained information became eligible.

### Roads: separate volumes, work zones and camera pixels

Use `us_road_activity` for official 2024 HPMS annual road-section activity:

```json
{"mode":"segments","state_fips":"36","bbox":[-74.01,40.7,-74.0,40.71],"limit":2,"offset":0}
```

Inspect geometry, reported year, vehicle/day units, missing values and paging.
Adjacent segments may repeat AADT; do not sum them into unique regional trips.
For current public roadway observations, `caltrans` supports
`{"mode":"cameras","district":3,"limit":5}`. Choose a returned current
camera identity for `camera_image`; do not invent a camera URL. Other supported
state feeds have their own key and view identities. WZDx work zones are events,
not measured vehicle counts. A camera still's local retrieval time is known;
its actual capture clock may remain unknown. Retain pixels and script hashes
if you build a count, then label and validate it independently before linking
it to an issuer outcome.

### Aviation: positions and monthly activity answer different questions

`adsb_lol` supports a bounded area sample such as
`{"latitude":40.7,"longitude":-74.0,"radius_nm":25,"limit":10}`.
`faa_nas_status` provides reported airport disruptions, and
`bts_transportation` provides selected monthly national transport measures.
Link the exact source receipt, units and clocks. Receiver coverage, an aircraft
position and an airport notice are not complete passenger, cargo or movement
counts. Revised monthly history has no proven original publication vintage.
Use aggregate area/period features and a documented airport/operator/issuer
mapping; no source card supplies that business exposure automatically.

## Alternative-data studies to design and test

The following are **proposed research designs**. They are not completed economic
backtests and have no success or profitability claim. Start with a bounded source
request, inspect the saved record clock, then construct the declared native model
inputs. Generic import or a catalog card alone is not provider verification.

### Weather and energy demand

Question: do prespecified heating/cooling anomalies improve later demand or
energy-equity forecasts over a seasonal baseline? Use NOAA observations, EIA
series and an appropriate reviewed product price. Record station/location,
observation period, release/revision availability and the decision cutoff. Fit
the baseline and candidate on training data, then compare frozen forecasts on
the holdout. A current revised weather history is not automatically an archived
weather forecast available to a past trader.

### Energy inventories and commodity exposures

Question: are returns after an EIA release related to the previously defined
inventory surprise? Preserve the actual release timestamp and a genuinely
pre-release expectation; an ex-post mean is not a market expectation. Use
**event_study** only after aligning nonoverlapping event windows and a justified
abnormal-return benchmark. Futures contracts require explicit expiry/roll rules.

### Hiring and company demand

Question: do changes in an industry hiring measure precede reported demand?
Use a permitted Indeed Hiring Lab export, official labor series and reviewed
issuer reports. Distinguish aggregate hiring activity from a company's complete
vacancy population. Define publication vintages and issuer/industry mappings,
then test a frozen lag with **factor**; do not convert a website observation
date into a historical release time.

### Procurement and supplier revenues

Question: does newly public contract-award exposure explain later supplier
revenue changes? Use USAspending or a permitted CanadaBuys export and SEC/issuer
fundamentals. Resolve subsidiaries and amendments. Award amount is not recognized
revenue or immediate cash. Features must use the public award information known
at the decision time; evaluate later reports without backfilling revised awards.

### Filings and fundamentals

Question: does a newly filed margin or cashflow change add information beyond a
prespecified baseline? Use SEC submissions and XBRL facts, keeping accession,
form, period, unit and amendment lineage. A fiscal quarter end is not the filing
publication time. Preserve first-known and revised facts separately, then align
returns after the public timestamp. Ownership forms need their own supported
parser/export; a company-facts endpoint does not imply Form 4/13F coverage.

### News and attention

Question: does a fixed, deduplicated event/topic count precede a defined return
window? Use bounded GDELT/Finnhub or another permitted source and retain original
links, timestamps and language/filter rules. Article discovery is not licensed
full-text access. Freeze tagging and deduplication before evaluation; account
for repeated stories, deleted material, bots and changing source coverage.
Use **Text features / review** to count explicit terms/company aliases or
extract reviewed numbers without custom code. Retain the exact preview and
publication selections. Current article APIs are not a complete as-issued news
archive, and article metadata does not grant access to licensed full text.

### Satellite and location activity

Question: can a declared imagery-derived aggregate explain a later official
activity measure? Record sensor, tile, acquisition time, processing/publication
time, cloud filtering, geometry and the counting script version. Test against
an independent labelled sample before using the series financially. Free
Sentinel/Landsat images are not reliable individual parking-lot car counters;
high-resolution commercial imagery is a separate product/entitlement. A map
preview is not a verified extraction pipeline or a measured customer count.

Start with a bounded `copernicus` or `landsat` catalog search, for example:

```json
{"mode":"search","bbox":[-79.5,43.5,-79.2,43.8],"start":"2024-01-01","end":"2024-02-01","limit":2}
```

Search metadata is not image data. Select an actual returned scene/collection
and approved asset for `mode:"asset"`; default `asset:"thumbnail"` is a preview,
with a bounded download and no inferred pixel transform. The `nasa_earthdata`
image mode can retain a bounded GIBS map image. For the built-in numerical route,
use the documented Planetary Computer spectral AOI mode and retain the exact
band/calibration metadata, then connect **Spectral band summary** or **NDVI +
quality mask**. Read [satellite ingestion](../SATELLITE_DATA.md) and
[raster features](../RASTER_FEATURES.md). Neither built-in measures cars or
georeferences a thumbnail by guessing from its footprint. Additional image
research can use the optional custom-code node and pinned image/GIS libraries;
it is not required for those standard statistics. Record cloud filtering,
scale and labelled error before testing any demand hypothesis.

## Review, retain and decide

For each exercise, retain the raw inputs, exact model parameters, transformation
script, information-clock decisions, receipt ID and replay result. Record the
baseline, chronological holdout, all trials and rejection decision. Diagnose
bad data or a failed numerical acceptance flag before repeating optimization.

Use a paper portfolio only for the implemented accounting scope. Supported SMA
rules can export to TradingView Pine v6 or read-only IBKR/Questrade signal scripts;
the other hypotheses in this workbook are not automatically translated into
those languages. No export or tutorial submits a live order.
Arbitrary retained Python/SQL/C++ code and artifacts can be downloaded as files;
that does not make arbitrary hypotheses losslessly translatable to Pine or a
broker execution API.
For a different saved model's already-reviewed target table, **Projects →
Export signals** packages a bounded frozen replay with mapped effective and
known-at times. It does not translate the model or produce new live forecasts.
For repetition, **Projects → Recurring runs** saves a paused schedule by
default. Review its fixed workflow/project, use **Run once now**, inspect the
job, then deliberately **Enable** or **Pause**. Only explicit Fetch nodes obtain
fresh provider data, and the local worker must remain open.

The [research manual](RESEARCH_MANUAL.md) expands the product conventions and
experimental sequence. The [reference](REFERENCE_MANUAL.md) contains every live
method/source contract and the complete offline tour. The
[original-plan coverage audit](../DATA_SOURCE_COVERAGE.md) separates actual
provider adapters, supported imports, candidates and factual source limitations.
