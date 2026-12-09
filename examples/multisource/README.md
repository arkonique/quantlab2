# Real multi-source studies

These examples include bounded, retained observations and populated workflows.
They use real source values, not invented market history. Their original plans,
provider responses, normalized records and transformation hashes are retained.
Installing or replaying them makes no provider request and needs no API keys.
No example places an order.

| Study | Question and sources | Fixed split |
| --- | --- | --- |
| `tlt_news` | Explain TLT returns with long Treasury-rate changes; test whether literal Federal Reserve statement features add next-session information. Tiingo prices/distributions, FRED Treasury rates, published Federal Reserve statements and Bank of Canada USD/CAD support price, text, rates and currency checks. | 2022–2023 training; 2024 holdout |
| `shipping_brent` | Do falling Panama Canal transits associate with higher subsequent Brent spot-price changes and improve a lagged-oil baseline? IMF PortWatch, Open-Meteo/ECMWF ERA5 precipitation near Gatun Lake and EIA Brent prices distributed by FRED. | 2023 training outcomes; 2024 holdout |
| `wheat_positioning` | Does extreme Managed-Money speculative crowding in CFTC CBOT Wheat futures predict lower subsequent 4-week WEAT ETF returns and beat a lagged-return baseline? CFTC Disaggregated COT, Open-Meteo/ECMWF ERA5 Kansas Plains weather and Tiingo WEAT adjusted prices. | 2015–2023 training; 2024–2025 holdout |
| `news_treasury_polarity` | Does segregating The Guardian business-press text into positive growth/easing versus negative macro-stress polarity predict subsequent 2-week TLT returns beyond lagged returns and 20-year Treasury yield changes, while unsegregated keyword volume fails? The Guardian Content API (4,400 articles), FRED DGS20 and Tiingo TLT adjusted prices. | 2015–2023 training; 2024–2025 holdout |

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

   ![Actual web dashboard: Templates contains Bundled studies; the installed shipping graph and saved scatter remain visible.](../../docs/manuals/images/study-shipping-workflow.jpg)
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
[`workflows/wheat_positioning.study.json`](workflows/wheat_positioning.study.json) and
[`workflows/news_treasury_polarity.study.json`](workflows/news_treasury_polarity.study.json).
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
| TLT contemporaneous rate attribution | 494 training observations, training R² **0.926112**; 20-year-yield coefficient **−0.176771 per percentage point**. On 247 held-out observations, augmented RMSE **0.00215594**, one-rate baseline **0.00220876**. | Supports the expected negative same-session relationship in this retained sample. This is attribution, not a next-session forecast. |
| TLT incremental statement features | 247 held-out observations: news-augmented RMSE **0.00893872**, market-control baseline **0.00892846**. | The news extension was worse; incremental prediction was not established. |
| Panama shipping and Brent | 51 training/52 held-out weeks: augmented RMSE **0.03853700**, lagged-oil baseline **0.03773651**. Shipping coefficient **−0.136275**, against the prespecified positive direction. | The directional hypothesis and holdout improvement were not supported. Directional accuracy was 51.923% versus 50%, which does not overturn the worse error metric. |
| CBOT wheat crowding (`wheat_positioning`) | 465 training / 101 held-out weeks: crowding coefficient **−0.01441** (Newey-West HAC(4) t = **−3.211**, p = **0.00132**). Holdout RMSE **0.052865** vs lagged-return baseline **0.056905** (**−7.10%** error reduction; OOS R² vs baseline **+0.1370**; directional accuracy **65.35%** vs **60.40%**; Pearson IC **+0.3345**; Spearman IC **+0.3129**; Clark-West HAC(4) t = **+1.870**, p = **0.03077**; `edge_supported = true`). Purged nested Ridge CV also lowers OOS MSE (**0.005319** vs **0.005349**). | **Supported.** Confirms the prespecified negative crowding-unwind hypothesis on frozen 2024–2025 holdout and purged walk-forward CV. |
| Segregated macro-news polarity (`news_treasury_polarity`) | 435 training / 96 held-out weeks: `news_polarity_28d` coefficient **+0.00974** (HAC(2) t = **+2.175**, p = **0.02962**). Holdout RMSE **0.023761** vs rate-and-return baseline **0.024261** (**−2.06%** error reduction; OOS R² vs baseline **+0.0408**; directional accuracy **59.38%** vs **56.25%**; Pearson IC **+0.2416**; Spearman IC **+0.2421**; Clark-West HAC(2) t = **+1.703**, p = **0.04425**; `edge_supported = true`). | **Supported.** Segregating positive/calm vs negative/stress press language adds statistically significant out-of-sample forecast skill beyond lagged TLT returns and 20-year yield changes. |
| Unsegregated keyword-count control (`news_treasury_polarity`) | Same 435 training / 96 held-out weeks using combined unsigned counts of the exact same words: holdout RMSE **0.024354** vs baseline **0.024261** (**+0.39%** worse; OOS R² **−0.0077**; Clark-West HAC(2) t = **−1.135**, p = **0.87175**; `edge_supported = false`). | **Not supported (control).** Demonstrates directly why directional segregation is essential for unstructured news features. |

RMSE uses decimal-return units. TLT's reported holdout skill **0.941556** is
relative to a zero-return prediction, not ordinary mean-centered R². Its return
series includes the retained distribution/adjustment convention; it is not a
bare close-price change. The [validation receipt](../../docs/evidence/multisource-studies-validation.json)
binds these results to the actual graph/native/runtime/source receipts.

![Actual retained TLT attribution and 2024 holdout; contemporaneous explanation rather than next-session prediction](../../docs/manuals/images/study-tlt-attribution-results.png)

![Actual retained TLT statement-feature test, preserving its failed incremental holdout result](../../docs/manuals/images/study-tlt-news-results.png)

![Actual retained Panama shipping/weather observations and Brent holdout, preserving the worse augmented error](../../docs/manuals/images/study-shipping-results.png)

These are exported scientific figures from the retained rows and native
predictions, with no refit or fabricated series. They are separate from the
application screenshots used for the operator instructions.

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

![Actual web dashboard: original Fed source passage and a fractional-percent candidate selected for review](../../docs/manuals/images/study-tlt-news-source.jpg)

![Actual web dashboard: High 0.25 with percent units, unassigned entity/date evidence and no published numeric feature](../../docs/manuals/images/study-tlt-news.jpg)

The [workbook](../../docs/manuals/TUTORIAL_WORKBOOK.md) explains the fields,
plots and falsification checks; the [research manual](../../docs/manuals/RESEARCH_MANUAL.md)
separates numerical replay, descriptive evidence and a tradable prediction.
