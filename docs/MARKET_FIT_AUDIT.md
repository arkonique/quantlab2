# E2: retained market-fit audit

*Historical audit record (engine `0.11.2`): this document preserves the E2 root-cause investigation of rejected live crypto-option fits on saved Deribit BTC and ETH snapshots. Its conclusions and unchanged empirical approval gates continue to govern calibration and surface binding in v2.11.1.*

The audit found no source-normalization, pricing, or optimizer bug behind the retained Heston, SSVI, and whole-expiry convex holdout rejections. Classifying those rejected fits as an unresolved software defect was incorrect: they reflect genuine model-family fit limits on specific observed market quotes. No API keys, relaxed acceptance tolerances, or selective quote removals were used to alter the outcome.

## Audited inputs and independent verification

- **Market normalization and selection**: Original BTC and ETH venue responses matched `24,106` independent comparisons across `2,050` quote records covering coin-denominated premiums, index USD conversion, forward normalization, implied discount factors, receipt-based maturities, eligibility filters, and disjoint holdout splits.
- **SSVI calibration**: All four retained SSVI jobs converged cleanly. Independent NumPy/SciPy repricing matched the native C++ evaluator within `1.46e-11` currency units, and four deterministic optimizer starts per job reproduced the native objective values within `7.46e-10`. While this confirms accurate local optimization rather than global optimality, it rules out numerical implementation error.
- **Heston calibration**: Replaying the frozen historical Heston inputs on the `0.11.2` engine reproduced the original result exactly, with both optimizer and quadrature checks converging. Training RMSE was `2.0700794485` half-spreads—above the unchanged `2.0` acceptance gate—while held-out RMSE was `1.9149638255`. Independent QuantLib characteristic-function evaluations and separate quadrature agreed within `6.45e-8` currency units (`4.98e-9` half-spreads).
- **Convex-call surfaces**: Forty independent scalar interpolation and metric controls passed, reproducing both strike-holdout and whole-expiry residuals exactly. Both `observed_expiries` convex calibrations remained accepted while both `expiry_holdout` fits remained rejected, illustrating directly that a global static-arbitrage certificate does not guarantee unseen-expiry predictive accuracy.

All findings pertain strictly to those retained single-venue Deribit inverse-option snapshots—following [Deribit's documented index and forward convention](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options)—and make no claim about live quotes on other dates, other venues, or other asset classes.

## Operational policy

Accepted `observed_expiries` convex calibrations remain eligible for bound pricing strictly at their exact calibrated maturities, whereas rejected calibrations are blocked from approved bound pricing. Heston and SSVI remain available for caller-supplied parameter research and calibration experiments, with empirical approval enforced by the same unchanged convergence, source-selection, and fit-tolerance gates in v2.11.1. Adding richer surface dynamics or guaranteeing that every market snapshot passes acceptance gates lies outside the scope of this audit.

Because the earlier Heston validation summary predated engine `0.11.2`, this audit explicitly re-executed the exact frozen snapshot on `0.11.2` without relabeling the original receipt or fabricating replacement market data.

References: [aggregate audit evidence](evidence/market-fit-audit.json), [surface validation results](SURFACE_VALIDATION.md), and [fixed issue register](KNOWN_ISSUES.md).
