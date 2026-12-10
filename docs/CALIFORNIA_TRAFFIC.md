# California roadway data

The `caltrans` connector reads directly from Caltrans's free [Commercial Wholesale Web Portal](https://cwwp2.dot.ca.gov/) (CWWP2) with no API key or secondary service required. It exposes highway camera inventories, explicit camera stills, lane closures, and published corridor travel-time feeds.

## Modes and coverage

| Mode | Districts | Returned data |
| --- | --- | --- |
| `cameras` | 1–12 | State-highway CCTV camera metadata per district |
| `camera_image` | 1–12 | Approved public JPEG or PNG still for one explicitly selected enabled camera |
| `lane_closures` | 1–12 | Active and approved planned lane, ramp, and road closures over the next seven days |
| `travel_times` | 3, 8, 11, 12 | Published corridor travel-time feeds (inspect observation timestamps before modeling) |

District numbers reflect the feeds documented in the [lane-closure file matrix](https://cwwp2.dot.ca.gov/documentation/lcs/lcs.htm) and [travel-time file matrix](https://cwwp2.dot.ca.gov/travel-times.html), not comprehensive all-road coverage or a guarantee that every district feed is fresh or populated.

## Parameters and bounds

For `lane_closures` and `travel_times`, specify `district` plus optional `limit` (`1–1000`), `offset` (`0–100000`), and `bbox` (`[west, south, east, north]`). All calls target fixed official portal URLs. QuantLab2 downloads and schema-validates the complete district response under a 32 MiB source-specific cap—sized to accommodate District 7's large closure feed without raising byte limits on other connectors—then filters and pages locally. Because `limit` is applied after download, it does not reduce upstream transfer size. Raw JSON, normalized observations, and content hashes are stored together, while malformed or oversized responses fail explicitly rather than falling back to another feed.

Example payloads:

```json
{"mode":"lane_closures","district":3,"limit":100,"offset":0}
```

```json
{"mode":"travel_times","district":3,"limit":100,"offset":0}
```

## Field semantics and observed feed quality

### Lane closures

Creation time, planned start/end, actual start/end, and cancellation timestamps carry distinct operational meanings, and the feed mixes live closures with upcoming schedules that are not yet confirmed on-road conditions. Indefinite end markers stay explicit, free-text lane descriptors such as `All` or shoulder labels are never converted into invented lane counts, and the provider's estimated-delay field keeps an unknown unit because the [official field definitions](https://cwwp2.dot.ca.gov/documentation/lcs/lcs-field-description.htm) do not specify one.

### Travel times

Travel duration and update interval are documented in minutes, and reported accuracy retains the provider's `0–100` scale without inferring speed or corridor distance. The parser reconciles both `calculatedTraveltime` and the documented `routeTravelTime` field without silently accepting contradictory values.

A successful HTTP response from CWWP2 does not guarantee fresh measurements. Bounded validation across all four published travel-time districts found the following conditions:

| District | Returned source data | Assessment |
| --- | --- | --- |
| 3 | 14 observations dated 2019 | Historical/stale records, not live traffic |
| 8 | Schema-valid empty response | No duration observations provided |
| 11 | 75 observations dated 2022 | Historical/stale records, not live traffic |
| 12 | 18 recent provider-stamped records with values `121–1875` and two `-1` entries | Outside the documented `1–99` minute nominal range; raw values retained, normalized minutes left null with quality flags |

Because published CWWP2 documentation neither defines a seconds-to-minutes conversion nor documents `-1` as a sentinel, the adapter refuses to divide by 60, clip values, or guess a sentinel meaning. Consequently, these checks do not establish a usable real-time travel-duration feed from CWWP2; the camera and lane-closure feeds operate independently as working capabilities.

District 12 also reused the provider index `XX` across 12 records. Every retained row preserves its raw `provider_index`, sets an explicit duplicate-index quality flag, and receives a local content-based identity rather than silently deduplicating repeated route IDs or treating the local key as a permanent segment identifier.

## Clocks and coordinates

UTC timestamps are derived strictly from documented Unix-second fields while original local PST/PDT strings remain retained. Record age means different things across modes: an old creation timestamp on a lane-closure record can still describe a valid active or future closure, whereas observation age on a travel-time record directly measures measurement staleness. Across every mode, first publication time remains unknown (`available_at` is null and `known_from` records local retrieval).

Begin and end coordinates denote reported endpoints rather than full roadway geometry, so `bbox` filtering evaluates known endpoints only. Missing-coordinate sentinels normalize to null, whereas malformed or half-specified coordinate pairs reject the payload instead of substituting zero. Camera coordinates locate the mounted device and neither georeference the camera image nor establish vehicle or parking counts.

## Validation and terms

The dated [California/New York traffic validation](evidence/california-new-york-traffic-validation.json) records camera, event, and still checks alongside individual failures. During that run, California's 12 camera inventories returned 3,624 entries, and all 12 lane-closure feeds plus all 4 published travel-time feeds passed operational and schema validation (including the valid empty District 8 travel-time response). District 7 supplied 5,377 raw closure records, from which 1,000 normalized rows were selected, and a final parser replay verified all 16 retained lane-closure and travel-time responses without re-fetching. All travel-time limitations noted above remain in effect. These bounded snapshots confirm schema and ingestion behavior at capture time rather than continuous uptime or statewide roadway completeness. Usage is governed by [Caltrans conditions of use](https://dot.ca.gov/conditions-of-use).
