# Historical Endpoint Repair Record (v0.11.3, Task E3)

> **Historical context:** This record documents the Python host endpoint-repair patch originally deployed in release **0.11.3** (task E3). Those host-side URL repairs and accepted fallback boundaries remain active in QuantLab2 v2.11.1, while the native C++20 compute engine (`quantlab-core.exe`) has since advanced well beyond the 0.11.2 binary referenced below.

Following review of free fallback coverage, the remaining direct-access limits on primary RBA and RBNZ workbooks and the reporting lag on NZD fixings were formally accepted as known data boundaries, closing E3 as an active repair task before moving on to authenticated IBKR validation (E4). All supported rate calculations continue to require every necessary fixing and never interpolate or invent missing observations.

## Bluesky AppView migration

The Bluesky search adapter (`bluesky`) was updated to target the documented official `api.bsky.app` AppView host ([official API directory](https://bsky.network/docs/api-directory/)) after the previously configured cached public host began returning HTTP 403 from this installation. Switching to the official host restored normal keyless access while preserving existing search parameters, normalization logic, and request logging for the configured local personal-use connection.

A stored live check passed with 50 posts: every normalized URI, CID, and text field matched the raw response payload, and `retrieved_at` matched the completed snapshot receipt. Because original publication availability cannot be verified from public search results, `available_at` remains null and post creation or indexing timestamps are never silently promoted into backtest availability.

## RBA and RBNZ workbooks and fallback fixings

The RBNZ workbook adapter (`rbnz_nziona`) was updated to its canonical `www` address to eliminate an obsolete HTTP 301 redirect hop, though both the canonical RBNZ destination and the direct RBA workbook (`rba_aonia`) continued returning HTTP 403 from this workstation. In keeping with QuantLab2's transport security policy, no generic redirect following, certificate bypass, or authentication guessing was introduced.

To maintain free historical fixing coverage without misrepresenting primary access, the separate fallback fixing adapters were verified with fresh stored checks:

| Source | Observations in checked interval | Last observation |
| --- | ---: | --- |
| DBnomics `RBA/F1/FIRMMCRID` AONIA (`dbnomics_aonia`) | 25 | 2026-12-04 |
| BIS `WS_CBPOL` `D.NZ` NZIONA/OCR (`bis_nziona`) | 20 | 2026-11-27 |

Neither fallback is relabeled as a successful primary RBA or RBNZ download: missing dates remain explicitly missing, BIS publication lag stays visible, and both feeds remain historical overnight fixing sources separate from the accepted AUD and NZD forward OIS curve limits.

## Evidence and historical engine boundary

All host-side endpoint repairs were deployed without requiring new API keys or paid subscriptions; the full set of checks and dated receipts is archived in [61 actual ingestion controls and dated source evidence](evidence/feed-repair.json). At the time of release 0.11.3, this patch touched only the Python host layer, leaving the then-current compiled 0.11.2 C++ engine binary hash, numerical contracts, and independent reference evidence completely unchanged.
