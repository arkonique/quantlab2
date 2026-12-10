# Option calibration and public market snapshots

`sabr_calibrate` and `heston_calibrate` are native C++20 calibration methods in `quantlab-core.exe` that fit supplied European option bid/ask quotes. The CLI, SDK, authenticated API, and desktop workspace all discover both contracts from the shared model catalog (`data/methods/calibration.json`). Python handles public quote retrieval, quote filtering, and experiment archiving; all numerical optimization and pricing execute in the native engine.

In the desktop workspace, selecting a stored Deribit snapshot together with either calibration model strips out hypothetical template quotes, applies the fixed quote-selection rules, and binds the exact source hash to the archived experiment. SABR defaults to the earliest eligible expiry unless you specify an exact ISO expiry, while Heston selects the documented multi-expiry basket. Because these captures are live chain snapshots, current-chain binding rejects claims of historical `as_of` reconstruction.

```powershell
python -m quantlab run sabr_calibrate --dataset SNAPSHOT_ID --params '{}'
python -m quantlab run heston_calibrate --dataset SNAPSHOT_ID --params '{}'
```

The Python SDK also exposes `calibration_expiry` and explicit `calibration_selection` overrides. Every run preserves its resolved parameters, selection filters, quote-quality diagnostics, source-records hash, and archived engine binary so replay verifies both the input snapshot and exact numerical output. Fit-acceptance thresholds are strictly caller-supplied inputs and are never relaxed automatically after a rejected calibration.

## Live public market snapshots

Calling `quantlab.market_data.options_snapshot("BTC")` (or `"ETH"`) fetches active inverse European options from Deribit's public `get_instruments`, `get_book_summary_by_currency`, and `get_index_price` endpoints without requiring an API key. Connected paid market-data feeds keep their own provider authentication and map their option chains onto the same native quote contract described below.

Raw provider response bodies are preserved in `raw`, and the dataset store persists them alongside normalized records, request metadata, and retrieval timestamps. Each capture represents an accepted current snapshot rather than a reconstructed historical chain: the venue summary creation time is recorded separately as `quote_timestamp`, while `available_at` is set no earlier than receipt time because USD-equivalent premiums depend on the separately fetched spot index. Since the three endpoints are polled asynchronously, a stored snapshot does not guarantee simultaneous order-book states or executable liquidity.

Inverse BTC and ETH option quotes are denominated in **coin units** and converted to USD equivalents using the observed index price `X` (not the forward `F`):

```text
bid_usd = bid_coin * index_price_usd
ask_usd = ask_coin * index_price_usd
discount_factor = index_price_usd / underlying_forward_usd
```

The implied discount factor reflects Deribit's published implied-rate convention `R = ln(F/X)/T`, giving `exp(-R*T) = X/F`, rather than an independent USD risk-free curve. Because the underlying derivatives are coin-settled inverse contracts, USD-equivalent quotes serve strictly as a consistent valuation representation and do not imply ordinary USD cash settlement. Time to maturity is computed from exact UTC seconds divided by 365 days. Venue mark prices and mark implied volatilities remain labeled as model marks, missing bids or asks stay `null` instead of being filled from marks, and open interest is excluded from selection due to its eight-hour publication delay.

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

By default, quote selection keeps out-of-the-money calls and puts with 7–365 days to expiry, positive uncrossed two-sided quotes, relative bid/ask spread at most 50%, and log-moneyness within `±0.6`. Each expiry is normalized to a single median forward; if any quote deviates by more than 0.2% from that median, the expiry is rejected and the applied normalization is logged. Duplicate strikes keep the narrowest spread, capped chains are stratified across strikes, and every fifth selected quote is assigned to holdout. For Heston, `calibration_inputs` combines up to three eligible expiries closest to 30, 90, and 180 days as a transparent selection rule rather than a claim of an optimal research universe. Returning an empty job list simply means the snapshot did not satisfy these eligibility rules.

## Native input contract

```json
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

Both calibrators require more training quotes than free parameters and accept at most 128 total quotes. Inputs are validated for finite bounds, positive maturities and discount factors, forward consistency, and bid/ask intersection with European no-arbitrage price bounds. `sabr_calibrate` fits `alpha`, `rho`, and `nu` on a single common forward and expiry while holding `beta` (default `0.5`) and `shift` (default `0`) fixed. `heston_calibrate` jointly fits `initial_variance`, `kappa`, `theta`, `vol_of_vol`, and `rho`, reporting Feller's condition without constraining the optimizer to satisfy it. Callers may pass optional `initial_parameters` and `parameter_bounds` objects keyed by those exact parameter names (with `[lower, upper]` arrays); unknown keys are rejected so a typo can never silently drop a constraint.

Default Heston search bounds are `[0.00001, 4]` for both initial and long-run variance, `[0.05, 50]` for `kappa`, `[0.01, 10]` for `vol_of_vol`, and `[-0.98, 0.98]` for `rho`. The wide mean-reversion and vol-of-vol ranges accommodate crypto option smiles—an earlier equity-oriented `vol_of_vol` ceiling of 4 hit the active bound on live BTC chains and was widened after reviewing that diagnostic without relaxing any spread-fit gate. Callers can pass tighter custom bounds, while upper numerical safety ceilings match the standalone pricer at `100` for variance and mean reversion and `20` for `vol_of_vol`.

The objective minimizes training midpoint residuals scaled by `max(half_bid_ask_spread, price_floor)` using bounded multi-start damped Gauss–Newton / Levenberg–Marquardt with finite-difference Jacobians, working in log coordinates for strictly positive parameters and linear coordinates for `rho`. Coordinates on an active bound with an outward gradient are fixed during the local step so free coordinates can reach constrained stationarity without stalling on naive projection clipping. Held-out quotes never enter the objective or initial-guess logic. Across multi-start trials, selection prefers a converged candidate whenever objective values lie within `tolerance * (1 + minimum observed objective)`; if a nonconverged start achieves a materially lower objective, its failed convergence flag is preserved honestly. Every trial's start, objective, termination reason, and equivalence tolerance are returned.

During optimization, SABR prices via Hagan's lognormal implied-volatility approximation and Black's formula, while Heston shares its Lewis characteristic-function evaluations across all strikes sharing a maturity on a 4,096-node, upper-300 Simpson grid (chosen after independent recovery tests revealed low-resolution Simpson bias). Once optimization finishes, final Heston prices are independently recomputed through the full refined and doubled-domain pricer checks.

## Reading calibration results

Four distinct acceptance indicators govern the final verdict:

- `optimizer_converged`: true only when a stationarity or small-step stopping rule fires; hitting `max_iterations` is never labeled converged.
- `pricing_converged`: requires the final pricer's mesh and tail checks to pass and agree with candidate optimization prices within `0.1` half-spread units.
- `fit_within_tolerance`: requires **both** training and held-out spread RMSE (whenever holdouts are present) to be at most `max_spread_rmse`.
- `converged`: combines all three gates above with finite-grid arbitrage checks.

Inspect every gate and metric directly: passing a configurable `max_spread_rmse` threshold does not guarantee that every individual quote lands inside its bid/ask spread. Results retain each quote's bid, ask, model price, currency residual, half-spread residual, and implied-volatility residual (leaving invalid midpoint IVs as `null` rather than extrapolating), along with separate train/holdout RMSE, in-spread fractions, all multi-start trajectories, active bound hits, and local Jacobian conditioning in the optimizer's coordinates.

Jacobian conditioning serves as a local numerical identification diagnostic rather than a statistical confidence interval; single-expiry Heston fits explicitly warn about weak parameter identification. Likewise, discrete grid monotonicity, vertical-spread, and convexity checks do not certify global wing or calendar no-arbitrage across an entire surface, and Hagan's SABR approximation is not globally arbitrage-free.

## Validation and boundaries

`tests/test_calibration.py` cross-checks both calibrators against independent QuantLib 1.44 SABR and analytical Heston targets across planted-parameter recovery, held-out quotes, noisy bid/ask spreads, weakly identified regimes, invalid inputs, and tight iteration limits. Those tests verify numerical implementation agreement in their tested regimes rather than live market fit. `tests/test_market_data.py` validates index/forward conversions, timestamp semantics, missing sides, raw payload retention, and job selection against offline fixtures, while the live-validation workflow separately archives actual public snapshots and observed market residuals. QuantLib is an optional validation dependency and is skipped automatically when absent.

Primary references:

- [Deribit inverse options specification and quote convention](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options)
- [Public option summaries](https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency)
- [Public instrument metadata](https://docs.deribit.com/api-reference/market-data/public-get_instruments)
- [Deribit options data collection guidance](https://docs.deribit.com/articles/options-data-collection-best-practices)
- [Cui, del Baño Rollin and Germano, Full and fast calibration of the Heston stochastic volatility model](https://arxiv.org/abs/1511.08718)

Note that QuantLab2 computes finite-difference Jacobians rather than Cui et al.'s analytical Jacobian, and multi-start local convergence never proves global optimality.
