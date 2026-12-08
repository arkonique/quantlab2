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
    p.add_argument("--home", help="Local state directory (default .quantlab)")
    subs = p.add_subparsers(dest="command", required=True)
    subs.add_parser("doctor", help="Check engine and local platform")
    subs.add_parser("catalog", help="List all source integrations and setup fields")
    subs.add_parser("methods", help="List research model contracts and example parameters")
    subs.add_parser("validation", help="Show latest provider and independent model evidence")
    subs.add_parser("learning", help="List the full guided tour, estimated duration and saved progress")
    subs.add_parser("manuals", help="List bundled user, research, reference and limitations manuals")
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
    subs.add_parser("jobs",help="List durable local jobs and attempts")
    job = subs.add_parser("job",help="Inspect one job's input, result and retained attempts")
    job.add_argument("id")
    queue = subs.add_parser("queue",help="Schedule a research action while the service or worker runs")
    queue.add_argument("--file",required=True,help="JSON with action, payload, optional run_at and max_attempts")
    worker = subs.add_parser("worker",help="Run durable jobs without opening the dashboard")
    worker.add_argument("--once",action="store_true",help="Execute at most one due job")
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
    imp_json = subs.add_parser("import-json", help="Import typed JSON records including revisions, macro levels and explicit delistings")
    imp_json.add_argument("file")
    imp_json.add_argument("--name", default="JSON observations")
    subs.add_parser("datasets")
    ds = subs.add_parser("dataset")
    ds.add_argument("id")
    ds.add_argument("--as-of", help="ISO timestamp with timezone; excludes unknown publication times")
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
    subs.add_parser("experiments")
    pipeline = subs.add_parser("pipeline", help="Run a sequential model pipeline with prior-step output references")
    pipeline.add_argument("--file", required=True)
    subs.add_parser("workflows")
    workflow = subs.add_parser("workflow")
    workflow.add_argument("id")
    inspect = subs.add_parser("inspect-data", help="Inspect dataset timestamp, revision and coverage quality")
    inspect.add_argument("id")
    exp = subs.add_parser("experiment")
    exp.add_argument("id")
    rep = subs.add_parser("reproduce")
    rep.add_argument("id")
    subs.add_parser("demo", help="Create explicitly simulated tutorial prices")
    server = subs.add_parser("serve", help="Start local dashboard and authenticated REST service")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument("--open", action="store_true", help="Open the authenticated dashboard in your default browser")
    subs.add_parser("token", help="Show API bearer token for an authorized client; keep private")
    subs.add_parser("shell", help="Interactive QuantLab research terminal")
    backup = subs.add_parser("backup", help="Consistent SQLite backup plus immutable snapshots")
    backup.add_argument("destination", help="New .zip file; existing files are preserved")
    return p


def execute(args):
    service = Service(args.home)
    command = args.command
    if command == "doctor":
        output(service.health())
    elif command == "catalog":
        output(service.catalog())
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
    elif command == "run":
        params = json.loads(Path(args.file).read_text() if args.file else args.params)
        output(service.run({"method": args.method, "params": params, "dataset_id": args.dataset, "as_of": args.as_of, "hypothesis": args.hypothesis, "symbols": [s.strip() for s in args.symbols.split(",")] if args.symbols else None, "value_field": args.value_field,"calibration_expiry":args.expiry,"surface_selection":json.loads(args.surface_selection),"surface_fit_id":args.surface_fit,"dated_trade":json.loads(Path(args.dated_trade).read_text(encoding="utf-8-sig")) if args.dated_trade else None,"rate_selection":json.loads(args.rate_selection),"rate_curve_fit_id":args.rate_curve_fit,"fixing_dataset_ids":[item.strip() for item in args.fixing_datasets.split(",") if item.strip()] if args.fixing_datasets else []}))
    elif command == "experiments":
        output(service.store.experiments())
    elif command == "pipeline":
        output(service.pipeline(json.loads(Path(args.file).read_text(encoding="utf-8"))))
    elif command == "workflows":
        output(service.store.workflows())
    elif command == "workflow":
        output(service.store.workflow(args.id))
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
        serve(args.port, args.home, args.open)
    elif command == "backup":
        import sqlite3
        import tempfile
        from contextlib import closing
        destination = Path(args.destination)
        with tempfile.TemporaryDirectory(prefix="quantlab-backup-") as temporary:
            snapshot = Path(temporary) / "registry.sqlite3"
            with service.store.connect() as source, closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
            with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED) as archive:
                archive.write(snapshot, "registry.sqlite3")
                for blob in sorted((service.store.home / "blobs").glob("*.json")):
                    archive.write(blob, "blobs/" + blob.name)
                for engine in sorted((service.store.home / "engines").iterdir()):
                    if engine.is_file() and not engine.name.startswith("."):
                        archive.write(engine, "engines/" + engine.name)
                for evidence in sorted((service.store.home / "evidence").glob("*/*.json")):
                    archive.write(evidence,evidence.relative_to(service.store.home).as_posix())
            with zipfile.ZipFile(destination) as archive:
                failed = archive.testzip()
                if failed:
                    raise RuntimeError("Backup validation failed: " + failed)
        output({"backup": str(destination.resolve()), "verified": True, "note": "DPAPI credentials restore only for the same Windows account/machine; reconfigure keys on other machines."})
    elif command == "shell":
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
        execute(parser().parse_args(argv))
        return 0
    except (ValueError, KeyError, RuntimeError, OSError) as exc:
        print("QuantLab2:", exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
