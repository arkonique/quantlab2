# Multi-period portfolio planning

QuantLab2 0.10 adds `multi_period_portfolio`: a deterministic, certainty-equivalent
planner for one existing paper cash/share account. It supports 1–12 explicitly
ordered assets and 1–8 decision intervals. The account keeps its own currency;
CAD remains the default when creating an account. Holdings are long only, cash
cannot be borrowed, execution uses fractional shares and proportional costs,
and fixed fees must be zero.

The planner projects a complete path but exposes only its first rebalance for
separate paper preview and commit. It does not schedule future orders, fund the
account, fetch providers or route broker orders. Forecast means, covariances,
cash returns and future cash flows are declared assumptions, not generated alpha
or a claim about realized investment performance.

## Dashboard workflow

1. Open **Portfolio planner** and select a paper account. Review currency, current
   revision, equity and cash. All held instruments are included and cannot be
   removed from the asset order. Add new instruments explicitly, up to 12 total.
2. Choose carried account quotes, declared manual scenarios or saved raw-price
   snapshots. New instruments require eligible prices and identity/source
   bindings. Existing paper currency, adjustment, event/availability and age
   controls remain active. The planner's quote age can tighten the account policy,
   but cannot loosen it.
3. Set the valuation cutoff and **Forecast known at** timezone-bearing timestamp.
   The declared forecasts must be known by the valuation cutoff. Decision zero
   uses the cutoff's UTC date. **Use current time** updates the visible times.
4. Enter simple interval mean returns, interval volatility and holding bounds in
   the ordered asset table. They apply from each decision date to the next date
   or terminal date, without annualization. The basic form copies these assumptions
   to each interval. Default values are editable assumptions, not estimates.
5. Enter dated decisions, future cash-flow assumptions, cash floors, turnover caps
   and cash returns. Decision dates must increase; the terminal date follows the
   last decision. Decision zero has no cash flow. A withdrawal is due before
   trades and cannot rely on selling holdings at that decision to fund it.
6. **Run projected plan** displays terminal equity, modeled execution costs,
   normalized risk penalty, objective, projected intervals and acceptance/KKT
   diagnostics. Rejected plans cannot be previewed or committed.
7. For an accepted, current plan, **Preview first rebalance** creates a frozen
   costed paper proposal. Inspect orders, prices, fees and remaining cash before
   **Commit first rebalance**. Replan from the updated account for a later decision.

Changing inputs invalidates execution controls; a late response cannot overwrite
a newer form/result selection. Recent plans display saved receipts rather than
silently rerunning old forecasts. Full forecasts, stage detail and lineage remain
collapsed. The orange theme, serif headings, sans-serif body and custom scrollbars
remain in use.

## Forecast units and constraints

Volatility is a decimal interval standard deviation after converting the form's
percentages. The form builds `covariance[i][j] = vol[i] * correlation[i][j] * vol[j]`
with a default identity correlation matrix. It does not infer an annual scale,
rescale by calendar length or estimate a covariance from observed prices. C++
independently checks covariance symmetry/positive semidefiniteness and solves the
planning problem.

**Correlation and interval constraints** accepts an explicit nested correlation
matrix and per-interval override objects. Ordered asset IDs, means, covariance
rows/columns and constraints must use the same order. Overrides may supply:

- `expected_returns`: decimal simple returns for that interval.
- `covariance`: a nested n-by-n interval covariance matrix.
- `lower_bounds` / `upper_bounds`: fractions of the frozen initial NAV.
- `linear_matrix`, `linear_lower`, `linear_upper`: stage linear exposures and
  limits, using the same initial-NAV scaling.

Holding bounds and turnover limits use **fixed initial NAV**, not changing future
portfolio weights. For example, a maximum of 100% caps a position at the original
NAV even if projected equity later grows. Cash floors and flows are actual
account-currency amounts. Cash return is an interval simple return. Asset and
cash projections follow the supplied intervals; unequal dates do not silently
change these units.

The objective balances projected terminal equity with proportional execution
costs and a sum of stage covariance-exposure penalties. This covariance-risk
proxy is not terminal wealth variance, a scenario distribution or a probability
of loss. This is certainty-equivalent MPC-style planning: execute one reviewed
step, observe a new account state, then explicitly replan.

## Acceptance and first-step validity

The solver retains iteration, primal/dual, stationarity, complementarity and
constraint diagnostics. Native acceptance also checks financial reconciliation
and the costed first rebalance. A failed solve remains a rejected research
receipt. An iteration limit or failed acceptance test does not prove that the
mathematical constraints are infeasible; no formal infeasibility certificate is
claimed.

A plan freezes its initial account revision, original paper receipt/ledger head,
source prices, forecasts, costs, constraints and model/executable identities.
Preview accepts the plan ID, account ID, unchanged revision, request ID and
current wall time. It cannot override weights, quotes, costs or forecasts.
Commit accepts the preview ID and that same account/revision relationship.

Preview and commit must occur on the first decision's UTC day, within the plan's
execution window and under source-age checks. The default window is 900 seconds;
the explicit maximum is 3,600 seconds. Expired plans remain replayable but must
be replaced for execution. A changed account revision requires a new plan.
Idempotent request IDs make retries of the same logical operation reviewable.

Only the first rebalance appends paper events. Future projected trades, cash
flows and returns do not change any account ledger. A future contribution in the
plan is not a standing funding instruction or proof that funding will exist.

## Terminal and SDK

Inspect accounts and planner status:

```powershell
python -m quantlab paper-accounts
python -m quantlab paper-account ACCOUNT_ID
python -m quantlab planning
```

The following request illustrates a one-interval, one-asset scenario. Replace
account/revision/instrument IDs and all times/dates with your intended current
cutoff and interval. The instrument must already have an eligible carried paper
quote, or you must add explicit manual/saved source inputs. The 0% mean and 5%
interval volatility are hypothetical inputs, not estimates or recommendations.
Save the request as `portfolio-plan.json`.

```json
{
  "action": "run",
  "account_id": "ACCOUNT_ID",
  "expected_revision": 0,
  "as_of": "2026-12-07T12:00:00Z",
  "forecast_as_of": "2026-12-07T12:00:00Z",
  "asset_ids": ["HELD_INSTRUMENT_ID"],
  "terminal_date": "2026-12-14",
  "risk_aversion": 1,
  "commission_bps": 1,
  "slippage_bps": 1,
  "fixed_fee": 0,
  "allow_fractional": true,
  "max_quote_age_days": 7,
  "max_execution_delay_seconds": 900,
  "periods": [{
    "date": "2026-12-07",
    "expected_returns": [0],
    "covariance": [[0.0025]],
    "cash_return": 0,
    "cash_flow": 0,
    "cash_floor": 0,
    "lower_bounds": [0],
    "upper_bounds": [1],
    "turnover_limit": 2,
    "linear_matrix": [],
    "linear_lower": [],
    "linear_upper": []
  }]
}
```

```powershell
python -m quantlab planning --file portfolio-plan.json
python -m quantlab planning-replay PLAN_ID
```

Run `preview` through a separate request file, replacing IDs/revision and supplying
the current time:

```json
{
  "action": "preview",
  "plan_id": "PLAN_ID",
  "account_id": "ACCOUNT_ID",
  "expected_revision": 0,
  "request_id": "example-reviewed-first-preview",
  "as_of": "2026-12-07T12:01:00Z"
}
```

After reviewing the costed result, a separate file uses `action: "commit"`,
`preview_id`, `account_id`, `expected_revision`, a new logical `request_id` and
current `as_of`. It supplies no replacement quotes or sizing controls. Both
files run through `python -m quantlab planning --file FILE.json`.

SDK methods share these controls:

```python
from quantlab.sdk import LocalClient

client = LocalClient()
status = client.planning()
plan = client.planning("run", **selection)  # The explicit request controls above
verification = client.planning("replay", id=plan["id"])
```

`APIClient.planning` uses the same authenticated `GET/POST /api/planning` route.
Generic research runs and pipeline steps bind `planning_selection`; local jobs
can use action `planning`. These paths do not bypass accepted-plan or paper
revision/source checks.

## Persistence and scope

Replay verifies forecast payload hashes, original paper receipt and source
lineage, the archived selection dependencies, model contract and exact native
calculation. Later forecasts, quotes or account changes do not replace frozen
inputs. A forecast timestamp is an explicit user knowledge assertion, not an
independently certified original publication vintage or a performance backtest.

This closes the defined deterministic multi-period cash/share planning and
reviewed first-step paper execution workflow. Stochastic scenario trees,
integer/fixed-fee optimization, contingent policies, multi-currency trading,
margin/derivative collateral, live execution and externally deployed operations
remain separate expansions. Existing free-source coverage limits, accepted
historical capability and deferred iOS delivery remain unchanged.

[Paper accounts](PAPER_PORTFOLIOS.md), [FX reporting](FX_PORTFOLIOS.md),
[current validation](VALIDATION.md), [remaining scope](OPEN_GAPS.md).
