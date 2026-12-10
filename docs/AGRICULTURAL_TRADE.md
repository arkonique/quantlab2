# Agricultural production, export sales, and trade

The `usda_fas` adapter connects directly to the official [USDA FAS Open Data API](https://apps.fas.usda.gov/opendatawebv2/). Configure a free [api.data.gov key](https://api.data.gov/signup/) in the connection wizard before fetching; QuantLab2 sends the key exclusively in the `X-Api-Key` HTTP header and never writes it to retained URLs, request parameters, or datasets.

## Modes and parameters

| Mode | Required and optional parameters | Retained data |
| --- | --- | --- |
| `psd` | Seven-digit `commodity_code`, `year`, `scope=country\|all_countries\|world`; add `country_code` when `scope=country` | Production, supply, and distribution attributes, forecast and current values, marketing year, provider calendar/month, unit IDs, and attribute IDs |
| `esr` | Integer `commodity_code`, `year`, `scope=country\|all_countries`; add integer `country_code` when `scope=country` | Weekly exports, accumulated exports, outstanding sales, new/net sales and commitments, next-year commitments, week-ending label, and unit ID |
| `gats` | `dataset=census\|customs_district\|un_trade`, `direction=imports\|exports\|reexports`, two-character `country_code`, `year`; include `month` except for annual `un_trade` | Monthly US HS10 trade, customs-district trade, or annual reporter HS6 UN Trade, preserving original values, quantities, and unit codes |
| `lookup` | `system=psd\|esr\|gats` and a system-supported `resource` | System-specific code dictionaries |
| `releases` | `system`; PSD requires `commodity_code`; GATS requires `dataset=census\|un_trade` and `direction=imports\|exports` | Provider's latest release metadata |

Every system exposes `regions`, `countries`, `commodities`, and `units` as `lookup` resources. PSD adds `attributes`, while GATS adds `hs6_commodities` and `customs_districts`. Because country and commodity codes are not interchangeable across PSD, ESR, and GATS, always join against the dictionary belonging to the same system. Leading zeros in PSD and HS codes are preserved as text.

Example request payloads:

```json
{"mode":"psd","scope":"world","commodity_code":"0440000","year":2024,"limit":100}
{"mode":"esr","commodity_code":104,"country_code":1220,"year":2024,"limit":100}
{"mode":"gats","dataset":"census","direction":"exports","country_code":"CA","year":2024,"month":1,"limit":1000}
{"mode":"lookup","system":"psd","resource":"units"}
```

## Bounds and local selection

`limit` accepts `1–10,000` (default `1,000`) and `offset` accepts `0–100,000`. Both parameters slice locally from a single retained provider response rather than performing server-side pagination. Each response is capped at 8 MiB and 100,000 provider rows; if a response exceeds either bound, the fetch fails explicitly rather than truncating silently.

Provenance records the full provider row count alongside any next local offset. Because re-running a query later can return a revised upstream dataset, frozen analyses should always read from the already saved dataset instead of issuing fresh offset requests.

All original JSON fields stay intact in raw storage, while selected normalized records add source identity, retrieval/`known_from` timestamps, and the original row index. A schema-valid empty list from the provider stays distinguishable from a transport or schema error, and a local `offset` past the end of a nonempty response is never recorded as an empty provider result.

## Clocks, units, and modeling scope

- **Publication clocks:** `available_at` remains unknown (`null`). ESR week-ending dates are calendar labels rather than UTC release instants, and GATS monthly or annual periods are stored without fabricating a publication timestamp. PSD marketing-year boundaries vary by country and commodity, and its calendar/month fields can reflect the latest forecast update rather than the target harvest period. Because the `releases` endpoints describe only the latest release or revision metadata—not historical vintages per observation—establishing point-in-time availability requires archiving successive snapshots from your own collection timestamp onward.
- **Units and conversions:** Values and quantities keep their original provider units and IDs. QuantLab2 does not automatically convert figures to metric tonnes, scale currencies, infer prices, or harmonize units across commodities. Join the matching lookup dictionaries and filter to the intended attribute before passing the resulting `Table` into a downstream Research workflow.
- **Granularity:** Census and UN Trade figures are statistical aggregates, not vessel-level cargo manifests.

## Validation

The adapter targets the portal's [published Swagger routes](https://apps.fas.usda.gov/opendatawebv2/assets/swagger/swagger.json). Bounded live checks in December 2026 confirmed PSD world corn, ESR Canada white wheat, GATS January 2024 Canada exports and customs districts, Iceland 2010 annual UN Trade, and all 15 system-specific lookup dictionaries. The production, export-sales, and Census samples also passed end-to-end through the application into retained raw and normalized datasets; see the [sanitized validation evidence](evidence/agricultural-trade-validation.json). Those checks verify connectivity and normalization for the sampled requests only and do not establish complete commodity, country, or historical coverage.
