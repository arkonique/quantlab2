# Volatility-surface validation

Volatility-surface validation separates mathematical checks, independent numerical reference sweeps, empirical bid/ask quote fits, and replay verification across the native C++20 evaluators (`ssvi_surface`, `ssvi_calibrate`, and `convex_surface` in `quantlab-core.exe`) and the pinned HiGHS linear-programming calibrator (`convex_calibrate` via the `scipy-highs` solver adapter). All quote-selection rules and acceptance gates were fixed before the final public option-chain snapshots were fetched.

## Independent numerical evidence

| Family | Checks | Status |
|---|---:|---|
| [surface-reference.json](evidence/surface-reference.json) | 32988 | passed |
| [convex-reference.json](evidence/convex-reference.json) | 3272 | passed |

## Final received public chains

| Currency | Family | Mode | Accepted | Train RMSE | Strike holdout RMSE | Whole-expiry RMSE | Replay |
|---|---|---|---|---:|---:|---:|---|
| ETH | `ssvi_calibrate` | `expiry_holdout` | False | 1.685703 | 0.951193 | 0.834833 | True |
| ETH | `ssvi_calibrate` | `observed_expiries` | False | 1.589886 | 0.858310 | n/a | True |
| ETH | `convex_calibrate` | `expiry_holdout` | False | 0.000023 | 0.329385 | 1.598687 | True |
| ETH | `convex_calibrate` | `observed_expiries` | True | 0.000022 | 0.387116 | n/a | True |
| BTC | `ssvi_calibrate` | `expiry_holdout` | False | 2.851188 | 2.296633 | 2.292177 | True |
| BTC | `ssvi_calibrate` | `observed_expiries` | False | 2.737011 | 2.258907 | n/a | True |
| BTC | `convex_calibrate` | `expiry_holdout` | False | 0.023156 | 0.288256 | 2.750387 | True |
| BTC | `convex_calibrate` | `observed_expiries` | True | 0.021472 | 0.342917 | n/a | True |

All RMSE values above are measured in half-spread units. Default acceptance requires half-spread RMSE `<= 1.0` and at least `80%` of quotes priced inside their bid/ask spread, evaluated independently across training and every supplied holdout scope, alongside solver convergence, strict algebraic no-arbitrage checks, and exact archived replay.

Under `expiry_holdout`, complete interior expiries are removed before fitting; rejected fits stay rejected and cannot be bound for accepted downstream pricing. Under `observed_expiries`, every selected expiry node enters calibration while fixed strike holdouts remain active, so approval is restricted strictly to the exact calibrated maturities and any query at an unseen maturity is blocked from bound pricing. Supplying an explicit surface manually for a model scenario never inherits empirical market approval, and a passing global static-arbitrage certificate never establishes unseen-expiry forecasting accuracy.

The two families reflect a direct modeling trade-off: `convex_surface` imposes bounded terminal support with atomic distributions—reporting explicit atom masses and one-sided Greeks without inventing smooth densities—to fit observed strike smiles tightly, whereas `ssvi_surface` enforces a smooth, globally shared smile shape that can legitimately reject tight market quote bands.

These results come from received live BTC and ETH inverse-option snapshots from a single venue (Deribit), using that venue's index/forward discounting convention. They do not establish historical coverage, equity-option calibration accuracy, cross-venue consistency, or live execution liquidity. See the [sanitized market evidence](evidence/surface-market.json), [SSVI contracts](SURFACES.md), and [convex surface contracts](CONVEX_SURFACES.md).
