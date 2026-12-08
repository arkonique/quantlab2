# SEC company fundamentals ledger

`sec_companyfacts` provides a typed XBRL fact ledger using the SEC's public
companyfacts endpoint. The existing `sec_edgar` adapter remains the submissions
and basic fact transport. This ledger adds explicit observation/revision
identity, original-unit separation, fiscal period context, filtering and strict
filing-day revision selection.

Configure your own name/organization and contact email as the required
`user_agent` setup field. This endpoint requires no API key. The request uses the
application's bounded public HTTPS transport, preserving its address pinning,
response-size cap and timeouts. Your identifying header is sent to SEC but is
omitted from request metadata and reports. No identity is inferred or generated.

## Query

```python
from quantlab.fundamentals import companyfacts

# Read credentials from the configured local provider connection.
snapshot = companyfacts(
    {"cik":"0000320193", "taxonomy":"us-gaap", "concept":"Assets", "unit":"USD"},
    credentials,
)
```

`fetch("sec_companyfacts", params, credentials)` is the shared provider dispatch
entry point. Inputs are:

| Field | Meaning |
| --- | --- |
| `cik` | One issuer's one-to-ten-digit CIK; padded to ten digits. Default `0000320193`. |
| `taxonomy` | Exact reported taxonomy; default `us-gaap`. |
| `concept` | Exact reported XBRL concept; default `Assets`. No tag aliases or economic equivalence are inferred. |
| `unit` | Optional exact source unit, such as `USD`, `shares` or `USD/shares`. Omission retains separate unit series. |
| `start`, `end` | Inclusive filters on **period end**, using ISO dates. These do not alter the fact's reported start. |
| `filed_start`, `filed_end` | Inclusive filing-day filters. These are not intraday publication cutoffs. |
| `limit` | Maximum accepted selected observations, 1–10,000; default 10,000. |

The endpoint returns all concepts for one issuer in one response; concept and
date filtering occurs locally. The transport accepts at most 8 MiB. If the
selected records exceed `limit`, the adapter asks for narrower filters instead
of truncating a revision group. Large companyfact files may exceed the transport
cap; this adapter does not download bulk archives or silently switch endpoints.

## Financial observation identity

Each normalized record preserves `taxonomy`, `concept`, `unit`, reported
`start`/`end` (also `period_start`/`period_end`), `fy`, `fp`, `form`, `filed`,
`accn`, `frame` and numeric `value`. Integers retain their source precision rather
than passing through a float conversion. Source monetary values are not rescaled
to millions or converted to another currency.

`entity_id` identifies the SEC issuer, not a permanent security or share class.
`filing_id` combines that issuer and accession. `record_id` hashes the issuer,
taxonomy, concept, unit and complete source fact; retrieval time and display
label changes do not change it. `revision_group` groups the same issuer,
concept, unit and **exact period start/end**. Repeated comparative disclosures
from later accessions remain separate even when their numeric values agree.
Only byte-equivalent normalized source-fact payloads are deduplicated. Original
response text and selection provenance survive in the immutable dataset store.

`is_amendment` records a `/A` form suffix. The ledger does not infer that every
amendment changes the fact, or classify every changed value as a restatement.
Absent optional frames remain null. Invalid numeric/date/accession contexts are
excluded with counts and warnings while their original response remains intact.

The SEC aggregation contains standardized whole-entity facts. `dimensions` is
empty and `dimension_scope` states that segment/custom dimensional context is
unavailable; no segment coverage is claimed.

## Availability and revisions

`event_time` is the reported period-end **date**, labeled with date precision.
`filed` is the filing calendar day. Neither becomes an intraday publication
timestamp: `available_at` stays null. `retrieved_at` records actual local receipt,
and the generic historical as-of engine consequently excludes these facts until
publication timing has been independently established. Matching a separate SEC
submission acceptance timestamp still requires an explicit policy for XBRL
extraction/dissemination latency; this adapter does not equate the two silently.

For an explicitly day-level research view:

```python
from quantlab.fundamentals import filing_day_view

view = filing_day_view(snapshot["records"], filed_before="2025-01-01")
```

This selects the latest filing day **strictly before** the supplied date in each
exact revision group. Filings on the cutoff day are excluded, and missing filing
dates are excluded. If distinct records compete on the selected latest day, the
helper rejects the ambiguous result; accession strings do not invent an
intraday ordering. Earlier ambiguous days do not prevent a later unique filing
from being selected. Input observations and unknown `available_at` remain
unchanged. This helper supplies a declared filing-day view, not an intraday
point-in-time guarantee.

## Duration and derivation limits

`period_kind` and inclusive `duration_days` use the actual reported start/end.
An absent start denotes an instantaneous context. Fiscal year/period tags describe
the filing context; a Q2 filing may report a standalone quarter, a six-month YTD
flow and comparative prior-year values. The ledger keeps those contexts separate.
It does not subtract YTD values, sum EPS/ratios, generate TTM or call a fiscal
quarter a calendar quarter. Those operations need explicit additive-flow types,
compatible period boundaries, units and revision/filing cutoffs.

The SEC frames endpoint is intentionally outside this ledger: it returns a
latest-filed calendar-aligned cross-section and does not provide the accession
revision history required here. Coverage also excludes custom tags, segment
financial statements, security master mapping and a complete historical vendor
fundamentals database.

Ten offline tests cover actual transport arguments without network access,
identity omission, preserved revisions and units, exact integer values, stable
IDs, YTD/quarter distinctions, invalid records, filing-day ambiguity, filtering,
limits and exclusion of unknown publication times from generic as-of queries.

Sources: [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
defines the companyfacts, taxonomy/unit and frames scope; [SEC developer resources](https://www.sec.gov/about/developer-resources)
describes identifying automated access and the aggregate fair-access limit.
The local application makes bounded single-issuer requests; it does not assert
exclusive throughput or a complete historical publication archive.
