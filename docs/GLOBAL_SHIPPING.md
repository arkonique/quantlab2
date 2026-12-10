# Global shipping data

The `imf_portwatch` and Global Fishing Watch (`global_fishing_watch`) connectors provide worldwide port and chokepoint discovery, gridded maritime activity, and inferred vessel events. Together they complement the regional `barentswatch_ais` connector and retained NOAA AIS archives, though none of these sources supplies a complete real-time global AIS fleet or verified cargo manifests.

## Worldwide ports and chokepoints (`imf_portwatch`)

The keyless `imf_portwatch` adapter queries four fixed official IMF ArcGIS FeatureServer endpoints:

| Mode | Returned data | Parameters |
| --- | --- | --- |
| `ports` | Current global port reference metadata and WGS84 Point geometry | Optional `port_ids`, `iso3`, `bbox`; `limit`, `offset`, `include_count` |
| `chokepoints` | Current global maritime chokepoint reference metadata and WGS84 Point geometry | Optional `chokepoint_ids`, `bbox`; `limit`, `offset`, `include_count` |
| `port_activity` | Daily port calls and estimated import/export volumes across cargo, container, dry-bulk, general-cargo, RoRo, and tanker categories | Required `port_ids`, `start`, `end`; optional `metrics`, `limit`, `offset`, `include_count` |
| `chokepoint_activity` | Daily transit counts and estimated trade volume by vessel category | Required `chokepoint_ids`, `start`, `end`; optional `metrics`, `limit`, `offset`, `include_count` |

Reference lookups return up to 1,000 rows per page; advance pages using `provenance.pagination.next_offset` from the receipt. Setting `include_count: true` runs a separate matching count query rather than an atomic inventory snapshot. Keep identifier roles straight: provider `ObjectId` is a mutable page row ID, whereas `portid` identifies the port or chokepoint (spanning both `port*` and `fso*` namespaces). Downloading today's reference catalog does not reconstruct a historical site master.

Activity queries accept 1–20 explicit IDs and up to 366 inclusive UTC days. Discover valid identifiers via `ports` or `chokepoints`, then request their daily series:

```json
{"mode":"ports","iso3":"CAN","limit":100,"offset":0}
```

```json
{"mode":"port_activity","port_ids":["port1350"],"start":"2026-11-01","end":"2026-11-02","metrics":["portcalls_cargo","import","export"],"limit":100}
```

In activity records, `portcalls*` and `n_*` count daily reported calls or transits, while `import`, `export`, and chokepoint `capacity*` fields estimate trade volume in metric tonnes. Despite the field name, IMF defines `capacity*` as inferred payload/utilization estimates rather than unadjusted deadweight tonnage or verified cargo manifests; check `metric_units` on each row. Missing values remain null, missing dates are never gap-filled, and reported zeros stay zero. Daily `event_time` carries `event_time_precision: "date"` instead of an invented `23:59:59` timestamp or publication instant, and reference-table annual averages stay distinct from daily activity counts. Exact wire JSON is preserved inside `raw.response_json` (plus `raw.count_json` when counts are requested); see the [publisher's field definitions](https://www.arcgis.com/sharing/rest/content/items/3da2b9ca97684916b75c4013f95d18ab?f=pjson).

Official service endpoints and terms:

- Services: [port reference](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/PortWatch_ports_database/FeatureServer/0), [chokepoint reference](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/PortWatch_chokepoints_database/FeatureServer/0), [daily ports](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0), and [daily chokepoints](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Chokepoints_Data/FeatureServer/0).
- Documentation and licensing: [IMF PortWatch methodology](https://portwatch.imf.org/pages/data-and-methodology) and [IMF terms](https://www.imf.org/en/About/copyright-and-terms). Attribute the UN Global Platform and IMF PortWatch.

## Global Fishing Watch

Configure your personal Global Fishing Watch API token in Setup. The `activity`, `events`, and `event_stats` modes query explicitly pinned `v5.0` datasets, while the default no-mode `query` vessel-identity search remains available unchanged.

**Licensing constraint:** The public GFW API is licensed strictly for non-commercial use under **CC BY-NC 4.0**. Holding a personal account and token does not grant permission for trading or profit-directed commercial workflows; permitted use remains governed by your connection confirmation and the [GFW license and quota policy](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits) and [version policy](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/key-concepts).

### Gridded activity (`mode=activity`)

```json
{"mode":"activity","dataset":"presence","bbox":[103.7,1.1,104.0,1.4],"start":"2026-11-01","end":"2026-11-02","limit":1000,"offset":0}
```

Set `dataset` to `presence` (vessel-hours with at least one AIS position per hour per vessel) or `fishing` (apparent fishing hours). Results arrive as 0.1° daily grid cells grouped by flag state, where coordinates locate cell centers rather than individual ships. Because `vessel_count` is deduplicated only within a single cell, day, and flag group, summing `vessel_count` across cells does not yield global unique vessels. Optional `flags` accepts up to 20 ISO3 country codes rather than raw filter expressions. References: [4Wings activity definitions](https://globalfishingwatch.org/our-apis/documentation/docs/v3/4wings) and [report API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/4wings/report).

Queries require an explicit `bbox` no larger than 25 square degrees and 10° per axis (without crossing the antimeridian), plus 1–31 end-exclusive days. `limit` (`1–1000`) and `offset` (`0–100000`) slice locally from a single retained response capped at 100,000 rows and 8 MiB rather than reducing the upstream payload. If a response exceeds those bounds, narrow the bounding box or date span. Because subsequent offset requests re-query a mutable upstream service rather than using a frozen continuation token, use the saved raw dataset for reproducible analysis.

### Inferred events (`mode=events`)

```json
{"mode":"events","event_type":"port_visit","bbox":[103.7,1.1,104.0,1.4],"start":"2026-11-01","end":"2026-11-02","limit":20,"offset":0}
```

Supported `event_type` values are `port_visit`, `loitering`, `encounter`, `gap`, and `fishing`, filterable by optional `bbox` (omit for worldwide bounded pages), ISO3 `flags`, and documented uppercase `vessel_types`. Date intervals are end-exclusive up to 31 days. Here `limit` (`1–1000`) and `offset` map directly to server-side pagination, with `provider_next_offset` recorded in provenance; see the [Events API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events/get-all-events).

GFW filters events by time overlap: an inferred port visit or encounter can begin years before the requested window and end after it (or leave its end timestamp unknown), so an event's start time is not necessarily an arrival newly observed during the query day. Raw event IDs, positions, confidence metadata, and vessel attributes remain archived under `provider_record`. A fused GFW vessel ID is not a permanent MMSI, beneficial owner, or corporate identifier, and QuantLab2 never maps vessels to listed issuers automatically.

### Worldwide event statistics (`mode=event_stats`)

```json
{"mode":"event_stats","event_type":"port_visit","start":"2026-11-01","end":"2026-11-02","limit":100}
```

Omitting `bbox` requests worldwide statistics while supplying `bbox` scopes to that area, across up to 366 end-exclusive days. Output rows distinguish `event_interval_summary` from `event_daily_count`: interval totals (`num_events`, `num_vessels`) and daily counts are distinct upstream aggregates that need not sum to one another and must not be labeled verified daily arrivals. Optional `limit` and `offset` slice locally across retained summary and daily rows; see the [Statistics API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events/stats).

## Retention, clocks, and validation

All modes archive raw provider responses, normalized tables, adapter module hashes, exact request parameters, retrieval clocks, and dataset hashes while preserving date precision and missing values. Because `available_at` remains unknown (`null`) and `known_from` captures local retrieval time, current revised history cannot be backdated into point-in-time strategies. Transport and schema errors fail explicitly, while schema-validated empty pages are retained as empty results.

The dated [validation receipt](evidence/global-shipping-validation.json) documents exact live modes, counts, and hashes checked, complemented by deterministic fixture tests covering input validation, bounded paging, duplicate identities, date/geometry/unit contracts, schema drift, secret redaction, and event-overlap semantics. Bounded passing samples do not certify every port, date, or event class, nor do they imply continuous uptime, global AIS completeness, verified cargo tonnage, or commercial licensing rights.
