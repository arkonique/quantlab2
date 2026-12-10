# Local research operations

QuantLab2 v2.11.1 runs as a single-user Windows workstation bound to loopback
and backed by one persistent User Data Folder (default
`%LOCALAPPDATA%\QuantLab2\state`). The native desktop host (`QuantLab2.exe`),
the browser dashboard, the 116-command terminal CLI (`python -m quantlab`), the
Python SDK, the C++20 compute core (`quantlab-core.exe`), and the background
Listener daemon (`quantlab-listener.exe`) all operate against that same local
state store.

## Queue and scheduled research jobs

The durable SQLite job queue (exposed in the UI alongside the CLI and SDK)
accepts JSON job specifications containing a declared `action`, an object
`payload`, an optional timezone-aware `run_at` timestamp, and `max_attempts`
between 1 and 3. Supported job actions cover the core research, data, and paper
workflows:

`run`, `fetch`, `pipeline`, `graph_run`, `script`, `prepare`,
`run_research_script`, `save_research_script`, `publish_research_artifact`,
`validate_sources`, `universe`, `paper`, `monitoring`, `monitor_tick`, `fx`,
and `planning`.

Up to 100 jobs may be queued or running at once. The local service starts one
background worker automatically, while terminal users can run `python -m
quantlab worker` for continuous polling or invoke `python -m quantlab worker
--once` from an external Windows Task Scheduler rule. Neither mode executes
scheduled jobs while stopped.

SQLite job claims are transactional, and every active job carries an explicit
owner and a renewable 45-second lease. If a worker crashes mid-run, lease
recovery marks the interrupted attempt outcome unknown and either consumes a
remaining retry (with backoff increasing from 60 seconds) or transitions the job
to failed. Late results from an expired lease are fenced so they cannot
overwrite a newer owner's attempt. This provides bounded at-least-once research
execution—never an exactly-once external transaction engine—and there is no
order-routing or arbitrary host-command job action. Only queued jobs can be
cancelled.

Each job row retains its payload hash, attempt history, due time, last error,
and result receipt. Numerical nonconvergence, gate rejection, or workflow
failure prevents a job from reporting success, while any raw snapshots or
experiments created prior to failure remain preserved as immutable artifacts.
Queue payloads should carry dataset IDs and research parameters only; provider
credentials belong strictly in encrypted connection setup.

## Background Signal and Metric Listeners

Scheduled research alerting runs independently of the general job queue through
the **Listeners** studio and its native C++20 daemon (`quantlab-listener.exe`),
with `python -m quantlab listener-tick` available for explicit single-pass
terminal evaluation. Listeners support two dedicated notification types:

- **Metric Notification (`metric_notify`)**: Evaluates any calculated scalar or
  series output against configured threshold or range rules.
- **Signal Notification (`signal_notify`)**: Classifies a tracked instrument as
  `Bullish`, `Bearish`, or `Hold` from numeric thresholds or upstream boolean
  logic gates, with optional state-change deduplication.

When triggered, `quantlab-listener.exe` dispatches alerts via native C++20 WinRT
Windows Toast notifications registered under `QuantLab2.Desktop` (never calling
PowerShell). Running `quantlab-listener.exe` at Windows sign-in is strictly
opt-in and can be toggled either during installation or later in **Setup** /
**Listeners**. Scheduled Listeners fire only while `quantlab-listener.exe` is
running (or when triggered manually via `listener-tick`).

## Isolated research scripts and custom code

Isolated multi-language code execution (Python, DuckDB SQL, custom C++20, and
offline PDF/raster extraction) is documented in
[SCRIPT_SANDBOX.md](SCRIPT_SANDBOX.md). The pinned Docker Linux image executes
without outbound network access, host application mounts, provider credentials,
or direct host compute-engine access, hashing all explicit scripts, JSON inputs,
and outputs. Docker is required with zero automatic host fallback. Resource and
network restrictions serve as concrete local workstation safeguards rather than
an independently audited multi-tenant security boundary.

## Source verification, evidence, and backups

Running `python -m quantlab validation` merges each provider's latest live check
into the validation summary while keeping earlier immutable receipts intact, so
rechecking one working feed never masks another provider's failure. Service API
checks enforce a one-minute per-provider cooldown, the opt-in CLI validator
supports bounded parallel public checks, and standard automated regression tests
run offline against fixtures without requiring paid API keys.

Local backups package the SQLite registry, immutable content blobs, and archived
compute engines and solver adapters so historical experiments remain replayable
after recovery. Because saved API credentials are encrypted with Windows DPAPI,
restored keys decrypt only under the same Windows machine and user account; on a
different machine or account, reconfigure credentials through Setup. Any
user-created `.env` file remains a local plaintext convenience outside both
backup archives and release packages.

External multi-user hosting, enterprise identity and tenancy, regulatory
approval, distributed storage, broker order routing, and independent security or
operational audits remain separate deployment work outside the local
workstation.
