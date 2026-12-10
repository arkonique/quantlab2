# BarentsWatch regional open AIS

The `barentswatch_ais` adapter connects to the Norwegian Coastal Administration's [open AIS service](https://developer.barentswatch.no/docs/AIS/live-ais-api/), covering the Norwegian EEZ and the protection zones around Svalbard and Jan Mayen. The upstream open feed excludes fishing vessels shorter than 15 m and leisure or sailing vessels shorter than 45 m, and retains history for only the last 14 days. Treat this connector as a regional maritime dataset rather than worldwide AIS or a cargo-manifest service.

## Registration and authentication

Register an account on [My Page](https://www.barentswatch.no/minside/) and create an **AIS-client** following the [official registration instructions](https://developer.barentswatch.no/docs/appreg/). Do not substitute the general API-client, which uses a different OAuth scope.

Enter the full client ID (which may include both an email address and client name) and client secret into QuantLab2's masked credential fields. At fetch time, the adapter requests an OAuth `client_credentials` token with scope `ais` from the fixed official identity endpoint, holds the bearer token strictly in memory for the request, and excludes it from saved snapshots, request metadata, and error output. Neither browser automation nor manual bearer-token pasting is required.

## Modes and query bounds

| Mode | Inputs | Returned data |
| --- | --- | --- |
| `latest` | Small `bbox=[W, S, E, N]` **or** `mmsis` list of 1–100 distinct identifiers; optional `since` within 24 h | Latest combined position and static reports within the provider's 24-hour window |
| `search` | Explicit `query` string (1–100 characters) | Vessel-name search returning at most 30 matches |
| `track_24h` | `mmsi` | Available position reports over the past 24 hours |
| `tracks` | `mmsi`, timezone-qualified `start` and `end`; optional `filter_satellite_positions` (boolean, default `true`) | Position reports across the requested recent window |
| `area_mmsis` | Small `bbox`, timezone-qualified `start` and `end` | MMSIs observed in the bounding box during the interval, without fabricating arrival or departure times |
| `open_area` | None | Official open-data coverage MultiPolygon reference |

Example requests:

```json
{"mode":"latest","bbox":[5.2,60.3,5.4,60.5],"limit":100}
{"mode":"latest","mmsis":["257111020"],"limit":100}
{"mode":"search","query":"<vessel name>","limit":30}
{"mode":"track_24h","mmsi":"257111020","limit":1000}
```

Historical `tracks` require an ordered time range inside the provider's rolling 14-day retention window. Area-presence queries (`area_mmsis`) are further constrained to 7 days and 500 km², while `latest` bounding boxes cap at 2,500 km². Every bounding box is limited to 5 degrees per side with no antimeridian crossing; the client builds a closed GeoJSON rectangle and enforces a conservative width-by-height area bound while rejecting arbitrary URLs, external geometry payloads, and custom host paths.

## Endpoints, response caps, and local selection

The adapter targets the **current OpenAPI server prefixes**, which some older prose and curl snippets omit:

- `https://live.ais.barentswatch.no/live` for latest combined reports (`POST /v1/latest/combined` with `modelType=Full` and `modelFormat=Json`) and coverage geometry. No unbounded stream, SSE feed, or WebSocket is opened.
- `https://historic.ais.barentswatch.no/open` for historical tracks and area presence (`/v1/historic/...`) as well as vessel search (`/v2/historic/search`).

Every response is capped at 8 MiB and 100,000 rows. `limit` (`1–10,000`, default `1,000`) and `offset` (`0–100,000`) slice locally from a single retained response rather than invoking undocumented server pagination. Because the complete raw JSON stays in the saved snapshot, frozen analyses should read from that stored dataset instead of issuing follow-up offset queries against live data that may have shifted. If a response breaches size limits, narrow the bounding box, MMSI list, or time window. A schema-valid empty provider list stays clearly distinct from transport errors and from out-of-range local offsets.

## Normalized fields and domain caveats

Normalized rows preserve original provider fields while keeping key semantics explicit:

- **Clocks:** Position `msgtime`, static/voyage `msgtimeStatic` (which can predate the position report), search `timeStamp`, and local retrieval time remain separate. Unknown, unqualified, or default static timestamps stay null. Because none of these timestamps are certified historical publication instants, `available_at` remains null and `known_from` records local retrieval.
- **Vessel identity:** MMSI values and checksum-valid IMO numbers are tracked separately. Zero, unavailable, or invalid IMO numbers never produce automatic ownership or issuer mappings, while the raw self-reported identifier remains intact for audit.
- **Coordinates:** AIS missing-coordinate sentinels (`91°` latitude and `181°` longitude) normalize to null rather than fabricating zero coordinates.
- **Draught:** Per the API specification, raw draught arrives in tenths of metres (for example, raw `14` normalizes to `1.4 m`). Raw `255` indicates right-censoring at `25.5 m` or deeper, so the exact draught field stays null and a `25.5 m` lower-bound field is populated. Raw `0` remains unknown.
- **Speed over ground:** Retained as reported and unconverted. Because the current OpenAPI schema declares a numeric field without documenting its output unit scale, QuantLab2 does not label it knots or infer cargo loads or port dwell times from it. Course, heading, navigation status, vessel dimensions, ETA, and destination stay as raw provider fields.

AIS reception and crew-entered static fields are frequently incomplete, stale, or erroneous, and vessel presence alone never establishes cargo volume, beneficial ownership, or issuer exposure. Apply explicit entity mappings and quality checks before joining AIS records to market prices or company hypotheses. Retain Kystverket/BarentsWatch attribution and comply with the [API terms](https://www.barentswatch.no/om/api-vilkar) and the provider's NLOD license.

## Observed live validation

All six authenticated modes completed end-to-end ingestion through Service and Store using a registered AIS-client. The [sanitized validation receipt](evidence/barentswatch-validation.json) records the observation timestamp, adapter and OpenAPI hashes, result hashes, and query bounds without exposing credentials, client/user IDs, vessel names, MMSIs, raw provider rows, or private dataset IDs.

| Mode | Selected rows | Full retained provider rows |
| --- | ---: | ---: |
| Latest small-area combined reports | 66 | 66 |
| Explicit vessel-name search | 1 | 1 |
| Single vessel's last 24 hours | 100 | 1,240 |
| Single vessel's bounded recent track | 25 | 25 |
| Small-area presence over a bounded interval | 32 | 32 |
| Open-coverage reference | 1 | 1 |

The session issued six data requests and six token requests with no retries, host substitution, or protocol workarounds. For the 24-hour track check, 100 rows were selected locally while all 1,240 rows remained stored in the raw snapshot. These results validate that single session and those bounded selections—not continuous service uptime, full regional fleet coverage, archives older than 14 days, or certified publication clocks; notably, the oldest 14-day boundary was not exercised.

Sixteen focused deterministic unit tests complement the live session, covering credential privacy, spatial and temporal bounds, schema validation, clock separation, missing sentinels, and draught censoring without extending the live run's geographic, temporal, or economic scope.
