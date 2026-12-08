# VaR forecast validation: `risk_backtest`

This C++ method assesses a sequence of one-period VaR forecasts against realized
losses. It separates exception frequency from first-order dependence and reports
when sparse transition data cannot support an independence comparison.

## Inputs and timing

- `losses`: 2–200,000 realized one-period losses. Positive numbers are losses;
  negative numbers are gains.
- `var_forecasts`: exactly the same number of ex-ante VaR forecasts in the same
  loss units. A forecast may be negative when its modeled loss quantile is a gain.
- `confidence=.99`: constant nominal VaR confidence. Expected exception probability
  is `1-confidence`.
- `test_level=.05`: significance level for the reported rejection decisions.

Inputs must be finite; absolute loss/forecast values above `1e100` are rejected as
outside the numerical bound. Confidence and test level lie strictly between zero
and one. No percent/currency conversion is inferred.

Index `t` must pair the realized loss in one period with a forecast that was known
**before that period**. Arrays alone do not prove that timing. Forecast estimation,
model selection, re-estimation windows, horizon matching, portfolio composition,
and receipt/publication timestamps remain the research author's responsibilities.
Overlapping multi-period P&L is outside the one-period independence calibration.

A breach is strictly `loss_t > VaR_t`. Equality is not a breach. The response
returns the complete breach sequence and indices, observed/expected counts and
rates, and the longest consecutive exception run.

## Unconditional coverage

The Kupiec likelihood-ratio statistic compares a Bernoulli exception likelihood at
the nominal exception probability with the maximized likelihood at the observed
exception rate. It uses every observation. Its asymptotic p-value is the survival
probability of a chi-square distribution with one degree of freedom, evaluated
using `erfc(sqrt(LR/2))`.

No-exception and all-exception samples use the continuous boundary convention
`0*log(0)=0`; they return finite coverage LR values. This avoids a numerical
undefined-log artifact, but does not make chi-square asymptotics reliable at a
boundary. Warnings identify boundary estimates and sparse expected/observed
exception categories. No exact small-sample binomial inference is claimed.

## Independence and conditional coverage

First-order transition counts are `n00`, `n01`, `n10`, `n11`, with zero denoting
no breach and one denoting a breach. There are `n-1` adjacent transitions. The
Christoffersen independence likelihood compares a common next-period exception
probability with separate probabilities conditional on the previous hit state.

The response returns the transition counts and fitted transition probabilities.
If an originating state was never observed, its transition probability is null.
Independence LR, its p-value, and conditional-coverage results are also null when
one originating state is unvisited or all next-period transition outcomes are
identical. Such a sample does not identify a regular comparison; it is not reported
as evidence that exceptions are independent.

With informative transition data, the independence LR uses the standard
one-degree-of-freedom chi-square approximation. A fitted transition probability
at zero or one remains evaluable using log-likelihood limits, with an explicit
boundary-calibration warning. The conventional conditional-coverage statistic
adds the all-observation Kupiec LR and conditional first-order independence LR;
its asymptotic survival probability is `exp(-LR/2)` for two degrees of freedom.
The transition likelihood conditions on the initial hit; no exact finite-sample
joint likelihood or higher-order dependence test is claimed.

Reported rejection flags compare each available p-value with `test_level`.
An unavailable test has a null rejection flag. Non-rejection is not model approval:
coverage tests can have poor power with the small numbers of exceptions typical
of high-confidence VaR.

## Severity and interpretation

Mean/max loss above the corresponding VaR and mean loss on exception periods
are descriptive summaries. They are null when no exception occurred. They are
**not expected-shortfall calibration tests**. These methods do not assess full
predictive distributions, nonlinear exposures, liquidation costs, stress adequacy,
or regulatory capital compliance.

## Reference and validation

Formula and interpretation checks used [Campbell, Federal Reserve FEDS 2005-21](https://www.federalreserve.gov/econres/feds/a-review-of-backtesting-and-backtesting-procedures.htm),
the [MathWorks conditional-coverage reference](https://www.mathworks.com/help/risk/varbacktest.cc.html),
and the [CRAN time-series tests vignette](https://cran.unimelb.edu.au/web/packages/tstests/vignettes/tstest_introduction.html).

Six independent tests verify known-rate Kupiec likelihoods, hand-counted Markov
transition likelihoods, chi-square survival formulas, zero/all exceptions,
unvisited or uninformative transition states, boundary transitions, strict breach
comparisons with signed thresholds, descriptive severity, and input rejection.
The method is original C++; no external statistical runtime is required.
