# Time-series estimation and diagnostics

These C++ tools support state estimation, unit-root diagnostics, and mean-reversion
research. A statistically estimated state or a fitted mean-reversion parameter is
not an investment thesis or execution rule. Observation spacing and information
availability remain explicit research inputs.

## `kalman_filter`: Gaussian local level

The latent state follows a random walk with process variance `Q`; the observation
equals that state plus independent measurement noise of variance `R`.

Parameters:

- `observations`: 1–100,000 finite numbers or JSON nulls. At least one observation
  must be present. A null is a missing measurement, not a zero.
- `process_variance=.01`: nonnegative state innovation variance.
- `observation_variance=1`: strictly positive measurement noise variance.
- `initial_mean=0`, `initial_variance=1`: prior for the **first state**, before the
  first measurement. No process variance is added before this first update.
- `smooth=false`: optionally request a retrospective RTS smoother.

At each observed value, the filter records the pre-measurement state/variance,
innovation, innovation variance, standardized innovation, Kalman gain, and updated
state/variance. A Joseph-form posterior variance update preserves nonnegativity.
Missing measurements retain the predicted state and variance; process uncertainty
continues to accumulate between observation slots. The Gaussian innovation
log-likelihood includes observed measurements only. Parameters are supplied, not
estimated by this method.

`predicted_states[t]` uses measurements before `t`. `filtered_states[t]` includes
measurement `t`, so it becomes available only when that measurement does. The
next-state mean/variance and next-observation variance are returned separately.
Initial-state uncertainty can be zero; a deterministic state with zero process
noise remains known regardless of subsequent noisy measurements.

With `smooth=true`, a scalar Rauch–Tung–Striebel backward pass returns
`smoothed_states` and `smoothed_variances`. These estimates explicitly use future
measurements. The response sets `smoother_uses_future=true` and includes a warning:
smoothed values must not be inserted into a causal historical feature series.
The final smoothed state equals its final filtered state; earlier uncertainty can
be reduced by later observations.

References: [statsmodels local-level specification](https://www.statsmodels.org/stable/generated/statsmodels.tsa.statespace.structural.UnobservedComponents.html)
and the [university text's RTS equations, section 8.5](https://eden.dei.uc.pt/~tbohnert/math/ap-cp.pdf).

## `stationarity`: Augmented Dickey–Fuller

The ADF regression models each first difference using the preceding level,
optional deterministic linear trend, an intercept, and selected lagged first
differences. Its null is a unit root; its alternative is stationarity around the
specified deterministic component. An intercept-only fit and an intercept-plus-
trend fit have different calibrated distributions.

Parameters:

- `series`: 25–5,000 finite, equally spaced observations.
- `regression="constant"` or `"trend"`; both include an intercept.
- `lags=0`: explicit nonnegative number of lagged differences, or `"aic"` for
  automatic lag selection.
- `max_lags`: optional AIC search maximum. It is rejected with fixed numeric lags.

At least 20 regression observations are retained. Lag count is also limited by
sample size, design width (maximum 28), and an operation budget. The default AIC
search maximum uses the usual sample-size-based candidate rule, reduced to respect
these bounds. Explicit requests exceeding the budget fail before fitting.

The regression uses the C++ column-scaled, pivoted Householder QR implementation.
The test statistic is the lagged-level coefficient divided by its **IID OLS**
standard error. This is the conventional ADF statistic; substituting HAC errors
would change the test's calibration.

AIC candidate regressions use the same sample, trimmed at the maximum candidate
lag. Candidates are compared using Gaussian OLS AIC, including the coefficient
penalty. The chosen lag is then refitted using all observations available at that
lag. Singular/degenerate candidates are marked unusable; an unestimable final
regression fails rather than returning an artificial significant statistic.

The p-value uses the MacKinnon 1994 **N=1 ADF** response-surface approximation.
The 1%, 5%, and 10% critical values use the MacKinnon 2010 finite-sample polynomial
evaluated at the actual final regression observation count. Approximate p-values
are asymptotic, whereas reported critical values incorporate sample size; they
can therefore differ near a significance boundary. `reject_unit_root_5pct` uses
the reported finite-sample 5% critical value. An ordinary normal/Student t p-value
is not used.

This is a univariate test. Its numerical calibration is **not valid for residuals
from an estimated cointegration regression**, which require a different family of
critical values. No residual-based cointegration claim is made. Trend choice,
structural breaks, repeated testing, short histories, heteroskedasticity, and
remaining serial correlation can materially affect inference. Failure to reject
a unit root is not proof of a unit root; rejection is not proof of a useful
tradable spread.

References: [statsmodels ADF contract and references](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.adfuller.html)
and [MacKinnon numerical response-surface tables](https://github.com/statsmodels/statsmodels/blob/main/statsmodels/tsa/adfvalues.py).
The C++ regression, lag search, and polynomial evaluation are original
implementations; the cited numerical calibration coefficients are identified
explicitly in the header.

## `ou_model`: exact-transition mean reversion

Parameters: `series` has 4–20,000 finite values; `dt=1` is positive equal spacing in
caller-chosen time units; `forecast_steps=10` requests 1–1,000 future intervals.

Conditional on the initial value, scalar Gaussian OU observations obey an exact
AR(1) transition. The implementation fits that discrete transition with an
intercept, estimates the innovation variance using ML `SSE / transitions`, and
converts the fitted parameters through the exact exponential relation. It does
not use an Euler approximation.

For a fitted slope strictly between zero and one, results include positive
mean-reversion speed, long-run mean, half-life, diffusion volatility, stationary
variance, and conditional forecast means/variances. Speed is measured per `dt`
time unit; half-life uses that same time unit. Diffusion volatility has level
units per square root of time. Forecast variance represents conditional process
uncertainty and does not include parameter-estimation uncertainty.

Two separate flags prevent an important modeling error:

- `stationary_ar1` checks whether the fitted discrete slope has magnitude below
  one.
- `valid_ou` requires that slope to be positive and below one. A negative slope
  can describe a stationary discrete AR(1) process but cannot arise from a
  stationary scalar continuous-time OU transition.

When the OU conversion is invalid, all continuous-time parameters are null and
OU forecast arrays are empty. The fitted AR(1) parameters/residuals remain
available. Constant lagged series are rejected. A degenerate zero-innovation fit
has null log-likelihood instead of an infinite likelihood. The reported IID slope
standard error is descriptive; it is not a calibrated unit-root test.

Finite-sample OU estimates may be biased, especially near a unit root. This method
does not infer cointegration, jumps, regime stability, tradability, borrowing
costs, transaction costs, or the economic source of mean reversion.

References: [Hansen/Aït-Sahalia exact OU discretization example](https://home.uchicago.edu/lhansen/newchap0405.pdf)
and [Aït-Sahalia and Mykland transition-law treatment](https://projecteuclid.org/journals/annals-of-statistics/volume-32/issue-5/Estimators-of-diffusions-with-randomly-spaced-discrete-observations--A/10.1214/009053604000000427.pdf).

## Validation

Ten dedicated tests verify hand-calculated Kalman updates/likelihood and RTS
smoothing, causal filtered prefixes versus future-dependent smoothing, missing
measurements, deterministic priors, ADF statistics against an independent
normal-equation regression, finite-sample critical values and non-normal unit-root
p approximations, common-sample AIC selection/refitting, deterministic stationary
AR(1)/random-walk fixtures, exact OU conversion/forecasts/time-unit changes, and
invalid conversions/degenerate inputs. These checks establish implementation
behavior; they do not replace independent validation on the intended research
universe.
