# Multi-period portfolio planning

`multi_period_portfolio` is a deterministic, certainty-equivalent multi-period allocation planner executed in the native C++20 engine (`quantlab-core.exe`) against a single existing paper cash-and-share account. It supports 1–12 explicitly ordered assets across 1–8 decision intervals while preserving the account's single base currency (CAD by default when creating an account). Positions remain long-only with no cash borrowing, execution uses fractional shares and proportional transaction costs, and `fixed_fee` must be zero.

Although the planner projects a full multi-period trajectory, it exposes only the first rebalance step for separate reviewed preview and commit inside the paper ledger. It does not schedule future trades, fund accounts automatically, query external providers, or route broker orders. Declared return means, covariances, cash yields, and planned external flows are researcher assumptions—never generated alpha or claims about realized investment returns.

## Desktop workflow

1. Open **Tools → Portfolio planner** and select a paper account to inspect its currency, current revision, equity, and cash balance. All currently held instruments are locked into the ordered asset list, and you may add new instruments explicitly up to the 12-asset cap.
2. Select market inputs from carried account quotes, declared manual scenarios, or saved raw-price snapshots. Newly added instruments require eligible prices and explicit identity/source bindings, and all standard paper currency, raw-price, event/availability, and quote-age guards apply. The planner's `max_quote_age_days` control can tighten the account's age limit, but never relax it.
3. Set the valuation cutoff and timezone-bearing **Forecast known at** timestamp, ensuring declared forecasts are known on or before the valuation cutoff. Decision zero uses the cutoff's UTC date; **Use current time** refreshes visible timestamps.
4. Populate simple interval expected returns, interval volatility, and holding bounds across the ordered asset table. Values apply from each decision date to the next decision or terminal date without annualization, and the basic form replicates those assumptions across every interval. Default entries are editable placeholders, not statistical estimates.
5. Configure dated decisions, future cash-flow assumptions, cash floors, turnover limits, and cash returns. Decision dates must strictly increase and terminate before the terminal date. Decision zero carries zero external cash flow, and any future withdrawal falls due *before* trading at that step—it cannot depend on liquidating holdings during the same decision to fund itself.
6. Select **Run projected plan** to inspect terminal equity, modeled execution costs, normalized risk penalty, objective value, per-interval projections, and solver acceptance/KKT diagnostics. Rejected plans cannot proceed to preview or commit.
7. When an accepted plan matches the current account state, choose **Preview first rebalance** to create a frozen, costed paper proposal. Verify orders, marks, fees, and post-trade cash before choosing **Commit first rebalance**, and replan explicitly from the updated account at the next decision date.

Editing any form input invalidates active execution buttons, and stale asynchronous responses cannot overwrite a newer selection or result. Recent plans display persisted receipts rather than silently rerunning old forecasts, with detailed forecast tables, stage breakdowns, and lineage kept collapsible.

## Forecast units and constraints

Interval volatility converts from form percentages to a decimal standard deviation, and the form constructs `covariance[i][j] = vol[i] * correlation[i][j] * vol[j]` using an identity correlation matrix by default. Nothing is annualized, rescaled by calendar day count, or estimated from historical prices; the native C++20 engine independently verifies covariance symmetry and positive semidefiniteness before solving.

Under **Correlation and interval constraints**, you can provide an explicit nested correlation matrix and per-interval override objects aligned strictly with `asset_ids`. Overrides support:

- `expected_returns`: decimal simple returns for that interval.
- `covariance`: nested `n × n` interval covariance matrix.
- `lower_bounds` / `upper_bounds`: position limits expressed as fractions of the frozen initial NAV.
- `linear_matrix`, `linear_lower`, `linear_upper`: stage linear exposure constraints scaled to the same frozen initial NAV.

Holding bounds, turnover caps, and linear constraints always scale against **fixed initial NAV** rather than evolving projected equity—for example, an upper bound of `1.0` (100%) caps a holding at the account's starting NAV even if projected portfolio equity grows later in the horizon. Cash floors and external flows are denominated in actual account-currency units, and cash return is a simple interval return. Unequal intervals between decision dates never rescale supplied units implicitly.

The objective trades off projected terminal equity against proportional execution costs and summed stage covariance-exposure penalties. That penalty acts as a quadratic risk proxy rather than terminal wealth variance, a scenario distribution, or a probability of loss. In practice this operates as certainty-equivalent model predictive control (MPC): execute one reviewed step, observe realized state, and explicitly replan.

## Acceptance and first-step validity

Solver receipts record iteration counts alongside primal, dual, stationarity, complementarity, and constraint residuals, while native acceptance verifies both financial reconciliation and exact feasibility of the costed first rebalance. Any failed solve persists as a rejected research receipt; hitting an iteration limit or failing an acceptance check does not certify mathematical infeasibility, and no formal infeasibility certificate is claimed.

Every plan freezes its baseline account revision, prior paper receipt and ledger head, source quotes, forecasts, cost parameters, constraints, and model/engine digests. Previewing takes `plan_id`, `account_id`, the unchanged `expected_revision`, `request_id`, and current wall time without allowing overrides to weights, prices, costs, or forecasts; committing takes the resulting `preview_id` under the exact same account and revision constraints.

Both preview and commit must occur on the first decision's UTC calendar day, inside the plan's execution window (900 seconds by default, capped at 3,600 seconds), and while source quotes remain within age limits. Expired plans stay replayable for audit but must be replaced before execution, and any account mutation forces a fresh plan. Account-scoped idempotent `request_id` values allow safe retries without duplicating operations.

Only the committed first rebalance writes events to the paper ledger. Projected later trades, returns, and external cash flows never touch account history, and declaring a future contribution inside a plan neither schedules funding nor proves cash will be available.

## Terminal and SDK

Inspect existing paper accounts and planner status:

```powershell
python -m quantlab paper-accounts
python -m quantlab paper-account ACCOUNT_ID
python -m quantlab planning
```

The following hypothetical request configures a single-interval, single-asset plan (save as `portfolio-plan.json`, substituting your account ID, current revision, held instrument ID, and intended dates/timestamps). The instrument must carry an eligible paper quote or be paired with explicit manual or saved source inputs. The 0% expected return and 5% interval volatility are illustrative placeholders, not forecasts or recommendations.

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

Stage the reviewed first rebalance through a separate preview file (updating IDs, revision, and current UTC timestamp):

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

Once you have reviewed the costed proposal, commit it via a third JSON file specifying `"action": "commit"`, `preview_id`, `account_id`, `expected_revision`, a fresh `request_id`, and current `as_of`—with no replacement quotes or sizing overrides—passed to `python -m quantlab planning --file FILE.json`.

The Python SDK exposes identical controls through `LocalClient` and `APIClient` (over the authenticated `GET`/`POST /api/planning` endpoint):

```python
from quantlab.sdk import LocalClient

client = LocalClient()
status = client.planning()
plan = client.planning("run", **selection)  # Same explicit request payload shown above
verification = client.planning("replay", id=plan["id"])
```

Generic research runs and pipeline steps can bind `planning_selection`, and local background jobs support the `planning` action; none of these entry points bypass solver acceptance, source eligibility, or account revision checks.

## Persistence and scope

Plan replay re-verifies forecast payload hashes, original paper receipt and source lineage, archived selection dependencies, the model contract, and the native C++20 calculation against its frozen inputs. Newer quotes, forecasts, or subsequent account mutations never alter archived plans. Remember that `forecast_as_of` records the operator's declared knowledge cutoff rather than an independently audited publication vintage or a live performance backtest.

This workflow covers deterministic multi-period cash-and-share planning with reviewed first-step paper execution. Stochastic scenario trees, mixed-integer or fixed-fee optimization, contingent recourse policies, multi-currency trading, margin or derivative collateral, live brokerage execution, and externally hosted multi-user deployments remain outside scope, alongside existing free-source limits, reduced historical security-master coverage, and deferred iOS delivery.

Related guides: [Paper accounts](PAPER_PORTFOLIOS.md), [FX reporting](FX_PORTFOLIOS.md), [current validation](VALIDATION.md), and [remaining scope](OPEN_GAPS.md).
