# UN Comtrade

The `un_comtrade` connector reads official merchandise and services trade data through the [Comtrade API](https://comtrade.un.org/en/api-docs). Its default `preview` mode works without credentials, while a free personal account unlocks `data` mode: register or sign in at [UN Comtrade](https://comtrade.un.org/) and generate a key under **My Comtrade → My API portal**. According to the [UN Comtrade subscription page](https://comtrade.un.org/en/subscriptions), free registered access provides 500 API calls per day at one call per second and up to 100,000 records per call, though free keys may require periodic renewal. Premium bulk and asynchronous services are neither required nor used.

## Request bounds and modes

To protect local memory and avoid accidental quota burn, the adapter caps each HTTP response at 8 MiB and limits row extraction to 10,000 rows in `data` mode and 500 rows in `preview` mode. Every query targets one reporter, one partner, one product code, and one annual or monthly period—QuantLab2 never runs implicit history loops or automatic server-side pagination. Responses that hit the requested row cap are explicitly flagged, and even a shorter response does not certify complete reporting coverage. If a query exceeds the 8 MiB transport cap, narrow the commodity, partner, or period selection.

```json
{"mode":"preview","reporter_code":124,"period":"2024","partner_code":0,"commodity_code":"TOTAL","flow":"M","limit":10}
{"mode":"data","reporter_code":124,"frequency":"M","period":"202401","commodity_code":"1001","flow":"X","limit":1000}
{"mode":"availability","reporter_code":124,"period":"2024"}
{"mode":"metadata","reporter_code":124,"period":"2024"}
{"mode":"reference","resource":"reporters","limit":500}
{"mode":"reference","resource":"units","limit":100}
```

Goods queries (`type=C`) default to `classification=HS`, with explicit HS editions `H0`–`H6`, SITC `S1`–`S4`, and BEC `BE` / `BE5` also available; services queries (`type=S`) use `EB`, `EB02`, `EB10`, or `EBS`. The `frequency` parameter (`A` or `M`) determines whether `period` uses `YYYY` or `YYYYMM` formatting. Reporter and partner codes are integers from Comtrade's reference dictionaries (partner `0` represents World), while commodity codes stay text so leading zeros are preserved. Trade flows require explicit documented codes such as `M` (imports), `X` (exports), `RX` (re-exports), or `RM` (re-imports).

Only `data` mode attaches `api_key` in the `Ocp-Apim-Subscription-Key` header; saved keys are never sent to public `preview`, `reference`, or `metadata` routes. The `metadata` and `availability` modes retain provider notes, valuation conventions, and dataset release timestamps. Reference lookups support local `offset` and `limit` slicing, whereas other modes do not silently paginate.

## Records, units and clocks

Normalized snapshots preserve all returned provider fields, including US-dollar trade values, quantity unit IDs, net and gross weights, estimated/reported/aggregate flags, classification editions, and bilateral reporter-partner identities. Provider zeros remain `0` and missing values remain `null`, and neither establishes a valid unit price. Because headline totals and detailed HS/SITC categories can overlap, do not sum rows without an explicit aggregation policy. Mirror flows—such as a reporter's imports versus its partner's exports—frequently disagree due to CIF/FOB valuation differences, transit timing, and national reporting conventions.

Annual and monthly period labels are accounting periods rather than publication timestamps. Current Comtrade rows therefore retain `available_at=null` alongside the actual collection clock in `known_from`. Dataset-level first-release dates, last-release dates, and publication notes stay attached as provenance rather than being stamped onto revised observations as point-in-time first-release clocks. Historical backtests require prospectively collected snapshots or an independently documented vintage policy.

## Scope, attribution and validation

UN Comtrade supplies reported bilateral trade aggregates rather than vessel movements, cargo manifests, corporate revenue, or complete supplier graphs, so linking trade series to securities requires explicit exposure mapping and statistical controls. Retain attribution to the United Nations Statistics Division (UN Comtrade), review the [Comtrade usage agreement](https://comtrade.un.org/en/license-agreement) before redistributing data or building commercial derivatives, and respect existing local connection entitlement settings.

In live verification through the application, a bounded keyless preview of Canada 2024 `TOTAL` imports, its matching availability and valuation metadata, and the quantity-unit reference dictionary all succeeded. A supplied free subscription key also passed a bounded `data` request through the application, retaining 10 rows with full provider dimensions. Because that call hit its 10-row limit, it does not represent a complete aggregate—transport mode, customs procedure, and partner breakdowns must still be reviewed before summing values. Details are recorded in the [sanitized validation evidence](evidence/agricultural-trade-validation.json); this confirms bounded access for the tested account rather than full commodity coverage, complete history, or redistribution rights.
