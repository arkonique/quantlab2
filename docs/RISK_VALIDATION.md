# VaR forecast validation: `risk_backtest`

`risk_backtest` is a native C++20 method in `quantlab-core.exe` (one of QuantLab2's 60 shipped quantitative methods) that evaluates a sequence of one-period Value-at-Risk (VaR) forecasts against realized losses. It separates unconditional exception frequency from first-order serial dependence and explicitly reports when sparse transition counts prevent a valid independence test.

## Inputs and timing conventions

- `losses`: 2 to 200,000 finite realized one-period losses, where positive values denote losses and negative values denote gains.
- `var_forecasts`: ex-ante VaR forecasts of the exact same length and loss units; negative forecasts are permitted whenever the modeled loss quantile corresponds to a gain.
- `confidence` (default `0.99`): constant nominal VaR confidence strictly in `(0, 1)`, defining an expected exception probability of `1 - confidence`.
- `test_level` (default `0.05`): significance threshold strictly in `(0, 1)` used for reported rejection flags.

All values must be finite and within `|x| <= 1e100`; no implicit percentage or currency scaling is applied.

Each index `t` must align the realized loss over period `t` with a VaR forecast formed **prior to period `t`**. Numeric arrays alone cannot verify temporal alignment—forecast estimation, model selection, rolling re-estimation windows, horizon matching, portfolio composition, and publication timestamps remain the responsibility of the researcher. Overlapping multi-period P&L series fall outside this one-period independence calibration.

An exception occurs strictly when `loss_t > VaR_t`; equality does not count as a breach. The output returns the full breach indicator sequence and indices, observed versus expected breach counts and rates, and the longest consecutive breach run.

## Unconditional coverage (Kupiec)

The Kupiec likelihood-ratio (LR) test compares the Bernoulli log-likelihood of the observed breaches under the nominal rate `1 - confidence` against the unconstrained MLE rate across all `n` observations. Its asymptotic p-value is evaluated from the 1-df chi-square survival function via `erfc(sqrt(LR / 2))`.

Zero-breach and all-breach samples use the continuous limit `0 * log(0) = 0` so the coverage statistic remains finite instead of raising a numerical log error. Boundary evaluations and sparse observed or expected exception counts emit explicit warnings because asymptotic chi-square calibration degrades near boundaries; no exact small-sample binomial test is claimed.

## Independence and conditional coverage (Christoffersen)

Adjacent hit indicators define `n - 1` first-order transitions counted in `n00`, `n01`, `n10`, and `n11`, where `0` denotes no breach and `1` denotes a breach. The Christoffersen independence LR test compares a common next-period breach probability against probabilities conditioned on the previous period's hit state.

The response reports all transition counts and fitted transition probabilities, returning `null` for any originating state that was never visited. Whenever an originating state is unvisited or all next-period outcomes are identical, the independence LR statistic, its p-value, and conditional-coverage fields are returned as `null` rather than treating an unidentifiable sample as evidence of independence.

When transitions are informative, the independence statistic uses the standard 1-df chi-square approximation; a fitted transition probability at `0` or `1` stays evaluable via log-likelihood limits accompanied by a boundary-calibration warning. The conditional-coverage statistic adds the full-sample Kupiec LR and the conditional first-order independence LR, evaluating its 2-df chi-square survival probability as `exp(-LR / 2)`. Because the Markov likelihood conditions on the initial observation, neither an exact finite-sample joint likelihood nor higher-order serial dependence tests are claimed.

Boolean rejection flags compare each available p-value against `test_level` and remain `null` when a test is unavailable. Failing to reject should never be treated as model approval: at high confidence levels (such as 99% VaR), small exception counts give coverage tests inherently low statistical power.

## Exceedance severity and scope limits

Mean and maximum excess loss above VaR, together with mean realized loss on breach periods, are reported as descriptive summaries (returning `null` when zero breaches occur). They are **not expected-shortfall calibration tests** and do not validate full loss distributions, nonlinear exposures, liquidation costs, stress adequacy, or regulatory capital compliance.

## References and verification

Formulas and edge-case semantics were checked against [Campbell, Federal Reserve FEDS 2005-21](https://www.federalreserve.gov/econres/feds/a-review-of-backtesting-and-backtesting-procedures.htm), the [MathWorks conditional-coverage reference](https://www.mathworks.com/help/risk/varbacktest.cc.html), and the [CRAN time-series tests vignette](https://cran.unimelb.edu.au/web/packages/tstests/vignettes/tstest_introduction.html).

Six independent C++ tests verify known-rate Kupiec statistics, hand-counted Markov transition likelihoods, chi-square survival identities, zero- and all-breach boundaries, unvisited or degenerate transition states, boundary transitions, strict inequality checks with signed thresholds, descriptive severity metrics, and input validation. The implementation is original C++20 compiled into `quantlab-core.exe` with no external statistical runtime required.
