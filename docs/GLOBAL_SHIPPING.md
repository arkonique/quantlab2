# Global shipping data

The existing IMF PortWatch and Global Fishing Watch connections support global geographic selection, port/chokepoint discovery and retained activity series. They complement the regional BarentsWatch AIS connector and retained NOAA AIS files. They do not supply a complete real-time worldwide AIS fleet or cargo manifests.

## Worldwide ports and chokepoints

`imf_portwatch` is keyless. Its four new modes query fixed official IMF ArcGIS services:

| Mode | Data | Controls |
| --- | --- | --- |
| `ports` | Current worldwide port reference metadata and WGS84 Point geometry | Optional `port_ids`, `iso3`, `bbox`; `limit`, `offset`, `include_count` |
| `chokepoints` | Current worldwide maritime chokepoint reference metadata and WGS84 Point geometry | Optional `chokepoint_ids`, `bbox`; paging/count controls |
| `port_activity` | Daily calls and estimated import/export volumes, including cargo/container/dry-bulk/general-cargo/RoRo/tanker categories | Required `port_ids`, `start`, `end`; optional `metrics`, paging/count controls |
| `chokepoint_activity` | Daily transit counts and estimated trade volume by vessel category | Required `chokepoint_ids`, `start`, `end`; optional `metrics`, paging/count controls |

Reference queries accept up to 1000 rows/page; use the receipt's `provenance.pagination.next_offset` to request another page. A separate `include_count:true` query provides a current matching count, not an atomic inventory snapshot. Provider `ObjectId` is a page identity, while `portid` identifies the port/chokepoint. The current port/site registry includes both `port*` and `fso*` identifier namespaces. A newly downloaded current registry does not establish a historical security/site master.

Activity queries accept 1–20 explicit IDs and up to 366 inclusive UTC days. Discover actual IDs from the reference modes, then request their series. For example:

```json
{"mode":"ports","iso3":"CAN","limit":100,"offset":0}
```

```json
{"mode":"port_activity","port_ids":["port1350"],"start":"2026-11-01","end":"2026-11-02","metrics":["portcalls_cargo","import","export"],"limit":100}
```

`portcalls*` and `n_*` represent daily reported calls/transits. Imports/exports and chokepoint `capacity*` fields estimate trade volume in metric tonnes. Despite their field names, the publisher defines `capacity*` as inferred payload/utilization estimates, not unadjusted vessel deadweight or verified shipment loads. See each row's `metric_units`. Nulls remain null, missing dates are not filled, and provider zeros remain zero. Daily `event_time` is a date label with `event_time_precision:"date"`, not an invented 23:59:59 or publication time. Current reference annual averages are not current daily counts. Raw responses retain the exact wire JSON text inside `raw.response_json` (and optional `raw.count_json`). [Publisher's field definitions](https://www.arcgis.com/sharing/rest/content/items/3da2b9ca97684916b75c4013f95d18ab?f=pjson).

Source services: [port reference](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/PortWatch_ports_database/FeatureServer/0), [chokepoint reference](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/PortWatch_chokepoints_database/FeatureServer/0), [daily ports](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0), [daily chokepoints](https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Chokepoints_Data/FeatureServer/0). Methodology and rights: [IMF PortWatch](https://portwatch.imf.org/pages/data-and-methodology), [IMF terms](https://www.imf.org/en/About/copyright-and-terms). Attribute the UN Global Platform and IMF PortWatch.

## Global Fishing Watch

Save the existing personal API token in Setup. The new modes use explicitly pinned `v5.0` datasets; the older no-mode `query` identity search remains unchanged. The public API is licensed for noncommercial use under CC BY-NC 4.0. A token and personal account do not establish permission for trading/profit-directed use. Source eligibility and permitted use remain subject to the existing connection confirmation and provider terms. [GFW licence and quota](https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits), [version policy](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/key-concepts).

### Activity grids

```json
{"mode":"activity","dataset":"presence","bbox":[103.7,1.1,104.0,1.4],"start":"2026-11-01","end":"2026-11-02","limit":1000,"offset":0}
```

`dataset` is `presence` or `fishing`. Presence reports vessel-hours with one AIS position/hour/vessel; fishing reports apparent fishing hours. These are 0.1° daily grid cells grouped by flag. Cell coordinates are grid centers, not individual vessel positions. `vessel_count` is distinct within that cell/day/group; adding it across cells does not produce global unique vessels. Optional `flags` accepts up to 20 ISO3 values, not arbitrary provider query expressions. [Activity definitions](https://globalfishingwatch.org/our-apis/documentation/docs/v3/4wings), [report API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/4wings/report).

An explicit bbox is required: at most 25 square degrees and 10° per axis, without antimeridian wrapping. Use 1–31 end-exclusive days. `limit` 1–1000 and `offset` 0–100000 select local rows from one retained response (maximum 100000 rows/8 MiB); they do not reduce the provider query. Narrow bbox/date range if that response is too large. A later offset fetch can reflect revised provider data; it is not a frozen continuation token. The exact full response remains retained for the saved dataset.

### Inferred event pages

```json
{"mode":"events","event_type":"port_visit","bbox":[103.7,1.1,104.0,1.4],"start":"2026-11-01","end":"2026-11-02","limit":20,"offset":0}
```

Supported `event_type` values: `port_visit`, `loitering`, `encounter`, `gap`, `fishing`. Optional bbox, ISO3 `flags`, and documented uppercase `vessel_types` constrain the request. Omit bbox for worldwide bounded pages. Dates are end-exclusive, at most 31 days. `limit` 1–1000 and `offset` are provider pages; `provider_next_offset` is retained. [Event API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events/get-all-events).

GFW uses overlap filtering: an inferred visit may start years before the query and end after it, or have an unknown end. Its start is not an arrival newly observed during the selected day. Original event IDs, positions, confidence evidence and vessel metadata remain in `provider_record`. A fused GFW vessel ID is not a certified permanent MMSI/owner/company identifier. No stock/issuer is assigned automatically.

### Worldwide event statistics

```json
{"mode":"event_stats","event_type":"port_visit","start":"2026-11-01","end":"2026-11-02","limit":100}
```

Without bbox, this requests worldwide provider statistics; with bbox it requests a selected area. Up to 366 end-exclusive days are supported. Returned rows distinguish `event_interval_summary` from `event_daily_count`. Interval `num_events`/`num_vessels` and daily buckets are separate reported statistics: they need not sum or agree. They must not be labelled verified daily arrivals. Optional `limit`/`offset` are local selection over the retained summary and daily rows. [Statistics API](https://globalfishingwatch.org/our-apis/documentation/docs/v3/events/stats).

## Retention, clocks and validation

All modes retain raw provider responses, normalized records, source module hashes, exact request controls, retrieval clocks and dataset hashes. They preserve date precision and missing values. `available_at` remains unknown; `known_from` is actual retrieval. Current revised history cannot be backdated into a point-in-time strategy. Provider transport/schema failures remain failures; only schema-validated empty pages are admitted.

The dated [validation receipt](evidence/global-shipping-validation.json) records the exact actual modes, counts and hashes checked. Fixture tests cover malformed inputs, bounded paging, duplicate identities, date/geometry/units contracts, schema drift, secret handling and inference semantics. Bounded successful samples do not certify every port/date/event type, continuous uptime, complete worldwide vessel coverage, cargo quantities or commercial rights.
