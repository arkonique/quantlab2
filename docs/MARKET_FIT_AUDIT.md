# E2: retained market-fit audit

The audit found no demonstrated source-normalization, pricing or optimizer defect
behind the retained Heston, SSVI and convex holdout failures. Listing these rejected
fits as an unfinished software repair was incorrect. They are model-fit limits
on specific saved observations. No API key, tolerance relaxation or removal of
poorly fitted quotes was used to change that result.

## Inputs and independent checks

- Original BTC/ETH responses matched 24,106 independent comparisons over 2,050
  records, including coin premiums, index conversion, forward, discount factor,
  receipt-based maturity, selection and disjoint holdout membership.
- All four retained SSVI jobs converged. Separate NumPy/SciPy prices agree within
  1.46e-11 currency units. Four deterministic optimizer starts per job reproduce
  the native objectives within 7.46e-10. This supports the local-fit finding;
  it does not prove global optimality.
- The 0.11.2 engine reproduces the original Heston result exactly using the same
  frozen inputs. Optimizer and integration checks converge. Its training RMSE
  is 2.0700794485 half-spreads, above its unchanged 2.0 gate; held-out RMSE is
  1.9149638255. Independent QuantLib characteristic functions and separate
  quadrature agree within 6.45e-8 currency units, or 4.98e-9 half-spreads.
- Forty independent convex interpolation/metric controls pass. Direct scalar
  interpolation reproduces the reported strike and whole-expiry residuals.
  Both observed-expiry convex fits remain accepted; whole-expiry fits remain
  rejected. A static-arbitrage certificate does not establish unseen-expiry
  accuracy.

These are retained single-venue crypto snapshots, not a claim about today's
quotes, other venues or every market regime. Inverse premiums follow
[Deribit's documented index and forward convention](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options).

## Operational result

Accepted convex fits support pricing at their exact calibrated maturities.
Rejected fits cannot supply approved bound prices. Heston and SSVI remain
available for supplied parameters and research, with empirical approval governed
by their existing gates. Additional model families or guarantees that every
snapshot will fit are outside this repair.

The historical Heston validation summary was dated and used an older engine;
this audit explicitly reruns that same case on 0.11.2. It does not relabel the
original receipt or invent a new market snapshot. Existing convergence contracts
and source-selection rules remain unchanged.

[Aggregate audit evidence](evidence/market-fit-audit.json),
[surface results](SURFACE_VALIDATION.md),
[fixed issue register](KNOWN_ISSUES.md).
