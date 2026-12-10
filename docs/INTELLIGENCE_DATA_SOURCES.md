# Intelligence dashboards and their upstream data

QuantLab2 pulls public datasets from the dashboard interfaces documented below and directly from their underlying providers. Inspecting upstream source code identifies candidate endpoints, but a URL found in a repository is never treated as proof of live access—validation receipts keep static discoveries and verified responses strictly separate, and QuantLab2 never executes upstream dashboard code.

Source inclusion is not filtered by any investment thesis, leaving researchers free to test unconventional cross-domain links. An entry belongs in the working source registry only when an adapter returns structured data, supports a defined file format, or implements an access-controlled API. Provider names without an implemented data path stay excluded from the working catalog and remain recorded as unmet requirements in the implementation audit.

## World Monitor

World Monitor's public source defines credential-less bootstrap endpoints covering fast, slow, and on-demand dataset groups. On 2026-12-08, both bootstrap tier calls and all 67 on-demand requests succeeded, returning **127 named groups** out of a 128-group registry (the single conditional group was omitted by its tested tier).

Those 127 groups belong to a single upstream aggregator rather than 127 independent providers. While some groups carry direct measurements, historical arrays, or reference tables, others contain derived scores, cached summaries, or upstream-status blocks. QuantLab2 retains all of those fields intact, and a successful fetch neither certifies that every upstream feed is fresh nor implies that historical vintages are archived.

To fetch a group, query source `world_monitor` with `mode="public_snapshot"` and an exact `key` listed in the source's `public_datasets` metadata:

```json
{"mode":"public_snapshot","key":"shippingStress","collection_path":["carriers"],"limit":100}
```

```json
{"mode":"public_snapshot","key":"climateAnomalies","collection_path":["anomalies"],"limit":1000}
```

When `collection_path` is omitted, the payload is saved as a single snapshot object rather than relabeled as individual physical observations, and provenance records all discovered array paths and row counts so follow-up steps can target a specific collection. Valid empty arrays store zero rows alongside the raw response, missing groups raise an explicit error, and observation timestamps are never treated as certified publication clocks.

The existing `public_weather` mode remains available, while paid country-risk REST access and authorized JSON imports stay on separate modes. Public requests send no API keys, cookies, or fabricated browser sessions.

- [Official source and pinned interface facts](https://github.com/koala73/worldmonitor)
- [Public interface registry](../data/world_monitor_public.json)
- [Live validation receipt](evidence/world-monitor-public-validation.json)
- [Static request-candidate inventory](evidence/world-monitor-request-audit.json)

## World news and article text

The `news_rss` adapter reads selected publisher RSS and Atom feeds directly from a fixed registry of 1,377 URL-deduplicated endpoints, incorporating the broad multilingual and topical coverage cataloged in World Monitor's public configuration. Tested publisher routes and untested catalog entries are labeled separately so the registry is never mistaken for a claim that every endpoint was live-verified. Each fetch selects up to eight feeds, keeping partial failures, text filters, pagination caps, and cross-feed deduplication explicit.

For full article bodies or specialized news pipelines, `guardian` queries a single bounded page per call using your registered Open Platform key (including article `bodyText` when requested), `finnhub` provides its separate company-news feed, and `gdelt` handles article discovery and official event batches. QuantLab2 never scrapes linked article pages to replace RSS summaries silently.

Reported `published_at` and `updated_at` fields preserve publisher assertions, whereas current article text is conservatively marked available at actual retrieval time rather than backdated to the headline's original publication date. This preserves prospective snapshot integrity without claiming a historical text-revision archive. See [news contracts and examples](NEWS_DATA.md), the selectable [feed registry](../data/news_feeds.json), and [text extraction tools](TEXT_FEATURES.md).

## Osiris AI

The pinned public Osiris repository declares 96 application routes, 86 of which export `GET` handlers. The static [request inventory](evidence/osiris-request-audit.json) documents route paths, upstream URL literals, credential environment variable names, and source hashes. Dynamic, user-specific, and active-tool routes are recorded solely as static candidates—they are never exposed as public feeds, and no network scanning or reconnaissance code is executed.

Separately, the `osiris_ai` adapter exposes 24 explicit anonymous `public_snapshot` selectors covering weather, flights, orbital context, news, transit, and public events, all 24 of which passed bounded application-to-storage validation checks. Provider-derived heuristics and known display constants are separated from direct measurements. Full normalization rules and limits are detailed in the [Osiris contract](OSIRIS.md) and [public validation receipt](evidence/osiris-public-validation.json).

Where primary upstream APIs are available, QuantLab2 connects directly to the original providers:

| Data | QuantLab2 source |
| --- | --- |
| Earthquakes and water | `usgs_earthquakes`, `usgs_water` |
| Weather, alerts, fires and natural events | `open_meteo`, `nws_alerts`, `nasa_firms`, `nasa_eonet` |
| Air quality | `openaq`, using current v3 rather than the retired v2 URL in the inspected route |
| Orbital elements | `celestrak` (orbital parameters, not satellite imagery) |
| Geomagnetic, solar-wind and X-ray data | `noaa_space_weather`, using current NOAA product paths |
| Known exploited vulnerabilities | `cisa_kev` (public vulnerability catalog, not active scanning) |
| Facilities and places | `openstreetmap`, with explicit local tag and geographic filters |
| Imagery and scene catalogs | STAC sources and dedicated satellite adapters |

Direct connectors keep original provider identifiers, units, timestamps, response limits, and access rules intact so local datasets never inherit an aggregator dashboard's editorial labels.

## Crucix.live

The hosted Crucix page embeds a strict JSON snapshot directly in its HTML response. Using `crucix_live` with `mode=public_dashboard` retains both the raw HTML page and the extracted JSON payload, which contained 29 data groups at inspection time, keeping upstream source status and dashboard generation timestamps separate from local retrieval. Because the hosted `/api/data` and `/api/health` endpoints returned HTTP 404 during inspection, the connector neither calls them nor implies they are active.

Local raw-sweep JSON imports remain on a separate `import` mode. Direct upstream adapters add radiation monitoring (`safecast`), disaster alerts and history (`gdacs`), current sanctions lists (`ofac_sdn`), and humanitarian reports (`reliefweb`). ReliefWeb's RSS feed works without credentials, whereas its separate v2 API requires an organization-approved appname that is not available to personal Gmail accounts. See the [Crucix contract](CRUCIX_ACCESS.md), [request audit](evidence/crucix-request-audit.json), and [public-context source contracts](PUBLIC_CONTEXT_DATA.md).

## Direct-source validation

The [direct upstream receipt](evidence/direct-upstream-validation.json) documents 15 bounded queries across OpenAQ, CelesTrak, NOAA SWPC, CISA, and OpenStreetMap executed end to end through standard connection setup, fetching, and immutable storage. Each record preserves capture timestamps and cryptographic hashes while excluding credentials and raw observation rows. For OpenStreetMap, the working North America Overpass endpoint is an explicit regional selection; because the global Private.coffee instance returned an upstream database error during testing, QuantLab2 does not silently substitute endpoints.

Environmental, satellite, and trade adapters maintain their own query contracts, validation receipts, and bounds. A well-defined API remains valid even when a bounded window contains no matching events—for instance, a schema-valid empty storm inventory is stored as a zero-row snapshot with raw evidence rather than turned into synthetic placeholder rows.

For public datasets outside prebuilt adapters, use a declared [ArcGIS service](ARCGIS_DATA.md) or [direct public file](PUBLIC_FILES.md), both of which enforce explicit source identities and transport bounds without pretending every remote dataset is preconfigured. For remote sensing and filings, [satellite tools](SATELLITE_DATA.md) handle calibrated Sentinel reflectance, scene discovery, and bounded AOI cutouts, while [Documents](DOCUMENT_DATA.md) feed retained filings and digital PDF pages into QuantLab2's deterministic text and numeric extraction pipeline.
