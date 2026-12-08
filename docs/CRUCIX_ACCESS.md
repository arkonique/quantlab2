# Crucix public data and imports

The official [Crucix repository](https://github.com/calesthio/Crucix) links to
the [public dashboard](https://www.crucix.live/). The bounded audit at commit
`3db7068817e0c815df353fa0f19657c85142789d` found an important distinction:

- The self-hosted server source declares `/api/data` and `/api/health`.
- Both routes returned HTTP 404 on the public hosted site in this audit.
- The public root page supplied an inline JSON snapshot. QuantLab2 can read
  that explicitly published value without running its JavaScript or querying
  any private/local server. The sampled payload contained 30 top-level keys,
  including metadata, and 29 data groups. These are not independently verified
  native providers.

Select `crucix_live` with `{"mode":"public_dashboard","limit":100}` to retain
this public snapshot. Optional `groups` selects exact reported group names.
Each normalized record is one group with nested `reported_data`; the entire
payload and original HTML remain in raw data. The explorer can inspect raw
collections and custom code can read selected snapshots. The HTML is inert
stored input, not executed or embedded as an active page by the connector.

Provider-generated time is separate from local retrieval. Original event and
publication clocks are unknown. Observed availability is local retrieval,
making the snapshot prospective evidence. Crucix success counts, contextual
signals, interpretations and reference chokepoints remain labelled upstream
claims; none becomes a calibrated market observation or automatic signal.

The existing `mode=import` remains separate: it accepts the user-run raw sweep
schema containing `crucix` metadata and a `sources` map. The hosted dashboard's
synthesized JSON is not silently passed off as that export, and no local sweep
or upstream source code is executed. No key or cookie is used for the sampled
public route.

The source audit inventories upstream endpoint and credential-name declarations,
including free, keyed, account-approved and optional commercial services. A
declaration is not proof those upstream APIs currently work or grant access to
QuantLab2. Existing direct connectors have their own contracts and source
evidence. The AGPL license governs application code; underlying provider content
retains its own rights and attribution conditions. Source was downloaded for
read-only audit only; no Crucix application implementation is copied into the
connector.

See [evidence/crucix-request-audit.json](evidence/crucix-request-audit.json) for
the pinned source/request facts and their verification limits.
