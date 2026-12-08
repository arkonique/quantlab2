# Recurring research runs

A recurring run queues an explicit saved workflow/script or a selected model,
preparation, code or fetch request on the existing local job worker. It does not
install a Windows service, Task Scheduler entry, autorun or Registry setting.
The local service or `worker` command must remain running. One-shot jobs keep
their existing behavior.

In **Research projects**, use **Recurring runs** to choose a saved workflow/code
receipt or the current prepared-data/code/signal controls. Review its name,
interval, timezone-qualified start, optional end and optional exact project
revision. New schedules are paused by default. Explicitly enable/resume after
review, or choose **Run now** for a separate immediate occurrence. Editing the
timing/name appends a configuration revision; existing revision identities remain.
Pause/cancel stops future dispatch. Already queued or running jobs retain their
own lifecycle and receipts; cancel a queued job separately when appropriate.

The interval is 60 seconds to 365 days of elapsed UTC time. This is not a market
calendar or a daily-local-time/DST rule. End is exclusive. Missed intervals are
skipped to one current slot rather than replaying a backlog. A queued/running
occurrence, including an existing job retry, prevents overlap. Concurrent service
or terminal workers share a transactionally unique due slot and durable leases.

Configuration freezes source code, parameters, selected dataset identities and
an optional project revision/receipt hash. It never silently selects the latest
code, dataset or project revision. A pipeline can explicitly fetch fresh data,
then use earlier-step references; each occurrence retains its new snapshots and
outputs. A model/preparation bound to an existing dataset continues to use that
same immutable dataset. Provider credentials stay in Connections and are not
accepted in schedule payloads.

Inspect last job state and retained history. A failed model, source, script or
workflow stays failed with its attempt/result evidence. A later interval may
run again; it does not erase previous failures. Missing/changed project/source
evidence blocks dispatch with a safe message. Limits are 100 schedules, 1,000
configuration revisions, 2 MiB per queued payload, and 500 recent dispatch rows
plus any older still-outstanding occurrence. The detail view returns the latest
50 retained history rows. No claims of distributed high availability are made.

## API and SDK

- `GET /api/research/schedules` lists bounded summaries.
- `GET /api/research/schedules/<id>` adds frozen configuration and history.
- `POST /api/research/schedules` accepts an explicit action.

Create with `name`, `operation` (`pipeline`, `script`, `prepare`, `model`, `fetch`),
`payload` (the existing request body), `interval_seconds`, `start_at`, optional
`end_at`, `enabled`, `max_attempts`, `project_id` and `project_revision`.
Alternatively, `source:{kind:"workflow"|"script",id}` snapshots a completed saved
workflow or saved research draft/successful run instead of operation/payload.

Actions `update`, `pause`, `resume`, `cancel`, `run_now` require `id` and
`expected_revision`. Update sends only changed configuration controls, not the
read-only hashes. `run_now` accepts an optional stable `request_id`; repeating it
returns the existing occurrence rather than enqueuing another. It does not
resume a paused schedule. API authentication and browser origin/CSRF rules apply.

Both SDK clients expose `schedules()`, `schedule(id)`, `save_schedule(**controls)`
and `schedule_action(action,id,expected_revision,**controls)`.

```powershell
python -m quantlab research-schedules
python -m quantlab research-schedule-save --file reviewed-schedule.json
python -m quantlab research-schedule SCHEDULE_ID
python -m quantlab research-schedule-action resume SCHEDULE_ID --expected-revision 1
python -m quantlab worker
```

`reviewed-schedule.json` is a create/update request with its explicit payload or
saved source. No credentials belong in it. Start/end strings must include a
timezone; the service normalizes them to UTC. Resource/error policies are in the
stored schedule and underlying job receipts.
