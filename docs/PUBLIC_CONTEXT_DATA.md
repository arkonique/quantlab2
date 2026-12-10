# Direct public context inputs

These four direct connectors preserve raw public observations and source clocks for user-authored research. None of them produces trading signals, medical hazard assessments, or automated sanctions-screening decisions.

| Source | Working public mode | Historical and filter scope |
| --- | --- | --- |
| `safecast` | Radiation measurements near explicit coordinates/radius or a bounded box | Capture-time bounds, device/unit filters, and explicit pages (one page of at most 100 measurements) |
| `gdacs` | Official disaster event-search GeoJSON | Event, alert, and date filters, explicit page, and optional country/bbox selection (one page of at most 100 events) |
| `ofac_sdn` | Current official SDN CSV export | Local literal name and program filters with exact offset paging; current snapshot only, not an effective-dated historical master |
| `reliefweb` | Keyless current report RSS | Local query filter and up to 50 feed entries; a separate historical v2 report search requires an approved organization appname |

## Radiation and disaster feeds

**Safecast** (`safecast`) queries require either `latitude` and `longitude` with an optional `radius_km` (up to 500 km) or a `[west, south, east, north]` `bbox`. Bounding-box queries fetch an enclosing radius from the API and filter the returned page locally, so a single page does not guarantee complete coverage inside the box. Time filters (`captured_after`, `captured_before`) require timezone-qualified ISO timestamps, and `device_id`, `unit`, `page`, and `limit` scope the request explicitly. Units and device identifiers remain exactly as reported—CPM readings are never converted into radiation dose or judged against a universal hazard threshold, and missing readings never become zero.

**GDACS** (`gdacs`) accepts `event_types`, `alert_levels`, `from_date`, `to_date`, and optional `country`, `bbox`, `page`, and `limit` parameters. Queries default to the most recent 30 days and may span up to five years per request. Returning a full page flags a possible next page in metadata; because `bbox` filtering operates on the selected page, narrow the filter or fetch subsequent pages explicitly. Point coordinates, event and episode IDs, severity values and units, properties, and raw GeoJSON stay linked. Unqualified provider date strings remain original text rather than gaining an invented UTC timezone, and distinct physical units across earthquakes, floods, and cyclones are preserved separately.

## Current OFAC sanctions export

The `ofac_sdn` connector downloads the official 12-column SDN CSV within an 8 MiB and 100,000-entry budget, retaining exact raw bytes/base64 and SHA-256 digests. `name_contains` and `program` perform local literal filtering, while `offset` and `limit` page the matched records alongside exact totals. Provider `-0-` placeholders normalize to `null`. Because this is a current-state export, a listed record neither establishes when an entity was first designated or modified nor provides an automated match against a security issuer or individual.

OFAC's stable resolver currently issues one redirect to a short-lived public gov-AWS artifact. QuantLab2 permits at most one redirect strictly to the verified host and exact `Published/UUID/date/UUID/SDN.CSV` path, sending no cookies or user credentials. Temporary signed query tokens are used only in memory and omitted from saved receipts, leaving the stable resolver URL and unsigned artifact provenance intact. The date embedded in the artifact path is export metadata rather than a per-entry historical publication timestamp.

## Humanitarian reports

`reliefweb` defaults to keyless `mode=rss` without sending an appname, storing official RSS descriptions and source dates while filtering locally via `query`. Linked report web pages, images, and attachments are never downloaded.

A separate `mode=reports` option targets ReliefWeb API **v2** and accepts `query`, ISO-3 `country` codes, date-created bounds, `offset`/`limit`, and an explicit `include_body` flag. This mode requires your own approved organization `appname`. Because ReliefWeb's registration process evaluates organizational email domains and does not approve personal Gmail, Yahoo, or Hotmail addresses, `mode=reports` is not treated as an ordinary personal-key feed; QuantLab2 never supplies a shared, example, or legacy default appname. Content rights remain with the original report publishers.

## Availability clocks and downstream use

Every snapshot preserves raw payloads, source and request identities, validated schemas, and cryptographic hashes. Because these endpoints expose current-state responses, `available_at`, `known_from`, and `retrieved_at` reflect local observation time while source capture, report, and generation dates stay separate—current snapshots never reconstruct historical published vintages. Schema-valid empty filtered pages remain distinct from transport or schema failures.

Saved snapshots can be wired into **Research** canvas workflows, transformed in custom scripts, or prepared with explicit clock and entity-mapping evidence inside a project before running QuantLab2's native C++20 statistical, ML, or validation methods. Keep original provider attribution and license terms attached to any derived output.

Primary contracts: [Safecast](https://api.safecast.org/), [GDACS OpenAPI](https://www.gdacs.org/gdacsapi/swagger/index.html), [OFAC Sanctions List Service](https://ofac.treasury.gov/sanctions-list-service), and [ReliefWeb v2 documentation](https://apidoc.reliefweb.int/).
