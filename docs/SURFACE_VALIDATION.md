# Volatility-surface validation

The native C++ evaluators and native HiGHS calibration have separate mathematical,
numerical, quote-fit and interface checks. Fixed selection and price gates were
declared before the final public-chain snapshots were fetched.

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

RMSE is measured in half-spreads. Default gates are RMSE <= 1 and at least 80%
inside bid/ask, separately for training and supplied holdout classes. Solver
convergence, strict model constraints and archived replay are additional checks.

`expiry_holdout` excludes complete interior expiries from fitting. Rejected
fits remain rejected and accepted-fit binding blocks them. `observed_expiries`
uses every selected expiry node, retaining fixed strike holdouts. Its approval
is restricted to exact calibrated maturities; other bound queries are rejected.
An explicit model scenario does not inherit that market approval. A passing
mathematical certificate does not establish unseen-expiry prediction accuracy.

The convex family assumes bounded terminal support and atomic distributions.
It reports atom masses and one-sided Greeks; smooth density at the atoms is not
invented. SSVI supplies a smooth but more restrictive shared smile shape.

These are received current BTC/ETH inverse-option snapshots from one venue.
Index/forward discounting follows that venue's convention. This does not prove
historical, equity-option, cross-venue or execution coverage. See
[sanitized market evidence](evidence/surface-market.json),
[SSVI contracts](SURFACES.md) and [convex surfaces](CONVEX_SURFACES.md).
