# Agricultural production, export sales and trade

`usda_fas` connects directly to the official [USDA FAS Open Data API](https://apps.fas.usda.gov/opendatawebv2/). Configure a free [api.data.gov key](https://api.data.gov/signup/) in the connection wizard. The key travels in `X-Api-Key`, never the retained URL, parameters or dataset.

| Mode | Selection | Retained data |
|---|---|---|
| `psd` | Seven-digit `commodity_code`, `year`, `scope=country\|all_countries\|world`; `country_code` for country scope | Production/supply/distribution attributes, forecast/current values, marketing year, provider calendar/month, unit and attribute IDs |
| `esr` | Integer `commodity_code`, `year`, `scope=country\|all_countries`; integer `country_code` for country scope | Weekly exports, accumulated exports, outstanding sales, new/net sales and commitments, next-year commitments, week-ending label and unit ID |
| `gats` | `dataset=census\|customs_district\|un_trade`, `direction=imports\|exports\|reexports`, two-character `country_code`, `year`; `month` except annual `un_trade` | Monthly US HS10 trade, customs-district trade, or annual reporter HS6 UN Trade, including original values, quantities and unit codes |
| `lookup` | `system=psd\|esr\|gats`, `resource` below | System-specific code dictionaries |
| `releases` | `system`; PSD `commodity_code`; GATS `dataset=census\|un_trade` and `direction=imports\|exports` | Provider's latest release metadata |

Lookup resources are `regions`, `countries`, `commodities`, `units` for all systems; PSD also has `attributes`; GATS has `hs6_commodities` and `customs_districts`. Use each system's own country and commodity dictionaries: their codes are not interchangeable. Leading zeros in PSD/HS codes are preserved.

Examples:

```json
{"mode":"psd","scope":"world","commodity_code":"0440000","year":2024,"limit":100}
{"mode":"esr","commodity_code":104,"country_code":1220,"year":2024,"limit":100}
{"mode":"gats","dataset":"census","direction":"exports","country_code":"CA","year":2024,"month":1,"limit":1000}
{"mode":"lookup","system":"psd","resource":"units"}
```

`limit` is 1–10,000 (default 1,000), `offset` is 0–100,000. These are local selections from one retained provider response, **not server pagination**. The response transport is bounded to 8 MiB and at most 100,000 provider rows. Provenance reports the complete response's row count and any next local offset. An oversized response fails rather than truncating silently. Retrying a local selection later queries a potentially revised provider response; use the saved dataset for a frozen analysis.

All original JSON fields are retained in raw data. Selected records also carry source ID, retrieval/known-from timestamps and their original row index. Schema-valid empty provider lists remain distinguishable from errors. A local offset beyond nonempty data does not certify an empty provider result.

`available_at` remains unknown. ESR week-ending dates are calendar labels, not UTC release instants. PSD marketing-year boundaries vary by country and commodity; its calendar/month fields can describe the current forecast update rather than the target harvest period. GATS monthly/annual periods are retained without inventing a publication date. Release endpoints describe the latest release/revision metadata, not each observation's historical vintage. Save successive snapshots to establish what was available from your own collection time onward.

Values and quantities keep provider units and IDs; no automatic tonnes, dollars, currency scaling, prices or comparable cross-commodity unit conversion is asserted. Join the relevant dictionaries and select the appropriate attribute before a model uses the numbers. Census/UN Trade aggregates are not vessel-level cargo manifests.

The adapter follows the portal's [published Swagger routes](https://apps.fas.usda.gov/opendatawebv2/assets/swagger/swagger.json). December 2026 bounded live checks confirmed PSD world corn, ESR Canada white wheat, GATS January 2024 Canada exports/customs districts, Iceland2010 annual UN Trade and all15 system-specific dictionaries. The three production/sales/Census samples also passed through the application into retained raw and normalized datasets. See the [sanitized evidence](evidence/agricultural-trade-validation.json). These checks establish access and normalization for those queries, not complete commodity/country/history coverage.
