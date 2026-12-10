# QuantLab2 delivery contract

This document defines the fixed completion checklist against the original
[architecture plan](../quant_research_platform_plan_with_data_sources.md),
incorporating the user's subsequent scope decisions. It anchors project
completion to concrete acceptance cases rather than a moving tally of model
"gaps."

## Current status (QuantLab2 v2.11.1)

The baseline table below was frozen at release **0.11.0** and is retained
verbatim in substance as the historical contract record. Readers evaluating
**QuantLab2 v2.11.1** should note how the platform has progressed since that
baseline:

- **P1–P6 are implemented and verified for the local single-user Windows
  workstation.** QuantLab2 v2.11.1 ships the native WebView2 desktop application
  (`QuantLab2.exe`), a 116-command CLI (`python -m quantlab`), and the Python
  SDK sharing one persistent state store. The visual **Research** canvas
  supports up to 100 nodes, 500 edges, and 4 MiB finite JSON with strict
  color-coded typed sockets (`Table`, `Series`, `OHLCV`, `Float`, `Int`, `Bool`,
  `Text`, `Array`, `Image`, `Model`, `Plot`, `Signal`, `Object`), Interactive
  Display nodes, Typed Data/Variable nodes, and in-node sliders wired to typed
  parameter ports.
- **Native C++20 engine and research inventory:** `quantlab-core.exe` links
  Eigen 3.4, Boost.Math 1.87, TA-Lib 0.6.4, OpenCV 4.12 C++, LightGBM 4.7, and
  ONNX Runtime 1.32 with OpenMP and DirectCompute GPU shaders (only
  `cvar_optimize` and `convex_calibrate` use pinned HiGHS through the solver
  adapter). The shipped registry includes **60 quantitative methods**, **140
  catalog source entries** reconciled against the original plan, **8 bundled
  real-data case studies** (5 supported out of sample, 3 not), and **7 PDF
  manuals**, alongside optional Docker-isolated Python, DuckDB SQL, and C++20
  execution plus document/PDF and imagery/GIS workflows.
- **Background alerting (`Listeners`):** `quantlab-listener.exe` evaluates
  scheduled node graphs for **Metric Notification** (value/range thresholds) and
  **Signal Notification** (`Bullish` / `Bearish` / `Hold`), dispatching native
  C++20 WinRT Windows Toast notifications (`QuantLab2.Desktop`, never
  PowerShell) with optional Windows sign-in startup configurable during
  installation or in Setup/Listeners.
- **P7 remains scoped to local workstation delivery.** Authenticated loopback
  routes, DPAPI-encrypted masked setup, isolated script execution, per-user
  installer/upgrade, and backup/restore are verified for a single Windows user.
  External multi-user hosting, tenant isolation, enterprise MFA/RBAC, TLS server
  deployment, and independent third-party security/operational audits remain
  outside the accepted local workstation target.

For current journey-by-journey acceptance evidence and operating boundaries, see
[RELEASE_ACCEPTANCE.md](RELEASE_ACCEPTANCE.md), [VALIDATION.md](VALIDATION.md),
and [manuals/LIMITATIONS.md](manuals/LIMITATIONS.md).

---

## Historical v0.11.0 baseline contract

The rules, packages, and stop criteria below preserve the original v0.11.0
completion agreement. Status labels in the table describe the conservative
v0.11.0 starting point rather than current v2.11.1 capabilities.

### Scope rules

- Rely on free data sources by default while allowing users to supply their own
  permitted paid keys, feeds, or licensed files; paid subscriptions are never
  required to use the platform.
- Retain the user-accepted reduced historical security-master coverage documented
  in [HISTORICAL_COVERAGE.md](HISTORICAL_COVERAGE.md).
- Keep iOS delivery deferred and treat live broker order execution as optional
  future work outside this checklist.
- Preserve the native C++ numerical engine, terminal CLI, desktop interface, and
  masked credential setup.
- Treat the existing tested models as the quantitative baseline. "Institutional
  quality" applies to correctness, reproducibility, and operational discipline on
  that baseline rather than creating an unbounded mandate for additional model
  families.
- Treat new models, asset instruments, and optimization extensions as optional
  enhancements unless explicitly added by the user; they cannot silently become
  prerequisites for closing an already delivered capability.
- Track any defect blocking an acceptance case inside its owning package rather
  than creating a new top-level package.
- Record missing credentials, permissions, unavailable free data, or pending
  external reviews explicitly as blockers—never mark them passed or work around
  them with unrelated features. Removing an original requirement requires an
  explicit user decision.

### Fixed work packages and acceptance cases (v0.11.0 baseline)

These seven packages map directly to the named components of the original
architecture plan, each governed by two fixed acceptance cases. The "v0.11.0
baseline" column records the conservative pre-completion starting state at
release 0.11.0, not a fresh end-to-end certification and not the current v2.11.1
implementation state summarized above.

| ID | Original-plan package | v0.11.0 baseline (historical) | Required acceptance |
|---|---|---|---|
| P1 | Interfaces and research projects | Partial at v0.11.0: terminal, GUI, and SDK/API existed, while a unified notebook/project workspace was still unfinished. | **P1-A:** One persisted project binds a hypothesis, code/notebook, datasets, parameters, and results. **P1-B:** Open, run, and inspect that same project across the terminal, GUI/notebook, and SDK/API without losing those identities. |
| P2 | Sources and ingestion | Partial at v0.11.0: working connectors, masked setup, entitlements, and immutable snapshots existed, while the full source inventory was not completely reconciled or live-verified. | **P2-A:** Reconcile every entry in the original source inventory as implemented/verified, credential-blocked, access-blocked, unavailable under free-only scope, or explicitly excluded; no catalog-only entry counts as a working feed. **P2-B:** Demonstrate masked setup, free/BYO inputs, scheduled ingestion, source failure handling, and retained source, availability, and usage-rights metadata. |
| P3 | Research data plane | Partial at v0.11.0: hashed snapshots, timestamps, revisions, and lineage existed, while the general analytical, document, and geospatial data plane was unfinished. | **P3-A:** Query and join versioned datasets with SQL while retaining exact input versions and availability cutoffs. **P3-B:** Ingest a document, an imagery/geospatial input, and a derived timestamped feature table while retaining source/entity mappings, transformations, and replayable lineage. |
| P4 | User-controlled research runtime | Partial at v0.11.0: bounded, isolated standard-library Python scripts existed, while the full scientific research runtime was unfinished. | **P4-A:** Execute user-authored Python, SQL, and C++ research with the declared scientific, text, image, and geospatial libraries inside a reproducible isolated environment. **P4-B:** Demonstrate resource limits, usage records, permitted network policy, and scoped runtime credentials without exposing other workspaces or secrets. |
| P5 | Quantitative workflows | Tested pricing, estimation, allocation, risk, execution-research, and validation methods were implemented within their documented scopes. | **P5-A:** Complete one declared case for each original discipline—factor research, pricing, portfolio construction, risk, execution research, and strategy simulation. **P5-B:** Retain costs, information timing, holdouts, numerical acceptance/rejection, and exact replay for those cases using existing methods (no extra model family required). |
| P6 | Results, scheduling, and paper operations | Partial at v0.11.0: runs, receipts, pipelines/jobs, paper portfolios, local monitoring, and backup/replay existed, while full project comparison and reporting acceptance remained. | **P6-A:** Compare two experiments and export a research report with charts, inputs, assumptions, diagnostics, and reproducibility identities. **P6-B:** Schedule a run, surface a data/model-health failure, exercise paper preview/commit, and restore a private backup while preserving the relevant receipts. |
| P7 | Deployment and handoff | Local authenticated Windows release existed at v0.11.0; external multi-user deployment controls were unfinished. | **P7-A:** Demonstrate identity/MFA, roles, tenant isolation, TLS, scoped secrets, quotas, and operational observability/alerts on the declared deployment target. **P7-B:** Complete installation, recovery, load/security checks, operator runbook, and an explicit record of any independent review still required. External inputs and reviews stay blocked until actually supplied or completed. |

Package P2's source inventory is bounded by the original catalog and accepted
source decisions; reconciling it row by row records explicit statuses rather than
inventing new product requirements. SARON, CAD/AUD/NZD OIS, and Eris transport
continuity belong under P2, and external source outages do not justify unrelated
numerical extensions.

### Execution and stop rule

1. Reconcile existing implementation and evidence against **P1-A** through
   **P7-B**, reusing valid prior evidence rather than rebuilding or retesting
   unchanged features without cause.
2. Maintain a single ordered backlog for failed or incomplete cases, noting
   dependencies and external blockers explicitly, and work strictly from that
   backlog.
3. Complete the required cases and integration/deployment checks, marking each
   passed, blocked, or excluded with supporting evidence and never labeling a
   blocked item complete.
4. Deliver the release and handoff, stopping feature development once all
   required cases pass or the user explicitly accepts any named remaining
   limitations.

Optional enhancements cannot reopen a passed case. Reporting-currency
time-weighted returns, additional benchmark attribution methods, stochastic
scenario-tree control, integer or fixed-fee optimization, XVA, and new exotic
derivatives models are not delivery blockers under this contract.

This contract governs scope tracking only; it neither alters a running service
nor supersedes any immutable release archive or its validation record.
