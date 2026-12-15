"""Terminal commands and interactive research shell."""
import argparse
import getpass
import json
import shlex
import sys
import zipfile
from pathlib import Path

from .service import Service


def output(value):
    print(json.dumps(value, indent=2, allow_nan=False, ensure_ascii=False))


def _write_new_text(filename, text):
    target = Path(filename).expanduser().resolve()
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
    return target


def print_signin_requirements(service, probe=True):
    """Present the complete configured-source checklist before session work."""
    report = service.session_setup({"probe": probe})
    pending = [entry for entry in report["entries"] if entry.get("needs_attention")]
    print("Session sign-ins: " + str(len(pending)) + " pending.")
    for entry in pending:
        print("- " + entry["name"] + ": " + str(entry.get("required_action") or entry["status"]).replace("_", " "))
        if entry.get("login_url"):
            print("  " + entry["login_url"])
        if entry.get("missing_fields"):
            print("  Setup fields: " + ", ".join(entry["missing_fields"]))
        if entry.get("instructions"):
            print("  " + entry["instructions"])
    if pending:
        print("Complete provider sign-ins, then use: session-setup --check")
    return report


def configure(service, source_id, session_auth=None):
    source = service.source(source_id)
    print(f"\n{source.get('name', source_id)} [{source.get('status', 'unknown')}]")
    print("Documentation:", source.get("docs_url", ""))
    print("Terms:", source.get("terms_url", ""))
    print("Free access does not automatically include commercial redistribution rights.")
    saved = next((item for item in service.connections() if item["source_id"] == source_id), None)
    saved_names = set(saved.get("credential_names", [])) if saved else set()
    credentials = {}
    for field in source.get("credential_fields", []):
        label = field.get("label", field["name"])
        suffix = " (saved; Enter to keep): " if field["name"] in saved_names else " (required): " if field.get("required") else " (optional, blank to skip): "
        value = getpass.getpass(label + suffix) if field.get("secret", True) else input(label + suffix)
        if value.strip() or field["name"] not in saved_names:
            credentials[field["name"]] = value.strip()
    existing_permission = saved and all(saved.get("entitlement", {}).get(key) for key in ("personal_use", "storage", "display"))
    permission = existing_permission or input("Does your provider agreement permit personal research, local storage, and local display? [y/N] ").lower() == "y"
    if not permission:
        print("Source skipped; no connection saved.")
        return
    body = {"source_id": source_id, "credentials": credentials, "preserve_credentials": bool(saved), "entitlement": {"personal_use": True, "storage": True, "display": True, "redistribution": False}}
    if session_auth is not None:
        body["session_auth"] = session_auth
    output(service.save_connection(body))


def parser():
    p = argparse.ArgumentParser(prog="quantlab", description="QuantLab2 C++ research workbench")
    p.add_argument("--home", help="User-content folder (default: QUANTLAB_HOME, installed selection, or checkout .quantlab)")
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("doctor", help="Check engine and local platform")
    subs.add_parser("catalog", help="List all source integrations and setup fields")
    subs.add_parser("projects", help="List saved research projects")
    project = subs.add_parser("project", help="Open a verified research project revision")
    project.add_argument("id")
    project.add_argument("--revision", type=int)
    project_report = subs.add_parser("project-report", help="Export an offline report and evidence manifest for a saved project revision")
    project_report.add_argument("id")
    project_report.add_argument("--revision", type=int)
    project_report.add_argument("--output", help="New HTML file; its evidence manifest is saved alongside it")
    project_create = subs.add_parser("project-create", help="Create a research project from a JSON file")
    project_create.add_argument("file")
    project_revise = subs.add_parser("project-revise", help="Append an immutable project revision from a JSON file")
    project_revise.add_argument("id")
    project_revise.add_argument("file", help="JSON content including expected_revision")
    project_compare = subs.add_parser("project-compare", help="Compare parameters and outputs of linked experiments")
    project_compare.add_argument("id")
    project_compare.add_argument("--experiments", nargs="+")
    project_compare.add_argument("--revision", type=int)
    project_entities = subs.add_parser("project-entities", help="Resolve a project's curated entity-to-issuer mappings")
    project_entities.add_argument("id")
    project_entities.add_argument("--effective-date", required=True)
    project_entities.add_argument("--knowledge-as-of")
    project_entities.add_argument("--revision", type=int)
    subs.add_parser("research-schedules", help="List recurring research runs and their latest job state")
    schedule = subs.add_parser("research-schedule", help="Inspect a frozen recurring configuration and bounded job history")
    schedule.add_argument("id")
    schedule_save = subs.add_parser("research-schedule-save", help="Create or edit recurring research from an explicit JSON specification")
    schedule_save.add_argument("--file", required=True)
    schedule_action = subs.add_parser("research-schedule-action", help="Pause, resume, cancel or explicitly dispatch a recurring run")
    schedule_action.add_argument("action", choices=("pause", "resume", "cancel", "run_now"))
    schedule_action.add_argument("id")
    schedule_action.add_argument("--expected-revision", type=int, required=True)
    schedule_action.add_argument("--request-id", help="Idempotency token for an explicit run_now")
    subs.add_parser("methods", help="List research model contracts and example parameters")
    subs.add_parser("validation", help="Show latest provider and independent model evidence")
    subs.add_parser("learning", help="List the full guided tour, estimated duration and saved progress")
    subs.add_parser("manuals", help="List bundled manuals, including the case studies")
    manual = subs.add_parser("manual", help="Read a bundled manual or save its complete Markdown")
    manual.add_argument("id")
    manual.add_argument("--output", help="New file to create; existing files are never overwritten")
    subs.add_parser("export-capabilities", help="Show supported script targets and exact translation limits")
    export = subs.add_parser("export-strategy", help="Export a verified SMA backtest or an explicit SMA rule")
    export.add_argument("--target", choices=("tradingview","ibkr","questrade"), required=True)
    export_source = export.add_mutually_exclusive_group(required=True)
    export_source.add_argument("--receipt", help="Saved backtest experiment ID")
    export_source.add_argument("--file", help="JSON quantlab2.sma.v1 rule specification")
    export.add_argument("--output", help="New script filename; omit to inspect the artifact as JSON")
    signal_export = subs.add_parser("export-signals", help="Export a mapped frozen target series; no live model translation or orders")
    signal_export.add_argument("--file", required=True, help="JSON target/dataset_id/symbol/timeframe/fields selection")
    signal_export.add_argument("--output", help="New source filename; creates its .manifest.json companion")
    signin = subs.add_parser("session-setup", help="List all configured-source sign-ins and setup requirements")
    signin_action = signin.add_mutually_exclusive_group()
    signin_action.add_argument("--check", action="store_true", help="Recheck supported read-only login status")
    signin_action.add_argument("--confirm-source", help="Record a manual browser sign-in inside the current interactive shell session")
    subs.add_parser("paper-accounts",help="List persistent paper portfolios")
    paper_view=subs.add_parser("paper-account",help="Inspect positions, attribution and immutable paper ledger")
    paper_view.add_argument("id")
    paper_history=subs.add_parser("paper-history",help="Page retained valuations, events or receipts at a frozen paper revision")
    paper_history.add_argument("id")
    paper_history.add_argument("--section",choices=("valuations","events","receipts"),default="valuations")
    paper_history.add_argument("--limit",type=int,default=25)
    paper_history.add_argument("--cursor",help="Opaque current/older page cursor returned by paper-history")
    paper_action=subs.add_parser("paper",help="Create, fund, value or rebalance a paper account from explicit JSON")
    paper_group=paper_action.add_mutually_exclusive_group(required=True)
    paper_group.add_argument("--file");paper_group.add_argument("--params")
    paper_replay=subs.add_parser("paper-replay",help="Verify a frozen paper account or valuation receipt")
    paper_replay.add_argument("id");paper_replay.add_argument("--receipt",action="store_true")
    monitor=subs.add_parser("monitoring",help="Inspect, configure, evaluate or replay local health checks")
    monitor_group=monitor.add_mutually_exclusive_group()
    monitor_group.add_argument("--file");monitor_group.add_argument("--params")
    fx=subs.add_parser("fx",help="Consolidate paper currencies, inspect FX exposure or attribute fixed holdings")
    fx_group=fx.add_mutually_exclusive_group()
    fx_group.add_argument("--file");fx_group.add_argument("--params")
    fx_refresh=subs.add_parser("fx-refresh",help="Fetch seven free indicative Bank of Canada FX series using existing setup")
    fx_refresh.add_argument("--limit",type=int,default=60)
    fx_replay=subs.add_parser("fx-replay",help="Verify archived currency valuation, FX sources and paper receipts")
    fx_replay.add_argument("id")
    planning=subs.add_parser("planning",help="Plan multiple dated portfolio decisions and preview or commit only the first paper rebalance")
    planning_group=planning.add_mutually_exclusive_group()
    planning_group.add_argument("--file");planning_group.add_argument("--params")
    planning_replay=subs.add_parser("planning-replay",help="Verify archived multi-period plan, forecast assumptions and paper source lineage")
    planning_replay.add_argument("id")
    subs.add_parser("security-master",help="Inspect exact-date instrument coverage and missing history")
    subs.add_parser("universe-views",help="List saved instrument-universe receipts")
    universe=subs.add_parser("universe",help="Build a verified date-specific listing view from saved snapshots")
    universe.add_argument("date")
    universe.add_argument("--policy",choices=("retrospective","observed"),default="retrospective")
    universe.add_argument("--knowledge-as-of")
    universe.add_argument("--symbols",help="Exact comma-separated source symbols; punctuation is preserved")
    universe_view=subs.add_parser("universe-view",help="Read a page of a saved instrument view")
    universe_view.add_argument("id")
    universe_view.add_argument("--section",choices=("universe","delisted","quarantined","exceptions"),default="universe")
    universe_view.add_argument("--offset",type=int,default=0)
    universe_view.add_argument("--limit",type=int,default=100)
    universe_replay=subs.add_parser("reproduce-universe",help="Verify archived instrument code, original snapshots and exact view")
    universe_replay.add_argument("id")
    subs.add_parser("history-reports",help="List security-event and scoped coverage evidence receipts")
    events=subs.add_parser("reconcile-events",help="Validate an official/user event evidence manifest without ticker-only joins")
    events.add_argument("file",help="JSON object with manifest and optional artifacts/knowledge_as_of")
    coverage=subs.add_parser("certify-coverage",help="Check an explicit research scope against historical-master evidence")
    coverage.add_argument("file",help="JSON object with scope, bundle and optional artifacts")
    report=subs.add_parser("history-report",help="Read bounded event/coverage report pages")
    report.add_argument("id")
    report.add_argument("--section",default="events")
    report.add_argument("--offset",type=int,default=0)
    report.add_argument("--limit",type=int,default=100)
    replay_report=subs.add_parser("reproduce-history",help="Replay event/coverage checks with their archived engine and policies")
    replay_report.add_argument("id")
    resolve=subs.add_parser("resolve-history",help="Overlay reviewed issue/alias evidence onto a saved listing view")
    resolve.add_argument("view_id");resolve.add_argument("events_id")
    resolve.add_argument("--symbols",help="Exact comma-separated provider symbols")
    live = subs.add_parser("validate-sources", help="Run real API checks; missing keys stay blocked")
    live.add_argument("sources", help="Comma-separated provider IDs, at most ten per request")
    instrument = subs.add_parser("instrument", help="Dates, calendars and instrument schedules")
    instrument.add_argument("operation")
    instrument.add_argument("--params",default="{}")
    script = subs.add_parser("script", help="Run Python in a bounded no-network Docker container")
    script.add_argument("file")
    script.add_argument("--input",help="JSON input file; mounted read-only with the script only")
    script.add_argument("--timeout",type=int,default=10)
    subs.add_parser("scripts",help="List isolated script receipts")
    runtime = subs.add_parser("research-runtime", help="Inspect or explicitly build the isolated research environment")
    runtime.add_argument("--build", action="store_true")
    for command in ("research-save", "research-execute"):
        research = subs.add_parser(command, help="Save or execute Python, C++ or SQL research against frozen inputs")
        research.add_argument("file")
        research.add_argument("--language", choices=("python", "cpp", "sql"), default="python")
        research.add_argument("--name")
        research.add_argument("--input", help="JSON parameter file")
        research.add_argument("--dataset", action="append", default=[], help="Saved dataset ID; repeat to select more")
        research.add_argument("--asset", action="append", default=[], help="Selected retained file/image dataset ID, optionally followed by :filename")
        research.add_argument("--timeout", type=int, default=30)
    subs.add_parser("research-scripts", help="List saved code and runs without full logs")
    subs.add_parser("custom-nodes", help="Discover Python and C++ functions without executing their files")
    subs.add_parser("custom-node-import", help="Import a .py or .cpp file into the selected user folder").add_argument("file")
    subs.add_parser("custom-node-run", help="Execute a pinned custom-function JSON request in the isolated runtime").add_argument("file")
    subs.add_parser("custom-node-result", help="Inspect retained outputs without executing code").add_argument("id")
    source_export = subs.add_parser("research-export", help="Export exact retained source and its frozen input manifest")
    source_export.add_argument("id")
    source_export.add_argument("--output", help="New source filename; omit to inspect the complete export as JSON")
    source_export.add_argument("--manifest-output", help="New manifest filename; requires --output")
    document = subs.add_parser("extract-document", help="Extract text/spans from a retained PDF, HTML or UTF-8 document")
    document.add_argument("id")
    document.add_argument("--start-page", type=int, default=1, help="First PDF page, numbered from 1")
    document.add_argument("--max-pages", type=int, default=100, help="At most 100 PDF pages per extraction")
    raster = subs.add_parser("raster-features", help="Extract a band summary or calibrated NDVI without custom code")
    raster.add_argument("--file", required=True, help="JSON raster feature request")
    for command in ("extracted-document", "reproduce-document", "raster-feature", "reproduce-raster-feature"):
        subs.add_parser(command).add_argument("id")
    for command in ("research-script", "research-script-reproduce"):
        research = subs.add_parser(command)
        research.add_argument("id")
    download = subs.add_parser("research-artifact", help="Copy a retained artifact to a new file")
    download.add_argument("script_id")
    download.add_argument("artifact_id")
    download.add_argument("--output", required=True)
    publish = subs.add_parser("research-publish", help="Publish a retained table or image as a dataset")
    publish.add_argument("script_id")
    publish.add_argument("artifact_id")
    publish.add_argument("--name")
    publish.add_argument("--column-types", default="{}", help='Explicit CSV types, e.g. {"feature":"number"}; other columns remain text')
    publish.add_argument("--availability-policy", choices=("unknown", "user_asserted"), default="unknown")
    subs.add_parser("jobs",help="List durable local jobs and attempts")
    job = subs.add_parser("job",help="Inspect one job's input, result and retained attempts")
    job.add_argument("id")
    queue = subs.add_parser("queue",help="Schedule a research action while the service or worker runs")
    queue.add_argument("--file",required=True,help="JSON with action, payload, optional run_at and max_attempts")
    worker = subs.add_parser("worker",help="Run durable jobs without opening the dashboard")
    worker.add_argument("--once",action="store_true",help="Execute at most one due job")
    ltick = subs.add_parser("listener-tick", help="Evaluate all due signal listeners and fire Windows notifications")
    ltick.add_argument("--force", action="store_true", help="Evaluate all enabled listeners immediately")
    ltick.add_argument("--no-notify", action="store_true", help="Suppress Windows toast notifications")
    ldaemon = subs.add_parser("listener-daemon", help="Run the background signal listener polling loop")
    ldaemon.add_argument("--interval", type=float, default=15.0, help="Seconds between poll checks")
    cancel = subs.add_parser("cancel-job")
    cancel.add_argument("id")
    setup = subs.add_parser("setup", help="Configure provider keys interactively or import an API setup file")
    setup.add_argument("--config", help="Import a quantlab2.setup.v1 JSON config and its optional local environment file")
    setup.add_argument("--dry-run", action="store_true", help="Validate a setup config without saving credentials or settings")
    conn = subs.add_parser("connect", help="Configure a source using masked key prompts")
    conn.add_argument("--session-login-url", help="Declare a browser sign-in URL for this source or custom feed")
    conn.add_argument("--session-instructions", default="", help="Manual sign-in steps; never enter credentials here")
    conn.add_argument("source_id")
    subs.add_parser("connections")
    forget = subs.add_parser("disconnect")
    forget.add_argument("source_id")
    fetch = subs.add_parser("fetch")
    fetch.add_argument("source_id")
    fetch.add_argument("--params", default="{}", help="JSON provider parameters; use catalog sample_params")
    fetch.add_argument("--name")
    imp = subs.add_parser("import-csv")
    imp.add_argument("file")
    imp.add_argument("--name", default="CSV import")
    file_import = subs.add_parser("import-file", help="Retain original table, image, document or UTF-8 file bytes without running code")
    file_import.add_argument("file")
    file_import.add_argument("--name")
    file_import.add_argument("--media-type")
    file_import.add_argument("--column-types", default="{}", help="Explicit CSV column type JSON")
    file_import.add_argument("--clock-columns", default="{}", help="Map event_time and available_at to exact input columns or nested paths")
    file_import.add_argument("--availability-policy", choices=("unknown", "user_asserted"), default="unknown")
    file_import.add_argument("--simulated", action="store_true")
    file_download = subs.add_parser("research-file", help="Download exact retained original file bytes to a new file")
    file_download.add_argument("id")
    file_download.add_argument("--output", required=True)
    text_features = subs.add_parser("text-features", help="Preview deterministic news/text evidence or publish explicitly reviewed numeric features")
    text_features.add_argument("--file", required=True, help="JSON preview or reviewed-publication specification; no custom code")
    imp_json = subs.add_parser("import-json", help="Import typed JSON records including revisions, macro levels and explicit delistings")
    imp_json.add_argument("file")
    imp_json.add_argument("--name", default="JSON observations")
    subs.add_parser("datasets")
    ds = subs.add_parser("dataset")
    ds.add_argument("id")
    ds.add_argument("--as-of", help="ISO timestamp with timezone; excludes unknown publication times")
    prepare = subs.add_parser("research-prepare", help="Save deterministic research transforms with frozen source lineage")
    prepare.add_argument("--file", required=True, help="JSON preparation specification")
    prepared = subs.add_parser("research-get", help="Open and verify a prepared research dataset")
    prepared.add_argument("id")
    preparation_replay = subs.add_parser("research-reproduce", help="Reproduce a saved preparation without provider requests")
    preparation_replay.add_argument("id")
    run = subs.add_parser("run", help="Run a C++ method and store its reproducibility receipt")
    run.add_argument("method", help="Model ID; use methods to inspect available contracts")
    group = run.add_mutually_exclusive_group()
    group.add_argument("--params", default="{}")
    group.add_argument("--file", help="JSON parameter file")
    run.add_argument("--dataset")
    run.add_argument("--symbols", help="Comma-separated columns in desired order")
    run.add_argument("--value-field", default="close", help="Observation field; use value for macro level-series models")
    run.add_argument("--as-of")
    run.add_argument("--hypothesis", default="")
    run.add_argument("--expiry",help="Exact ISO expiry for a bound Deribit calibration; default is earliest eligible")
    run.add_argument("--surface-selection",default="{}",help="JSON deterministic multi-expiry quote/holdout selection controls")
    run.add_argument("--surface-fit",help="Accepted calibration ID to bind a surface query of the same family")
    run.add_argument("--dated-trade",help="JSON file with valuation instant/date and dated rate legs")
    run.add_argument("--rate-selection",default="{}",help="JSON currency, valuation_time/date and optional bound Eris maturity limit; anchors supplied quote calibration")
    run.add_argument("--rate-curve-fit",help="Accepted dated curve calibration to use for a rate valuation")
    run.add_argument("--fixing-datasets",help="Comma-separated official or declared imported fixing snapshot IDs")
    run.add_argument("--research-selection", help="JSON file with an explicit research dataset and field/clock mappings")
    subs.add_parser("experiments")
    pipeline = subs.add_parser("pipeline", help="Run model or mixed fetch/prepare/code/publish/model steps with prior-step references")
    pipeline.add_argument("--file", required=True)
    subs.add_parser("workflows")
    workflow = subs.add_parser("workflow")
    workflow.add_argument("id")
    replay_workflow = subs.add_parser("reproduce-workflow", help="Reproduce a retained mixed research workflow without provider refetches")
    replay_workflow.add_argument("id")
    subs.add_parser("graphs", help="List saved visual research graphs")
    subs.add_parser("graph-capabilities", help="Inspect node operations, ports and limits")
    for command in ("graph-create", "graph-validate", "graph-import"):
        subs.add_parser(command).add_argument("--file", required=True)
    graph_compile = subs.add_parser("graph-compile", help="Validate and compile a graph without running it")
    graph_compile.add_argument("--file", required=True)
    graph_compile.add_argument("--node")
    for command in ("graph", "graph-export"):
        graph = subs.add_parser(command)
        graph.add_argument("id")
        graph.add_argument("--revision", type=int)
        if command == "graph-export":
            graph.add_argument("--output", help="New JSON export filename; omit for terminal output")
    graph_save = subs.add_parser("graph-save", help="Save a new graph revision against an exact prior identity")
    graph_save.add_argument("id")
    graph_save.add_argument("--file", required=True)
    graph_save.add_argument("--expected-revision", required=True, type=int)
    graph_save.add_argument("--expected-hash", required=True)
    graph_run = subs.add_parser("graph-run", help="Run a saved graph or a selected node through the existing research engine")
    graph_run.add_argument("id")
    graph_run.add_argument("--revision", type=int)
    graph_run.add_argument("--expected-hash")
    graph_run.add_argument("--node")
    graph_run.add_argument("--saved-inputs", help="Verified previous graph-run ID from the same saved revision")
    graph_run.add_argument("--queue", action="store_true", help="Queue the exact saved revision and return its job ID")
    subs.add_parser("graph-run-receipt").add_argument("id")
    subs.add_parser("graph-runs", help="List verified outcomes for a saved graph").add_argument("id")
    inspect = subs.add_parser("inspect-data", help="Inspect dataset timestamp, revision and coverage quality")
    inspect.add_argument("id")
    exp = subs.add_parser("experiment")
    exp.add_argument("id")
    rep = subs.add_parser("reproduce")
    rep.add_argument("id")
    subs.add_parser("demo", help="Create explicitly simulated tutorial prices")
    server = subs.add_parser("serve", help="Start internal loopback backend for the QuantLab2 Desktop shell")
    server.add_argument("--port", type=int, default=8765)
    subs.add_parser("token", help="Show API bearer token for an authorized client; keep private")
    subs.add_parser("shell", help="Interactive QuantLab research terminal")
    backup = subs.add_parser("backup", help="Consistent SQLite backup plus immutable snapshots")
    backup.add_argument("destination", help="New .zip file; existing files are preserved")
    restore = subs.add_parser("restore", help="Verify a backup and recover into a new state directory")
    restore.add_argument("archive", help="Verified state backup ZIP")
    restore.add_argument("--destination", required=True, help="New state directory; existing directories are preserved")
    return p


def execute(args):
    command = args.command
    if command == "restore":
        from .backup import restore
        output(restore(args.archive,args.destination))
        return
    service = Service(args.home)
    if command == "doctor":
        output(service.health())
    elif command == "catalog":
        output(service.catalog())
    elif command == "projects":
        output(service.projects())
    elif command == "project":
        output(service.project(args.id, args.revision))
    elif command == "project-report":
        report = service.project_report(args.id, args.revision)
        if args.output:
            target = Path(args.output).expanduser().resolve()
            manifest_target = target.with_name(target.name + ".manifest.json")
            if target.exists() or manifest_target.exists():
                raise ValueError("Choose new output files; existing reports are preserved")
            with target.open("xb") as stream:
                stream.write(report["content"].encode("utf-8"))
            with manifest_target.open("xb") as stream:
                stream.write(report["manifest_json"].encode("utf-8"))
            output({"file": str(target), "manifest_file": str(manifest_target), "sha256": report["sha256"], "metadata": report["metadata"]})
        else:
            output(report)
    elif command == "project-create":
        output(service.projects(json.loads(Path(args.file).read_text(encoding="utf-8-sig"))))
    elif command == "project-revise":
        output(service.revise_project(args.id, json.loads(Path(args.file).read_text(encoding="utf-8-sig"))))
    elif command == "project-compare":
        output(service.compare_project(args.id, {"experiment_ids": args.experiments, "revision": args.revision}))
    elif command == "project-entities":
        output(service.project_entities(args.id, {"effective_date": args.effective_date, "knowledge_as_of": args.knowledge_as_of, "revision": args.revision}))
    elif command == "research-schedules":
        output(service.schedules())
    elif command == "research-schedule":
        output(service.schedule(args.id))
    elif command == "research-schedule-save":
        body = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
        output(service.schedules({"action": "create", **body}))
    elif command == "research-schedule-action":
        output(service.schedules({"action": args.action, "id": args.id, "expected_revision": args.expected_revision,
                                  **({"request_id": args.request_id} if args.request_id is not None else {})}))
    elif command == "validation":
        output(service.validation_status())
    elif command == "session-setup":
        output(service.session_setup({"confirm_source_id": args.confirm_source} if args.confirm_source else {"probe": args.check}))
    elif command == "paper-accounts":
        output(service.paper_accounts())
    elif command == "paper-account":
        output(service.paper_account(args.id))
    elif command == "paper-history":
        output(service.paper_history(args.id,args.section,args.limit,args.cursor))
    elif command == "paper":
        output(service.paper(json.loads(Path(args.file).read_text(encoding="utf-8-sig") if args.file else args.params)))
    elif command == "paper-replay":
        output(service.paper_replay({"receipt_id" if args.receipt else "account_id":args.id}))
    elif command == "monitoring":
        body=json.loads(Path(args.file).read_text(encoding="utf-8-sig") if args.file else args.params) if args.file or args.params else None
        output(service.monitoring(body) if body is not None else service.monitoring_status())
    elif command == "fx":
        body=json.loads(Path(args.file).read_text(encoding="utf-8-sig") if args.file else args.params) if args.file or args.params else None
        output(service.fx(body) if body is not None else service.fx_status())
    elif command == "fx-refresh":
        output(service.fx({"action":"refresh","limit":args.limit}))
    elif command == "fx-replay":
        output(service.fx({"action":"replay","id":args.id}))
    elif command == "planning":
        body=json.loads(Path(args.file).read_text(encoding="utf-8-sig") if args.file else args.params) if args.file or args.params else None
        output(service.planning(body) if body is not None else service.planning_status())
    elif command == "planning-replay":
        output(service.planning({"action":"replay","id":args.id}))
    elif command == "security-master":
        output(service.security_inventory())
    elif command == "universe-views":
        output(service.store.security_views())
    elif command == "universe":
        output(service.universe({"effective_date":args.date,"policy":args.policy,"knowledge_as_of":args.knowledge_as_of,"symbols":args.symbols.split(",") if args.symbols else None}))
    elif command == "universe-view":
        output(service.security_view(args.id,args.section,args.offset,args.limit))
    elif command == "reproduce-universe":
        output(service.reproduce_security_view(args.id))
    elif command == "history-reports":
        output(service.store.reference_reports())
    elif command in {"reconcile-events","certify-coverage"}:
        path=Path(args.file)
        if path.stat().st_size>8*1024*1024:raise ValueError("History import exceeds 8 MiB")
        body=json.loads(path.read_text(encoding="utf-8-sig"))
        output(service.reconcile_events(body) if command=="reconcile-events" else service.certify_coverage(body))
    elif command == "history-report":
        output(service.reference_report(args.id,args.section,args.offset,args.limit))
    elif command == "reproduce-history":
        output(service.reproduce_reference_report(args.id))
    elif command == "resolve-history":
        output(service.resolve_history({"view_id":args.view_id,"events_id":args.events_id,"symbols":args.symbols.split(",") if args.symbols else None}))
    elif command == "validate-sources":
        output(service.validate_sources({"sources":args.sources.split(",")}))
    elif command == "instrument":
        output(service.instrument({"operation":args.operation,"params":json.loads(args.params)}))
    elif command == "script":
        output(service.script({"script":Path(args.file).read_text(encoding="utf-8"),"inputs":json.loads(Path(args.input).read_text(encoding="utf-8")) if args.input else None,"timeout_seconds":args.timeout}))
    elif command == "scripts":
        output(service.store.scripts())
    elif command == "research-runtime":
        output(service.research_runtime({"action": "build"} if args.build else None))
    elif command in {"research-save", "research-execute"}:
        body = {"code": Path(args.file).read_text(encoding="utf-8-sig"), "language": args.language,
                "inputs": json.loads(Path(args.input).read_text(encoding="utf-8-sig")) if args.input else None,
                "dataset_ids": args.dataset, "asset_selections": [], "timeout_seconds": args.timeout}
        if args.name is not None:
            body["name"] = args.name
        for selected in args.asset:
            identifier, separator, name = selected.partition(":")
            body["asset_selections"].append({"dataset_id": identifier, **({"name": name} if separator else {})})
        output(service.save_research_script(body) if command == "research-save" else service.run_research_script(body))
    elif command == "research-scripts":
        output(service.research_scripts())
    elif command == "custom-nodes":
        output(service.custom_nodes())
    elif command == "custom-node-import":
        source = Path(args.file)
        if source.stat().st_size > 256 * 1024:
            raise ValueError("Custom-node source exceeds 256 KiB")
        output(service.import_custom_node({"filename": source.name, "code": source.read_text(encoding="utf-8-sig")}))
    elif command == "custom-node-run":
        source = Path(args.file)
        if source.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("Custom-node request exceeds 2 MiB")
        output(service.run_custom_node(json.loads(source.read_text(encoding="utf-8-sig"))))
    elif command == "custom-node-result":
        output(service.custom_node_result(args.id))
    elif command == "research-script":
        output(service.research_script(args.id))
    elif command == "research-export":
        artifact = service.export_research_script(args.id)
        if args.manifest_output and not args.output:
            raise ValueError("--manifest-output requires --output")
        if args.output:
            target = Path(args.output)
            manifest_target = Path(args.manifest_output) if args.manifest_output else target.with_name(target.name + ".manifest.json")
            if target.resolve() == manifest_target.resolve() or target.exists() or manifest_target.exists():
                raise ValueError("Choose two distinct new output filenames")
            with target.open("xb") as stream:
                stream.write(artifact["content"].encode("utf-8"))
            with manifest_target.open("xb") as stream:
                stream.write(artifact["manifest_json"].encode("utf-8"))
            output({"output": str(target.resolve()), "manifest_output": str(manifest_target.resolve()), "sha256": artifact["sha256"], "manifest": artifact["manifest"]})
        else:
            output(artifact)
    elif command == "research-script-reproduce":
        output(service.reproduce_research_script(args.id))
    elif command == "research-artifact":
        item, data = service.research_artifact(args.script_id, args.artifact_id)
        with Path(args.output).open("xb") as stream:
            stream.write(data)
        output({"output": str(Path(args.output).resolve()), "sha256": item["sha256"], "bytes": len(data)})
    elif command == "research-publish":
        output(service.publish_research_artifact({"script_id": args.script_id, "artifact_id": args.artifact_id,
               "availability_policy": args.availability_policy, "column_types": json.loads(args.column_types), **({"name": args.name} if args.name is not None else {})}))
    elif command in {"jobs","job","queue","worker","cancel-job"}:
        from .jobs import Jobs
        jobs = Jobs(service.store)
        if command == "jobs":
            output(jobs.list())
        elif command == "job":
            output(jobs.get(args.id))
        elif command == "queue":
            output(jobs.enqueue(json.loads(Path(args.file).read_text(encoding="utf-8"))))
        elif command == "cancel-job":
            output(jobs.cancel(args.id))
        elif args.once:
            output(jobs.run_next(service))
        else:
            import time
            from .monitoring import start_worker as start_monitoring
            monitor_stop=start_monitoring(service)
            print("QuantLab2 local job worker; Ctrl+C stops. Schedules run only while a worker or service is running.")
            try:
                while True:
                    if jobs.run_next(service) is None:time.sleep(1)
            finally:monitor_stop.set()
    elif command == "learning":
        output(service.learning())
    elif command == "manuals":
        output(service.learning()["manuals"])
    elif command == "manual":
        document=service.learning_manual(args.id)
        if args.output:
            target=_write_new_text(args.output,document['markdown'])
            output({'manual':document['id'],'file':str(target),'bytes':target.stat().st_size})
        else:output(document)
    elif command == "export-capabilities":
        output(service.export_capabilities())
    elif command == "export-strategy":
        body={'target':args.target}
        if args.receipt:body['receipt_id']=args.receipt
        else:body['spec']=json.loads(Path(args.file).read_text(encoding='utf-8-sig'))
        artifact=service.strategy_export(body)
        if args.output:
            target=_write_new_text(args.output,artifact['content'])
            output({k:v for k,v in artifact.items() if k!='content'}|{'file':str(target)})
        else:output(artifact)
    elif command == "export-signals":
        artifact = service.signal_export(json.loads(Path(args.file).read_text(encoding='utf-8-sig')))
        if args.output:
            target = Path(args.output).expanduser().resolve()
            manifest_path = target.with_name(target.name + '.manifest.json')
            if target.exists() or manifest_path.exists():
                raise ValueError("Choose new output files; existing exports are preserved")
            with target.open('xb') as stream:
                stream.write(artifact['content'].encode('utf-8'))
            with manifest_path.open('xb') as stream:
                stream.write(artifact['manifest_json'].encode('utf-8'))
            output({key:value for key,value in artifact.items() if key!='content'} | {'file':str(target),'manifest_file':str(manifest_path)})
        else:
            output(artifact)
    elif command == "import-file":
        from .research_files import MAX_BYTES
        path = Path(args.file)
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        output(service.import_research_file(data, path.name, name=args.name, media_type=args.media_type,
            column_types=json.loads(args.column_types), clock_columns=json.loads(args.clock_columns),
            availability_policy=args.availability_policy, simulated=args.simulated))
    elif command == "research-file":
        info, data = service.research_file(args.id)
        path = Path(args.output).expanduser().resolve()
        with path.open("xb") as stream:
            stream.write(data)
        output({"dataset_id": args.id, "file": str(path), "bytes": len(data), "sha256": info["sha256"]})
    elif command == "extract-document":
        output(service.extract_document({"dataset_id": args.id, "start_page": args.start_page, "max_pages": args.max_pages}))
    elif command == "extracted-document":
        output(service.extracted_document(args.id))
    elif command == "reproduce-document":
        output(service.reproduce_document(args.id))
    elif command == "raster-features":
        output(service.raster_features(json.loads(Path(args.file).read_text(encoding="utf-8-sig"))))
    elif command == "raster-feature":
        output(service.raster_feature(args.id))
    elif command == "reproduce-raster-feature":
        output(service.reproduce_raster_features(args.id))
    elif command == "text-features":
        output(service.text_features(json.loads(Path(args.file).read_text(encoding="utf-8-sig"))))
    elif command == "methods":
        from .native import definitions
        output(definitions())
    elif command == "setup":
        if args.config:
            from .setup_config import import_file
            result=import_file(service,args.config,dry_run=args.dry_run)
            output(result)
            if not args.dry_run and (result.get("error") or not result.get("setup_complete")):
                raise RuntimeError("Configuration import did not finish; review the safe result and resume setup")
            return
        if args.dry_run:
            raise ValueError("--dry-run requires --config")
        for source in service.catalog():
            print(f"{source.get('id', source.get('source_id')):24} {source.get('status', ''):14} {source.get('name', '')}")
        print("Select sources to connect now. Every selected source prompts for its required/free-tier keys.")
        selected = input("Source IDs (comma separated; blank to defer): ")
        for source_id in filter(None, (s.strip() for s in selected.split(","))):
            configure(service, source_id)
        service.store.set_setting("setup_complete", True)
        print("Setup saved. Unselected providers remain unconfigured. Use connect SOURCE later.")
    elif command == "connect":
        session_auth = {"auth_kind": "browser_session", "session_login_url": args.session_login_url, "manual_instructions": args.session_instructions} if args.session_login_url else None
        if args.session_instructions and not args.session_login_url:
            raise ValueError("--session-instructions requires --session-login-url")
        configure(service, args.source_id, session_auth)
    elif command == "disconnect":
        service.remove_connection(args.source_id)
        output({"removed": args.source_id})
    elif command == "connections":
        output(service.connections())
    elif command == "fetch":
        output(service.fetch({"source_id": args.source_id, "params": json.loads(args.params), "name": args.name}))
    elif command == "import-csv":
        output(service.import_csv(Path(args.file).read_text(encoding="utf-8-sig"), args.name))
    elif command == "import-json":
        records = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
        output(service.import_records(records, args.name))
    elif command == "datasets":
        output(service.store.datasets())
    elif command == "dataset":
        output(service.store.dataset(args.id, args.as_of))
    elif command == "research-prepare":
        output(service.prepare(json.loads(Path(args.file).read_text(encoding="utf-8-sig"))))
    elif command == "research-get":
        output(service.prepared(args.id))
    elif command == "research-reproduce":
        output(service.reproduce_prepared(args.id))
    elif command == "run":
        params = json.loads(Path(args.file).read_text() if args.file else args.params)
        output(service.run({"method": args.method, "params": params, "dataset_id": args.dataset, "as_of": args.as_of, "hypothesis": args.hypothesis, "symbols": [s.strip() for s in args.symbols.split(",")] if args.symbols else None, "value_field": args.value_field,"calibration_expiry":args.expiry,"surface_selection":json.loads(args.surface_selection),"surface_fit_id":args.surface_fit,"dated_trade":json.loads(Path(args.dated_trade).read_text(encoding="utf-8-sig")) if args.dated_trade else None,"rate_selection":json.loads(args.rate_selection),"rate_curve_fit_id":args.rate_curve_fit,"fixing_dataset_ids":[item.strip() for item in args.fixing_datasets.split(",") if item.strip()] if args.fixing_datasets else [],"research_selection":json.loads(Path(args.research_selection).read_text(encoding="utf-8-sig")) if args.research_selection else None}))
    elif command == "experiments":
        output(service.store.experiments())
    elif command == "pipeline":
        output(service.pipeline(json.loads(Path(args.file).read_text(encoding="utf-8"))))
    elif command == "workflows":
        output(service.store.workflows())
    elif command == "workflow":
        output(service.workflow(args.id))
    elif command == "reproduce-workflow":
        output(service.reproduce_pipeline(args.id))
    elif command == "graphs":
        output(service.research_graphs())
    elif command == "graph-capabilities":
        output(service.graph_capabilities())
    elif command in {"graph-create", "graph-validate", "graph-compile", "graph-import"}:
        document = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
        if command == "graph-create":
            result = service.research_graphs(document)
        elif command == "graph-validate":
            result = service.validate_graph(document)
        elif command == "graph-compile":
            result = service.compile_graph(document, args.node)
        else:
            result = service.import_graph(document)
        output(result)
    elif command == "graph":
        output(service.research_graph(args.id, args.revision))
    elif command == "graph-save":
        output(service.revise_research_graph(args.id, {"graph": json.loads(Path(args.file).read_text(encoding="utf-8-sig")),
            "expected_revision": args.expected_revision, "expected_receipt_hash": args.expected_hash}))
    elif command == "graph-export":
        document = service.export_graph(args.id, args.revision)
        if args.output:
            target = _write_new_text(args.output, json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
            output({"path": str(target), "export_hash": document["export_hash"]})
        else:
            output(document)
    elif command == "graph-run":
        payload = {"graph_id": args.id}
        if args.revision is not None:
            payload["revision"] = args.revision
        if args.expected_hash:
            payload["expected_receipt_hash"] = args.expected_hash
        if args.node:
            payload["node_id"] = args.node
        if args.saved_inputs:
            payload.update(dependency_mode="saved_inputs", previous_run_id=args.saved_inputs)
        if args.queue:
            saved = service.research_graph(args.id, args.revision)["receipt"]
            if args.expected_hash and saved["receipt_hash"] != args.expected_hash:
                raise ValueError("Saved graph identity changed; reopen before queueing")
            payload.update(revision=saved["revision"], expected_receipt_hash=saved["receipt_hash"])
            output(service.queue({"action": "graph_run", "payload": payload}))
        else:
            output(service.graph_run(payload))
    elif command == "graph-run-receipt":
        output(service.graph_run_receipt(args.id))
    elif command == "graph-runs":
        output(service.graph_runs(args.id))
    elif command == "inspect-data":
        from .data_engineering import inspect_records
        output(inspect_records(service.store.dataset(args.id)["records"]))
    elif command == "experiment":
        output(service.store.experiment(args.id))
    elif command == "reproduce":
        output(service.reproduce(args.id))
    elif command == "demo":
        output(service.demo()["dataset"])
    elif command == "token":
        from .server import api_token
        print(api_token(service.store))
    elif command == "serve":
        from .server import serve
        serve(args.port, args.home)
    elif command == "listener-tick":
        output(service.tick_listeners(notify=not args.no_notify, force=bool(args.force)))
    elif command == "listener-daemon":
        from . import listeners
        listeners.run_daemon_loop(service.store.home, interval=args.interval)
    elif command == "backup":
        from .backup import create
        output(create(service.store,args.destination))
    elif command == "shell":
        service.start_ibkr_gateway()
        print_signin_requirements(service)
        print("QuantLab2 research shell. help lists commands; exit leaves. JSON parameters need single quotes.")
        while True:
            try:
                line = input("quantlab> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if line in {"exit", "quit"}:
                break
            if line == "help":
                parser().print_help()
            elif line:
                try:
                    parsed = parser().parse_args(shlex.split(line))
                    parsed.home = str(service.store.home)
                    if parsed.command == "shell":
                        print("Already in research shell.")
                    else:
                        execute(parsed)
                except SystemExit:
                    pass
                except Exception as exc:
                    print("Error:", exc, file=sys.stderr)


def main(argv=None):
    try:
        # Console entry points also write UTF-8 when Windows redirects an ANSI pipe.
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if callable(reconfigure):
                reconfigure(encoding="utf-8", errors="strict")
        execute(parser().parse_args(argv))
        return 0
    except (ValueError, KeyError, RuntimeError, OSError) as exc:
        print("QuantLab2:", exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
