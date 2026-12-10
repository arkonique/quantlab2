# Recurring Research Runs

Recurring schedules dispatch a saved workflow, saved script, native model, preparation, or connector fetch onto QuantLab2's local durable job worker at fixed elapsed intervals. Recurring research runs do not install Windows services, Task Scheduler jobs, autorun entries, or Registry keys—either the QuantLab2 local service or `python -m quantlab worker` must be running for due slots to execute. One-shot jobs retain their normal behavior.

> **Note on Listeners vs. Recurring Runs:** If you want continuous background monitoring that fires native Windows Toast alerts (`Metric Notification` or `Signal Notification`) even after signing in to Windows, use the **Listeners** studio instead. Listeners are driven by `quantlab-listener.exe` with native C++20 WinRT notifications (`QuantLab2.Desktop`) and optional Windows sign-in startup configurable during installation or in Setup/Listeners.

## Managing schedules in Research projects

In **Research projects**, open **Recurring runs** and pick either a saved workflow/code receipt or your current **Prepare data**, **Code**, or **Test a signal** configuration. Review the schedule name, interval, timezone-qualified start time, optional end time, and optional exact project revision.

New schedules are created paused by default so you can inspect the frozen configuration before activating them. Use **Resume** / **Enable** to begin recurring dispatch, or **Run now** to enqueue a single immediate execution without unpausing a paused schedule. Updating timing or metadata appends a new configuration revision while keeping prior revision receipts intact. Pausing or cancelling stops future dispatches without aborting jobs that are already queued or running (cancel queued jobs separately if needed).

## Timing, concurrency, and immutability

- **Elapsed UTC intervals**: Intervals range from 60 seconds to 365 days of elapsed UTC time rather than market calendars or local DST rules. `end_at` is exclusive.
- **No backlog storms or overlap**: If the worker was offline across multiple missed slots, QuantLab2 skips ahead to a single current slot rather than replaying a backlog. An already queued or running occurrence (including retries) blocks overlapping dispatch. Concurrent service and CLI workers coordinate through a transactionally unique due slot and durable SQLite leases.
- **Frozen inputs**: Saving a schedule freezes source code, parameters, selected dataset identities, and any linked project revision and receipt hash—it never silently drifts to newer code, datasets, or project edits. A scheduled `pipeline` with a `fetch` step explicitly acquires fresh snapshots on each occurrence and passes them downstream via `$ref`, whereas a model or preparation bound to a saved dataset always runs against that same immutable snapshot. Provider credentials remain in **Connections** and are rejected inside schedule payloads.

Inspect the latest job status and retained dispatch history at any time. Failed fetches, scripts, models, or workflows keep their full attempt and error evidence; a subsequent scheduled interval may run again without overwriting earlier failure records. Missing or altered project or dataset evidence blocks dispatch with a clear error message.

Operational bounds are **100 schedules**, **1,000 configuration revisions** per schedule, **2 MiB** per queued payload, **1 to 3** `max_attempts`, and **500 retained dispatch rows** (plus any older still-active job), with the detail view returning the 50 most recent dispatches. This is a single-host local durable queue with no claim of distributed high availability.

## HTTP API, Python SDK, and CLI

- `GET /api/research/schedules` returns bounded schedule summaries.
- `GET /api/research/schedules/<id>` returns full schedule details including the frozen configuration and recent dispatch history.
- `POST /api/research/schedules` performs an explicit `action` (`create`, `update`, `pause`, `resume`, `cancel`, or `run_now`) subject to API authentication and same-origin/CSRF checks.

To create a schedule (`quantlab2.research-schedule.v1`), supply `name`, `operation` (`pipeline`—supporting 1 to 20 explicit steps—`script`, `prepare`, `model`, or `fetch`), `payload` (the corresponding request body), `interval_seconds`, `start_at`, optional `end_at`, `enabled`, `max_attempts`, `project_id`, and `project_revision`. Alternatively, pass `source: {"kind": "workflow" | "script", "id": "<saved ID>"}` instead of `operation` and `payload` to snapshot a completed saved workflow or a saved research script draft/run.

`update`, `pause`, `resume`, `cancel`, and `run_now` all require `id` and `expected_revision`. `update` accepts only the configuration fields being modified rather than read-only hashes. `run_now` accepts an optional idempotent `request_id`: submitting the same `request_id` again returns the existing occurrence instead of enqueueing a duplicate, and `run_now` leaves a paused schedule paused.

Both `LocalClient` and `APIClient` expose `schedules()`, `schedule(id)`, `save_schedule(**controls)`, and `schedule_action(action, id, expected_revision, **controls)`.

```powershell
python -m quantlab research-schedules
python -m quantlab research-schedule-save --file reviewed-schedule.json
python -m quantlab research-schedule SCHEDULE_ID
python -m quantlab research-schedule-action resume SCHEDULE_ID --expected-revision 1
python -m quantlab worker
```

`reviewed-schedule.json` holds a create or update request with its explicit payload or saved `source` reference and must contain no provider credentials. All `start_at` and `end_at` timestamps require explicit timezone offsets and are normalized to UTC by the service; applied resource and error policies are recorded in both the schedule receipt and each underlying job receipt.
