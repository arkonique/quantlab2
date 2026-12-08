# Current scope and model-gap status

For repairs to features already shipped, use the fixed
[confirmed issue register](KNOWN_ISSUES.md).

Current readiness and accepted limitations are summarized in the
[maintained limitations manual](manuals/LIMITATIONS.md). All active E1–E6 repairs
are closed or explicitly accepted; the older release sections below are historical
records and do not supersede the current CAD/SARON or feed repair evidence.

Completion is governed by the fixed [delivery contract](DELIVERY_CONTRACT.md).
The sections below retain release history, data blockers and capability limits;
they are not an expanding checklist of mandatory new features.

## Accepted limitation: historical instrument data

Removed from open development gaps by user decision. The supported product
retains bounded listing queries, saved snapshots, reviewed event evidence and
import/replay tools. Complete market-wide history is outside current scope.
[Historical capability limits](HISTORICAL_COVERAGE.md) list the tested exact
dates and missing coverage classes. Existing integrity and unsupported-coverage
checks remain active. Paid data is optional.

## Delivered in 0.11: committed-ledger FX money attribution

The new native bridge walks every committed cash/share paper revision between
paired receipts and decomposes trades, flows, fees, income, splits and marks.
Converted funding is excluded from P&L. Local, FX and interaction components,
signed local categories and account/checkpoint totals reconcile ending wealth
to starting wealth plus external flows.

Seven existing no-key Bank of Canada indicative daily series supply a common
observed date at or before each checkpoint under a bounded lag. The report uses
source availability at one retrospective cutoff, retains later-availability
flags and verifies the entire paper/FX lineage with archived replay. It creates
no conversions or broker orders and does not calculate reporting-currency TWR.

This closes the defined transaction-aware money bridge for up to 20 accounts,
500 total stages and 20,000 shadow events. Benchmark/regulatory attribution,
linked performance returns, intraday FX execution, FX swaps/basis, collateral,
XVA and multi-currency settlement remain separate. Existing free full
CAD/AUD/NZD OIS and current SARON coverage gaps remain open. The 0.11 registry
has 58 methods and 96 scoped source definitions.
[Workflow and limits](FX_LEDGER_ATTRIBUTION.md),
[actual-source validation](FX_LEDGER_VALIDATION.md).

## Delivered in 0.10: deterministic multi-period planning

The native planner projects 1–8 dated decision intervals for 1–12 ordered assets
in one existing paper account. Declared interval return/covariance assumptions,
proportional costs, cash floors/flows, fixed initial-NAV holding/turnover/linear
constraints and financial/KKT acceptance produce an immutable projected plan.
Only its accepted first rebalance can pass a separate frozen preview and paper
commit with account revision, source-age, same-day and expiry checks.

Later trades, funding and returns remain assumptions; no future order schedule,
provider fetch or broker routing is created. The sum of stage covariance penalties
is a risk proxy, not terminal variance or proof of predictive performance. The
continuous model requires fractional long-only shares, nonnegative cash and zero
fixed fee. Forecast, source, paper and native dependencies remain replayable.

This closes the defined certainty-equivalent planning/first-step paper workflow.
Stochastic scenario trees, contingent controls, integer/fixed-fee optimization,
multi-currency trading, derivative margin and external operations remain separate
expansions. The 0.10 registry has 57 methods and 96 scoped source definitions.
[Workflow and limits](PORTFOLIO_PLANNING.md), [validation](VALIDATION.md).

## Delivered in 0.9: spot-FX consolidation and fixed-holding attribution

Existing single-currency paper accounts can be consolidated in CAD or another
supported reporting currency. C++ converts cash/positions, reconciles exposures,
measures proportional FX sensitivity and applies declared hypothetical stresses.
Strict paired-receipt attribution decomposes local-price, FX and interaction P&L
only when quantities/cash are unchanged and no intervening non-mark events occur.

Seven no-key Bank of Canada daily series supply indicative CAD-pivot rates.
A common observation date, time/age eligibility, positive unambiguous rates and
frozen paper/source lineage remain required. Run/replay reads saved data; explicit
refresh performs the free provider requests. No live orders, cash conversion,
executable quote or original historical publication-vintage claim is introduced.

This closes the defined cash/share spot-FX reporting workflow. FX forwards and
basis, cross-currency swaps, derivative collateral/XVA, transaction-aware FX
attribution and hedge execution remain separate expansions. The 0.9 registry recorded
56 methods and 96 individually scoped source definitions. Final validation and
deployment evidence are in [VALIDATION.md](VALIDATION.md).
[FX workflow and exact limits](FX_PORTFOLIOS.md).

## Delivered in 0.8: paper portfolios and local monitoring

Persistent long-only cash/share accounts, average-cost P&L attribution,
unitized external flows, dated valuation history and frozen post-cost
rebalances are implemented through the dashboard, CLI, SDK and authenticated
API. Native C++ performs accounting, order sizing and health statistics;
transactional revisions, idempotent requests, source bindings and immutable
receipt/event chains protect the persisted book and archived replay.

Account drawdown, concentration, manual/stale-price and model/data-health
checks retain local alerts and evaluation evidence. Automatic valuation uses
newer eligible saved snapshots only. The service/continuous worker must remain
running; no outbound provider polling, real broker routing or automatic trades
are implied. Acknowledgement records review without resolving the condition.

This closes the defined paper cash/share workflow and local monitoring gap.
Multi-currency margin books, derivative collateral, live execution, tax-lot
reconciliation, distributed alert operations and external institutional approval
remain separate expansions. The 0.8 registry recorded 54 methods and 96 sources;
final check totals are in [VALIDATION.md](VALIDATION.md).
[Paper scope and examples](PAPER_PORTFOLIOS.md).

## Delivered in 0.7: published curve loading and exact SARON history

The 0.7 registry has 51 numerical contracts and 96 catalog entries. The new C++
`published_rates_curve` loads complete grids without compression and performs
zero conversion, log-discount interpolation and a declared frozen-curve roll.
Free Eurex snapshots supply USD SOFR, EUR ESTR, GBP SONIA, JPY TONA and CHF SARON
discount curves; four exact EURIBOR identities remain separate projection
curves. The Bank of England whole/short fitted SONIA OIS segments remain separate.
Loaded curves support dated valuation and zero-curve risk; numerical acceptance
is not an independent par-quote fit and cannot authorize quote-refit risk.

The eight currency profiles, CAD default, same-currency dated parents, fixing
identity/cutoff checks and supplied instrument calibration remain supported.
The dashboard uses compact controls, primary results and collapsed receipts.
Original source bytes, printed precision, evaluation dates, actual receipt,
age policy and exact executable dependencies remain replayable. Final check
counts and dated source evidence are in [VALIDATION.md](VALIDATION.md), not
inferred from adapter or model totals. The 0.6 portable release remains intact.

[Source identities, conventions and loading](PUBLISHED_CURVES.md),
[currency profiles and SARON history](CURRENCY_RATES.md),
[workflow and setup](RATES_WORKFLOW.md).

## Still open: current complete SARON fixing coverage

The exact SNB `zirepo/D0(H0)` secondary history is implemented at its supplied
precision, distinct from SNB's rounded monetary-policy display. The received
snapshot has 6,903 observations from June 30, 1999 through November 13, 2026.
It is stale for current realized accruals and lacks 14 known administrator
correction dates. Those rates are not filled. Automated acquisition of a current,
complete SIX closing-fixing series remains research; no complete closure is
claimed. Published CHF discount factors do not supply missing past fixings.
Provider derived-use and licensing conditions remain separate from download
access. [Exact limits](CURRENCY_RATES.md#saron-historical-coverage-in-07).

## Still open under free-only scope: full CAD / AUD / NZD OIS data

The user selected free sources only. No verified usable free full CAD CORRA,
AUD AONIA or NZD OCR/NZIONA published discount curve was found. Existing official
fixings, government-bond yields and sparse futures observations do not supply a
complete OIS curve. Ordinary BKBM swaps and realized NZONIA do not become OCR OIS.

The actual December 4, 2026 DTCC public report contains 477 / 28 / 8 CAD / AUD /
NZD same-currency OIS rows. A stricter recent new-trade, non-package candidate
screen leaves 87 / 19 / 4. These are unreconciled candidates, not accepted
independent quotes. Sparse AUD/NZD maturities, unresolved amendment/termination
chains and missing cashflow/observation/collateral conventions prevent a complete
source-backed curve claim. LCH automation restrictions and masked numeric
Chatham fields also prevented usable integration. The checked alternatives and
precise boundaries are recorded in [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md).

Optional keyed provider adapters are separate expansion paths. A 14-day trial is
not a permanent free source; none was used to close these gaps. Actual supplied
calibration instruments remain supported without claiming free market coverage.

## Source continuity: Eris anonymous endpoint retirement

[Eris's primary notice](https://erisfutures.com/news/action-required-changes-erisfuturescom-and-eris-public-ftp-effective-january-1-2027)
announces a January 1, 2027 anonymous-file retirement. Replacement registered
transport remains unvalidated; frozen receipts remain replayable.
[Access details and source notice](PUBLISHED_CURVES.md#source-rights-and-continuity).

## Retained delivery: dated multicurve rates and fixing-aware instruments

Release 0.5 delivers the defined USD OIS/term/basis implementation through four
C++ methods: `overnight_coupon`, `multicurve_swap`, `multicurve_bootstrap` and
`multicurve_quote_risk`. Dated schedules, payment lags, overnight observation
conventions and required-fixing availability are supported in the
**Rates** dashboard. All four numerical contracts, including
complete dependent-curve quote refits, are callable through the terminal, SDK,
authenticated API, pipelines and dashboard model library. They are no longer an
open implementation gap.

Free Eris SOFR model-curve/cashflow data and official NYFed fixings/index have
saved-source bindings and archived replay. Own typed term-fixing imports retain
declared source, index, tenor and availability semantics; authorized custom REST
sources use masked credentials. Additional legal conventions and independent
paid term/basis inputs remain explicit, as do cross-currency and XVA boundaries.

The 0.5 release recorded 50 methods (48 standalone C++ and two pinned native
HiGHS contracts), 83 source definitions, 555 tests and 46,212 independent checks.
Real SOFR validation passed 2,110 checks and 35 exact replays. Independent term
and basis comparisons are synthetic; the public-data result does not certify
their live market inputs. Receipt-time knowledge and the frozen vendor-curve
roll are retained without an original-publication-vintage claim.

[Numerical contracts](MULTICURVE_RATES.md), [workflow and setup](RATES_WORKFLOW.md),
[actual validation](RATES_VALIDATION.md),
[pipeline example](../examples/multicurve_pipeline.json).

## Delivered: globally controlled volatility-surface construction

Release 0.4.0 adds two reusable surface families with global static shape
controls, explicit maturity policies and empirical acceptance gates:

- Native C++ modified-power-law SSVI calibration and evaluation, with sufficient
  all-strike butterfly/calendar conditions, a monotone variance curve, density
  diagnostics and analytic Greeks.
- Native C++ HiGHS calibration of flexible normalized-call grids, with C++
  evaluation. Shared strike knots, convex decreasing calls and ordered expiry
  rows imply nonnegative mean-one atomic distributions and global calendar
  control. Finite terminal support and one-sided Greeks are explicit.

Terminal, dashboard, SDK, API and pipelines share contracts. Generated quotes,
original raw snapshots, selector dependencies, executable/solver identities,
model contracts and acceptance diagnostics are retained for archived replay.
Held-out targets never choose fitted knots, expiry nodes or optimizer starts.

Fresh BTC and ETH observed-expiry fits passed the unchanged strike-holdout gates.
Accepted use is restricted to their exact calibrated maturities. Whole-expiry
interpolation checks failed and remain rejected; other maturities cannot inherit
observed-expiry approval. Explicit model scenarios retain mathematical validity
without an empirical market-approval claim. The shared-shape SSVI fits also
rejected these quote bands. This is a documented model/data acceptance boundary,
not a reason to lower thresholds or fabricate accepted outputs.

[Contracts and SSVI derivation](SURFACES.md), [convex-call proof and calibration](CONVEX_SURFACES.md),
[actual validation results](SURFACE_VALIDATION.md), [regression/reference record](VALIDATION.md).
The retained 0.4 validation record has 487 regression tests and 43,161 independent
numerical checks; its market report retains all eight accepted/rejected
family/mode runs.

## Why separate smile checks were insufficient

The pre-extension SABR example used forward 100, discount 1, beta 1 and zero
rho/nu. A six-month flat smile at 40% priced the ATM call at 11.24629160; a
year-long smile at 15% gave 5.97852881. Both passed supplied-strike checks, while
the stitched calendar spread was -5.26776279. The new surface validators reject
inverted total variance or decreasing normalized calendar calls. This example
does not imply a consistently specified Heston model has that defect.

## Remaining boundaries

Stochastic surface/hedge dynamics, smooth flexible smile extensions, additional
asset/quote conventions and unseen-expiry prediction accuracy require their own
validation. Additional rates legal conventions, cross-currency instruments and
XVA remain separate from the delivered defined single-currency workflow. Other platform
work remains in [model coverage](MODEL_COVERAGE.md)
and [delivery targets](DELIVERY_TARGETS.md). Historical coverage remains the
accepted reduced scope; iOS delivery remains deferred.
