# Research inference, attribution and execution models

All these calculations execute C++ in `core/research_models.hpp`. Model templates
are hypothetical inputs, not sufficiently long performance records.

## Performance and selection: `performance`

Input simple returns use a consistent observation interval. `risk_free_per_period`
uses that interval, while `periods_per_year` controls annualized summary outputs.
Outputs include historical risk, geometric CAGR, Calmar, downside-RMS Sortino,
non-excess kurtosis, skewness, annualized excess Sharpe, and optional aligned
benchmark beta/tracking error/information ratio.

`benchmark_sharpe` and optional `trial_sharpes` are **per-observation** Sharpe
estimates. PSR uses sample Sharpe, sample length, population-moment skewness and
non-excess kurtosis in the asymptotic moment formula. DSR estimates the null
expected maximum using the variance and number of supplied trial Sharpes.
Serial independence and a complete set of comparable independent trials are
assumptions; supplying only successful or highly correlated trials defeats the
intended correction. See the authors' [Deflated Sharpe Ratio paper](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf).

Seeded circular moving-block resampling reports percentile intervals for
annualized excess mean and Sharpe. Block length controls retained local dependence;
it is not estimated automatically. Undefined zero-variance Sharpes are omitted
from the bootstrap Sharpe interval and counted explicitly. For a block as long as
the entire sample, some summaries can have degenerate bootstrap intervals. Short
samples and a normal asymptotic PSR do not establish investment skill.

## Splits and multiple testing

`purged_cv` accepts sorted integer information intervals `label_start,label_end`.
Touching closed intervals overlap. It removes training observations whose label
information intersects test information. Optional gap and embargo use these index
units. The default is forward-only; the first test fold may have no training data.
Nonforward CV deliberately allows future training observations and is not a causal
trading replay. The function returns indices and never fits a model.

`multiple_testing` supplies BH, BY and Holm adjusted p-values in original order.
BH assumes independent or suitable positively dependent tests, BY controls FDR
under arbitrary dependence, and Holm controls family-wise error. Valid marginal
p-values and the complete planned testing family are necessary. Results are
checked against known examples and the procedures described in the
[statsmodels multiple-testing reference](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html).

## Portfolio attribution

`attribution` implements arithmetic single-period Brinson-Fachler allocation,
selection and interaction. Both bucket-weight vectors sum to one. Allocation uses
benchmark bucket return minus total benchmark return. Effects reconcile exactly
to portfolio minus benchmark return. Inputs must represent beginning-of-period
weights and aligned bucket returns; no geometric multi-period linking is inferred.

## Execution research

`execution_model` square-root mode estimates half the full quoted spread,
commission and `eta * daily_volatility * sqrt(quantity/(ADV*horizon_days))` impact.
ADV is shares per day; volatility is fractional daily volatility. Coefficients
are supplied assumptions, not calibrated venue estimates or fill predictions.

Almgren-Chriss mode solves a discrete zero-drift liquidation problem with linear
temporary impact, fixed horizon and variance penalty. Remaining inventory follows
the discrete hyperbolic-sine solution; zero risk aversion gives equal trades.
It reports the temporary-impact cost, execution variance and their objective.
The test suite verifies the discrete first-order conditions and risk-neutral
limit. Permanent impact, stochastic liquidity, participation caps and actual
routing are omitted. The model family is described in
[Almgren and Chriss, Optimal Execution of Portfolio Transactions](https://static1.squarespace.com/static/5df018ec4c9d61288094246c/t/5e39db229a16b072d97fce9b/1580849954431/Optimal%2BExecution%2Bof%2BPortfolio%2BTransaction%2B_%2BAlmgren%26Chriss%2B1999.pdf).
