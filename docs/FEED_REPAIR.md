# E3: provider endpoint repair in 0.11.3

User decision after reviewing fallback sufficiency: accept the remaining primary
access and NZD fixing-freshness limitations for now. E3 is no longer an active
repair task. Supported calculations still require every necessary fixing; no
missing observation is invented. The next task is E4, authenticated IBKR validation.

Bluesky search now uses the documented official `api.bsky.app` AppView host.
The previously configured cached public host returned HTTP 403 here; the same
query succeeded on the other documented public host. The repaired connector
retains the original search controls, normalization and request URL. It needs
no key. The local personal-use connection is configured.

An actual stored check passed with 50 posts. Every post's URI, CID and text
matched the original response, and its retrieval timestamp matched the completed
snapshot receipt. Original publication availability remains unknown; creation
or indexing timestamps are not silently promoted into backtest availability.
[Official API hosts](https://bsky.network/docs/api-directory/).

RBNZ's workbook URL now uses the official `www` canonical address, removing an
obsolete 301 hop. The exact canonical destination still returns HTTP 403 from
this installation. Direct RBA workbook access also remains HTTP 403. No general
redirect following, certificate bypass or authentication guessing was added.

The separately selected free fixing sources passed fresh stored checks:

| Source | Observations in checked interval | Last observation |
|---|---:|---|
| DBnomics RBA/F1/FIRMMCRID AONIA | 25 | 2026-12-04 |
| BIS WS_CBPOL D.NZ NZIONA/OCR | 20 | 2026-11-27 |

These results do not relabel either source as a successful primary RBA/RBNZ
download. Missing dates remain missing; BIS lag remains visible. Both are
historical fixing sources, separate from the accepted AUD/NZD forward OIS
coverage limitations.

The software endpoint repairs are deployed; primary workbook access remains a
provider/access limitation here. No new API key or paid source was required.
[61 actual ingestion controls and dated source evidence](evidence/feed-repair.json).

This is a Python host patch. The compiled C++ engine remains version 0.11.2,
with identical binary hash and numerical contracts. Its existing independent
reference evidence remains valid; no numerical model was changed.
