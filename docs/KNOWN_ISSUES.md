# Confirmed issues in shipped QuantLab2 features

This fixed record tracks the issues identified in the focused v0.11 audit. It
does not include unbuilt architecture components or optional model extensions.
Existing numerical contracts and accepted historical coverage remain unchanged.

| ID | Confirmed issue | Status and user impact |
|---|---|---|
| E1 | Rates-data coverage | Accepted coverage limitations after 0.11.2; no active repair remains for current SARON or full AUD/NZD OIS coverage. All 14 historical SARON corrections are supplied, and the public CAD CORRA model curve is connected for personal research with [20 passing live checks](evidence/personal-cad-curve.json). ASX's 18-month cash-futures data and NZD BKBM swaps do not establish full AONIA/NZIONA OIS curves. Missing required inputs still reject. See the [repair record](RATES_DATA_REPAIR.md) and [AUD/NZD evidence](evidence/aud-nzd-free-coverage.json). |
| E2 | Market-fit acceptance | Audit complete: a verified model-fit limitation, not a demonstrated implementation defect. Independent quote normalization, pricing, SSVI optimization and convex interpolation reproduce the retained failures. Current 0.11.2 Heston reproduces its original result exactly. Convex fits remain usable at accepted calibrated expiries; rejected fits and unapproved maturities stay blocked. Thresholds and model scope are unchanged. See the [bounded audit](MARKET_FIT_AUDIT.md). |
| E3 | Failed implemented feed checks | Repaired endpoints plus accepted remaining access/freshness limits. Bluesky works on its documented official host; RBNZ uses its canonical URL. The user accepts direct RBA/RBNZ access failures and the separate fixing sources' coverage/lag for now. DBnomics AONIA and BIS NZIONA/OCR passed actual ingestion; a calculation requiring unavailable fixings still rejects. No further E3 repair is active. See the [repair record](FEED_REPAIR.md). |
| E4 | IBKR end-to-end validation | Passed for the implemented read-only IBM workflow: signed-in SSO, four distinct contract listings, explicit NYSE selection, a usable delayed quote and 19 daily OHLC bars. Independent audit passed 61 checks and 303 source-field comparisons. The initial incomplete quote remains preserved; no real-time entitlement, universal instrument coverage or finalized current-day bar is claimed. Session-start sign-in checks now cover configured connections and declared custom-feed browser logins. [Actual validation](evidence/ibkr-validation.json), [session setup](SESSION_START.md). |
| E5 | Stale validation summaries | Repaired. The latest reliable dated observation is shown alongside the last explicit provider check and latest successful ingestion. Alpha Vantage's retained 100-row download supersedes its older credential-blocked check as `data_ingested`, preserving the original download time and historical check. Offline verification and downloads are distinct from a fresh passing query or current connectivity. New ingestion attempts produce immutable sanitized receipts; imports and simulated data receive no automatic transport trust. Later failures remain visible. The verified legacy proof can be retained with private state for installation portability. See [source evidence](LIVE_VALIDATION.md). |
| E6 | Paper-history browsing | Repaired in 0.11.6. Dashboard, API, SDK and terminal page through all retained valuations, events and receipts on a verified fixed snapshot. Later commits/previews do not shift existing pages; Latest starts a new snapshot. Independent checks reached every row in a genuine synthetic ledger exceeding the old 500-valuation/1,000-event caps and verified native replay. Existing bounded account-detail arrays remain compatible. [Workflow](PAPER_HISTORY.md), [repair evidence](evidence/paper-history.json). |

## Maintenance and operating limits

- M1: replacement Eris transport is unvalidated. This is a continuity risk, not
  evidence that the existing endpoint is currently down.
- L1: automatic monitoring consumes eligible saved snapshots; provider ingestion
  is a separate operation.
- L2: scheduled checks require the local service/continuous worker to run.

The focused audit found no confirmed accounting, rebalance, planning-execution
or FX-ledger defect. That finding is bounded by the checks performed; it does not
prove the absence of latent bugs.

The retained evidence is in [validation](VALIDATION.md),
[surface results](SURFACE_VALIDATION.md), [source checks](LIVE_VALIDATION.md),
[SARON coverage](CURRENCY_RATES.md) and [published curves](PUBLISHED_CURVES.md).
Statuses will be updated against these same issue IDs; a new optional capability
does not become an additional issue.
