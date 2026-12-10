# Crucix public data and imports

The official [Crucix repository](https://github.com/calesthio/Crucix) links to the hosted [public dashboard](https://www.crucix.live/). A bounded audit at commit `3db7068817e0c815df353fa0f19657c85142789d` established an important architectural distinction between the self-hosted source and the public site:

- While the self-hosted server source defines `/api/data` and `/api/health`, both endpoints returned HTTP 404 on the hosted site during the audit.
- Instead, the public root page embeds an inline JSON snapshot. QuantLab2 parses that published payload passively without executing page JavaScript or querying any private or local server. The audited snapshot contained 30 top-level keys—metadata plus 29 data groups—representing aggregated outputs rather than independently verified primary providers.

## Modes and stored data

Select `crucix_live` with `{"mode":"public_dashboard","limit":100}` (and optional `groups` listing exact reported group names) to capture the hosted snapshot without credentials or cookies. Each normalized record corresponds to one data group with nested `reported_data`, while the full JSON payload and original HTML stay archived in raw storage. The stored HTML is kept strictly as inert evidence and is never executed or embedded as an active page by the connector; datasets can be inspected in the data explorer or loaded into Research workflows and custom scripts.

The separate `mode=import` path accepts a user-generated local raw sweep export containing `crucix` metadata and a `sources` map. QuantLab2 keeps these two formats strictly separated: it never disguises the hosted dashboard's synthesized JSON as a local sweep export, nor does it invoke local Crucix sweeps or execute upstream application code.

## Clocks, claims, and licensing

Provider-generated timestamps remain distinct from local retrieval time, and original upstream event or publication instants are unknown. Because observed availability equals local retrieval (`known_from`), captured dashboard snapshots serve strictly as prospective evidence. Crucix success counts, contextual signals, interpretations, and reference chokepoints remain labeled as upstream aggregator claims rather than calibrated market observations or automated trading signals.

The read-only audit cataloged upstream endpoint and credential-name declarations across free, keyed, account-approved, and optional commercial services. A declaration inside Crucix's source code neither confirms that an upstream API currently works nor grants QuantLab2 access to it; QuantLab2's direct connectors maintain their own contracts and validation evidence. Crucix's AGPL license applies to its application code, whereas underlying data providers retain their own usage and attribution terms. Crucix source files were reviewed strictly read-only for audit purposes, and no Crucix implementation code is copied into QuantLab2.

See [evidence/crucix-request-audit.json](evidence/crucix-request-audit.json) for the pinned commit, audited requests, and verification boundaries.
