# California roadway data

The existing `caltrans` connection uses the official free [Commercial Wholesale Web Portal](https://cwwp2.dot.ca.gov/). It now exposes cameras, explicit camera stills, lane closures and the portal's published travel-time feeds. No key or additional provider is required.

| Mode | Districts | Meaning |
| --- | --- | --- |
| `cameras` | 1–12 | Returned district camera metadata; source is the state-highway device network |
| `camera_image` | 1–12 | One explicitly selected enabled camera's approved public JPEG/PNG |
| `lane_closures` | 1–12 | Current and approved planned lane/ramp/road closures for the next seven days |
| `travel_times` | 3, 8, 11, 12 | Published corridor travel-time observations; check their observation clocks before use |

The district selectors describe documented feeds, not all-road coverage or a guarantee that every district's current response is fresh/nonempty. [Lane-closure definition and file matrix](https://cwwp2.dot.ca.gov/documentation/lcs/lcs.htm), [travel-time file matrix](https://cwwp2.dot.ca.gov/travel-times.html).

For new lane/travel modes, select `district` and optional `limit` (1–1000), `offset` (0–100000) and `bbox:[west,south,east,north]`. Requests use fixed official URLs. The complete district response is bounded at 32 MiB and schema-validated, then filtered/paged locally; `limit` does not reduce the downloaded provider response. The larger source-specific bound accommodates the published District 7 closure file and does not change other connectors' limits. Exact raw JSON is retained alongside normalized observations and source hashes. Invalid or unexpectedly large responses fail rather than silently substituting another feed.

```json
{"mode":"lane_closures","district":3,"limit":100,"offset":0}
```

```json
{"mode":"travel_times","district":3,"limit":100,"offset":0}
```

Lane-closure record creation, planned start/end, actual start/end and cancellation fields have distinct meanings. The feed includes future plans: scheduled closures are not automatically confirmed road conditions. Indefinite end values remain explicit, and text lane descriptions such as `All` or shoulder labels are not converted into invented lane counts. The provider's estimated delay has no documented unit, so its unit remains unknown. [Official field definitions](https://cwwp2.dot.ca.gov/documentation/lcs/lcs-field-description.htm).

Travel duration and update interval are documented in minutes; reported accuracy retains the provider's 0–100 scale. No speed or distance is inferred. Both actual `calculatedTraveltime` and the documented layout's `routeTravelTime` field are handled without silently accepting contradictory values. A provider URL that responds successfully can still contain old measurements: the D3 discovery response had 2019 observation timestamps. It must not be presented as current traffic.

The bounded district checks found these travel-time data conditions:

| District | Returned source data | Interpretation |
| --- | --- | --- |
| 3 | 14 observations dated 2019 | Historical/stale observations, not current conditions |
| 8 | Schema-valid empty response | No duration observations supplied |
| 11 | 75 observations dated 2022 | Historical/stale observations, not current conditions |
| 12 | 18 recent provider-stamped records; reported values 121–1875 and two `-1` values | Outside the documented 1–99 minute nominal range; original values retained, normalized minutes null with quality flags |

The published definitions do not establish a seconds conversion or the meaning of `-1` for these records. The adapter does not divide by 60, clip values or invent a sentinel meaning. This check therefore does not establish a usable current duration feed from CWWP2. Its camera and closure data are separate working capabilities.

District 12 also reused the provider index `XX` in 12 records. Each retained row keeps its original `provider_index`, an explicit duplicate-index quality flag and a local content-based record identity. That identity is not a permanent segment identifier, and repeated route IDs are not silently deduplicated.

UTC clocks are derived only from documented Unix-second fields. Source local PST/PDT strings remain retained. A closure record created long ago can still describe a current or future closure; record-creation age alone does not establish feed staleness. A travel-time observation's age does measure how old that reported observation is. In every mode, first publication remains unknown: `available_at` is null and `known_from` is actual retrieval.

Begin/end coordinates describe reported endpoints. They do not reconstruct the intervening road alignment; bbox filtering selects known endpoints only. Unknown coordinate sentinels remain null; invalid or incomplete pairs reject the response instead of being replaced by zero. Camera coordinates locate the device and do not georeference the image or establish parking/vehicle counts.

The dated [California/New York traffic validation](evidence/california-new-york-traffic-validation.json) retains the camera/event/still checks and individual failures. The twelve California camera inventories returned 3,624 entries during that check. All twelve lane-closure and four published travel-time district requests passed their operational/schema checks, including a valid empty travel response. District 7 supplied 5,377 closure records in its full retained response; 1,000 were selected as normalized rows. Final parser replay checked all sixteen retained lane/travel responses without fetching replacements. Travel-time measurement limitations above remain explicit. These are bounded snapshots, not continuous uptime or all-road completeness claims. [Caltrans conditions of use](https://dot.ca.gov/conditions-of-use) apply.
