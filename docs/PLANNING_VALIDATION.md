# Portfolio planning validation

This document records the historical multi-period planning validation run completed on `2026-12-07T07:44:02.394799+00:00`, which passed all 43 checks and reproduced 5 archived plan and paper receipts exactly.

## Isolated setup and planning scenario

A previously saved Alpha Vantage IBM raw daily snapshot was copied unchanged into an isolated test store with its original source bytes, normalized hashes, and receipt availability intact. Both the paper account and return forecasts are explicitly synthetic—no user holdings, API credentials, outbound provider requests, or brokerage actions took part in the run.

Starting from a USD 100,000 paper account with an 80% IBM allocation, 1 bp commission, and 2 bp slippage, the validation compares one-period and two-period plans. Adding a declared USD 70,000 cash withdrawal in the second period shifts the first-period allocation to raise cash in advance. Only the separately reviewed first-step paper rebalance commits to the account ledger; projected future withdrawals and later-period trades never post.

## Verification checks

Independent 50-digit `Decimal` equations verify every projected cash transition, proportional execution cost, holding value, terminal wealth figure, and conservation identity within a currency tolerance of `0.000001`, while the native C++20 solver checks primal/dual feasibility and KKT residuals against its recorded normalized tolerances. The validation confirms that:

- Frozen rebalance preview parameters and costed fill outputs match the accepted first planning step exactly.
- Retrying a request with the same `request_id` returns the identical receipt idempotently.
- Attempting to preview or commit against a changed account revision rejects the stale plan.
- Archived plan and paper receipts replay identically even after subsequent changes to the account book.

## Scope and reproduction

The illustrative interval forecasts (2% mean return, `0.0004` variance) and planned withdrawal serve solely as deterministic test inputs, not market estimates or allocation advice. This run validates the bounded deterministic planning and first-step paper execution contract; it does not establish expected-return accuracy, realized investment performance, executable market liquidity, or stochastic recourse behavior.

To reproduce the run against a saved IBM raw daily snapshot (adding `--home PATH` if stored outside the default state directory):

```powershell
python scripts/validate_planning_market.py --dataset SAVED_IBM_DATASET_ID
```

Evidence and references: [aggregate receipt](evidence/planning-market.json), [planner workflow and limits](PORTFOLIO_PLANNING.md), and [independent optimization reference](evidence/planning-reference.json).
