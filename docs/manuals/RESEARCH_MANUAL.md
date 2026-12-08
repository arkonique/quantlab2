# QuantLab2 research manual

Use this manual to turn a question into a falsifiable, retained experiment.
The runnable examples use synthetic data so they work without keys, paid feeds
or brokerage sessions. Their numerical replay is testable; their investment
hypotheses remain untested on market data. The [user manual](USER_MANUAL.md)
covers controls and [reference](REFERENCE_MANUAL.md) covers every contract.

## Concrete product subjects for a real-data study

These subjects connect the exercises to identifiable instruments. They are not
investment recommendations or evidence of your account's permissions. The
runner still uses synthetic values and does **not** price these named products.

| Class | Illustrative subject | Identity and input checks before a real study |
|---|---|---|
| Stock | IBM, the exact NYSE listing already verified by the local IBKR workflow | Reconfirm conid/listing, currency, dates and raw/adjusted history; retained validation does not prove today's entitlement. [Local evidence](../IBKR.md) |
| Option | A standard listed SPY ETF put, selected from an authorized option chain | Record exact OCC/contract ID, expiry, strike, put/call, deliverable and quote time. Standard ETF options have American exercise and physical settlement; the European example is only a comparison model. [Cboe specifications](https://www.cboe.com/exchange-traded-stock/) |
| Forex | USD/CAD, quoted as CAD per USD | Preserve rate direction, simultaneous observation and indicative-versus-executable distinction. [Bank of Canada convention](https://www.bankofcanada.ca/rates/exchange/daily-exchange-rates/) |
| Future | CME Micro E-mini S&P 500, product code MES, with one explicitly selected expiry | Obtain contract-specific settlement/quotes, expiry, multiplier, tick, margin and roll conventions; do not substitute a continuous chart. [Official CME product](https://www.cmegroup.com/markets/equities/sp/micro-e-mini-sandp-500.contractSpecs.html) |
| Government fixed income | US Treasury note CUSIP 91282CGM7, 3.5% coupon, due 2033-02-15 | Rebuild actual remaining coupons, settlement/accrued and currency from the issuer terms; the tutorial's toy cashflows are different. [Treasury offering announcement](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2023/A_20230406_1.pdf) |
| ETF | SPY and Canadian broad-market XIC as separately identified research subjects | Preserve listing/currency, distributions, splits and fund inception/history. Comparing them also needs explicit FX treatment. [SPY issuer](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy), [XIC issuer](https://www.blackrock.com/ca/investors/en/products/239837/ishares-sptsx-capped-composite-index-etf) |

QuantLab2's verified stock Gateway workflow does not imply implemented option,
future or bond brokerage ingestion. Obtain authorized inputs and confirm product
permissions independently. No numerical example submits a broker order.

## A research record that can fail

Before examining the final test sample, write: the economic mechanism, eligible
instruments/date range, null hypothesis, decision rule, signal/label timestamps,
execution convention, costs, benchmark, training/validation/test split, primary
metric and a rejection threshold. Record every candidate and discarded trial.
Do not change the threshold after inspecting the final holdout.

Separate three checks. **Implementation:** does the calculation agree with a
known identity or independent result? **Statistical:** does correctly aligned
unseen evidence reject the stated null under its assumptions? **Economic:** does
the effect survive costs, feasible execution, changing regimes and the actual
data available at the decision time? Exact replay addresses the first check's
reproducibility; it cannot answer the other two by itself.

Work in an isolated tutorial/research state, save raw inputs, inspect clocks and
write the hypothesis into each run. Use explicit sample parameters first, then
replace one assumption at a time. Keep the untouched holdout out of tuning and
feature construction. Freeze the chosen specification before exporting it.

## Common experimental sequence

1. **Define the universe.** Record issue/listing identity and currency. A current
   symbol list is not a survivorship-safe historical universe. Exclude or clearly
   bound unresolved episodes rather than assuming today's ticker existed then.
2. **Acquire and inspect.** Configure the intended source, fetch a bounded
   request or import an authorized export, inspect raw/normalized records and
   preserve dataset ID/hashes. Record whether prices are raw or adjusted.
3. **Align information.** Distinguish observation, publication and local receipt.
   Do not use a revised value before it was known. Unknown publication times
   prevent a verified historical `as_of` claim; they do not justify invented times.
4. **Build training transformations.** Align exact observation intersections;
   estimate scaling, covariance, features and thresholds inside each training
   fold. Kalman smoothing and full-sample covariance are retrospective unless
   explicitly separated from signal generation.
5. **Validate chronology.** Use walk-forward selection or correctly supplied
   feature/label intervals with purging/embargo. Ensure an overlapping forward
   label has matured before a training decision. A split generator alone does
   not fit transformations causally.
6. **Price execution.** Specify spread, commission, slippage, fees, participation,
   stale/halt treatment, carry/borrow and contract conventions where relevant.
   A supplied impact coefficient is an assumption, not fitted evidence.
7. **Measure and try to falsify.** Compare an aligned net benchmark, report
   drawdown, turnover and uncertainty, inspect regime/concentration dependence,
   and apply an appropriate multiple-testing rule to the complete trial family.
8. **Retain and replay.** Save parameters, hypothesis, data binding, diagnostics
   and rejected runs. Reproduce the archived run. A new source snapshot or model
   assumption should produce a new research record.

## Run all six product exercises

From the application directory:

```powershell
python examples/tutorials/run_tutorials.py --all --home "$env:LOCALAPPDATA/QuantLab2/tutorials/state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/six-products.json"
```

The runner makes 16 native calculations, retains hypotheses and verifies each
archived replay. It never contacts a provider or broker. Use a fresh output
filename on another run. `--product stocks|options|forex|futures|bonds|etfs`
selects one product. The report deliberately retains
`economic_null_rejected:false`. The designs below explain what additional real
evidence is needed before a market inference.

## Stocks: a prespecified momentum family

**Question and null.** Does a lagged SMA rule outperform an equally funded
buy-and-hold benchmark after all declared costs on unseen observations? The
primary null is nonpositive mean net excess return; a positive in-sample Sharpe
does not reject it. This is a methodology example, not a claim about any stock.

**Exercise.** `--product stocks` creates 180 deterministic synthetic closes.
`walk_forward` selects only among fast windows 5/10 and slow windows 20/30 using
90-point training windows and 30-point test windows. Commission and slippage
are each 5bp, explicit illustrative assumptions. `risk` describes the final
60 synthetic simple returns. Inspect folds, chosen windows, net returns,
turnover, drawdown and tail outputs; the tiny synthetic sample proves no tail
coverage or investment effect.

**Real input workflow.** In Data, inspect an implemented daily equity source or
IBKR's exact stock history contract. Fetch the intended listing, retain its
response and inspect missing observations, exchange/session convention and raw
price basis. For an authorized CSV, import `event_time,close` and `symbol`, with
evidenced availability where present. Inspect it before binding **Backtest** to
the saved dataset. Never turn a current listing snapshot into a historical
survivor universe. Bound reduced-history studies explicitly.

**Holdout and falsification.** Reserve a final contiguous period before tuning.
Use the same currency, starting wealth and entry/exit costs for the benchmark.
Apply block bootstrap only with a predeclared dependence/block convention; log
all window families for multiple-testing control. Reject the proposed use if
the unseen net excess effect disappears, drawdown/turnover violates the chosen
constraint, a small cost increase erases it, or most performance comes from an
unavailable event or a handful of names. The runner does not automatically make
that economic decision.

## Options: price, exercise and model uncertainty

**Question and null.** Is an observed quote discrepancy larger than model,
parameter, spread and execution uncertainty? The null is no robust actionable
discrepancy. Model disagreement alone does not establish expected profit.

**Exercise.** `--product options` values the same synthetic put using European
GBM and an American CRR lattice. Compare price bounds and the early-exercise
premium. Refine lattice steps separately to check numerical stability. A
`portfolio_revalue` scenario reprices supplied option/credit inputs under joint
shocks. Scenario shocks carry no probability and are not a margin calculation.

For implied volatility, supply a compatible European price and inspect bounds
and root convergence. Black76 uses a forward and relative volatility;
Bachelier uses volatility in absolute forward units. Heston's variance inputs
are squared volatilities. SABR parameters are not an arbitrage-free surface
merely because a finite strike grid passes.

**Real input workflow.** Retain underlying, strike, expiry/exercise, multiplier,
bid/ask timestamp, dividend/carry and premium currency. Do not compare an
American stock option to an unadjusted European model as if the contracts were
identical. The implemented automatic calibration binding accepts current Deribit
inverse-option snapshots with their explicit conversion conventions. That feed
is not historical US equity-options coverage. Equity-option research needs
authorized, correctly normalized data supplied through an explicit contract.

**Holdout and falsification.** Choose strike/expiry holdouts before fitting and
retain train versus holdout spread errors. Require optimizer, pricing and
arbitrage/fit gates independently. If a saved convex surface is approved only
at calibrated maturities, an unseen expiry is outside that approval. Falsify the
proposed use when a discrepancy lies inside executable spreads, disappears
under plausible parameters or fails held-out prices. Exercise, hedging,
assignment, liquidity and financing costs are additional evidence; the cash/share
paper account does not simulate an options book.

## Forex: mean reversion, CAD exposure and attributable changes

**Statistical/economic question.** Do prespecified USD/CAD level deviations show
stable mean reversion that improves untouched forecast error versus a random
walk, and could any proposed use survive actual executable costs and carry?
For the ADF stage, the null is **a unit root** and the alternative is stationarity
around the specified constant. Failure to reject is not proof of a unit root;
rejection is not evidence of profitable trading. The predictive null is no
out-of-sample forecast-error improvement. The economic null of no net tradable
edge remains a separate, untested question in these exercises.

**Runnable statistical exercise.** `stationarity` receives only the first 160
observations of a seeded 240-observation synthetic mean-reverting deviation
series, measured in CAD-per-USD units around an arbitrary 1.35 level anchor.
It uses a constant and training-only AIC lag choice up to six. `ou_model` fits
the same training rows with `dt=1`; only fitted persistence strictly between
zero and one permits its stationary OU mapping. The script freezes the native
80-horizon conditional means before reading the final 80 holdout targets.

Inspect training ADF p/statistic/lag diagnostics, OU persistence/half-life and the
retained holdout MSE against random-walk conditional means that repeat the final
training value. The illustrative forecast gate is a MSE ratio no greater than
0.90, declared in advance as a teaching threshold, plus an admissible OU fit.
It is not a recommended live threshold. ADF uses a separate 5% training diagnostic;
neither gate establishes market stationarity or profitability. The 80 forecast
horizons are dependent, not 80 independent validation trials. Repeated currencies,
anchors, lookbacks and lag choices require a complete trial log and appropriate
multiple-testing treatment. Do not estimate a deviation anchor on the holdout.

**Accounting question.** For unchanged foreign holdings, do reported CAD wealth
changes reconcile to local-price, FX and interaction terms? The computational
null is zero unexplained residual within numerical tolerance. This tests
accounting, not an FX trading signal or hedge profitability.

**Exercise.** `--product forex` runs `currency_consolidation` with CAD pivot
quotes and a hypothetical USD decline. `fx_attribution` reconciles fixed USD
holdings between two synthetic endpoint rates. For quantity Q, local price P
and CAD-per-foreign-unit F, inspect
`Q*(P1-P0)*F0 + Q*P0*(F1-F0) + Q*(P1-P0)*(F1-F0)` against the total value change.
Cash is a fixed local quantity with unit price. Keep quote direction explicit:
native pivot maps are pivot-currency units per one unit of each currency.

**Real input workflow.** Configure the free Bank of Canada source, inspect the
requested series, fetch and review its observed dates. In Currencies, select
frozen paper accounts, reporting currency, source datasets, common-date cutoff
and permitted lag. Fixed-holding attribution rejects intervening trades/flows;
use the ledger bridge for changed quantities, funding and income. Inspect
converted external flows separately from P&L. Daily indicative observations are
not executable dealer quotes and do not establish original publication vintages.

**Falsification and extensions.** Reject the proposed forecasting use if OU
persistence is inadmissible/unstable, the untouched forecast ratio exceeds the
prespecified threshold, a structural break dominates, or the apparent effect
depends on an ex-post anchor. ADF on a univariate FX level/deviation is not a
cointegration-residual test. This synthetic result supplies no observed-market
evidence, whatever its numerical gates show.

A nonzero unexplained reconciliation residual,
wrong rate direction, mixed dates or hidden flow falsifies this accounting use.
An economic hedging study needs a separately specified hedge rule, untouched
periods, bid/ask/commission, rollover/carry and supported hedge instruments.
Spot reporting and hypothetical proportional shocks cannot establish a forward
hedge's realized costs or performance. There is no margin FX trading ledger.

## Futures: forward options and a hedge relationship

**Question and null.** Does a prespecified spot/futures hedge relationship reduce
out-of-sample variance after roll and trading costs? The null is no improvement
over the predeclared baseline hedge. The runnable exercise illustrates components;
it does not claim a complete futures backtest.

**Exercise.** `--product futures` prices a synthetic European forward option with
Black76, regresses supplied synthetic price changes using `factor`, and produces
an assumed-impact liquidation schedule using `execution_model`. Match price-change
units and contract multiplier before interpreting beta. The short regression is
a numerical demonstration, not calibrated hedge evidence.

**Real input workflow.** Obtain authorized contract-specific settlement/quote
history plus expiry, multiplier, tick, currency and roll specification. Import
reviewed inputs or use a separately supported adapter. The implemented IBKR
stock adapter has not thereby become a futures data connector. A continuous
chart's adjustment method must be documented; it is not an investable contract
path. Preserve both legs' simultaneous observation and availability conventions.

**Holdout and falsification.** Estimate beta in a trailing training window and
freeze it for each future test interval. Compare hedged versus baseline changes,
variance reduction, tail loss, turnover and sensitivity to roll rules. Use an
untouched contract/date segment and account for exchange/broker commission,
spread, roll and variation-margin/funding effects. If improvement vanishes under
a reasonable roll/cost convention, reject the use. QuantLab2's cash/share ledger
does not supply futures variation margin, expiry/delivery, a contract roll engine
or a futures order route. Do not label its ETF/share simulator as one.

## Bonds: cashflows and curve-shock risk

**Question and null.** Does the explicit cashflow valuation reconcile, and does
the local DV01/convexity approximation adequately describe a prespecified small
curve move? This is a pricing/risk question; it is not a forecast of rates or a
claim that a bond is cheap.

**Exercise.** `--product bonds` values supplied settlement-relative cashflows and
revalues the same instrument after a +100bp continuous-zero shift. Compare exact
price change to `-DV01*100` only with the method's reported currency/notional and
bump convention. The finite 100bp change can require convexity; failure of a
linear approximation at that size does not prove a pricing defect.

**Real input workflow.** Supply actual security identity, settlement, day count,
coupon dates/rates, redemption, accrued interest and currency. The legacy `bond`
contract accepts explicit times/cashflows; it does not infer the bond's schedule
or accrued interest. Use source-bound published or calibrated curves within their
currency and coverage. CAD's public CORRA curve is a vendor-modelled grid, not a
set of executable bond yields or an issuer credit spread curve.

**Holdout and falsification.** Compare an independently sourced settlement price
with compatible clean/dirty units and retained accrued inputs. Predeclare curve
bumps and a tolerance informed by rounding and numerical error. Falsify the
valuation specification if cashflows, accrued, settlement or yield convention
cannot reconcile. Callable/defaultable bonds require suitable optionality/credit
models; a risk-free discount curve alone is insufficient. Credit survival uses
supplied hazards and is not certified ISDA CDS implementation. The paper book
does not provide bond custody, settlement or coupon-tax accounting.

## ETFs: delayed multi-asset rebalancing

**Question and null.** Does a predeclared periodic allocation rule improve the
chosen unseen risk/return objective after turnover and costs compared with a
matched buy-and-hold benchmark? The null is no improvement under the same data,
cash/distribution and execution conventions.

**Exercise.** `--product etfs` simulates three synthetic prices, rebalance targets
every 15 observations, one-close execution lag, 2bp commission and 3bp slippage.
Ten percent target cash is an illustrative parameter, not an allocation
recommendation. A training-only OAS covariance calculation uses the first 60
return rows; the remaining observations are held out of that estimate.

**Real input workflow.** Obtain fund-specific raw prices and explicit
distributions/splits, or a documented total-return series for a return-only
study. Do not add distributions to an already adjusted series. Record listing,
currency, inception/delisting and any leverage/inverse reset mechanics. For an
execution study, use `execution_backtest` only with its declared raw-price,
volume, action, stale and tradability inputs. A fund's current constituents are
not its historical holdings.

**Holdout and falsification.** Choose the rebalance calendar and any allocation
estimator inside training. Match the benchmark's initial capital, distributions,
costs and FX conversion. Report turnover, tracking error, drawdown, cash drag,
concentration and bootstrap uncertainty under an explicit dependence convention.
Reject the economic hypothesis if unseen improvement is absent, results depend
on one fund/date, or plausible distribution/spread assumptions reverse it.

## Extend to the rest of the model library

`method_samples.json` contains all 58 current complete hypothetical parameter
sets. `run_tutorials.py --method METHOD` runs one through the local SDK and
reproduces it. `--all-methods` runs every current registered sample. Two methods
require the pinned native HiGHS environment. Inspect diagnostic flags even when
execution and replay succeed; successful replay of a rejected fit remains a
rejected fit.

Use estimation methods to prepare explicitly aligned training inputs; use
allocation methods with one horizon and credible scenarios; use validation
methods with forecasts made before the outcome and complete trial histories. Use
surface/rates bindings to freeze valid parents and publication cutoffs. Use
paper/planning/FX workflows for their retained book and source controls rather
than treating unbound numerical arrays as equivalent evidence.

## From retained research to an external tool

Freeze a supported portable specification, review its source identity, signal
timing, cost units and export manifest, then inspect the target code. Arbitrary
notes and all 58 model contracts are not automatically translatable. The
implemented export subset is deliberately narrower than the research library.
TradingView uses its own Pine v6 execution/simulator environment; use standard
bars and explicit costs/timing when comparing outputs.
[Pine v6](https://www.tradingview.com/pine-script-docs/welcome/),
[TradingView emulator controls](https://www.tradingview.com/support/solutions/43000786181-broker-emulator/).

Provider product access is separate from QuantLab2 integration. Questrade's
personal API documentation describes account/market data, with trade placement
for partner developers. IBKR's product permissions and the Canadian-exchange
equity API restriction also require the exact account/product context.
[Questrade scope](https://www.questrade.com/api/documentation/getting-started),
[IBKR Canada scope](https://www.interactivebrokers.ca/en/accounts/trading-and-market-data.php),
[IBC API restriction](https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898).
The shipped examples are GET-only research/data/signal artifacts, not permission
to submit orders. Review the current supported export controls and
[limitations](LIMITATIONS.md) before any external use.
