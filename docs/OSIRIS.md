# Osiris public snapshots

The existing `osiris_ai` connection now supports anonymous observational snapshots from the [project's official legacy demo](https://osirisai.live/). No API key, browser cookie or sign-in is used. The newer README link, `osirislive.app`, failed DNS resolution in this environment; it was not bypassed or replaced with an unverified host. The implementation uses fixed HTTPS paths on `osirisai.live`.

```json
{"mode":"public_snapshot","dataset":"earthquakes","limit":100}
{"mode":"public_snapshot","dataset":"news","limit":100}
{"mode":"public_snapshot","dataset":"cctv","region":"uk","limit":100}
{"mode":"public_snapshot","dataset":"transit","bbox":[-0.2,51.45,0,51.6],"limit":100}
{"mode":"public_snapshot","dataset":"gdelt_events","quad":[1,4],"min_articles":2,"provider_limit":100,"limit":100}
```

`mode=import` with `json_text` and `mode=api` with an explicitly authorized instance's `/api/earthquakes` endpoint retain their existing behavior. The public mode does not accept arbitrary hosts or paths.

| Selector | Retained content and interpretation |
|---|---|
| `earthquakes` | USGS event occurrence, magnitude, depth, location and source fields |
| `weather` | EONET/NWS/GDACS reported alerts; a provider zero/zero location fallback becomes unknown |
| `wind_times`, `wind_field` | GFS run/valid-time index and georeferenced 10m wind U/V grids; analyses/forecasts, not measured station weather |
| `space_weather` | Available Kp measurement, alerts and solar flares; missing readings never become quiet/zero |
| `satellites` | Provider-propagated TLE positions and keyword mission labels; not directly observed locations or verified missions |
| `flights` | Hosted commercial/private/military aircraft categories and inferred jamming labels; categories can overlap |
| `maritime` | Curated port/chokepoint reference and any hosted vessel reports; no complete AIS, cargo-manifest or measured congestion claim |
| `news` | Secondary text/headlines, publisher references and provider editorial/keyword/location labels |
| `disasters` | GDACS alerts; upstream path `/api/gdelt` is misleadingly named and is **not** GDELT |
| `gdelt_events` | Actual GDELT coded/geocoded news events, with article/source counts; not independently confirmed incidents |
| `markets`, `crypto` | Secondary Yahoo/CoinGecko quote fields; original instrument, currency and source time where supplied |
| `cctv` | Camera inventory and source URLs for one explicit region; no image pixels, streams or capture-time assertion |
| `frontlines` | DeepState published territorial GeoJSON, without independent verification |
| `conflicts` | Curated zones/severity with headline enrichment; no calibrated risk probability |
| `transit` | Operator GTFS-Realtime vehicle reports within an explicitly requested bounding box |
| `infrastructure` | Curated facility locations/capacity/reference, without measured operating-status claims |
| `cyber_threats`, `cyber_indicators` | Public CISA vulnerability entries and published C2 indicators; no scans or probes |
| `fires` | FIRMS detections plus labeled EONET volcano references; known invented volcano measurements are suppressed |
| `country_risk` | Editorial baselines, quake-derived heuristics and simplified exchange schedules; no validated probability or holiday calendar |
| `rain_frames` | RainViewer frame metadata/references; tile images are not downloaded |
| `internet_outages` | IODA inferred connectivity disruption records; no confirmed physical infrastructure failure assertion |

Optional `collection` selects one declared collection, such as `ports` versus `ships` or a flight category. `limit` is 1–10,000 (default1,000); `offset` is 0–100,000. Both operate locally on the retained snapshot. An optional bbox also filters locally, except for transit where it is an explicit native request. Unknown locations are excluded from bbox selections. Wind grids/times and territorial geometry do not support this point bbox filter.

CCTV requires one region such as `uk`; `all`, multiple regions and automatic global discovery are rejected. Other region names depend on the hosted deployment; the response must explicitly confirm the requested region. GDELT's `provider_limit` (1–2,000) is a separate native request bound from local `limit`/`offset`. Provider and matching counts, next local offset and incomplete-coverage flags remain in provenance. A later fetch can return a changed snapshot; analyze the saved raw data for a frozen selection. Responses are limited to8MiB and100,000 provider collection rows. These are not completeness guarantees.

For wind, first fetch `wind_times`, then explicitly choose one advertised `run` and `time`:

```json
{"mode":"public_snapshot","dataset":"wind_times"}
{"mode":"public_snapshot","dataset":"wind_field","run":"<advertised run ISO timestamp>","time":"<advertised valid-time ISO timestamp>"}
```

The field retains `ni`, `nj`, `la1`, `lo1`, `dx`, `dy`, `u`, `v` and `refTime` in `provider_record`. U/V integers are **tenths of metres per second**; multiply by `component_scale_to_m_per_s=0.1`. Rows run north to south. `model_reference_time` and requested forecast `event_time` remain distinct. The adapter does not silently label a forecast as a realized observation.

Every normalized record retains its collection, original row index, provider fields, source/quality basis, common title/text/identifier/URL and location when supplied. These fields are available to saved research preparation, text features and custom scripts. Full original UTF-8 JSON text remains in raw data, including source metadata, nested geometry and rows outside the local selection. Links and HTML are inert; no article/media/stream/tile URL is fetched.

Known data-quality corrections are explicit:

- EONET volcano display constants (`brightness=500`, `frp=100`, `confidence=high`) become null in normalized `provider_record`; the originals remain only in raw evidence.
- Maritime heuristic congestion/dwell/risk labels become null. When no ships are reported, nearby/waiting counters become unknown, and display strings lose their fabricated live-zero suffix. Static throughput references remain labeled reference data.
- Osiris's hard-coded CVE severity and curated/heuristic facility operating status become null. Original raw fields remain available for auditing.
- Editorial conflict/country risk, inferred jamming, satellite mission labels and approximate schedules remain clearly labeled provider context rather than validated measurements.

Source occurrence/report clocks are distinct from snapshot generation. Earthquake and RainViewer epochs are milliseconds; transit and quote source epochs are seconds. Unqualified date strings remain original provider text rather than gaining an invented timezone. `available_at` stays unknown and `known_from` is actual retrieval. A new snapshot does not reconstruct older as-issued payloads or historical publication times.

The [sanitized validation evidence](evidence/osiris-public-validation.json) records all24 actual application-to-storage checks plus source/request hashes. The hosted code version is **not** certified by the [pinned reference source](https://github.com/simplifaisoul/osiris/tree/ad6ab87f2f91354e85913306d237d44a7d652c5b). The code was read, not executed. The air-quality route returned an empty result with an obsolete upstream API in the reference source; it is audited rather than advertised as usable data. QuantLab2's direct `openaq` adapter is separate. No claim is made for the remaining parameterized, active, account or plumbing routes in Osiris.

The repository's MIT licence covers its code, not all aggregated data. Original publisher/provider rights and attribution remain applicable. Existing local research/storage/display entitlement controls apply; this adapter supplies no credential or licensing bypass.
