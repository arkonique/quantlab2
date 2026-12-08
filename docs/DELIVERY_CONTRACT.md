# QuantLab2 delivery contract

This is the fixed completion checklist against the original
[architecture plan](../quant_research_platform_plan_with_data_sources.md), with
the user's subsequent decisions applied. It replaces changing counts of model
"gaps" as the measure of project completion. Baseline: release 0.11.0.

## Scope rules

- Use free data sources only. Support users bringing their own permitted paid
  data, keys or files without requiring a paid subscription to use the platform.
- Retain the user's accepted reduced historical-security coverage, documented in
  [HISTORICAL_COVERAGE.md](HISTORICAL_COVERAGE.md).
- iOS delivery is deferred. Live broker execution is optional later work and is
  outside this checklist.
- Preserve the requested C++ numerical engine, terminal, dashboard, masked setup,
  orange themes, sans-serif body text and serif headings.
- Existing tested models are the quantitative baseline. The phrase
  "institutional quality" governs correctness, reproducibility and operation of
  this baseline; it does not create an unlimited requirement for more models.
- New models, instruments and optimization extensions are optional enhancements
  unless the user explicitly adds them. They cannot silently become prerequisites
  for finishing an already delivered capability.
- A defect that prevents an acceptance case from passing is work within its
  existing package. It does not create another top-level package.
- Missing credentials, permissions, unavailable free data or external review are
  recorded as blockers. They cannot be marked passed or worked around by adding
  unrelated features. Removing an original requirement requires a user decision.

## Fixed work packages and acceptance cases

These seven packages come from the original plan's named components. They are
not seven newly discovered defects. Each has two fixed acceptance cases.
Implementation status below is a conservative baseline; it is not a fresh
end-to-end certification.

| ID | Original-plan package | Current baseline | Required acceptance |
|---|---|---|---|
| P1 | Interfaces and research projects | Partial: terminal, GUI and SDK/API exist; a complete notebook/project workspace is unfinished. | P1-A: one persisted project binds a hypothesis, code/notebook, datasets, parameters and results. P1-B: open, run and inspect that same project through the terminal, GUI/notebook and SDK/API without losing those identities. |
| P2 | Sources and ingestion | Partial: working connectors, masked setup, entitlements and immutable snapshots exist; the source inventory is not wholly implemented or live-verified. | P2-A: reconcile every entry in the original source inventory as implemented/verified, credential-blocked, access-blocked, unavailable under free-only scope or explicitly excluded; no catalog-only entry counts as a working feed. P2-B: demonstrate masked setup, free/BYO inputs, scheduled ingestion, source failure handling and retained source/availability/usage-rights metadata. |
| P3 | Research data plane | Partial: hashed snapshots, timestamps, revisions and lineage exist; the general analytical, document and geospatial data plane is unfinished. | P3-A: query/join versioned datasets with SQL and retain exact input versions and availability cutoffs. P3-B: ingest a document, imagery/geospatial input and derived timestamped feature table; retain source/entity mappings, transformations and replayable lineage. |
| P4 | User-controlled research runtime | Partial: bounded, isolated standard-library Python scripts exist; the full research runtime is unfinished. | P4-A: run user-authored Python/SQL/C++ research with the declared scientific, text, image and geospatial libraries in a reproducible isolated environment. P4-B: demonstrate resource limits, usage records, permitted network access and scoped runtime credentials without exposing other workspaces or secrets. |
| P5 | Quantitative workflows | Existing pricing, estimation, allocation, risk, execution-research and validation methods are implemented and tested within their documented scopes. | P5-A: complete one declared case for each original discipline: factor research, pricing, portfolio construction, risk, execution research and strategy simulation. P5-B: retain costs, information timing, holdouts, numerical acceptance/rejection and exact replay for those cases. Use existing methods; no additional model family is required by this gate. |
| P6 | Results, scheduling and paper operations | Partial: runs, receipts, pipelines/jobs, paper portfolios, local monitoring and backup/replay exist; complete project comparison/reporting acceptance remains. | P6-A: compare two experiments and export a research report with charts, inputs, assumptions, diagnostics and reproducibility identities. P6-B: schedule a run, surface a data/model-health failure, exercise paper preview/commit and restore a private backup while preserving the relevant receipts. |
| P7 | Deployment and handoff | Local authenticated Windows release exists; the original external multi-user deployment controls are unfinished. | P7-A: demonstrate identity/MFA, roles, tenant isolation, TLS, scoped secrets, quotas and operational observability/alerts on the declared deployment target. P7-B: complete installation, recovery, load/security checks, operator runbook and an explicit record of any independent review still required. External inputs/reviews stay blocked until actually supplied/completed. |

P2's source inventory is fixed by the original catalog and accepted source
decisions. Its row-level reconciliation will expose specific statuses, not add
new product requirements. SARON, CAD/AUD/NZD OIS and Eris continuity belong there.
Source outages do not justify unrelated numerical extensions.

## Execution and stop rule

1. Reconcile the existing implementation/evidence to P1-A through P7-B. Reuse
   prior valid evidence; do not rebuild or retest working features without cause.
2. Publish one ordered implementation backlog for the failed or incomplete cases,
   with dependencies and explicit external blockers. Work only that backlog.
3. Complete the cases and final integration/deployment checks. Mark each passed,
   blocked or excluded with evidence; never describe a blocked item as complete.
4. Deliver the release and handoff. Stop feature development when all required
   cases pass or the user explicitly accepts named remaining limitations.

An optional enhancement cannot reopen a passed case. Reporting-currency TWR,
additional benchmark methods, stochastic scenario-tree control, integer/fixed-fee
optimization, XVA and new exotic models are not automatic delivery blockers.

This document changes scope tracking only. It does not claim that the unfinished
packages are implemented, change the running service, or replace any immutable
release archive or its validation record.
