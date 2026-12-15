# Strategy Testing and Robustness

These nodes extend the current Research canvas. Find the nine statistical presets under **Stats > Strategy Testing & Robustness** and **Scalar Comparison** under **Logic > Comparisons & Crossovers**. Calculations run in the C++20 engine; Python validates inputs and retains results. Existing statistical, finance, listener and custom-node operations keep their existing interfaces.

## 1. Choose the question before the test

Use a permutation test for a specified randomization null, a block bootstrap for uncertainty under serial dependence, and path stress for empirical wealth and drawdown scenarios. They answer different questions. A small p-value is evidence against the selected null, conditional on its assumptions. It does not establish profitable future trades.

| Node | Question and output |
| --- | --- |
| Monte Carlo Paired Permutation Test | Is the paired mean difference unusual under independent sign flips? Estimate, p-value and null distribution. |
| Two-Sample Permutation Test | Are group means different under exchangeable group labels? Groups may have different lengths. |
| Signal Alignment Permutation Test | Is an already-lagged signal unusually aligned with returns under circular shifts? Correlation or mean product. |
| Moving Block Bootstrap | Resample fixed-length contiguous blocks without wrapping the end. Statistic, percentile CI and draws. |
| Circular Block Bootstrap | Resample fixed-length blocks with end-to-start wrapping. Statistic, percentile CI and draws. |
| Stationary Bootstrap | Resample circular blocks with geometrically distributed lengths. Block length sets the expected length. |
| Strategy vs Benchmark Test | Jointly resample aligned returns; estimate mean excess return, percentile CI and approximate centered-null p-value. |
| Monte Carlo Strategy Path Stress | Compound resampled net returns into wealth, maximum drawdown and first-passage ruin outcomes. |
| Test Family Correction | Apply existing native Holm, BH or BY correction to all supplied hypotheses, preserving their IDs. |
| Scalar Comparison | Compare a scalar result with a threshold or another scalar, producing a Boolean for logic and listeners. |

Paired sign flips assume the required symmetry/exchangeability; they do not preserve serial dependence. Independent label permutations require exchangeability across groups. Circular shifts preserve within-series order but assume the shift-based timing null is appropriate; they do not repair trends, structural breaks, signal leakage or transaction-cost models. Use the dependence-aware paired comparison where independent sign flips are unsuitable.

## 2. Wire inputs without losing alignment

Feed **Series** sockets from existing Series Extraction, data preparation, backtest outputs or custom nodes. For strategy comparison and path stress, values are simple returns after the costs appropriate to your hypothesis: 0.01 means +1%, -0.02 means -2%. Values below -1 are rejected. An adjusted-price return is a historical proxy unless you have also modeled trading costs and execution.

The new tests reject missing, Boolean and nonfinite observations. They never silently compress a return series. Clean or join upstream, retaining the date relationship. Paired tests require equal lengths and exactly identical timestamps on both inputs. Two plain arrays are paired by position, so their alignment is your responsibility. Dates must be unique and increasing. Trading weekends are allowed; a block counts ordered observations, not calendar days. Do not concatenate unrelated periods and interpret a block as an uninterrupted trading sequence.

For signal tests, the signal must already be lagged to when it was actually knowable. The node does not build, fit or execute the trading rule. Both mean-product and correlation statistics use paired observations. Changing the permutation design updates the available statistic choices in the inspector.

## 3. Set resampling controls

Start with a recorded seed, confidence level and enough draws for your question. The defaults are seed 42, 1,999 draws, 95% confidence and five observations per block. These are editable examples, not an automatic optimal block-length choice. Compare sensible block lengths and methods; record every trial and keep a fresh holdout for follow-up claims.

Permutation modes are **monte_carlo** and **exact**. Exact enumeration is limited to 20,000 assignments. Independent groups enumerate partitions, paired tests enumerate sign assignments, association tests enumerate permutations and circular tests enumerate rotations. Randomized p-values use `(extreme + 1) / (draws + 1)`; exact p-values use the full enumerated proportion. Ties count as extreme. The two-sided test compares absolute statistics with the null value zero; it is not the alternative convention of doubling the smaller one-sided tail.

Bootstrap statistics are mean, median, sample standard deviation, annualized Sharpe, total return and maximum drawdown. Set **Observations per year** correctly when using Sharpe. Do not annualize overlapping outcomes as if they were independent daily returns. Intervals are percentile bootstrap intervals, not simultaneous family confidence bands. Fixed full-sample blocks can produce a degenerate distribution; the result warns about this instead of treating a point interval as proof of certainty. Undefined Sharpe draws remain visible as null rows in the outcome table; the distribution Series contains only finite draws with their original draw IDs.

Limits are 200,000 input observations, 20,000 resamples or paths, and 50 million processed observations per call. A paired comparison charges both columns to that work budget. Requests above the limit fail before allocating a large simulation. Reduce the horizon or draws explicitly rather than assuming a hidden truncation.

## 4. Read results and build another hypothesis

Select a completed testing node to see its retained result, warnings and inferential status. Wire **Replicate statistics** to a histogram Display, **Test summary** or **Resample outcomes** to a table Display, and scalar outputs to Scalar Comparison. Terminal wealth and maximum drawdown have separate distribution outputs in path stress. A resample index is a draw ID, not a market timestamp.

To require both an economic direction and statistical evidence, wire **CI lower > 0** and the appropriate **adjusted p-value < alpha** into an AND node. Use **Inference available** to inspect whether a test could produce valid inference. A legitimate False decision is a successful workflow result. Unavailable inference is a separate condition: a null p-value, CI or decision cannot silently be coerced to zero or False by a downstream scalar wire. Inspect the warning and fix the data or test design before using that output.

For multiple tests, add one hypothesis slot per p-value, assign distinct IDs and wire the individual Float sockets. Alternatively supply the entire p-value Array; both forms cannot be wired at once. Individual corrected p-value and rejection sockets are available for the first 32 hypotheses; the full Array and Table support up to 2,000. **Holm** controls family-wise error under valid input p-values; **BH** controls false discovery rate under its required dependence assumptions; **BY** is the more conservative arbitrary-dependence FDR option. Correction does not repair invalid original tests.

Keep **I included the complete testing family** unchecked unless you have actually supplied the complete family. The software cannot infer omitted searches. The correction covers only the values supplied. A new hypothesis designed after inspecting these results is exploratory: reserve new data, register its rule and account for the complete subsequent search rather than treating the old observations as a new holdout. Listeners evaluate your chosen Boolean; they do not turn exploratory results into validated strategies.

## 5. Run the retained-data examples

The two portable graph exports and their builder are in [examples/strategy_testing](../examples/strategy_testing/README.md). They use retained real Tiingo adjusted QQQ and SHY prices, with an exact source hash and aligned dates. There are no provider calls, API keys or generated market observations. Returns are computed by the existing native C++ percentage-change primitive. The price source lacks complete historical publication timestamps, so these examples illustrate resampling and historical comparisons rather than point-in-time strategy validation.

1. In **Research**, open the toolbar's **... > Import graph** and select an example `.json` file.
2. Inspect the two input Series and the graph hypothesis. Read the retained-data provenance in the example README before interpreting a result.
3. Click **Validate**, resolve any local engine/build warning, then **Run**. These examples require the updated C++ engine but no Docker or provider login.
4. Select each test node. Open its summary, distributions and warnings. Follow the scalar wires to the final condition. False conditions remain successful runs.
5. Save the graph under your own name before changing dates, block length, cost assumptions or hypotheses. Rerun and retain the new result separately.
6. Use workflow reproduction to check the saved test under its original engine and adapter. Cold reopening reads the retained output; reproduction actually reruns the new native testing operations.

**Example 1: QQQ versus short-duration Treasuries.** Compare historical daily adjusted-price QQQ returns with SHY on the same sessions. Inspect three bootstrap schemes for mean excess return, the paired permutation null and the stationary paired comparison. A two-result Holm node demonstrates scalar family wiring. These two tests address closely related versions of the same effect; they are a wiring example, not an exhaustive record of searches. The graph deliberately leaves family completeness undeclared. Compare the CI and corrected-p conditions without claiming that one chosen year proves investable alpha.

The recorded 252-session run returned mean excess **0.08153% per session**, stationary p-value **0.0915**, sign-flip p-value **0.1275** and Holm-adjusted p-values **0.183**. The stationary 95% interval was **[-0.04199%, 0.19815%] per session**. The final evidence condition was **False**, and the workflow completed successfully.

**Example 2: Conditional path risk.** Resample each historical ETF return series into one-year wealth paths. Compare drawdown probabilities with a chosen risk threshold, and inspect terminal wealth and drawdown histograms. These are scenarios conditional on the retained history and selected resampling scheme. A bootstrap over simulated terminal wealth, if included, measures simulation precision conditional on that empirical generator. It adds no independent market observations and provides no new evidence of market alpha.

From 753 sessions in 2022-2024, 1,999 stationary paths of 252 sessions produced 20% drawdown frequencies of **48.57% for QQQ** and **0 of 1,999 for SHY**; zero sampled events does not establish zero underlying risk. The conditional risk condition was **True**. QQQ median terminal wealth was **1.10018**, with a central 95% scenario range **[0.70472, 1.68286]**, starting from wealth 1.

## 6. Interpret path stress correctly

**Initial wealth** is in your chosen currency or normalized units; returns are dimensionless. **Horizon** counts simulated observations. Maximum drawdown is a positive fraction measured from the running wealth peak, including the initial wealth. A threshold of 0.20 means a 20% drawdown. The reported drawdown probability is the fraction of simulated paths meeting the threshold.

**Ruin threshold** is a fraction of initial wealth, from zero up to but excluding one. Ruin is a first-passage event: a path that crosses the threshold and later recovers still counts. With initial wealth 100 and threshold 0.5, crossing wealth 50 counts. A zero threshold counts total loss. The reported wealth interval is the selected central percentile range of simulated terminal wealth; it is not a confidence interval for the population mean or a forward price forecast. The estimate is median terminal wealth, with mean terminal wealth also retained.

The simulator resamples supplied returns. It does not refit signals, model order fills, recompute turnover-dependent costs, include unseen crises or guarantee stationarity. Test structural changes and costs upstream and document the limitations of the historical window. Different block schemes and lengths are sensitivity analyses, not extra independent confirmations.

## 7. Reproduce and retain

Each new statistical result retains its request and seed, input and parameter hashes, C++ executable and runtime-DLL hashes, adapter identities and draw-level outputs. Reproduction checks those identities, reruns the native calculation and compares result hashes. A changed binary, DLL or adapter causes an explicit reproduction error; it never labels an old blob as a successful new calculation. Keep the matching installation or rebuild the study as a new version. Existing legacy statistics retain their previous replay policy.

The tests do not fetch data, change source credentials or alter existing datasets. The worked graphs contain portable literal Series and their provenance. They import into a new graph; existing studies, saved graphs, custom nodes and listeners do not need conversion.

## 8. Method references

- [SciPy permutation-test reference](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.permutation_test.html): randomization designs, exact enumeration and randomized p-value correction. The two-sided convention is stated explicitly above because it can differ between implementations.
- [arch time-series bootstrap reference](https://arch.readthedocs.io/en/latest/bootstrap/timeseries-bootstraps.html): moving, circular and stationary bootstrap schemes.
- [Politis and Romano, The Stationary Bootstrap](https://users.ssc.wisc.edu/~bhansen/718/Politis%20Romano.pdf): the stationary bootstrap construction and its assumptions.
