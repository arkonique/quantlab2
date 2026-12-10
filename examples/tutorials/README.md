# Synthetic research tutorials

Every price, return, cashflow, quote, cost, and scenario in these exercises is synthetic. They demonstrate QuantLab2's numerical methods and receipt-replay mechanics without contacting external providers, using API keys, or making investment claims.

Run the full six-product suite from the QuantLab2 directory using an isolated state folder and a fresh output path:

```powershell
python examples/tutorials/run_tutorials.py --all --home "$env:LOCALAPPDATA/QuantLab2/tutorials/state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/six-products.json"
```

Pass `--product stocks`, `options`, `forex`, `futures`, `bonds`, or `etfs` to run a single exercise. Saved state and receipts persist afterward, and the runner never overwrites an existing report filename.

| Product | Native methods | What the exercise covers |
| --- | --- | --- |
| Stocks | `walk_forward`, `risk` | Lagged, cost-bearing SMA selection across rolling folds with held-out tail diagnostics |
| Options | `pricing`, `binomial`, `portfolio_revalue` | European vs. American valuation and parameter stress repricing |
| Forex | `currency_consolidation`, `fx_attribution`, `stationarity`, `ou_model` | CAD exposure consolidation plus training-only ADF/OU estimation and a frozen synthetic forecast holdout |
| Futures | `option_models`, `factor`, `execution_model` | Black-76 forward-option pricing, hedge regression, and square-root market-impact scheduling |
| Bonds | `bond` (twice) | Explicit dated cashflow valuation and `+100 bp` yield-shock comparison |
| ETFs | `multi_asset_backtest`, `covariance_model` | Three-asset delayed rebalances with costs and training-only covariance estimation |

The futures, options, and bonds scripts are pricing and scenario exercises rather than margin or derivative paper-account backtests. Across all six products, the suite archives and replays 16 native C++20 calculations; in the seeded forex synthetic series (160 training / 80 holdout observations), the planted OU persistence sits near `0.83568` with a fixed-origin random-walk MSE ratio near `0.58749`—illustrating the validation pipeline rather than real USD/CAD evidence.

Every registered method (all 60 quantitative contracts) also has a complete hypothetical template in `method_samples.json`:

```powershell
python examples/tutorials/run_tutorials.py --method bond --home "$env:LOCALAPPDATA/QuantLab2/tutorials/state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/bond-contract.json"
python examples/tutorials/run_tutorials.py --all-methods --home "$env:LOCALAPPDATA/QuantLab2/tutorials/all-methods-state" --output "$env:LOCALAPPDATA/QuantLab2/tutorials/all-methods.json"
```

The two HiGHS methods (`cvar_optimize` and `convex_calibrate`) require the pinned native solver adapter and report missing dependencies explicitly. Always inspect `accepted` and `converged` flags directly—replaying a rejected fit verifies reproducibility without turning a failed fit into an approved result.

See the [Research Manual](../../docs/manuals/RESEARCH_MANUAL.md) for hypothesis-testing methodology, the eight bundled real-data empirical studies in [Case Studies](../../docs/manuals/CASE_STUDIES.md), and scope boundaries in [Scope and Limitations](../../docs/manuals/LIMITATIONS.md).
