# Strategy-testing examples

Import either `.graph.json` file into Research and run it. Both graphs contain
dated, real observations derived from the retained Tiingo QQQ/SHY adjusted-price
file. They make no provider calls and need no API keys, custom code or saved
datasets. The node labels identify the assumptions and follow-up questions.

These are retrospective teaching examples, not independent discoveries of
investment alpha. Execution costs are unknown, and original vendor publication
and correction timestamps are unavailable.

## Mean-return evidence

`qqq_shy_mean_evidence.graph.json` asks whether QQQ's mean adjusted daily return
exceeded SHY's in the 252 trading sessions of 2024.

1. The three Data nodes supply identically dated QQQ, SHY and QQQ-minus-SHY
   returns. Missing observations have not been silently removed or filled.
2. Moving, circular and stationary block-bootstrap nodes estimate the excess
   mean and its percentile interval. Compare the distributions in their Displays.
3. Strategy comparison tests the paired excess mean using stationary resampling.
   Paired permutation tests a different null using sign flips, which additionally
   assumes exchangeable, symmetric differences and does not retain serial order.
4. Holm correction receives both p-values through individual Float sockets.
   Its family is explicitly incomplete: asset, sample and method selection, and
   earlier research, are not enumerated by this two-test demonstration.
5. Corrected p-value output 0 feeds Scalar comparison. The stationary-bootstrap
   lower bound feeds another Scalar comparison. Boolean AND combines them.
   Inspect the correction table, comparison summary and final gate.

The recorded run found a daily excess mean of **0.08153%**, a stationary-test
p-value of **0.0915**, and a paired sign-flip p-value of **0.1275**. Both Holm
adjusted p-values were **0.183**. The stationary 95% mean interval was
**[-0.04199%, 0.19815%] per session**. The evidence gate was **false**. The graph
completed successfully; a false research decision is a valid result.

## Empirical path stress

`qqq_shy_path_stress.graph.json` uses 753 paired daily returns from 2022–2024.
Each ETF produces 1,999 stationary-block scenarios of 252 sessions, with initial
wealth 1, mean block length 10 and seed 42.

1. Inspect terminal-wealth and maximum-drawdown distributions for each ETF.
2. Compare QQQ's simulated chance of a 20% drawdown with SHY's through the second
   Float input on Scalar comparison. A second gate compares QQQ's chance with 10%.
3. Boolean AND forms a new, model-conditional risk question from those results.
4. The **SIMULATION PRECISION** node receives QQQ's simulated terminal wealths
   directly and bootstraps their mean. Its interval measures Monte Carlo numerical
   precision conditional on the fixed historical data and model. It does **not**
   represent extra historical observations, predictive uncertainty, parameter
   uncertainty or new investment evidence.

The recorded scenario frequency of a 20% drawdown was **48.57% for QQQ** and
**0 out of 1,999 for SHY**. The risk gate was **true**. QQQ's median terminal wealth
was **1.10018**, with scenario 2.5th–97.5th percentiles **[0.70472, 1.68286]**.
SHY's corresponding values were **1.01340** and **[0.96946, 1.06221]**. These are
conditional historical-resampling scenarios, not forecasts. Zero observed SHY
events does not establish zero underlying risk.

## Reproduce

From the repository root, with the current Python dependencies and C++ core:

```powershell
python examples/strategy_testing/build_examples.py --build
```

The default executable is `build/quantlab-core.exe`. For a
different build, supply `--engine PATH`. Omit `--build` to import and execute the
existing portable exports without reading or deriving the original price file.

The helper always creates an explicit isolated home, defaulting to
`build/strategy-testing-examples`. It does not use the application's personal
home or alter existing studies. Use `--home PATH` to select another test home.

`data_provenance.json` records the original source SHA-256, the date selection,
native derivation hashes and input hashes. C++ computes percentage changes and
excess returns; Python only validates and assembles the graph. The one leading
undefined return, dated 2021-12-31, is removed jointly. All other values and both
calendars must be complete and identical; weekends and holiday gaps are retained.

Execution evidence is written to
`build/strategy-testing-examples/execution-evidence.json`. It records successful
import/run, cold receipt and metric checks, and actual native reruns of all nine
new statistics steps. Existing data, logic and display steps retain their usual
frozen-result verification policy. Statistics reruns refuse a changed pinned
core, runtime DLL or adapter identity instead of substituting a different engine.

Changing assets, dates, blocks, thresholds or hypotheses creates exploratory
research. Validate a selected finding on fresh, untouched data before making an
out-of-sample claim. Neither example estimates trading costs or causal effects.
