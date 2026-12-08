# Option calibration and public market snapshots

The C++ methods `sabr_calibrate` and `heston_calibrate` fit supplied European
option bid/ask quotes. The terminal, service and dashboard discover both methods
from the shared model catalog. Python only fetches and selects data; it does not
replace the numerical C++ implementation.

In the dashboard, select a Deribit stored dataset and either calibration model.
The host removes hypothetical template quotes, applies the fixed quote-selection
rules, and binds the exact source hash to the experiment. SABR defaults to the
earliest eligible expiry; select its exact ISO expiry to override that choice.
Heston selects the documented multi-expiry set. Current-chain binding rejects
historical `as_of` reconstruction claims.

```powershell
python -m quantlab run sabr_calibrate --dataset SNAPSHOT_ID --params '{}'
python -m quantlab run heston_calibrate --dataset SNAPSHOT_ID --params '{}'
```

The SDK also accepts `calibration_expiry` and explicit `calibration_selection`
controls. Parameters, filters, selection quality, source records hash and engine
are retained. Reproduction verifies the stored source snapshot as well as the
archived engine and exact result. Threshold changes are explicit user inputs,
never automatic responses to a rejected fit.

## Live public input

`quantlab.market_data.options_snapshot("BTC")` fetches active inverse options
using Deribit's public `get_instruments`, `get_book_summary_by_currency` and
`get_index_price` endpoints. ETH is also supported. No API key is required for
these public endpoints. Connected paid feeds retain their own provider setup;
their options can use the same native quote contract below.

Original response texts are returned in `raw`. The platform dataset store can
persist these along with normalized records, request descriptions and retrieval
times. These are current accepted snapshots, not reconstructed historical chains.
The summary creation timestamp is retained separately as `quote_timestamp`.
`available_at` is at least receipt time because a normalized USD premium depends
on the separately fetched index. The three endpoints are asynchronous; a snapshot
does not imply simultaneous order books or execution availability.

Inverse BTC/ETH option premiums are **coin amounts**. Conversion to USD equivalent
uses the observed index X, not the forward F:

```
bid_usd = bid_coin * index_price_usd
ask_usd = ask_coin * index_price_usd
discount_factor = index_price_usd / underlying_forward_usd
```

The discount factor follows Deribit's published implied-rate convention
`R = ln(F/X)/T`, so `exp(-R*T) = X/F`. It is not an independently observed USD
risk-free curve. The derivative is an inverse, coin-settled contract. A USD
equivalent quote is a valuation representation, not a claim that settlement is an
ordinary USD cash payment. Maturity uses exact UTC seconds divided by 365 days.
Mark price/mark IV remain labeled model marks. A missing bid or ask remains null;
no mark becomes a two-sided calibration target. Open interest has an eight-hour
publication delay and is not used to select calibration observations.

```python
from quantlab.market_data import options_snapshot, calibration_inputs
from quantlab.native import run

snapshot = options_snapshot("BTC")
jobs = calibration_inputs(snapshot, model="sabr")  # one smile per eligible expiry
for job in jobs:
    result = run(job["method"], job["params"])
    print(job["expiries"], result["converged"], result["holdout_metrics"])

joint_jobs = calibration_inputs(snapshot, model="heston")
```

Selection defaults to 7–365 days, positive uncrossed two-sided quotes, relative
spread at most 50%, log moneyness within 0.6, and OTM calls/puts. Each expiry uses
one median forward; deviations over 0.2% reject that expiry, and the applied
normalization is reported. Strikes are deduplicated by narrowest spread and
stratified when capped. Every fifth selected quote is held out. Heston combines
up to three eligible expiries near 30, 90 and 180 days; this is a transparent
selection rule, not an assertion that those quotes are the correct research
universe. Empty jobs mean the supplied snapshot did not satisfy the rules.

## Native input contract

```
{
  "quotes": [{
    "id": "provider instrument identifier",
    "forward": 100, "strike": 105, "maturity": 0.5,
    "discount_factor": 0.98, "option": "call",
    "bid": 3.1, "ask": 3.3, "holdout": false
  }],
  "multi_starts": 3, "max_iterations": 100,
  "price_floor": 0.00001, "tolerance": 0.0000001,
  "max_spread_rmse": 2
}
```

Each method needs more training observations than free parameters and at most
128 total observations. Bounds, bid/ask intersection with European price bounds,
positive maturity/discount factors and compatible forwards are validated. SABR
fits `alpha`, `rho`, `nu`, holds `beta` (default 0.5) and `shift` (default zero)
fixed, and requires one common forward and expiry. Heston jointly fits
`initial_variance`, `kappa`, `theta`, `vol_of_vol`, `rho`. Its Feller condition is
reported rather than imposed. Supply optional `initial_parameters` and
`parameter_bounds`, keyed by these names; each bound is `[lower,upper]`.
Unknown names in either nested object are rejected so a misspelled constraint
cannot silently disappear.
Default Heston bounds are variance `[0.00001,4]` for both initial and long-run
variance, kappa `[0.05,50]`, vol-of-vol `[0.01,10]` and rho `[-0.98,0.98]`.
The broad reversion and vol-of-vol bounds accommodate crypto option chains;
an earlier equity-style vol-of-vol ceiling of four bound-constrained the live
BTC fit and was expanded after inspecting that diagnostic. No spread-acceptance
threshold was relaxed. User bounds may be narrower; high-end numerical limits
are 100 for variance/reversion and 20 for vol-of-vol, matching the final pricer.

The optimizer minimizes training midpoint residuals divided by
`max(half_bid_ask_spread, price_floor)`. It uses bounded multi-start damped
Gauss–Newton/Levenberg–Marquardt, central/one-sided finite differences, log
coordinates for positive parameters and linear coordinates for correlation.
Outward-gradient active-bound coordinates are fixed during the local step so
free parameters can reach constrained stationarity; clipping alone can stall.
Held-out observations never enter the objective or initial volatility estimate.
Multi-start selection prefers a converged candidate when objective differences
are within `tolerance*(1+minimum observed objective)`. A materially better failed
candidate retains its failed convergence status. Every trial, the selected start,
minimum observed objective and equivalence tolerance remain in the result.
SABR uses the Hagan lognormal approximation and Black prices. Heston shares its
Lewis characteristic-function evaluation across strikes of a common maturity.
The default 4,096-node, upper-300 integration grid was chosen after independent
recovery tests exposed low-resolution Simpson bias. Final Heston prices are
recomputed using the existing pricer's refined and doubled-domain grids.

## Reading results

`optimizer_converged` means a stationarity or small-step termination criterion
was met; iteration exhaustion is not called convergence. `pricing_converged`
requires the final pricer's mesh/tail checks and candidate-to-final discrepancy
of at most 0.1 half-spread units. `fit_within_tolerance` requires **both** training
and held-out spread RMSE at most `max_spread_rmse` (when holdouts exist).
`converged` combines these gates with finite-grid arbitrage checks. Inspect all
gates and metrics: the acceptance threshold is configurable and does not mean
every fitted observation lies inside its spread.

Results retain each supplied bid/ask, prediction, currency price residual,
spread residual, implied-volatility residual, separate train/holdout RMSE,
in-spread fractions, all start objectives/terminations, bound hits, and local
Jacobian conditioning in the stated coordinates. Invalid midpoint IVs are null
rather than extrapolated. Conditioning is a numerical identification diagnostic,
not a parameter confidence interval. A single-expiry Heston fit explicitly warns
about weak identification. Grid monotonicity, vertical-spread bounds and convexity
checks do not certify a full surface's wings or calendar arbitrage. SABR's Hagan
approximation is not globally arbitrage free.

## Validation and boundaries

`tests/test_calibration.py` uses independent QuantLib 1.44 SABR and analytic
Heston targets for planted-parameter recovery, separate held-out prices, noisy
spreads, degenerate identification, rejected inputs and honest iteration limits.
These recovery tests establish implementation agreement for their parameter
regimes; they are not live-market fit evidence. `tests/test_market_data.py`
checks known index/forward conversion, timestamps, missing sides, raw retention
and ready job selection using offline provider fixtures. The root live-validation
run separately records actual public snapshots and market residuals. QuantLib is
optional in the application; independent tests skip when it is unavailable.

Primary references:

- [Deribit inverse options specification and quote convention](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options)
- [Public option summaries](https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency)
- [Public instrument metadata](https://docs.deribit.com/api-reference/market-data/public-get_instruments)
- [Deribit options data collection guidance](https://docs.deribit.com/articles/options-data-collection-best-practices)
- [Cui, del Baño Rollin and Germano, Full and fast calibration of the Heston stochastic volatility model](https://arxiv.org/abs/1511.08718)

The implementation uses finite-difference Jacobians, not Cui et al.'s analytic
Jacobian. Multi-start numerical convergence does not prove a global optimum.
