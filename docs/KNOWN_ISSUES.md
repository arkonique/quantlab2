# Confirmed issues in shipped QuantLab2 features

This fixed register tracks the confirmed issues identified during the focused
v0.11 audit (`E1`–`E6`), along with ongoing maintenance and operating limits
(`M1`, `L1`–`L2`). It covers shipped behavior rather than unbuilt enterprise
infrastructure or optional model extensions, and statuses continue to be tracked
under these same identifiers so new capabilities do not churn the issue list.

## Status in QuantLab2 v2.11.3

All six v0.11 audit items (`E1`–`E6`) retain their closed, repaired, or accepted
dispositions in QuantLab2 v2.11.3 (which ships 60 quantitative methods, 140
catalog source entries, 116 CLI commands, 8 bundled real-data case studies, and 7
PDF manuals on the native C++20 engine). None of the documented data or model-fit
acceptance gates (`E1`, `E2`, `E3`) were loosened to manufacture passing runs.

Two operational details clarify how `L1` and `L2` interact with the v2.11.1
**Listeners** studio:

- `L1` still governs **paper-account automatic monitoring**, which marks accounts
  from newer eligible saved snapshots only while provider ingestion stays a
  separate action. By contrast, scheduled **Listeners** (`quantlab-listener.exe`)
  evaluate their wired node pipelines—including **Metric Notification** and
  **Signal Notification** (`Bullish` / `Bearish` / `Hold`)—and dispatch native
  C++20 WinRT Windows Toast notifications (`QuantLab2.Desktop`, never PowerShell).
- `L2` still applies to all scheduled local work: research queue jobs and
  paper-account checks require the local service or worker process to run, and
  scheduled Listeners require `quantlab-listener.exe` to run (which users can
  optionally enable at Windows sign-in during installation or in Setup/Listeners).

## Audit issue register (E1–E6)

| ID | Confirmed issue | Status and user impact |
|---|---|---|
| E1 | Rates-data coverage | **Accepted coverage limitations** (closed after 0.11.2; no active repair for current realized SARON or full free AUD/NZD OIS curves). All 14 historical SARON administrator corrections are supplied, and the public CAD CORRA vendor-modelled curve is connected for personal research with [20 passing live checks](evidence/personal-cad-curve.json). ASX 18-month cash-futures data and NZD BKBM swaps do not establish full AONIA/NZIONA OIS curves, so calculations missing required curve or fixing inputs still reject cleanly. See [RATES_DATA_REPAIR.md](RATES_DATA_REPAIR.md) and [AUD/NZD coverage evidence](evidence/aud-nzd-free-coverage.json). |
| E2 | Market-fit acceptance | **Audit complete: verified model-fit limitation, not an implementation defect.** Independent quote normalization, pricing, SSVI optimization, and convex interpolation reproduce the retained rejections, and the engine reproduces the original Heston result exactly. Accepted convex fits remain usable strictly at calibrated expiries while rejected fits and unapproved maturities stay blocked; acceptance thresholds and model scope are unchanged. See [MARKET_FIT_AUDIT.md](MARKET_FIT_AUDIT.md). |
| E3 | Failed implemented feed checks | **Repaired endpoints plus accepted access/freshness limits** (no active repair remaining). Bluesky targets its documented official host and RBNZ uses its canonical URL. Direct RBA and RBNZ workbook access failures (HTTP 403) and the separate coverage/lag characteristics of alternative fixing feeds are accepted for now. DBnomics AONIA and BIS NZIONA/OCR passed live ingestion, while calculations requiring unavailable fixings still reject. See [FEED_REPAIR.md](FEED_REPAIR.md). |
| E4 | IBKR end-to-end validation | **Passed for the implemented read-only IBM workflow:** signed-in Client Portal Gateway SSO, four distinct contract listings, explicit NYSE selection, a usable delayed quote, and 19 daily OHLC bars. Independent verification passed 61 checks and 303 source-field comparisons while preserving the initial incomplete quote snapshot. No real-time entitlement, universal instrument coverage, finalized current-day bar, or order routing is claimed. Session-start sign-in checks cover configured connections and declared custom-feed browser logins. See [IBKR validation evidence](evidence/ibkr-validation.json) and [SESSION_START.md](SESSION_START.md). |
| E5 | Stale validation summaries | **Repaired.** Source views now show the latest reliable dated observation alongside both the last explicit provider check and the latest successful ingestion. Alpha Vantage's retained 100-row download supersedes its older credential-blocked check as `data_ingested` while keeping the original download timestamp and historical check visible. Offline proof and prior downloads remain clearly distinct from fresh connectivity checks, new ingestion attempts write immutable sanitized receipts, imports and simulated records never inherit automatic transport trust, and later failures remain visible. Verified legacy proofs can travel with private state for installation portability. See [LIVE_VALIDATION.md](LIVE_VALIDATION.md). |
| E6 | Paper-history browsing | **Repaired in 0.11.6.** The desktop UI, authenticated API, SDK, and terminal paginate across all retained valuations, events, and receipts on a verified fixed snapshot so later commits or previews never shift open pages while **Latest** starts a fresh snapshot. Independent checks traversed every row of a synthetic ledger exceeding the former 500-valuation and 1,000-event caps and verified full native replay, preserving backward compatibility with existing bounded account-detail arrays. See [PAPER_HISTORY.md](PAPER_HISTORY.md) and [paper-history evidence](evidence/paper-history.json). |

## Maintenance and operating limits

- **M1 (Eris SOFR transition — SFTP + import implemented in v2.11.3):** Anonymous
  public Eris FTP/HTTPS retires on January 1, 2027. `eris_sofr` now implements
  authenticated Eris MarketView SFTP (SSH public-key authentication with strict
  pinned server host-key verification and public-IP DNS checks), manual
  secured-browser CSV bundle import (`mode="import"`), and automatic transport
  selection (`sftp` whenever SFTP credentials are configured, falling back to
  legacy `public_https` until retirement). End-to-end live verification against
  an onboarded Eris MarketView SFTP account still requires each user's own
  registered SSH key; keyless published USD SOFR discount curves also remain
  available via `eurex_curves` (`currency="USD"`, `curve_id="USD.SOFR.1D"`).
- **L1 (paper-monitor snapshot boundary):** Automatic paper-account monitoring
  evaluates eligible saved snapshots only; fetching fresh provider data remains a
  separate explicit operation (distinct from scheduled Listeners graphs evaluated
  by `quantlab-listener.exe`).
- **L2 (local process requirement):** Scheduled research jobs and paper-account
  checks execute only while the local service or worker is running, and scheduled
  Listeners execute only while `quantlab-listener.exe` is running (optionally
  launched at Windows sign-in).

The focused audit identified no confirmed defects in paper accounting,
rebalancing, multi-period planning execution, or the FX ledger bridge. That
conclusion is bounded by the checks executed and does not guarantee the absence
of latent bugs.

Supporting evidence is retained across [VALIDATION.md](VALIDATION.md),
[SURFACE_VALIDATION.md](SURFACE_VALIDATION.md),
[LIVE_VALIDATION.md](LIVE_VALIDATION.md), [CURRENCY_RATES.md](CURRENCY_RATES.md),
and [PUBLISHED_CURVES.md](PUBLISHED_CURVES.md).
