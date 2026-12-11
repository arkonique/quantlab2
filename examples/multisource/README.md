# Real multi-source studies

These examples include bounded, retained observations and populated workflows.
They use real source values, not invented market history. Their original plans,
provider responses, normalized records and transformation hashes are retained.
Installing or replaying them makes no provider request and does not ask for a key. EIA, FRED, Tiingo, CFTC, and The Guardian required API keys when those retained series were collected.
No example places an order.

The measured write-up of every bundled study is the [case studies manual](../../docs/manuals/CASE_STUDIES.md). This folder keeps the retained files. All eight studies install from **Projects → Bundled end-to-end studies**.

| Study | Question and sources | Fixed split |
| --- | --- | --- |
| `tlt_news` | Explain TLT returns with long Treasury-rate changes; test whether literal Federal Reserve statement features add next-session information. Tiingo prices/distributions, FRED Treasury rates, published Federal Reserve statements and Bank of Canada USD/CAD support price, text, rates and currency checks. | 2022–2023 training; 2024 holdout |
| `shipping_brent` | Do falling Panama Canal transits associate with higher subsequent Brent spot-price changes and improve a lagged-oil baseline? IMF PortWatch, Open-Meteo/ECMWF ERA5 precipitation near Gatun Lake and EIA Brent prices distributed by FRED. | 2023 training outcomes; 2024 holdout |
| `wheat_positioning` | Does extreme Managed-Money speculative crowding in CFTC CBOT Wheat futures predict lower subsequent 4-week WEAT ETF returns and beat a lagged-return baseline? CFTC Disaggregated COT, Open-Meteo/ECMWF ERA5 Kansas Plains weather and Tiingo WEAT adjusted prices. | 2015–2023 training; 2024–2025 holdout |
| `news_treasury_polarity` | Does segregating The Guardian business-press text into positive growth/easing versus negative macro-stress polarity predict subsequent 2-week TLT returns beyond lagged returns and 20-year Treasury yield changes, while unsegregated keyword volume fails? The Guardian Content API (4,400 articles), FRED DGS20 and Tiingo TLT adjusted prices. | 2015–2023 training; 2024–2025 holdout |
| `ta_beginner_crossover_disproved` | Do retail binary signals (EMA 9/21 crossover, RSI 14 30/70, MACD sign) beat a lagged-return baseline on 30 real Dow-30 US stocks? Yahoo Finance adjusted OHLCV. | 2012–2019 training; 2020–2025 holdout |
| `ta_multi_indicator_stock_edge` | Does a cross-sectionally standardized 6-indicator pure technical ensemble beat the baseline on the exact same 30 Dow-30 stocks? Yahoo Finance adjusted OHLCV. | 2012–2019 training; 2020–2025 holdout |
| `oil_volatility_multisource` | Do EIA physical crude & Cushing inventories, FRED CBOE OVX & BAA10Y credit spreads, Tiingo USO Parkinson intraday range, and CFTC WTI positioning forecast 21-trading-day crude oil realized volatility out of sample beyond both HAR-RV and HAR-RV + OVX? EIA API v2, FRED API, Tiingo EOD API, and CFTC COT API (2010–2026). | 2015–2021 training; 2022–2026 holdout |
| `qqq_cash_regime` | Do FRED CBOE VXN, VIX/VXV term-structure slope, VXN/VIX tech spread, and Tiingo QQQ intraday Parkinson range forecast 21-trading-day QQQ volatility beyond both HAR-RV and HAR-RV + VXN—and drive a zero-margin QQQ/SHY retail cash-account Signal & Metric Listener? Tiingo EOD API (`QQQ`, `SHY`) and FRED API (`VXNCLS`, `VIXCLS`, `VXVCLS`, 2007–2026). | 2009–2021 training; 2022–2026 holdout |

## Open and run in Workflow

1. Open **Workflow → Templates → Bundled studies** at the bottom of the node
   library. On an empty canvas, **Open bundled study** reaches the same dialog.
   Read the selected study's question,
   sources, requirements and clock limitations in **Bundled studies**.
2. Choose **Install & open study**. This installs the bundled data and a populated
   saved graph in this workspace; it does not run the graph. Your current draft
   is preserved. Installation creates local dataset/graph identities rather
   than relying on another workstation's saved IDs.
   TLT installs five datasets and three saved workflows: **TLT · rate and price
   attribution**, **TLT · incremental news prediction** and **TLT · review
   original Fed statements**. Choose companions under **Saved graphs…**. The
   shipping study installs three datasets and one 17-node workflow.
   `wheat_positioning` installs three datasets and two saved workflows: **CBOT
   wheat positioning crowding and subsequent WEAT prices** (18 nodes including
   native C++ `forecast_comparison`) and **purged nested Ridge walk-forward**
   (7 nodes). `news_treasury_polarity` installs four datasets and three saved
   workflows: **Segregated macro-news polarity and subsequent TLT returns**
   (18 nodes), **TLT · unsegregated keyword-count control** (18 nodes) and
   **Guardian · review segregated macro-news polarity** (using directional
   `positive_terms` / `negative_terms` in `text_features`).
   To return to the draft you left, choose **••• → Restore previous draft**.

   ![Bundled studies menu and installed shipping workflow with holdout scatter](../../docs/manuals/images/study-shipping-workflow.jpg)
3. If the study lists the research runtime as a requirement, open **Projects →
   Code → Build research runtime** using an existing Docker Linux engine. The
   graph's short supplied Python step only arranges native predictions and
   contributions for publication/charts; you do not have to author that code.
   Native C++ performs the model fit, frozen-coefficient predictions and metrics.
4. Return to the installed graph. Inspect its source nodes and native controls,
   then choose **Run graph**. Opening a graph or installing a study does not
   execute it. Missing runtime or failed nodes remain explicit failures.
5. Inspect **Runs**, the native baseline/augmented outputs, the published output
   table and **Chart**. Compare the same held-out observations. A plot or exact
   replay alone does not establish useful prediction.
   Select its scatter, timeline, table or contribution-waterfall node to inspect
   that saved view. The waterfall shows the first held-out observation's model
   contributions, chosen by date rather than by performance.
6. Save the run/project evidence and use **Reproduce** for its retained workflow.
   Preserve the unchanged study before making a separate revised trial.

Standalone workflow bundles are in
[`workflows/tlt_news.study.json`](workflows/tlt_news.study.json),
[`workflows/shipping_brent.study.json`](workflows/shipping_brent.study.json),
[`workflows/wheat_positioning.study.json`](workflows/wheat_positioning.study.json),
[`workflows/news_treasury_polarity.study.json`](workflows/news_treasury_polarity.study.json),
[`workflows/ta_beginner_crossover_disproved.study.json`](workflows/ta_beginner_crossover_disproved.study.json),
[`workflows/ta_multi_indicator_stock_edge.study.json`](workflows/ta_multi_indicator_stock_edge.study.json),
[`workflows/oil_volatility_multisource.study.json`](workflows/oil_volatility_multisource.study.json), and
[`workflows/qqq_cash_regime.study.json`](workflows/qqq_cash_regime.study.json).
They bind the retained inputs and supplied processing steps. Ordinary graph
exports without a study bundle do not contain copies of their datasets.

## Terminal equivalent

From the application directory, use a separate state directory and a new report
filename. Installation and execution are separate:

```powershell
python examples/multisource/run_studies.py `
  --home "build/real-study-state" `
  --study tlt_news

python -m quantlab `
  --home "build/real-shipping-state" `
  research-runtime --build

python examples/multisource/run_studies.py `
  --home "build/real-shipping-state" `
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

Use either `--study` or `--workflow`, not both. File loading checks the embedded
checksum and the exact source inputs/controls for this application version
before creating study state; changing a parameter and recomputing that checksum
does not silently become the shipped study. Create a separately labelled trial
for your own changes.

The build commands require an existing, running Docker Linux engine. They save
the runtime receipt in the same `--home` used by the following study run; a
receipt in another workspace is not sufficient. With `--run`, the command executes **all** workflows installed by
the selected study, replays them, checks cold reopening and strict historical
eligibility, and links their evidence into the project. Its report contains the
native metrics, source/graph/run identities and those check results. Omitting
`--run` installs without executing. Do not overwrite the original report after
changing a feature or fitting window.

## Results from the retained studies

All four installed workflows completed, reproduced and reopened with matching
retained results. Their runs made zero provider requests. The strict historical
binding rejected the unknown-publication model inputs. Numerical completion
does not mean a proposed economic relationship passed its test.

| Test | Frozen result | Interpretation |
| --- | --- | --- |
| TLT contemporaneous rate attribution | 494 training observations, training R² **0.926112**; 20-year-yield coefficient **−0.176771 per percentage point**. On 247 held-out observations, two-rate RMSE **0.00215594** and one-rate RMSE **0.00220876**. Holdout R² versus a zero return is **+0.941556** (two-rate) and **+0.938657** (one-rate). Direction is **91.1%**. Pearson correlation is **+0.973**. | This is a strong description of the same session. It is not a next-session forecast. |
| TLT incremental statement features | 247 held-out observations: statement-count RMSE **0.00893872**, market-control RMSE **0.00892846**. R² versus a zero return is **−0.00918** and **−0.00687**. Direction is **45.7%** and **47.4%**. | Neither forecast is useful. Both are worse than predicting a zero return. |
| Panama shipping and Brent | 51 training/52 held-out weeks: augmented RMSE **0.03853700**, lagged-oil baseline **0.03773651**. R² versus a zero forecast is **−0.03777** (augmented) and **+0.00489** (baseline). Shipping coefficient **−0.136275**, against the prespecified positive direction. Directional accuracy **51.92%** versus **50%**. | Not supported, and not a useful predictor. The shipping model is worse than predicting zero. |
| CBOT wheat crowding (`wheat_positioning`) | 465 training / 101 held-out weeks: crowding coefficient **−0.01441** (Newey-West HAC(4) t = **−3.211**, p = **0.00132**). Holdout RMSE **0.052865** vs lagged-return baseline **0.056905** (**−7.10%** error; OOS R² vs baseline **+0.1370**). R² versus a zero forecast is **+0.1620** for the crowding model and **+0.0290** for the lag. R² versus this holdout's own mean is **+0.1101** and **−0.0311**. Direction **65.35%** vs **60.40%**. Pearson IC **+0.3345**. Clark-West HAC(4) p = **0.03077**. `edge_supported = true`. The scored regression is lag plus crowding. Drought is not in that regression. | **Supported, with moderate standalone skill on this sample.** RMSE is still 0.053 in decimal 4-week return. |
| Segregated macro-news polarity (`news_treasury_polarity`) | 435 training / 96 held-out weeks: polarity coefficient **+0.00974** (HAC(2) t = **+2.175**, p = **0.02962**). Holdout RMSE **0.023761** vs baseline **0.024261** (**−2.06%**; OOS R² vs baseline **+0.0408**). R² versus a zero forecast is **+0.0463** for polarity and **+0.0057** for the baseline. Direction **59.38%** vs **56.25%**. Pearson IC **+0.2416**. Clark-West HAC(2) p = **0.04425**. `edge_supported = true`. | **A relative edge, not a useful predictor.** Beating the baseline by this margin leaves a weak forecast of two-week TLT returns. |
| Unsegregated keyword-count control (`news_treasury_polarity`) | Same 435 / 96 weeks: holdout RMSE **0.024354** vs baseline **0.024261** (**+0.39%** worse; OOS R² vs baseline **−0.0077**). R² versus a zero forecast is **−0.0019**. Clark-West HAC(2) p = **0.87175**. `edge_supported = false`. | **Not supported.** Worse than the baseline and worse than predicting zero. |
| Crude oil multi-source volatility (`oil_volatility_multisource`) | 361 training / 216 held-out weeks (2022–2026): standalone R² vs holdout mean **+40.72%** (+95.87% vs zero, Pearson IC **+0.645**). Beats HAR-RV by **+28.77%** (CW p = **0.00230**) and beats `HAR-RV + OVX` referee by **+8.20%** (CW p = **0.00189**) across all 5 split years 2020–2024; 25% vol-managed USO achieves **24.91%** vol and **3.03** kurtosis. | **Strongly supported.** High standalone volatility accuracy across four API sources. |
| Nasdaq-100 (`QQQ`) cash-account risk regimes (`qqq_cash_regime`) | 674 training / 252 held-out weeks (2022–2026): standalone R² vs holdout mean **+43.36%** (+97.07% vs zero, Spearman IC **+0.692**). Beats HAR-RV by **+19.21%** (CW p < **0.00001**) and beats `HAR-RV + VXN` referee by **+7.71%** (CW p = **0.00326**) across all 6 split years 2019–2024 plus strict zero-overlap 5-week spacing (`0/186` overlap, `R² = +41.34%`, `IC = +0.700`, `CW p = 0.0217`). Zero-margin `QQQ/SHY` 3-State Signal Listener cuts max drawdown from **−31.43%** to **−18.20%** (Calmar **0.50**). | **Strongly supported.** Retail non-margin cash-account strategy with deploy-ready Signal & Metric Listener. |

RMSE uses decimal-return units. R² versus a zero forecast is
`1 - SSE(model) / SSE(a forecast of 0)`. R² versus the holdout mean uses that
sample's own mean, which was not known in advance. TLT's attribution skill
**0.941556** is the same-session two-rate model versus a zero return, not a
next-session forecast. Its return series includes the retained
distribution/adjustment convention. The [validation receipt](../../docs/evidence/multisource-studies-validation.json)
binds these results to the actual graph/native/runtime/source receipts.

![Retained TLT rate attribution and 2024 holdout](../../docs/manuals/images/study-tlt-attribution-results.png)

![Retained TLT statement-feature holdout comparison](../../docs/manuals/images/study-tlt-news-results.png)

![Retained Panama shipping, rainfall, and Brent holdout comparison](../../docs/manuals/images/study-shipping-results.png)

## Shipping input coverage and identities

The shipped inputs cover **2022-12-19 through 2024-12-29**. The December 2022
observations supply the initial weekly lags. The study begins with the
2023-01-02 feature week. It preserves all daily records, including unreported
Brent values, before applying the declared complete-week rules.

| Source file | Retained rows | Input SHA-256 prefix | Derived field |
| --- | --- | --- | --- |
| [`shipping/panama-transits.json`](shipping/panama-transits.json) | 742 daily transit records | `e791eceed0185d6e3` | `shipping_shock = -log(weekly_calls / prior_weekly_calls)` |
| [`shipping/gatun-weather.json`](shipping/gatun-weather.json) | 742 daily precipitation records | `2a049430aad84571` | `rainfall_100mm = weekly_precipitation_mm / 100` |
| [`shipping/brent-oil.json`](shipping/brent-oil.json) | 530 dated price records, including missing reported values | `42073d01e194097f` | Weekly endpoint log changes; the next endpoint change is the target. |

The fixed [plan](shipping/plan.json) has SHA-256
`62eeb99338c4d73772df607f7b06ca8497e99b345da484f0e04bba3ed302fb68`.
The [builder](shipping_study.py) rejects changed input bytes, checks normalized
values against the original responses and exposes full `input_sha256` and
canonical `original_raw_sha256` for every source. The standalone study bundle
retains those complete hashes; the abbreviated values above are identifiers,
not replacements for an integrity check. None contains API credentials.

## What the clocks allow

The main fits are **retrospective current-vintage studies**. Market/yield/FX,
PortWatch and weather observations lack evidenced historical publication times;
their capture dates are retained as retrieval knowledge, not backdated as
publication. Fed statements have announced release evidence, while the fetched
text is not an immutable historical text-vintage archive.

**Match observation date** (`observation_join`) matches the declared observation key exactly. It does not
make a historical as-of claim or fill missing dates. The explicit retrospective
model mode keeps unknown clocks visible. A separate strict historical-binding
check must exclude or reject those ineligible histories; a successful
retrospective fit does not override it.

The TLT rate attribution is a contemporaneous association, not a forecast. Its
news extension tests a separate future target. The shipping study uses Brent
spot-price log changes, not executable futures or ETF returns. Neither study
establishes causation, trading profitability or suitability for an account.

The TLT text workflow separately exposes 24 real Federal Reserve statements.
Run its **Extract terms and numbers** preview and inspect literal counts and
source spans. Publishing a reviewed numeric interpretation remains a separate
decision; the preview does not certify accounting facts or sentiment.
Its 145 numeric candidates include **0 to 1/4 percent**: the reviewed high
endpoint is **0.25 percent**. The demonstrated `federal_funds_upper_bound`
selection remains unpublished with entity/date evidence unassigned.

![Federal Reserve source passage and fractional-percent candidate selected for review](../../docs/manuals/images/study-tlt-news-source.jpg)

![Reviewed High 0.25 percent range with unassigned entity and date evidence](../../docs/manuals/images/study-tlt-news.jpg)

The [case studies](../../docs/manuals/CASE_STUDIES.md) record the aim, hypothesis, procedure, results, implementation, and conclusion. The [tutorial workbook](../../docs/manuals/TUTORIAL_WORKBOOK.md) is the install-and-run exercise. The [research manual](../../docs/manuals/RESEARCH_MANUAL.md) separates numerical replay, descriptive evidence, and a tradable prediction.
