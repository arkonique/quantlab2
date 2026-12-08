# Direct public context inputs

These inputs retain source values and clocks for user-authored research. They do
not create market signals, medical assessments or sanctions-match decisions.

| Source | Working public mode | Historical/filter scope |
|---|---|---|
| `safecast` | Radiation measurements near explicit coordinates/radius, or a bounded box | Capture-time filters, device/unit filters and explicit pages; one page of at most 100 measurements |
| `gdacs` | Official disaster event-search GeoJSON | Event/alert/date filters, page and optional country/bbox selection; one page of at most 100 events |
| `ofac_sdn` | Current official SDN CSV export | Local literal name/program filters and exact offset pages; current list, not a historical effective-dated master |
| `reliefweb` | Keyless current report RSS | Local query and at most 50 feed entries; optional approved organization appname unlocks separate historical v2 reports search |

## Radiation and disasters

Safecast requires `latitude`, `longitude`, optional `radius_km` (up to 500), or a
`bbox` of west/south/east/north. Its box uses an enclosing radius and filters the
returned page locally; it is not all measurements within the box. Capture bounds
`captured_after`/`captured_before` require timezone-qualified ISO timestamps.
`device_id`, `unit`, `page` and `limit` select explicit data. Units and devices
remain as reported. CPM is not converted into dose or compared with a universal
hazard threshold. Missing measurements do not become zero.

GDACS accepts `event_types`, `alert_levels`, `from_date`, `to_date`, optional
`country`, `bbox`, `page` and `limit`. The default interval is the recent 30 days;
explicit intervals can span up to five years per request. Metadata indicates a
possible next page when a full page is returned. Point coordinates, event/episode
IDs, severity value/unit, properties and raw GeoJSON remain linked. Bbox filtering
is over the selected page; narrow/search subsequent pages explicitly. Unqualified
provider date strings remain reported text rather than acquiring an invented UTC
timezone. Earthquake magnitude, flood severity and cyclone measurements retain
their distinct units.

## Current sanctions export

The OFAC mode downloads the current official 12-column SDN CSV within an 8 MiB
and 100,000-entry bound, preserving exact bytes/base64 and SHA-256. `name_contains`
and `program` are local literal filters; `offset`/`limit` page the matched rows
and report exact totals. `-0-` missing markers normalize to null. A current entry
does not establish when it was first designated, the effective time of earlier
versions, or an automatic match to another issuer/person.

The fixed OFAC resolver currently redirects to a short-lived public gov-AWS
artifact. Only its verified host and exact `Published/UUID/date/UUID/SDN.CSV`
path are accepted, with one redirect and no cookies/user credentials. Temporary
signed query values are used in memory and excluded from receipts. The original
stable resolver URL and unsigned artifact provenance remain. The path date is
artifact metadata, not a per-entry historical publication timestamp.

## Humanitarian reports

`reliefweb` defaults to `mode=rss`, with no appname sent. It retains the current
official RSS descriptions and source dates. It does not download linked report
pages, images or attachments. `query` filters the returned text locally.

`mode=reports` uses current documented API **v2** and requires the user's own
approved organization appname. It accepts query, country ISO-3, date-created
bounds, offset/limit and an explicit `include_body` choice. The present approval
form considers organization email addresses and does not process personal
Gmail/Yahoo/Hotmail requests; therefore it is not described as another readily
obtainable key for a personal-email user. No example/borrowed appname or legacy
upstream default is used. Original report owners' content rights still apply.

## Availability and reuse

Raw responses, source/request identities, validated schemas and byte/code hashes
are retained. `available_at`, `known_from` and `retrieved_at` use actual local
observation of the current payload. Source capture/report/generated dates remain
separate; current rows do not reconstruct historical published versions. Empty
validated filtered pages remain distinguishable from transport/schema failures.

Select snapshots as custom-code inputs, prepare explicitly clocked features and
link source/entity evidence in a project before using existing native validation
methods. Keep attribution and provider terms with any derived output.

Primary contracts:
[Safecast](https://api.safecast.org/),
[GDACS OpenAPI](https://www.gdacs.org/gdacsapi/swagger/index.html),
[OFAC Sanctions List Service](https://ofac.treasury.gov/sanctions-list-service),
[ReliefWeb v2 documentation](https://apidoc.reliefweb.int/).
