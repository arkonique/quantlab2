# Public ArcGIS data

`public_arcgis` retrieves records and geometry from anonymous public ArcGIS FeatureServer and MapServer layers. It complements `municipal_open_data` (CKAN/Socrata); neither replaces the other. No API key, token, ArcGIS account or local software is needed.

The adapter supports public services across subjects and publishers. A public endpoint is not a license grant. Check the selected publisher's terms before storing, displaying or redistributing its data. The ArcGIS item owner is retained as supplied, without asserting that an account has been independently authenticated as a government agency.

## Find a service, inspect it, retrieve rows

All modes use `source_id="public_arcgis"` with these parameters:

| Mode | Required inputs | Returned data |
| --- | --- | --- |
| `portal_search` | Literal `query` phrase; default `infrastructure` | Public ArcGIS Online item records, owner, title, service URL, metadata, portal dates and continuation |
| `service` | `service_url` ending in `/FeatureServer` or `/MapServer` | Actual layer/table inventory and publisher service metadata |
| `layer` | `service_url` plus `layer_id`, or a URL ending in the numeric layer ID | Field names/types/domains/aliases, extent/CRS, geometry type, limits, query capabilities and date reference |
| `query` | Exact layer selected as above | Actual features, original attributes, object IDs, geometry and retained source/query metadata |

Portal search accepts `owner`, `item_type` (`Feature Service` or `Map Service`), geographic `bbox`, `limit` 1–100, 1-based `start`, and `sort` / `sort_direction`. Search text is a literal phrase. The adapter adds public-access/type constraints. Returned service URLs are **not automatically followed**; a portal result can be stale or access-restricted when opened later.

Example actual feature query:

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

This is the public EPA_GEO portal item's wastewater service. Attributes such as facility name, registry ID, state, city and industry codes are retained as supplied. A facility record is not automatically mapped to a listed issuer.

The Canadian sample uses [Open Database of Infrastructure](https://services.arcgis.com/wjcPoefzjpzCgffS/arcgis/rest/services/Open_Database_of_Infrastructure/FeatureServer), layer 11 (Electric Grid). It returns actual point/multipoint asset records with province, ownership, name, wattage, voltage and fuel-source fields. Provider strings such as `..`, missing values and ambiguous unit strings remain unchanged; the adapter does not invent numeric conversions.

## Query controls

| Parameter | Meaning |
| --- | --- |
| `fields` | `['*']` or 1–100 exact schema field names; object-ID field is included when available |
| `filters` | Up to 20 predicates: `{field,op,value}`; `op` is `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, `not_in`, `is_null` or `not_null` |
| `order_by` | Up to five `{field,direction:'asc'|'desc'}` entries, only where advertised; object ID is appended as a tie-breaker |
| `bbox` | `[xmin,ymin,xmax,ymax]`; antimeridian requests must be split |
| `bbox_crs` | Input WKID, default 4326; requires a bbox |
| `out_crs` | Output WKID, default 4326; reprojection is requested from the provider |
| `object_ids` | Explicit, unique signed 64-bit integer IDs or exact integer strings; at most the effective row limit |
| `limit` | 1–1000; reduced to the publisher's `maxRecordCount` if smaller |
| `offset` | Zero-based result offset, only with advertised pagination and without an explicit ID subset |
| `include_count` | Boolean, default false; adds a matching count request when needed |
| `return_geometry` | Boolean, default true |
| `geometry_format` | `auto` (default), `geojson`, or `esri` |

Filters and sort fields must be exact metadata-known identifiers. Text values are quoted as literals; strings cannot introduce SQL expressions. Raw `where`, tokens, arbitrary headers and arbitrary REST operations are rejected. Membership lists are limited to 100 values.

Date filters support `esriFieldTypeDate` with timezone-aware, whole-second ISO timestamps when the layer uses UTC/default UTC, and `DateOnly` calendar values. Local/unknown time zones and TimeOnly/TimestampOffset filter subtypes are rejected rather than guessed. Original date attributes and the full date-reference metadata remain available even when a structured filter subtype is unsupported.

## Geometry and clocks

When the layer advertises GeoJSON and output CRS is 4326, output follows the provider's RFC7946 GeoJSON contract, including polygon ring/hole handling. Point rows also expose longitude/latitude. With projected CRS or no GeoJSON support, the adapter retains `geometry_esri` and the **returned** spatial reference. It does not relabel projected x/y values as longitude/latitude or invent a local transform. Raw layer/query metadata is retained with the dataset.

Original attributes are kept under `attributes` and ordinary field names are also exposed directly for analysis. Reserved normalized names (such as `available_at`, `geometry` or `source_id`) cannot overwrite source identity or clocks; their original values remain in `attributes`. Object IDs have an exact string `provider_object_id` accessor. Publisher refreshes can replace these IDs, so they are not asserted to be permanent identifiers.

`retrieved_at` and `known_from` are local acquisition clocks. `event_time` and `available_at` remain unknown. Portal creation/modification dates, layer editing metadata and dates inside attributes do not automatically establish an observation's historical availability. Current layers do not acquire point-in-time history simply because they are public.

## Bounds and completeness

Each transport response is limited to 8 MiB; combined retained layer/data responses are capped at 24 MiB. Requests have fixed timeouts, no automatic redirects, no proxy forwarding and no token refresh. Custom service URLs must use public HTTPS on port 443 with no credentials, query, fragment or path traversal. DNS and the actual connection both reject nonpublic addresses.

For layers without pagination, the adapter obtains an object-ID inventory, retains it, sorts IDs and queries an explicit bounded subset. Inventories over 100,000 IDs are rejected; narrow the bbox/filters or supply a subset. Positive offsets are rejected for such layers. No offsets are silently ignored.

Provenance records requested/effective limits, offset, total count when requested/known, pagination support, provider `exceededTransferLimit` and `next_offset`. `has_more=null` means continuation is unverified, for example a full GeoJSON page without a count or transfer flag. It is not a completeness claim. A true transfer flag advances by the requested page size even when spatial-index filtering returns fewer rows or zero rows. Separate count/page calls read a mutable service and are not one atomic snapshot. Users must explicitly request further pages/subsets; there is no unbounded automatic download.

Valid zero-feature responses retain zero rows with validated-empty provenance. HTTP errors, ArcGIS HTTP-200 error objects, inaccessible/token-required layers and malformed schemas raise errors; they do not produce placeholder rows.

## Verification

Public validation: [ArcGIS validation evidence](evidence/arcgis-validation.json). It contains bounded query scopes, counts, hashes and capture-time implementation identities; provider rows and local state paths are excluded.

`tests/test_arcgis_data.py` covers literal filters, metadata field validation, credential/URL/DNS guards, row bounds, pagination and non-paginated ID subsets, 64-bit IDs, date time zones, empty/error distinctions, original attribute clocks and projected geometry.

Actual anonymous evidence is in `build/arcgis-live/index.json`: public search; Canada service/schema/grid records; EPA NY facility records and a distinct next page; native projected geometry; a valid zero-feature filter. `mapserver-proof.json` adds a real bbox-filtered Esri Census MapServer polygon query. `service-proof.json` verifies no-key setup, live fetch, immutable storage and raw retrieval for positive and zero-row datasets with the final adapter. Exact query bounds, counts and hashes are retained there. Live availability and records can change. No private service or paid entitlement was tested.

## Primary references

- [Esri portal search](https://developers.arcgis.com/rest/users-groups-and-items/search/).
- [Feature layer metadata](https://developers.arcgis.com/rest/services-reference/enterprise/layer-feature-service/).
- [Feature layer query parameters, dates and transfer limits](https://developers.arcgis.com/rest/services-reference/enterprise/query-feature-service-layer/).
- [Map service layer queries](https://developers.arcgis.com/rest/services-reference/enterprise/query-map-service-layer/).
- [Public EPA wastewater service](https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/FRS_Wastewater/FeatureServer).
- [Canada infrastructure service](https://services.arcgis.com/wjcPoefzjpzCgffS/arcgis/rest/services/Open_Database_of_Infrastructure/FeatureServer).
