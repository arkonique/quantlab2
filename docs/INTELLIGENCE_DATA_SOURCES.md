# Intelligence dashboards and their upstream data

QuantLab2 retrieves data from the public interfaces below and from their original
providers. Source-code inspection identifies candidate requests; a URL in source
code is not evidence of successful access. Validation receipts distinguish those
two facts. No upstream application code is executed by these connectors.

Topics are not filtered by an investment thesis. A user can investigate an
unexpected connection. The implementation check is whether an adapter returns
data, supports a defined file format, or implements an access-controlled API.
Provider names with no implemented data path are excluded from the working source
list and retained in the implementation audit as unmet requirements.

## World Monitor

The official public source declares credential-less bootstrap requests for fast,
slow and on-demand groups. Both tier requests and all 67 on-demand requests passed
on 2026-12-08. Together they returned **127 named groups** from a registry of 128;
the remaining conditional group was not returned by its tested tier.

These are groups within one provider, not 127 independent providers. Some groups
contain measurements, history arrays or reference records; others contain derived
scores, cached summaries or explicit upstream-status information. Those fields
are retained. A successful request does not establish that every underlying feed
is current or that complete historical vintages exist.

Use source `world_monitor`, mode `public_snapshot`, and an exact `key` from the
source's `public_datasets` metadata. Examples:

```json
{"mode":"public_snapshot","key":"shippingStress","collection_path":["carriers"],"limit":100}
```

```json
{"mode":"public_snapshot","key":"climateAnomalies","collection_path":["anomalies"],"limit":1000}
```

Without `collection_path`, an object is retained as a snapshot object. It is not
labelled an individual physical observation. The provenance lists discovered
collection paths and row counts so a later step can choose an exact array.
Valid empty arrays retain zero rows and the original response. Missing groups
fail explicitly. Observation timestamps are not certified publication clocks.

The existing `public_weather` mode remains available. Paid country-risk REST and
authorized JSON import remain separate modes. Public requests attach no API key,
cookie or manufactured browser session.

- [Official source and pinned interface facts](https://github.com/koala73/worldmonitor)
- [Public interface registry](../data/world_monitor_public.json)
- [Live validation receipt](evidence/world-monitor-public-validation.json)
- [Static request-candidate inventory](evidence/world-monitor-request-audit.json)

## World news and article text

`news_rss` reads selected publisher RSS/Atom feeds directly. Its registry contains
1,377 distinct selectable endpoints, including the broad topic and language
coverage identified in World Monitor's public configuration. Endpoints are
deduplicated by URL. Tested routes and untested configuration facts are labelled
separately; the registry is not a claim that all endpoints were live-tested.
Each request selects at most eight feeds. Partial failures, text filtering,
pagination limits and deduplication remain explicit.

`guardian` uses the user's registered Open Platform key to retrieve a bounded
search page, including article body text when requested. `finnhub` supplies its
separate company-news feed. `gdelt` supplies article discovery and official event
batches. Publisher RSS descriptions are not silently replaced with scraped
article bodies.

Published/updated timestamps retain their provider meaning. Current article text
is conservatively available at its observed retrieval time; it is not backdated
to the original headline's publication date. This supports prospective collection
without claiming a historical text-version archive.

See [news contracts and examples](NEWS_DATA.md), the selectable
[feed registry](../data/news_feeds.json), and [text extraction tools](TEXT_FEATURES.md).

## Osiris AI

The pinned public source contains 96 application routes, 86 exporting GET.
The [request inventory](evidence/osiris-request-audit.json) records paths, upstream
URL literals, credential-variable names and source hashes. It includes dynamic,
user-specific and active-tool routes as candidates; it does not call them public
data feeds or execute scanning/reconnaissance tools.

The `osiris_ai` adapter also exposes 24 explicit anonymous `public_snapshot`
selectors. All 24 passed bounded application-to-storage checks. Their data
includes weather, flights, orbital context, news, transport and public events.
Provider-derived estimates and known display constants are identified separately
from measurements. The exact limits and normalization corrections are in the
[Osiris contract](OSIRIS.md) and
[public validation receipt](evidence/osiris-public-validation.json).

Direct upstream integrations include:

| Data | QuantLab2 source |
|---|---|
| Earthquakes and water | `usgs_earthquakes`, `usgs_water` |
| Weather, alerts, fires and natural events | `open_meteo`, `nws_alerts`, `nasa_firms`, `nasa_eonet` |
| Air quality | `openaq`, using current v3 rather than the retired v2 URL in the inspected route |
| Orbital elements | `celestrak`; this is orbital data, not satellite imagery |
| Geomagnetic, solar-wind and X-ray data | `noaa_space_weather`, with current NOAA product paths |
| Known exploited vulnerabilities | `cisa_kev`, a public dataset rather than an active scan |
| Facilities and places | `openstreetmap`, with explicit local tag and geographic filters |
| Imagery and scene catalogs | Existing STAC sources and the separate satellite adapters |

Original providers' identifiers, units, times, response bounds and access limits
remain visible. Local dataset copies do not acquire the interpretation or
classification assigned by a dashboard.

## Crucix.live

The hosted page publicly embeds a strict JSON dataset. The `crucix_live` connector
supports `mode=public_dashboard` to retain that exact public page and extracted
JSON. The observed dataset contained 29 data groups. Underlying source status and
the dashboard's generation timestamp are retained separately from local
retrieval. The hosted `/api/data` and `/api/health` routes returned 404 during
inspection; the connector does not pretend those routes worked.

The existing raw-sweep JSON import remains a separate contract. Direct upstream
adapters add radiation (`safecast`), disaster alerts/history (`gdacs`), sanctions
(`ofac_sdn`) and humanitarian reports (`reliefweb`). ReliefWeb RSS works without
an API credential. Its separate v2 API requires an approved organization appname;
that is not described as an obtainable personal Gmail credential.

See [Crucix contract](CRUCIX_ACCESS.md),
[request audit](evidence/crucix-request-audit.json), and
[public-context source contracts](PUBLIC_CONTEXT_DATA.md).

## Direct-source validation

The [direct upstream receipt](evidence/direct-upstream-validation.json) records
15 bounded queries across OpenAQ, CelesTrak, NOAA SWPC, CISA and OpenStreetMap,
through normal setup, fetching and immutable storage. Each has its original
timestamp and hashes. It contains no user credentials or provider observation
rows. The working North America OSM endpoint is an explicit regional selection;
the global Private.coffee instance returned an upstream database error at the
time of testing. There is no silent instance substitution.

Environmental, satellite and trade adapters have their own query examples,
validation evidence and limits. A defined API is useful even when a particular
bounded query has no observations. A schema-valid empty storm inventory, for
example, is retained as zero rows with raw evidence; it is not turned into a
fabricated observation.

For another public dataset, use a declared [ArcGIS service](ARCGIS_DATA.md) or
[direct public file](PUBLIC_FILES.md). These are bounded retrieval tools with
exact source identities, not a claim that every remote dataset is preconfigured.
The [satellite tools](SATELLITE_DATA.md) include calibrated Sentinel reflectance,
scene discovery and bounded imagery. [Documents](DOCUMENT_DATA.md) connect
retained filings and PDF pages to the built-in text/numeric extraction path.
