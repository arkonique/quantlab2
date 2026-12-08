# BarentsWatch regional open AIS

`barentswatch_ais` uses the Norwegian Coastal Administration's [open AIS service](https://developer.barentswatch.no/docs/AIS/live-ais-api/). It covers the Norwegian EEZ and the protection zones around Svalbard and Jan Mayen. Fishing vessels shorter than 15 m and leisure/sailing vessels shorter than 45 m are excluded. The provider retains only the last 14 days. This is a regional source, not worldwide AIS or a cargo-manifest service.

Create a user at [My Page](https://www.barentswatch.no/minside/) and self-register an **AIS-client**, following the [official registration instructions](https://developer.barentswatch.no/docs/appreg/). The general API-client uses a different scope. Configure the full client ID and client secret in the masked fields; a client ID can contain an email address and client name. The application requests `client_credentials` with scope `ais` at the fixed official identity endpoint. Tokens stay in memory for the query and are never written into snapshots, request metadata or error messages. No browser sign-in automation or bearer-token copying is required.

| Mode | Inputs | Result |
|---|---|---|
| `latest` | One small `bbox=[W,S,E,N]` **or** `mmsis` list of 1–100 distinct identifiers; optional `since` within 24 h | Latest combined position/static reports in the provider's 24-hour window |
| `search` | Explicit `query` of 1–100 characters | Provider vessel-name search, at most 30 results |
| `track_24h` | `mmsi` | Provider's available position reports over the last 24 h |
| `tracks` | `mmsi`, timezone-qualified `start`, `end`; optional `filter_satellite_positions` boolean, default true | Position reports within the explicitly selected recent interval |
| `area_mmsis` | Small `bbox`, timezone-qualified `start`, `end` | MMSIs reported in the area at some point during the interval; no exact arrival/departure time is invented |
| `open_area` | No additional selection | Official open-data coverage MultiPolygon reference |

```json
{"mode":"latest","bbox":[5.2,60.3,5.4,60.5],"limit":100}
{"mode":"latest","mmsis":["257111020"],"limit":100}
{"mode":"search","query":"<vessel name>","limit":30}
{"mode":"track_24h","mmsi":"257111020","limit":1000}
```

Tracks require an ordered interval inside the provider's last 14 days. Area-presence queries are further limited to 7 days and 500 km². Latest bounding boxes are limited to 2,500 km², and all boxes to5 degrees per side without an antimeridian crossing. The client constructs a closed GeoJSON rectangle and uses a conservative width-by-height area bound. It does not accept an arbitrary URL, geometry document or host path.

The adapter uses the **current OpenAPI server prefixes**:

- `https://live.ais.barentswatch.no/live` for latest combined reports and coverage.
- `https://historic.ais.barentswatch.no/open` for search, history and area presence.

Some older prose/curl examples omit these prefixes. The latest request is a bounded POST to `/v1/latest/combined` with `modelType=Full` and `modelFormat=Json`; no unbounded stream, SSE or WebSocket is opened. History uses the published `/v1/historic/...` paths and search uses `/v2/historic/search`.

All responses are bounded to 8 MiB and 100,000 rows. `limit` is 1–10,000 (default 1,000) and `offset` is 0–100,000; these select locally from one retained response, **not undocumented server pagination**. A later query can return changed data. Original raw JSON and all response rows remain in the saved snapshot, so use that saved data for a frozen analysis. If a response is too large, narrow the bbox, MMSIs or interval. A schema-valid empty provider list is distinct from an error or a local offset beyond nonempty data.

Normalized records preserve the original provider fields and distinguish:

- Position `msgtime`, static/voyage `msgtimeStatic`, search `timeStamp` and actual retrieval. A static report can be older than its position. Unknown/unqualified/default static dates stay unknown. These are not certified historical publication clocks; `available_at` stays null and `known_from` is retrieval.
- MMSI identity and checksum-valid IMO references. Zero/unavailable or invalid IMO values do not become automatic ownership/issuer mappings. The raw self-reported identifier remains available for review.
- Missing coordinates, including AIS's 91° latitude/181° longitude unavailable sentinels, rather than inventing zero coordinates.
- **Draught in tenths of metres**, as explicitly documented by this API. A raw 14 becomes 1.4 m. Raw 255 is censored at 25.5 m or greater, so the exact-value field stays null and a 25.5 m lower bound is supplied. Raw zero remains unknown.
- Speed over ground as **reported and unconverted**. The current OpenAPI declares a number but does not document the output scale; the adapter does not label it knots or infer cargo/port dwell times from it. Original course, heading, navigation status, dimensions, ETA and destination remain provider fields.

AIS reception and self-entered/static information can be incomplete, incorrect or stale. Vessel presence does not establish cargo quantity, economic ownership or issuer exposure. Apply explicit mappings and controls before joining these observations to prices or company hypotheses. Retain Kystverket/BarentsWatch attribution and comply with [API terms](https://www.barentswatch.no/om/api-vilkar) and the provider's NLOD licence.

## Observed live validation

All six bounded actual authenticated modes passed through Service and Store
using the configured AIS client. The [sanitized validation receipt](evidence/barentswatch-validation.json)
records the observation time, adapter/OpenAPI hashes, result hashes and scope.
It contains no credential or client/user identifiers, vessel names/MMSIs, raw
provider rows or private dataset IDs.

| Mode | Selected rows | Full retained provider rows |
| --- | ---: | ---: |
| Latest small-area combined reports | 66 | 66 |
| One explicit vessel-name search | 1 | 1 |
| One vessel's last 24 hours | 100 | 1,240 |
| One vessel's bounded recent track | 25 | 25 |
| Small-area presence over a bounded interval | 32 | 32 |
| Open-coverage reference | 1 | 1 |

The checks used six data requests and six token requests, with no retries,
host substitution or new protocol changes. The 24-hour page was selected
locally; the complete provider response remained in its raw snapshot. This
validates one observed session and these selections, not continuous service,
the full regional fleet, an older-than-retention archive or certified historical
publication. In particular, the oldest 14-day boundary was not exercised.

The 16 focused adapter tests also pass, covering authentication privacy,
range/geometry bounds, schema, clocks, missing values and draught censoring.
Those fixture checks complement the live observations; they do not extend
their geographic, temporal or economic coverage.
