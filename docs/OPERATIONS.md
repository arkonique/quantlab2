# Local research operations

The authenticated dashboard remains bound to loopback and one Windows user.
**Checks & jobs** exposes provider validation, dated schedules, isolated scripts,
and a durable SQLite research queue. The CLI and SDK use the same operations.

## Queue and schedules

Queue JSON has `action` (`run`, `pipeline`, `fetch`, `script`, `validate_sources`),
an object `payload`, optional timezone-aware `run_at`, and `max_attempts` from
one to three. Up to 100 jobs may be queued/running. The dashboard service starts
one worker; `python -m quantlab worker` is the terminal alternative. Neither
executes scheduled work while stopped. An OS scheduler may invoke `worker --once`.

SQLite claims are transactional. A running job has an owner and a renewable
45-second lease. A crash leaves an unknown attempt outcome; lease recovery either
consumes a remaining attempt or marks it failed. This is at-least-once research
execution, not an exactly-once external transaction system. Only queued jobs can
be cancelled. The retry delay increases from 60 seconds; retries are bounded.
There is no trading or arbitrary host-command job action.

Job rows retain payload hashes, attempts, due times, last errors and result
receipts. Numerical rejection and workflow failure prevent a successful job
state. Raw snapshots and experiments remain separate immutable artifacts even
when a containing workflow fails. Queue payloads should contain dataset IDs or
research inputs; provider secrets belong in connection setup.

## Scripts

See [SCRIPT_SANDBOX.md](SCRIPT_SANDBOX.md). The fixed Python image has no network,
host application mounts, provider credentials or host numerical-engine access.
Explicit script/JSON source and outputs are retained by hash. Docker is required;
there is no automatic host execution fallback. Resource isolation is a concrete
local control, not an independently audited multi-tenant security boundary.

## Verification and evidence

`python -m quantlab validation` merges the latest check for each provider while
retaining immutable earlier evidence. A targeted recheck cannot hide another
provider's failure. API checks have a one-minute per-provider cooldown in the
service. The opt-in CLI validator supports bounded parallel public requests;
normal regression tests use fixtures and never require paid keys.

Backups include registry, immutable blobs and archived engines/adapters. Restore
keys on the same Windows account/machine or reconfigure them; DPAPI is machine
and account bound. A separately requested `.env` is a local plaintext file and
is not included in backup archives or release packages.

External hosting, user/tenant identity, regulatory approval, distributed storage,
order routing and independent operational/security acceptance remain separate
deployment work.
