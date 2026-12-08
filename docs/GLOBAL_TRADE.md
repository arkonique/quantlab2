# UN Comtrade

`un_comtrade` uses the official [Comtrade API](https://comtrade.un.org/en/api-docs). The default `preview` mode needs no key. A free personal account unlocks `data` mode: register/sign in at [UN Comtrade](https://comtrade.un.org/) and open **My Comtrade → My API portal**. The [current subscription page](https://comtrade.un.org/en/subscriptions) lists 500 API calls/day, one call/second and up to 100,000 records/call for free registered access. Free keys may need renewal. Premium bulk/async services are not required or used.

This adapter imposes a lower 8 MiB transport limit and maximum 10,000 rows in data mode, 500 in preview. Each request selects one reporter, partner, product and annual/monthly period. No automatic history loops or invented server pagination spend your quota. A response at the requested cap is flagged; even a shorter response does not certify full reporting coverage. Narrow the selection if the provider response exceeds the transport bound.

```json
{"mode":"preview","reporter_code":124,"period":"2024","partner_code":0,"commodity_code":"TOTAL","flow":"M","limit":10}
{"mode":"data","reporter_code":124,"frequency":"M","period":"202401","commodity_code":"1001","flow":"X","limit":1000}
{"mode":"availability","reporter_code":124,"period":"2024"}
{"mode":"metadata","reporter_code":124,"period":"2024"}
{"mode":"reference","resource":"reporters","limit":500}
{"mode":"reference","resource":"units","limit":100}
```

`type=C` (goods) defaults to `classification=HS`; explicit HS editions H0–H6, SITC S1–S4 and BEC BE/BE5 are available. `type=S` uses EB/EB02/EB10/EBS service classifications. `frequency=A|M` controls the required YYYY/YYYYMM period. Reporter/partner codes are integers from the Comtrade dictionaries; partner `0` means World. A product code remains text, preserving leading zeros. Flow is an explicit documented code such as M (imports), X (exports), RX (re-exports) or RM (re-imports).

Only `data` sends `api_key`, in `Ocp-Apim-Subscription-Key`. A saved key is never forwarded to public preview/reference/metadata routes. `metadata` and `availability` retain the provider's notes, valuation conventions and dataset release fields. References support local `offset` and `limit`; other modes do not silently page.

The records retain all provider fields: US-dollar value fields, quantity unit IDs, net/gross weights, estimated/reported/aggregate flags, classification edition and bilateral identities. A provider zero stays zero and null stays null. Neither establishes a valid unit price. Totals and detailed categories can overlap; do not sum them without an explicit aggregation policy. Reporter imports and partner exports can disagree due to valuation, timing and reporting conventions.

Annual/monthly labels are not publication instants. Current trade rows keep `available_at=null` and an actual collection `known_from`. Dataset-level first/last release dates and publication notes remain evidence; they are not silently assigned as first-release clocks to revised observations. Historical backtests require collected snapshots or an independently supported vintage policy.

These are reported trade aggregates, not individual ships, cargo manifests, company revenue or a complete supplier map. Explicit exposure mapping and controls are required when joining them to securities. Retain attribution to United Nations Statistics Division, UN Comtrade, and review its [usage agreement](https://comtrade.un.org/en/license-agreement) before sharing/redistribution or commercial reuse. Existing connection entitlement controls apply.

A bounded live Canada2024 TOTAL import preview, matching availability/valuation metadata and the quantity-unit reference succeeded through the application without a key. The supplied free subscription key also passed a live `data` request through the application and retained ten records with their provider dimensions. That request reached its ten-row cap and does not establish a complete total: transport/customs/other dimensions must be reviewed before aggregation. See the [sanitized validation evidence](evidence/agricultural-trade-validation.json). This verifies that account's bounded access, not every product, all history or redistribution rights.
