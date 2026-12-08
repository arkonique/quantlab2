# Readiness and limitations

This is the current scope of the implemented local workstation. It is not a
growing list of unbuilt architecture ideas. The fixed [issue record](../KNOWN_ISSUES.md)
tracks E1–E6: repaired implementation defects and explicitly accepted coverage or
model limits remain distinct. No new confirmed implementation defect is asserted
by this manual.

## What is ready

The desktop, web dashboard, terminal and SDK expose the same retained research
state. The registered numerical methods, source bindings, archive/replay,
cash/share paper accounting, paged history, planning and local monitoring can be
used within their documented contracts. Synthetic examples verify calculations
and workflow behavior. Passing software tests does not establish a profitable
strategy, complete source history or independent institutional approval.

## Data boundaries that still matter

| Boundary | Actual consequence | Supported response |
|---|---|---|
| Historical issue identity | Free/current symbol lists do not supply complete permanent issue IDs, ticker changes, corporate actions and delisting outcomes | Restrict the universe and date scope; retain unresolved coverage; import a licensed/reviewed master only if available |
| SARON | Fourteen published historical corrections are supplied, but complete current realized fixings are still not established | Combine the identified correction source with supported SNB observations; missing required fixings reject |
| AUD/NZD OIS | Secondary overnight observations do not supply full free AONIA/NZIONA discount curves | Use explicit supplied curves only with their assumptions; do not relabel cash futures/BKBM swaps or policy history as full OIS |
| CAD curves | A public CAD CORRA vendor-modelled discount curve is implemented; executable calibration quotes and independent collateral certification are not supplied | Use the published-curve loading/valuation scope and zero-curve risk; do not claim market-quote refit PV01 |
| Direct RBA/RBNZ access | This installation observed access failures; separately selected DBnomics/BIS observations have their own coverage and lag | Inspect source identity/date and choose those sources explicitly; missing eligibility still rejects |
| Free market prices | Quotas, exchange coverage, delays, adjustments and history depth vary | Check each catalog entry and actual saved response; no universal real-time/executable-price claim |
| Publication vintages | Downloaded historical values may contain revisions without proven original publication times | Preserve receipt/publication clocks; historical `as_of` excludes unavailable rows |
| Equity options | Current Deribit inverse-crypto snapshots do not provide historical OPRA equity-option chains | Use authorized correctly normalized inputs for separate explicit studies; never transfer crypto validation to equity options |

The current CAD implementation and historical SARON corrections supersede older
statements that those capabilities are wholly absent. [Rates repair](../RATES_DATA_REPAIR.md),
[published curves](../PUBLISHED_CURVES.md), [currency rates](../CURRENCY_RATES.md)
and each live catalog entry supply the exact source/model distinction.

## Product and execution boundaries

The IBKR adapter reads stock contract definitions, snapshots and bars through a
locally authenticated Gateway. Actual end-to-end validation covered IBM's
selected listing, a delayed quote and daily bars. Other symbols, permissions,
data subscriptions, products and sessions require their own checks. It does not
read account balances/positions or place orders. An IBKR account alone does not
prove market-data entitlement or broad product coverage.
[Implemented adapter and evidence](../IBKR.md),
[IBKR product/data permissions](https://www.interactivebrokers.ca/en/accounts/trading-and-market-data.php).

IBC states that clients' own applications cannot submit API orders for equities
on Canadian exchanges/marketplaces. This is a specific published restriction;
it is not a statement that every US-market or futures API workflow is prohibited.
QuantLab2 submits no orders in any case.
[Official Canadian API FAQ](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898).

Paper accounting is long-only, single-currency cash/share accounting. It omits
margin, short borrow, derivative exercise/assignment, futures settlement/roll,
bond settlement/coupon custody, tax lots and tax reporting. Option/futures/bond
tutorials therefore use pricing, risk and scenario research, not unsupported
tradable cash/share backtests. Currency reporting is not an FX execution ledger.
An ETF price series does not encode fund distributions, fees, changing holdings
or creation/redemption mechanics automatically.

Questrade documents account/market-data access for personal applications, with
trade placement described for partner developers. A provider's exposed endpoint
does not make it an implemented QuantLab2 broker integration.
[Questrade getting started](https://www.questrade.com/api/documentation/getting-started).

Pine Script v6 is TradingView's hosted language. A supported exported strategy
must be reviewed under TradingView's simulator, costs, timing and data context;
it is not execution of QuantLab2's C++ engine inside Pine.
[Pine v6](https://www.tradingview.com/pine-script-docs/welcome/),
[broker emulator](https://www.tradingview.com/support/solutions/43000786181-broker-emulator/).

## Model and statistical boundaries

- Vanilla GBM, CRR, Heston, SABR and PDE methods retain their exercise, carry,
  quadrature/grid and approximation contracts. A finite strike check is not a
  global certificate. No general exotic-payoff framework is implied.
- Published discount loading is distinct from fitting observed par instruments.
  Quote-refit risk requires the original supported calibration instruments and
  successful independent refits. Historic fixings cannot be forecast away.
- Some current real quote sets reject SABR, Heston or SSVI fit gates. This is an
  audited model-fit limitation. Accepted convex fits can have approved use only
  at calibrated expiries. Do not relax gates or claim unseen-expiry validation.
  [Market-fit audit](../MARKET_FIT_AUDIT.md).
- Covariance, return forecasts and scenarios share one declared horizon.
  Numerical optimizer acceptance does not validate those estimates or certify
  infeasibility when a solve fails.
- ADF is not a cointegration test. Admissible OU estimation is not stationarity
  proof. Kalman smoothing consumes future observations. Training transforms,
  features and labels must obey causal availability.
- PSR/DSR, tail tests, bootstrap intervals and multiple-testing controls have
  sample-size/dependence assumptions. A synthetic short sample supplies no
  economic inference. Complete trial history and honest untouched holdouts matter.
- Daily capacity/impact models do not reconstruct live queue priority, order-book
  liquidity, borrow/funding, stochastic fills or exchange-specific matching.
- Credit/rates/full-revaluation methods do not establish ISDA certification,
  legal netting, collateral/XVA, cross-currency basis or regulatory capital approval.

The complete assumptions are carried by each of the 58 registered method
contracts; use the reference appendix rather than inferring scope from a name.

## Operations and assurance

Local monitoring needs a running service or worker and eligible saved snapshots.
Fetching providers is separate. Reproducing a run verifies computation from its
retained artifacts; it does not prove independent model approval, hardware
availability, source correctness or future performance. A source ingestion
observation is dated evidence, not a promise of current uptime or full coverage.

The Eris replacement transport remains unvalidated as a maintenance continuity
risk. That statement does not establish that the retained/current endpoint is
down. Offline fixtures do not become live paid-provider checks. Manual and
candidate catalog entries are not silently promoted to connected feeds.

The application is a local single-user workstation. It is not a highly available
distributed service, independently approved institutional trading platform or
automated broker execution system. iOS delivery is outside the current delivery
scope. These boundaries are deliberate scope statements, not additional E1–E6
repair tickets.
