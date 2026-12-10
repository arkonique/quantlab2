# Public ArcGIS data

The `public_arcgis` adapter queries records and geometry from anonymous public ArcGIS FeatureServer and MapServer layers. It complements `municipal_open_data` (CKAN/Socrata) rather than replacing it, and requires no API key, token, ArcGIS account, or local GIS software.

Although the adapter works across public services from many publishers, an anonymous endpoint is not a license grant. Review the selected publisher's terms before storing, displaying, or redistributing any dataset. QuantLab2 preserves the ArcGIS item owner string as reported without claiming independent verification that the account represents a government agency.

## Discovery, schema inspection, and querying

All modes run under `source_id="public_arcgis"`:

| Mode | Required inputs | Returned data |
| --- | --- | --- |
| `portal_search` | Literal `query` phrase (default `infrastructure`) | Public ArcGIS Online item records, owner, title, service URL, metadata, portal dates, and continuation metadata |
| `service` | `service_url` ending in `/FeatureServer` or `/MapServer` | Layer and table inventory plus publisher service metadata |
| `layer` | `service_url` with `layer_id`, or a URL ending in the numeric layer ID | Field names, types, domains, and aliases; extent and CRS; geometry type, transfer limits, query capabilities, and date reference |
| `query` | Exact layer selected via `service_url` + `layer_id` or a layer URL | Matching features, original attributes, object IDs, geometry, and retained source/query metadata |

`portal_search` also accepts `owner`, `item_type` (`Feature Service` or `Map Service`), geographic `bbox`, `limit` (`1–100`), 1-based `start`, and `sort` / `sort_direction`. Search input is treated as a literal phrase while the adapter appends public-access and item-type constraints. Returned service URLs are never followed automatically, because portal listings can go stale or become access-restricted after indexing.

Example feature query against the public `EPA_GEO` wastewater service:

```json
{
  "mode": "query",
  "service_url": "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/FRS_Wastewater/FeatureServer",
  "layer_id": 0,
  "fields": ["REGISTRY_ID", "CWP_NAME", "CWP_STATE", "CWP_CITY", "NAICS_CODES"],
  "filters": [{"field": "CWP_STATE", "op": "eq", "value": "NY"}],
  "include_count": true,
  "limit": 5
}
```

Facility attributes such as name, registry ID, state, city, and NAICS codes are stored as supplied; facility records are never automatically mapped to listed issuers.

Similarly, the Canadian infrastructure example queries layer 11 (Electric Grid) of the [Open Database of Infrastructure](https://services.arcgis.com/wjcPoefzjpzCgffS/arcgis/rest/services/Open_Database_of_Infrastructure/FeatureServer), returning point and multipoint asset records with province, ownership, name, wattage, voltage, and fuel-source fields. Placeholder strings such as `..`, missing values, and ambiguous unit labels stay untouched rather than receiving fabricated numeric conversions.

## Query controls

| Parameter | Behavior |
| --- | --- |
| `fields` | `["*"]` or 1–100 exact schema field names; the object-ID field is added automatically when available |
| `filters` | Up to 20 structured predicates `{field, op, value}` with `op` in `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, `not_in`, `is_null`, or `not_null` |
| `order_by` | Up to five `{field, direction: "asc"\|"desc"}` entries on layers advertising sorting; object ID is appended as a deterministic tie-breaker |
| `bbox` | `[xmin, ymin, xmax, ymax]`; requests crossing the antimeridian must be split into separate boxes |
| `bbox_crs` | Input WKID (default `4326`); valid only when `bbox` is supplied |
| `out_crs` | Output WKID (default `4326`); server-side reprojection is requested from the publisher |
| `object_ids` | Explicit unique signed 64-bit integer IDs or exact integer strings, up to the effective row limit |
| `limit` | `1–1000`, automatically capped at the publisher's `maxRecordCount` when lower |
| `offset` | Zero-based offset, permitted only when the layer advertises pagination and `object_ids` is not set |
| `include_count` | Boolean (default `false`); issues a matching count query when needed |
| `return_geometry` | Boolean (default `true`) |
| `geometry_format` | `auto` (default), `geojson`, or `esri` |

Every filter and sort field must match an exact identifier declared in layer metadata. String literals are quoted safely so values cannot inject SQL expressions, membership lists (`in` / `not_in`) are capped at 100 entries, and raw `where` clauses, auth tokens, custom headers, and arbitrary REST operations are rejected.

Structured date filters support `esriFieldTypeDate` with timezone-aware whole-second ISO timestamps (when the layer declares UTC or defaults to UTC) as well as `DateOnly` calendar strings. Layers using local or unknown time zones—and `TimeOnly` or `TimestampOffset` filter subtypes—are rejected rather than guessed, though raw date attributes and full date-reference metadata remain available on fetched records.

## Geometry, attributes, and clocks

When a layer advertises GeoJSON output and `out_crs` is `4326`, features follow the provider's RFC 7946 GeoJSON geometry (including polygon ring and hole orientation), and point features also expose convenience longitude and latitude fields. When `out_crs` is projected or GeoJSON is unavailable, QuantLab2 retains `geometry_esri` alongside the **returned** spatial reference instead of mislabeling projected x/y coordinates as longitude/latitude or applying a local reprojection guess. Raw layer and query metadata stay bundled with the dataset.

Original provider attributes are preserved intact under `attributes`, while ordinary non-colliding field names are also hoisted to the top level for downstream inspection and Research table operations. Reserved normalized fields (`available_at`, `geometry`, `source_id`, and related clocks/identifiers) cannot be overwritten by source columns; any colliding source value remains inside `attributes`. Object IDs are exposed as exact strings via `provider_object_id`, though publisher refreshes can reassign object IDs, so they should not be treated as permanent primary keys.

`retrieved_at` and `known_from` reflect local acquisition time, while `event_time` and `available_at` remain unknown (`null`). Portal creation/modification timestamps, layer edit metadata, and date columns inside attributes do not automatically prove when a record became publicly available; public ArcGIS layers represent current state unless a publisher explicitly maintains versioned history.

## Bounds, pagination, and error handling

Transport responses are capped at 8 MiB each, with combined retained layer and feature payloads capped at 24 MiB. Requests enforce fixed timeouts with no automatic redirects, no proxy forwarding, and no token refresh. Custom service URLs must use public HTTPS on port 443 without embedded credentials, query strings, fragments, or path traversal, and both DNS resolution and the outbound socket reject nonpublic IP addresses.

When a layer does not advertise native pagination, the adapter fetches and retains the object-ID inventory, sorts the IDs, and requests an explicit bounded subset. Inventories larger than 100,000 IDs are rejected—narrow `bbox` or `filters`, or pass explicit `object_ids`. Positive `offset` values are rejected on non-paginated layers rather than silently ignored.

Provenance records requested and effective limits, offset, total count (when requested or returned), pagination support, the provider's `exceededTransferLimit` flag, and `next_offset`. A `has_more=null` status indicates unverified continuation—for instance, a full GeoJSON page without a count or transfer-limit flag—and is never a claim of completeness. When `exceededTransferLimit` is true, `next_offset` advances by the requested page size even if spatial-index filtering yields fewer or zero rows. Because separate count and feature calls read a live mutable service, they do not form a single atomic snapshot, and subsequent pages or subsets always require explicit requests rather than unbounded automatic harvesting.

Valid zero-feature queries save zero rows with validated-empty provenance. HTTP failures, ArcGIS HTTP-200 error objects, token-gated layers, and malformed responses raise explicit errors without emitting placeholder rows.

## Validation

Public validation metadata is recorded in [ArcGIS validation evidence](evidence/arcgis-validation.json), capturing bounded query scopes, counts, content hashes, and implementation hashes while excluding provider rows and local paths.

Deterministic tests in `tests/test_arcgis_data.py` cover literal filter escaping, schema-field validation, URL/credential/DNS guards, size and row caps, paginated vs non-paginated ID-subset queries, 64-bit object IDs, date time-zone enforcement, empty-vs-error separation, reserved-field protection, and projected geometry handling.

Local live capture receipts under `build/arcgis-live/index.json` document anonymous portal search, Canadian service/schema/Electric Grid queries, EPA New York facility records plus a distinct second page, native projected geometry, and a validated zero-feature filter. `mapserver-proof.json` adds a bbox-filtered Esri Census MapServer polygon query, and `service-proof.json` verifies keyless setup, live fetch, immutable storage, and raw retrieval for both positive and empty results. Live services and record counts change over time, and no private or paid ArcGIS entitlement was tested.

## Primary references

- [Esri portal search](https://developers.arcgis.com/rest/users-groups-and-items/search/)
- [Feature layer metadata](https://developers.arcgis.com/rest/services-reference/enterprise/layer-feature-service/)
- [Feature layer query parameters, dates, and transfer limits](https://developers.arcgis.com/rest/services-reference/enterprise/query-feature-service-layer/)
- [Map service layer queries](https://developers.arcgis.com/rest/services-reference/enterprise/query-map-service-layer/)
- [Public EPA wastewater service](https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/FRS_Wastewater/FeatureServer)
- [Canada infrastructure service](https://services.arcgis.com/wjcPoefzjpzCgffS/arcgis/rest/services/Open_Database_of_Infrastructure/FeatureServer)
