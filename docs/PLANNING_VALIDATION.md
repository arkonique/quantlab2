# Portfolio planning validation

Passed 2026-12-07T07:44:02.394799+00:00: 43 checks and 5 exact archived plan/paper replays.

An actual saved IBM raw daily snapshot was copied unchanged into an isolated store. Original source bytes, normalized hashes and actual receipt availability were preserved. The paper account and forecasts are explicitly synthetic; no user holdings, credentials, provider requests or broker operations were involved.

The case starts a USD 100,000 paper account, allocates 80% to IBM with 1 bp commission and 2 bp slippage, and compares one- and two-period plans. A declared USD 70,000 withdrawal in the second period changes the first allocation and requires advance cash preparation. Only the separately reviewed first paper rebalance commits; the future withdrawal and later trades never post.

Independent 50-digit Decimal equations verify every projected cash transition, proportional execution cost, holding value, terminal wealth and conservation identity. Currency comparisons allow 0.000001; native feasibility/KKT checks have their own recorded normalized tolerances. Frozen preview parameters and fill/cost outputs match the accepted first step exactly. Duplicate requests return the same receipts; a changed account rejects a new stale preview. Archived plans and paper receipts reproduce after the book changes.

The illustrative interval forecasts (mean 2%, variance 0.0004) and planned withdrawal are test assumptions, not observations or recommendations. This proves this bounded deterministic accounting/execution workflow; it does not validate expected returns, investment performance, executable liquidity or stochastic recourse.

Reproduce with `python scripts/validate_planning_market.py --dataset SAVED_IBM_DATASET_ID`; add `--home PATH` for another private state directory.

[Aggregate receipt](evidence/planning-market.json), [planner workflow and limits](PORTFOLIO_PLANNING.md), [independent optimization reference](evidence/planning-reference.json).
