# Synthetic research tutorials

All prices, returns, cashflows, quotes, costs and scenarios in these exercises
are synthetic. They demonstrate supported calculations and evidence retention.
They do not identify an investment opportunity or validate an economic signal.
No provider request, API key or brokerage order is used.

Run from the QuantLab2 application directory with its Python environment. Supply
an isolated state directory and a new report filename:

```powershell
python examples/tutorials/run_tutorials.py --all --home "$env:LOCALAPPDATA/QuantLab2/tutorials/state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/six-products.json"
```

Use `--product stocks`, `options`, `forex`, `futures`, `bonds` or `etfs` instead
of `--all` for one exercise. Use a new report name for another run. State and
immutable receipts remain available afterward; reports are never overwritten.

| Product | Native methods | What the exercise establishes |
|---|---|---|
| Stocks | `walk_forward`, `risk` | Lagged, cost-bearing SMA selection on synthetic folds; held-out tail description |
| Options | `pricing`, `binomial`, `portfolio_revalue` | European/American model comparison and supplied parameter stress |
| Forex | `currency_consolidation`, `fx_attribution`, `stationarity`, `ou_model` | CAD exposure/reconciliation plus training-only unit-root/OU estimation and a frozen synthetic forecast holdout |
| Futures | `option_models`, `factor`, `execution_model` | Black76 forward-option pricing, price-change hedge regression and assumed-impact schedule |
| Bonds | `bond` twice | Explicit cashflow valuation and exact +100bp scenario comparison |
| ETFs | `multi_asset_backtest`, `covariance_model` | Three synthetic assets, delayed rebalances/costs and training-only covariance |

Futures, options and bonds are pricing/scenario research examples. They do not
become supported derivative paper-account positions or exchange/margin backtests.
The complete six-product exercise makes 16 native calculations, each retained
and replayed. The forex example reports existing holdings and tests synthetic level dynamics;
it does not execute currency trades. Its 160 training/80 holdout split, ADF null
orientation and illustrative forecast-error threshold are retained in the report.
The seeded verification run has admissible OU persistence near 0.83568 and a
held-out/fixed-origin-random-walk MSE ratio near 0.58749. Those are properties of
the planted synthetic series, not observed USD/CAD evidence or a trading result.

Every current method also has a complete hypothetical sample in
`method_samples.json`. To run one or every registered contract:

```powershell
python examples/tutorials/run_tutorials.py --method bond --home "$env:LOCALAPPDATA/QuantLab2/tutorials/state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/bond-contract.json"
python examples/tutorials/run_tutorials.py --all-methods --home "$env:LOCALAPPDATA/QuantLab2/tutorials/all-methods-state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/all-methods.json"
```

The two HiGHS methods require the pinned native SciPy solver environment.
Unavailable dependencies are reported explicitly. A computed result can contain
`accepted:false` or `converged:false`; inspect those flags. Exact replay of a
rejected fit does not approve it. The runner records flags without relabeling
them as passing financial evidence.

Read [the research manual](../../docs/manuals/RESEARCH_MANUAL.md) for each
testable null hypothesis, holdout design, cost treatment, falsification and real
data replacement steps. The six bundled real-data studies are in the
[case studies](../../docs/manuals/CASE_STUDIES.md). [Limitations](../../docs/manuals/LIMITATIONS.md) identify
the data and product boundaries before interpreting a result.
