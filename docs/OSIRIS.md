# Osiris public snapshots

The `osiris_ai` connector supports anonymous observational snapshots from the [official Osiris legacy demo](https://osirisai.live/) without an API key, browser cookie, or sign-in. Because the newer host referenced in the upstream README (`osirislive.app`) failed DNS resolution during validation, QuantLab2 does not bypass or substitute an unverified domain and instead restricts `public_snapshot` requests to fixed HTTPS paths on `osirisai.live`.

```json
{"mode":"public_snapshot","dataset":"earthquakes","limit":100}
{"mode":"public_snapshot","dataset":"news","limit":100}
{"mode":"public_snapshot","dataset":"cctv","region":"uk","limit":100}
{"mode":"public_snapshot","dataset":"transit","bbox":[-0.2,51.45,0,51.6],"limit":100}
{"mode":"public_snapshot","dataset":"gdelt_events","quad":[1,4],"min_articles":2,"provider_limit":100,"limit":100}
```

The existing `mode=import` (`json_text`) and `mode=api` (targeting an explicitly authorized instance's `/api/earthquakes` route) remain unchanged. Public snapshot mode never accepts arbitrary hosts or custom URL paths.

## Supported public selectors

All 24 anonymous selectors below retain original provider metadata while separating direct observations from dashboard estimates:

| Selector | Retained content and interpretation |
| --- | --- |
| `earthquakes` | USGS event occurrence, magnitude, depth, location and source fields |
| `weather` | EONET/NWS/GDACS reported alerts; a provider `0,0` location fallback becomes unknown |
| `wind_times`, `wind_field` | GFS run/valid-time index and georeferenced 10 m wind U/V grids (analyses/forecasts, not measured station weather) |
| `space_weather` | Available Kp measurement, alerts and solar flares; missing readings never become quiet or zero |
| `satellites` | Provider-propagated TLE positions and keyword mission labels (not directly observed locations or verified missions) |
| `flights` | Hosted commercial/private/military aircraft categories and inferred jamming labels; categories can overlap |
| `maritime` | Curated port/chokepoint reference and any hosted vessel reports; no claim of complete AIS, cargo manifests or measured congestion |
| `news` | Secondary text/headlines, publisher references and provider editorial/keyword/location labels |
| `disasters` | GDACS alerts (upstream path `/api/gdelt` is misleadingly named and is **not** GDELT) |
| `gdelt_events` | Actual GDELT coded/geocoded news events with article and source counts; not independently confirmed incidents |
| `markets`, `crypto` | Secondary Yahoo/CoinGecko quote fields, preserving original instrument, currency and source time where supplied |
| `cctv` | Camera inventory and source URLs for one explicit region; no image pixels, streams or capture-time assertions |
| `frontlines` | DeepState published territorial GeoJSON, without independent verification |
| `conflicts` | Curated zones and severity with headline enrichment; no calibrated risk probability |
| `transit` | Operator GTFS-Realtime vehicle reports within an explicitly requested bounding box |
| `infrastructure` | Curated facility locations, capacity and references, without measured operating-status claims |
| `cyber_threats`, `cyber_indicators` | Public CISA vulnerability entries and published C2 indicators; no active scans or probes |
| `fires` | FIRMS detections plus labeled EONET volcano references; known synthetic volcano display constants are suppressed |
| `country_risk` | Editorial baselines, earthquake-derived heuristics and simplified exchange schedules; no validated probability or holiday calendar |
| `rain_frames` | RainViewer frame metadata and references; tile images are not downloaded |
| `internet_outages` | IODA inferred connectivity disruption records; no assertion of confirmed physical infrastructure failure |

## Filtering, pagination and wind grids

An optional `collection` parameter narrows multi-collection datasets (such as `ports` versus `ships`, or a specific flight category). Local slicing uses `limit` from 1 to 10,000 (default 1,000) and `offset` from 0 to 100,000 over the retained snapshot. Optional `bbox` filtering also runs locally on retained points, except on `transit`, where it is passed directly as a native provider parameter. Records with unknown coordinates are excluded from `bbox` selections, and wind grids, wind times, and territorial geometries reject point `bbox` filtering.

For `cctv`, you must supply one explicit region such as `uk`—requests using `all`, multiple regions, or global discovery are rejected, and the response must confirm the requested region. For `gdelt_events`, `provider_limit` (1–2,000) bounds the upstream query independently of local `limit` and `offset`. Provenance records provider totals, matched counts, next local offset, and incomplete-coverage flags. Because repeat calls hit a live mutable host, work from the saved raw snapshot whenever you need a frozen sample. Every response is capped at 8 MiB and 100,000 provider collection rows, neither of which certifies completeness.

To pull a GFS wind field, query `wind_times` first and then pass one advertised `run` and `time` pair explicitly:

```json
{"mode":"public_snapshot","dataset":"wind_times"}
{"mode":"public_snapshot","dataset":"wind_field","run":"<advertised run ISO timestamp>","time":"<advertised valid-time ISO timestamp>"}
```

`wind_field` stores `ni`, `nj`, `la1`, `lo1`, `dx`, `dy`, `u`, `v`, and `refTime` inside `provider_record`. Integer `u` and `v` components are encoded in **tenths of meters per second**—multiply by `component_scale_to_m_per_s=0.1` to obtain m/s—and grid rows run north to south. `model_reference_time` and forecast `event_time` stay distinct so forecast grids are never relabeled as realized observations.

## Normalization and data-quality guards

Every normalized record retains its collection name, original row index, `provider_record`, source/quality basis, common title/text/identifier/URL fields, and coordinates when provided, making it directly usable in **Research** pipelines, data preparation, [text features](TEXT_FEATURES.md), and custom scripts. Complete original UTF-8 JSON remains in raw storage (including nested geometry, source metadata, and rows outside any local slice). Links and embedded HTML stay inert—the connector never downloads linked articles, media, camera streams, or map tiles.

Known upstream display artifacts are explicitly neutralized during normalization while preserving raw originals for audit:

- EONET volcano placeholder constants (`brightness=500`, `frp=100`, `confidence=high`) are set to `null` in normalized `provider_record`.
- Maritime heuristic congestion, dwell, and risk labels are set to `null`. When no ships are reported, nearby and waiting counters become unknown and fabricated live-zero suffixes are stripped from display strings, while static throughput values remain labeled as reference data.
- Osiris's hard-coded CVE severities and curated or heuristic facility operating statuses are set to `null`.
- Editorial conflict and country-risk baselines, inferred GPS jamming tags, keyword satellite mission labels, and approximate exchange schedules stay explicitly labeled as provider context rather than validated measurements.

## Clocks, validation and licensing

Source occurrence and report timestamps remain separate from snapshot generation times. Earthquake and RainViewer epochs are parsed as milliseconds, whereas transit and quote epochs are parsed as seconds, and unqualified date strings stay original text rather than gaining an invented timezone. `available_at` remains unknown and `known_from` records local retrieval time; a fresh snapshot never reconstructs earlier as-issued payloads or historical publication clocks.

The [sanitized validation evidence](evidence/osiris-public-validation.json) documents all 24 live application-to-storage checks alongside source and request hashes. Note that the hosted site's running version is **not** certified by the [pinned reference source](https://github.com/simplifaisoul/osiris/tree/ad6ab87f2f91354e85913306d237d44a7d652c5b), which was inspected read-only and never executed. Because the air-quality route returned empty results against a retired upstream API in the reference code, it is recorded in the audit rather than exposed as usable data—use QuantLab2's direct `openaq` connector instead. No claims are made for parameterized, active-tool, account, or internal plumbing routes in Osiris.

The Osiris repository's MIT license governs its application code, not the underlying aggregated feeds. Original publisher terms, attribution requirements, and QuantLab2's local research, storage, and display entitlement controls continue to apply without any credential or licensing bypass.
