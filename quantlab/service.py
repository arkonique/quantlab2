"""Application operations shared by terminal and HTTP clients."""
import csv
import hashlib
import io
import math
import random
import re
import json
import platform
import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__, native
from .store import ROOT, Store, canonical, digest, utcnow


def _serialization_identity():
    return hashlib.sha256((inspect.getsource(canonical)+inspect.getsource(digest)).encode()).hexdigest()


class _FrozenSnapshots:
    """Replay metadata is frozen; source content is verified by its own hashes."""
    def __init__(self,store,metadata):
        self.store=store
        self.metadata={item["id"]:item for item in metadata}
        self.loaded={}

    def datasets(self):
        return list(self.metadata.values())

    def dataset(self,identifier):
        if identifier in self.loaded:return self.loaded[identifier]
        metadata=self.metadata[identifier]
        self.store.read_blob(metadata["raw_hash"])
        result={"dataset":metadata,"records":self.store.read_blob(metadata["records_hash"])}
        if metadata.get("quarantine_hash"):
            result["quarantined_records"]=self.store.read_blob(metadata["quarantine_hash"])
        self.loaded[identifier]=result
        return result

    def blob(self,value):
        return self.store.blob(value)


class Service:
    def __init__(self, home=None):
        self.store = Store(home)

    def catalog(self):
        from .connectors import catalog
        from .reference_data import definitions
        return [source for source in catalog() + definitions()
                if source.get("status") in {"implemented", "configurable"}]

    def prepare(self, body):
        from .research_data import prepare
        return prepare(self.store, body)

    def traffic_setup(self):
        from .traffic_setup import metadata
        return metadata(self.catalog())

    def prepared(self, identifier):
        from .research_data import get
        return get(self.store, identifier)

    def reproduce_prepared(self, identifier):
        from .research_data import reproduce
        return reproduce(self.store, identifier)

    def plots(self, body=None):
        from .plots import list_plots, save
        return list_plots(self.store) if body is None else save(self.store, body)

    def plot(self, identifier):
        from .plots import get
        return get(self.store, identifier)

    def projects(self, body=None):
        from .research_projects import create, list_projects
        return list_projects(self.store) if body is None else create(self.store, body)

    def project(self, identifier, revision=None):
        from .research_projects import get
        return get(self.store, identifier, revision=revision)

    def project_report(self, identifier, revision=None):
        from .research_reports import export_report
        return export_report(self.store, identifier, revision=revision)

    def revise_project(self, identifier, body):
        from .research_projects import revise
        return revise(self.store, identifier, body)

    def compare_project(self, identifier, body=None):
        from .research_projects import compare
        body = {} if body is None else body
        if not isinstance(body, dict) or set(body) - {"experiment_ids", "revision"}:
            raise ValueError("Project comparison accepts experiment_ids and revision")
        return compare(self.store, identifier, **body)

    def project_entities(self, identifier, body):
        from .research_projects import resolve_entities
        if not isinstance(body, dict) or set(body) - {"effective_date", "knowledge_as_of", "revision"} or "effective_date" not in body:
            raise ValueError("Project entity queries require effective_date and optional knowledge_as_of/revision")
        return resolve_entities(self.store, identifier, **body)

    def schedules(self, body=None):
        from .research_schedules import list_schedules, operate
        return list_schedules(self.store) if body is None else operate(self.store, body)

    def schedule(self, identifier):
        from .research_schedules import get
        return get(self.store, identifier)

    def source(self, source_id):
        for source in self.catalog():
            if source.get("id", source.get("source_id")) == source_id:
                return source
        raise ValueError("Unknown source: " + str(source_id))

    def connections(self):
        from .session_setup import effective_config
        from .connectors import catalog
        unavailable = {source["id"] for source in catalog() if source.get("status") not in {"implemented", "configurable"}}
        result = []
        for saved in self.store.connections():
            row = dict(saved)
            if row["source_id"] in unavailable:
                row.update(available=False, session_auth=None, implementation_state="not_implemented")
                result.append(row)
                continue
            row["enabled"] = row["source_id"] != "ibkr_gateway" or self.store.setting("ibkr_enabled", True) is not False
            if not row["enabled"]:
                row["session_auth"] = None
                result.append(row)
                continue
            try:
                row["session_auth"] = effective_config(self.store, row["source_id"])
            except (ValueError, OSError, RuntimeError):
                row["session_auth"] = None
                row["session_auth_error"] = "Review connection session settings."
            result.append(row)
        return result

    def ibkr_gateway(self, body=None):
        from .ibkr_gateway import status
        if body is not None:
            if not isinstance(body, dict) or set(body) != {"enabled"} or type(body["enabled"]) is not bool:
                raise ValueError("IBKR settings accept only an enabled boolean")
            self.store.set_setting("ibkr_enabled", body["enabled"])
            if body["enabled"]:
                self.start_ibkr_gateway()
        return status(self.store)

    def start_ibkr_gateway(self):
        if self.store.setting("ibkr_enabled", True) is False:
            return {"status": "disabled", "enabled": False}
        from .ibkr_gateway import start
        try:
            return start(self.store)
        except (OSError, RuntimeError, ValueError):
            result = {"status": "unavailable", "message": "IBKR Gateway could not start. Review its setup in Connections."}
            self.store.set_setting("ibkr_gateway_startup", result)
            return result

    def session_setup(self, body=None):
        from .session_setup import build, confirm
        body = {} if body is None else body
        if not isinstance(body, dict) or set(body) - {"probe", "confirm_source_id"}:
            raise ValueError("Session setup accepts probe and confirm_source_id")
        if type(body.get("probe", False)) is not bool:
            raise ValueError("probe must be boolean")
        if "confirm_source_id" in body:
            if not isinstance(body["confirm_source_id"], str):
                raise ValueError("confirm_source_id must name a configured source")
            confirm(self, body["confirm_source_id"])
        return build(self, probe=body.get("probe", False))

    def setup_wizard(self, body=None):
        from .setup_wizard import inventory, update
        return inventory(self) if body is None else update(self, body)

    def compute_config(self, body=None):
        from .compute_config import detect_hardware, load_config, save_config
        hardware = detect_hardware()
        config = load_config(self.store.home) if body is None else save_config(self.store.home, body)
        return {"hardware": hardware, "config": config, "user_data_dir": str(self.store.home)}

    def compute_benchmark(self, body=None):
        from . import native
        paths = int((body or {}).get("paths", 1000000))
        return native.run("gpu_benchmark", {"paths": max(10000, min(paths, 2000000))})

    def learning(self):
        from .learning import content
        return content(self)

    def learning_progress(self, body):
        from .learning import update_progress
        return update_progress(self,body)

    def learning_manual(self, identifier):
        from .learning import manual
        return manual(self,identifier)

    def export_capabilities(self):
        from .strategy_exports import capabilities
        return capabilities()

    def strategy_export(self, body):
        from .strategy_exports import export_strategy
        return export_strategy(self.store,body)

    def signal_export(self, body):
        from .signal_exports import export_signals
        return export_signals(self.store, body)

    def remove_connection(self, source_id):
        from .session_setup import forget
        self.store.remove_connection(source_id)
        forget(self.store, source_id)
        if source_id == "ibkr_gateway":
            self.store.set_setting("ibkr_enabled", False)

    def health(self):
        from .solvers import dependency_info
        return {"name": "QuantLab2", "version": __version__, "native_available": native.available(), "solver":dependency_info(), "mode": "local-single-user", "setup_complete": self.store.setting("setup_complete", False), "counts": {"datasets": len(self.store.datasets()), "experiments": len(self.store.experiments()), "connections": len(self.store.connections())}}

    def validation_status(self):
        from .source_status import sources
        rows = sources(self.store)
        return {"sources":rows, "summary":{status:sum(row["status"]==status for row in rows) for status in sorted({row["status"] for row in rows})}, "reference":self.store.setting("latest_reference_validation"), "market_calibration":self.store.setting("latest_market_calibration"), "surfaces":self.store.setting("latest_surface_validation"), "rates":self.store.setting("latest_rates_validation"), "currencies":self.store.setting("latest_currency_validation"), "published_curves":self.store.setting("latest_curve_market_validation"), "note":"Dated explicit checks and completed ingestion observations are separate evidence. A later stored download can supersede an older setup failure without becoming a new provider validation or an uptime/coverage claim. Original checks remain in last_explicit_check."}

    def validate_sources(self, body):
        from .live_validation import validate_sources
        sources = body.get("sources")
        if not isinstance(sources,list) or not 1 <= len(sources) <= 10 or any(not isinstance(x,str) for x in sources):
            raise ValueError("Select 1 to 10 provider IDs per check")
        latest = {row["source_id"]:row for row in self.validation_status()["sources"]}
        now = datetime.now(timezone.utc)
        if any((now-datetime.fromisoformat(latest[source]["checked_at"].replace("Z","+00:00"))).total_seconds()<60 for source in sources if source in latest):
            raise ValueError("Wait at least 60 seconds between checks of the same provider")
        return validate_sources(self.store.home,sources)

    def instrument(self, body):
        from . import instruments
        from . import rate_instruments
        operations = {"schedule":instruments.schedule,"year_fraction":instruments.year_fraction,"adjust":instruments.adjust,"nyse_session":instruments.nyse_session,"calendar_info":instruments.calendar_info}
        operations.update(rate_profile=rate_instruments.rate_profile,rate_profiles=lambda:[rate_instruments.rate_profile(currency) for currency in ("USD","CAD","EUR","GBP","JPY","CHF","AUD","NZD")],
                          rate_calendar=rate_instruments.rate_calendar,rate_schedule=rate_instruments.dated_schedule,
                          overnight_leg=rate_instruments.overnight_leg,term_leg=rate_instruments.term_leg,fixed_leg=rate_instruments.fixed_leg)
        operation, params = body.get("operation"), body.get("params",{})
        if operation not in operations or not isinstance(params,dict):
            raise ValueError("Choose a declared instrument or rate convention operation with object params")
        import inspect
        try:
            inspect.signature(operations[operation]).bind(**params)
        except TypeError as exc:
            raise ValueError(str(exc)) from exc
        try:result=operations[operation](**params)
        except TypeError as exc:raise ValueError(str(exc)) from exc
        receipt={"operation":operation,"params":params,"result":result,"conventions_sha256":instruments._SOURCE_HASH}
        if operation in {"rate_profile","rate_profiles","rate_calendar","rate_schedule","overnight_leg","term_leg","fixed_leg"}:
            receipt["rate_conventions_sha256"]=rate_instruments._SOURCE_HASH
            from . import rate_conventions
            receipt["currency_profiles_sha256"]=rate_conventions._SOURCE_HASH
        return receipt

    def script(self, body):
        from .sandbox import run_script
        receipt = run_script(body.get("script"),body.get("inputs"),timeout_seconds=body.get("timeout_seconds",10))
        receipt["source_blob_hash"] = self.store.blob({"script":body["script"],"inputs":body.get("inputs")})
        return self.store.save_script(receipt)

    def research_runtime(self, body=None):
        from .research_runtime import build_image, status
        home = self.store.home
        if body is None:
            return status(runtime_home=home)
        if body != {"action": "build"}:
            raise ValueError("Research runtime setup accepts action: build")
        return build_image(runtime_home=home)

    def research_scripts(self):
        from .research_scripts import list_scripts
        return list_scripts(self.store)

    def save_research_script(self, body):
        from .research_scripts import save
        return save(self.store, body)

    def import_research_file(self, data, filename, **options):
        from .research_files import ingest
        return ingest(self.store, data, filename=filename, **options)

    def research_file(self, identifier):
        from .research_files import get
        return get(self.store, identifier)

    def extract_document(self, body):
        from .document_data import extract
        return extract(self.store, body)

    def extracted_document(self, identifier):
        from .document_data import get_extraction
        return get_extraction(self.store, identifier)

    def reproduce_document(self, identifier):
        from .document_data import reproduce
        return reproduce(self.store, identifier)

    def raster_features(self, body):
        from .raster_features import extract
        return extract(self.store, body)

    def raster_feature(self, identifier):
        from .raster_features import get
        return get(self.store, identifier)

    def reproduce_raster_features(self, identifier):
        from .raster_features import reproduce
        return reproduce(self.store, identifier)

    def graph_capabilities(self):
        from .research_graphs import capabilities
        return capabilities()

    def custom_nodes(self):
        from .custom_nodes import catalog
        return catalog(self)

    def import_custom_node(self, body):
        from .custom_nodes import import_source
        return import_source(self, body)

    def run_custom_node(self, body):
        from .custom_nodes import execute
        return execute(self, body)

    def custom_node_result(self, script_id):
        from .custom_nodes import get_result
        return get_result(self.store, script_id)

    def bundled_studies(self):
        from .bundled_studies import inventory
        return inventory()

    def install_bundled_study(self, identifier):
        from .bundled_studies import install
        return install(self, identifier)

    def research_graphs(self, graph=None):
        from .research_graphs import create, list_graphs
        return list_graphs(self.store) if graph is None else create(self.store, graph)

    def research_graph(self, identifier, revision=None):
        from .research_graphs import get
        return get(self.store, identifier, revision=revision)

    def revise_research_graph(self, identifier, body):
        from .research_graphs import revise
        if not isinstance(body, dict) or set(body) != {"graph", "expected_revision", "expected_receipt_hash"}:
            raise ValueError("Save a graph with its expected revision and receipt hash")
        return revise(self.store, identifier, body["graph"], expected_revision=body["expected_revision"], expected_receipt_hash=body["expected_receipt_hash"])

    def validate_graph(self, graph):
        from .research_graphs import validate_graph
        return validate_graph(graph)

    def compile_graph(self, graph, node_id=None):
        from .research_graphs import compile_graph
        return compile_graph(graph, node_id=node_id)

    def export_graph(self, identifier, revision=None):
        from .research_graphs import export_graph
        return export_graph(self.store, identifier, revision=revision)

    def import_graph(self, document, project_id=None):
        from .research_graphs import import_graph
        return import_graph(self.store, document, project_id=project_id)

    def graph_run(self, body):
        from .research_graphs import run
        return run(self, body)

    def graph_run_receipt(self, identifier):
        from .research_graphs import get_run
        return get_run(self.store, identifier)

    def graph_runs(self, identifier):
        from .research_graphs import list_runs
        return list_runs(self.store, identifier)

    def text_features(self, body):
        from .text_features import dispatch
        return dispatch(self.store, body)

    def run_research_script(self, body):
        from .research_scripts import run
        return run(self.store, body)

    def research_script(self, identifier):
        from .research_scripts import get
        return get(self.store, identifier)

    def export_research_script(self, identifier):
        from .research_exports import export_source
        return export_source(self.store, identifier)

    def research_artifact(self, script_id, artifact_id):
        from .research_scripts import artifact
        return artifact(self.store, script_id, artifact_id)

    def publish_research_artifact(self, body):
        from .research_scripts import publish
        return publish(self.store, body)

    def reproduce_research_script(self, identifier):
        from .research_scripts import reproduce
        return reproduce(self.store, identifier)

    def queue(self, specification):
        from .jobs import Jobs
        return Jobs(self.store).enqueue(specification)

    def paper(self, body):
        from . import paper
        receipt=paper.dispatch(self.store,body)
        if body.get("action")=="create":
            from .monitoring import Monitoring
            manager=Monitoring(self)
            if not any(rule.get("account_id")==receipt["account_id"] for rule in manager.rules()):
                manager.save_account({"account_id":receipt["account_id"]})
        return receipt

    def paper_accounts(self):
        from .paper import accounts
        return accounts(self.store)

    def paper_account(self, identifier):
        from .paper import account
        return account(self.store,identifier)

    def paper_history(self, identifier, section="valuations", limit=25, cursor=None):
        from .paper import Paper
        return Paper(self.store).history(identifier,section,limit,cursor)

    def paper_replay(self, body):
        from .paper import replay
        return replay(self.store,body)

    def monitoring(self, body):
        from .monitoring import Monitoring
        return Monitoring(self).dispatch(body)

    def monitoring_status(self):
        from .monitoring import Monitoring
        return Monitoring(self).summary()

    def monitor_tick(self, body=None):
        if body not in (None,{}):raise ValueError("Monitor tick has no request controls")
        from .monitoring import Monitoring
        return Monitoring(self).tick()

    def fx_status(self):
        from . import fx
        return fx.status(self)

    def planning_status(self):
        from . import planning
        return planning.status(self)

    def planning(self,body):
        if not isinstance(body,dict):raise ValueError("Planning request must be an object")
        action=body.get("action","run")
        if action in {"preview","commit"}:
            from . import planning
            return getattr(planning,action)(self,body)
        if action=="replay":
            if set(body)-{"action","id"}:raise ValueError("Planning replay accepts only id")
            original=self.store.experiment(body.get("id"))
            if (original.get("data_binding") or {}).get("kind")!="multi_period_portfolio_plan":raise ValueError("Select a source-bound multi-period portfolio plan")
            return self.reproduce(original["id"])
        if action!="run":raise ValueError("Planning action: run, preview, commit or replay")
        if body.get("method","multi_period_portfolio")!="multi_period_portfolio":raise ValueError("Planning requires multi_period_portfolio")
        selection={k:v for k,v in body.items() if k not in {"action","method","hypothesis"}}
        selection.setdefault("as_of",utcnow())
        return self.run({"method":"multi_period_portfolio","planning_selection":selection,
                         "as_of":selection["as_of"],"hypothesis":body.get("hypothesis","")})

    def fx(self,body):
        if not isinstance(body,dict):raise ValueError("Currency workflow request must be an object")
        action=body.get("action","run")
        if action=="refresh":
            from . import fx
            result=fx.refresh(self,body)
            if result.get("complete") is False:result["status"]="failed"
            return result
        if action=="replay":
            if set(body)-{"action","id"}:raise ValueError("Currency replay accepts only id")
            original=self.store.experiment(body.get("id"))
            if (original.get("data_binding") or {}).get("kind") not in {"cross_currency_portfolio","fx_ledger_attribution"}:raise ValueError("Select a source-bound currency workflow receipt")
            return self.reproduce(original["id"])
        if action!="run":raise ValueError("Currency workflow action: run, refresh or replay")
        selection={k:v for k,v in body.items() if k not in {"action","method","hypothesis"}}
        selection.setdefault("as_of",utcnow())
        return self.run({"method":body.get("method","currency_consolidation"),"fx_selection":selection,
                         "as_of":selection["as_of"],"hypothesis":body.get("hypothesis","")})

    def security_inventory(self):
        from .security_master import inventory
        return {**inventory(self.store),"validation":self.store.setting("latest_security_master_validation")}

    def universe(self,body):
        from . import security_master
        if not isinstance(body,dict) or set(body)-{"effective_date","policy","knowledge_as_of","symbols"}:
            raise ValueError("Universe fields: effective_date, optional policy, knowledge_as_of and symbols")
        params={"effective_date":body.get("effective_date"),"policy":body.get("policy","retrospective"),"knowledge_as_of":body.get("knowledge_as_of"),"symbols":body.get("symbols")}
        metadata=[item for item in self.store.datasets() if item["source_id"] in security_master.SOURCES]
        frozen=_FrozenSnapshots(self.store,metadata)
        view=security_master.build_view(frozen,**params)
        for binding in view["source_bindings"]:
            if binding.get("data_materialized") is not False:frozen.dataset(binding["dataset_id"])
        path=ROOT/"quantlab/security_master.py"
        if hashlib.sha256(path.read_bytes()).hexdigest()!=view["engine"]["source_sha256"]:
            raise RuntimeError("Instrument-history code changed after process startup; restart the service before creating a new view")
        _,sha=self.store.archive_engine(path)
        payload={"view":view,"input_snapshots":metadata,"params":params,"archived_engine_sha256":sha,"runtime":{"python_version":platform.python_version(),"serialization_sha256":_serialization_identity()}}
        return self.store.save_security_view(payload)

    def security_view(self,identifier,section="universe",offset=0,limit=100):
        if section not in {"universe","delisted","quarantined","exceptions"} or type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=500:
            raise ValueError("Choose a valid view section, nonnegative offset and page size 1 to 500")
        saved=self.store.security_view(identifier)
        view=saved["view"]
        return {"receipt":saved["receipt"],"section":section,"offset":offset,"limit":limit,"total":len(view[section]),"rows":view[section][offset:offset+limit],"coverage":view["coverage"],"limitations":view["limitations"],"source_bindings":view["source_bindings"]}

    def reproduce_security_view(self,identifier):
        import importlib.util
        saved=self.store.security_view(identifier)
        runtime=saved["runtime"]
        if runtime["python_version"]!=platform.python_version() or runtime["serialization_sha256"]!=_serialization_identity():
            raise RuntimeError("Instrument view replay requires its recorded Python and serialization runtime")
        sha=saved["archived_engine_sha256"]
        if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha):raise RuntimeError("Invalid archived instrument engine identity")
        path=self.store.home/"engines"/(sha+".py")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
            raise RuntimeError("Archived instrument engine is missing or corrupt")
        spec=importlib.util.spec_from_file_location("quantlab._security_archive_"+sha,path)
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        frozen=_FrozenSnapshots(self.store,saved["input_snapshots"])
        materialized=[binding for binding in saved["view"]["source_bindings"] if binding.get("data_materialized") is not False]
        for binding in materialized:frozen.dataset(binding["dataset_id"])
        replay=module.build_view(frozen,**saved["params"])
        matched=replay["view_hash"]==saved["view"]["view_hash"]
        return {"id":identifier,"matches":matched,"replay_engine":"archived","data_matches":True,"source_artifacts_verified":len(materialized),"source_artifacts_not_materialized":len(saved["view"]["source_bindings"])-len(materialized),"original_view_hash":saved["view"]["view_hash"],"rerun_view_hash":replay["view_hash"],"status":replay["status"]}

    def _reference_artifacts(self,hashes,supplied=None):
        if not isinstance(hashes,list) or len(hashes)>32 or any(not isinstance(h,str) or not re.fullmatch(r"[a-f0-9]{64}",h) for h in hashes):
            raise ValueError("Reference evidence requires at most 32 canonical artifact hashes")
        supplied={} if supplied is None else supplied
        if not isinstance(supplied,dict) or set(supplied)-set(hashes):raise ValueError("Supplied artifacts must be referenced by the input manifest")
        values={};total=0
        for sha in dict.fromkeys(hashes):
            if sha in supplied:
                value=supplied[sha]
                if digest(value)!=sha:raise ValueError("Supplied reference artifact hash mismatch")
                if len(canonical(value))>8*1024*1024:raise ValueError("Reference artifact exceeds 8 MiB")
            else:
                path=self.store.home/"blobs"/(sha+".json")
                if not path.is_file():raise ValueError("Referenced artifact is not stored: "+sha)
                if path.stat().st_size>8*1024*1024:raise ValueError("Reference artifact exceeds 8 MiB")
                value=self.store.read_blob(sha)
            total+=len(canonical(value))
            if total>32*1024*1024:raise ValueError("Reference evidence exceeds 32 MiB aggregate limit")
            values[sha]=value
        return values

    def _save_reference_analysis(self,module,kind,inputs,result,policy,artifacts):
        path=Path(module.__file__)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=module._SOURCE_HASH:
            raise RuntimeError("Reference-analysis code changed after startup; restart the service")
        _,sha=self.store.archive_engine(path)
        if sha!=module._SOURCE_HASH:raise RuntimeError("Reference engine changed while it was being archived; retry after restarting the service")
        for key,value in artifacts.items():
            if self.store.blob(value)!=key:raise RuntimeError("Reference evidence identity changed")
        payload={"kind":kind,"inputs":inputs,"result":result,"policy":policy,"artifact_hashes":list(artifacts),
                 "archived_engine_sha256":sha,"runtime":{"python_version":platform.python_version(),"serialization_sha256":_serialization_identity()}}
        return self.store.save_reference_report(kind,payload)

    def reconcile_events(self,body):
        from . import security_events
        if not isinstance(body,dict) or set(body)-{"manifest","artifacts","knowledge_as_of"} or not isinstance(body.get("manifest"),dict):
            raise ValueError("Event reconciliation fields: manifest, optional artifacts and knowledge_as_of")
        manifest=body["manifest"]
        if len(canonical(manifest))>4*1024*1024:raise ValueError("Event manifest exceeds 4 MiB")
        documents=manifest.get("documents",[])
        if not isinstance(documents,list):raise ValueError("Event documents must be a list")
        artifacts=self._reference_artifacts([d.get("raw_hash") for d in documents if isinstance(d,dict)],body.get("artifacts"))
        policy={"trusted_authorities":json.loads((ROOT/"data/security_authorities.json").read_text(encoding="utf-8")),
                "verification_registry":self.store.setting("security_event_reviews",{})}
        inputs={"manifest":manifest,"knowledge_as_of":body.get("knowledge_as_of")}
        result=security_events.reconcile_manifest(manifest,artifacts,**policy,knowledge_as_of=inputs["knowledge_as_of"])
        return self._save_reference_analysis(security_events,"security_events",inputs,result,policy,artifacts)

    def certify_coverage(self,body):
        from . import coverage
        if not isinstance(body,dict) or set(body)-{"scope","bundle","artifacts","require_original_vintage"} or not isinstance(body.get("scope"),dict) or not isinstance(body.get("bundle"),dict):
            raise ValueError("Coverage fields: scope, bundle, optional artifacts and require_original_vintage")
        if type(body.get("require_original_vintage",False)) is not bool:raise ValueError("require_original_vintage must be boolean")
        inputs={"scope":body["scope"],"bundle":body["bundle"],"require_original_vintage":body.get("require_original_vintage",False)}
        if len(canonical(inputs))>8*1024*1024:raise ValueError("Coverage input exceeds 8 MiB")
        source=body["bundle"].get("source",{})
        if not isinstance(source,dict):raise ValueError("Coverage source must be an object")
        artifacts=self._reference_artifacts(source.get("artifact_hashes",[]),body.get("artifacts"))
        policy={"verification_registry":self.store.setting("history_verification_registry",{})}
        result=coverage.certify(inputs["scope"],inputs["bundle"],**policy,require_original_vintage=inputs["require_original_vintage"])
        return self._save_reference_analysis(coverage,"coverage",inputs,result,policy,artifacts)

    def reference_report(self,identifier,section="events",offset=0,limit=100):
        if section not in {"events","aliases","quarantined","securities","issuers","coverage_declarations","blockers","vintage_blockers","document_bindings","rows"} or type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=500:
            raise ValueError("Choose a supported reference-report section, nonnegative offset and limit 1 to 500")
        saved=self.store.reference_report(identifier);result=saved["result"]
        rows=result.get(section,[])
        if not isinstance(rows,list):rows=[rows]
        summary={key:value for key,value in result.items() if not isinstance(value,list) or key=="limitations"}
        if saved["kind"]=="resolved_history":
            source_view=self.store.security_view(saved["inputs"]["view_id"])["view"]
            summary["source_view"]={"id":saved["inputs"]["view_id"],"view_hash":source_view["view_hash"],"coverage":source_view["coverage"],
                                    "excluded_observations":len(source_view["quarantined"]),"exception_count":len(source_view["exceptions"])}
            requested=saved["inputs"].get("symbols")
            if requested is not None:summary["missing_provider_symbols"]=sorted(set(requested)-{r.get("provider_symbol") for r in result["rows"]})
        return {"receipt":saved["receipt"],"summary":summary,"section":section,"offset":offset,"limit":limit,"total":len(rows),"rows":rows[offset:offset+limit]}

    def resolve_history(self,body):
        from . import security_events
        if not isinstance(body,dict) or set(body)-{"view_id","events_id","symbols"}:
            raise ValueError("History resolution fields: view_id, events_id, optional provider symbols")
        view=self.store.security_view(body.get("view_id"))["view"]
        evidence=self.store.reference_report(body.get("events_id"))
        if view["status"]!="ready" or evidence["kind"]!="security_events":raise ValueError("Choose an available historical view and a security-event evidence report")
        symbols=body.get("symbols")
        if symbols is not None and (not isinstance(symbols,list) or not 1<=len(symbols)<=100 or any(not isinstance(s,str) or not s for s in symbols)):
            raise ValueError("Choose 1 to 100 exact provider symbols or omit the filter")
        rows=view["universe"]+view["delisted"]
        if symbols is not None:rows=[row for row in rows if row["provider_symbol"] in symbols]
        result=security_events.resolve_listing(rows,evidence["result"],view["effective_date"],knowledge_as_of=view.get("knowledge_as_of"))
        inputs={"view_id":body["view_id"],"events_id":body["events_id"],"symbols":symbols}
        return self._save_reference_analysis(security_events,"resolved_history",inputs,result,{},self._reference_artifacts(evidence["artifact_hashes"]))

    def reproduce_reference_report(self,identifier):
        import importlib.util
        saved=self.store.reference_report(identifier)
        if saved["runtime"]!={"python_version":platform.python_version(),"serialization_sha256":_serialization_identity()}:
            raise RuntimeError("Reference replay requires the recorded Python/serialization runtime")
        sha=saved["archived_engine_sha256"]
        if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha):raise RuntimeError("Invalid archived reference-engine identity")
        path=self.store.home/"engines"/(sha+".py")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise RuntimeError("Archived reference engine is missing or corrupt")
        spec=importlib.util.spec_from_file_location("quantlab._reference_archive_"+sha,path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        inputs=saved["inputs"];artifacts=self._reference_artifacts(saved["artifact_hashes"])
        if saved["kind"]=="security_events":
            result=module.reconcile_manifest(inputs["manifest"],artifacts,**saved["policy"],knowledge_as_of=inputs["knowledge_as_of"])
        elif saved["kind"]=="coverage":
            result=module.certify(inputs["scope"],inputs["bundle"],**saved["policy"],require_original_vintage=inputs["require_original_vintage"])
        elif saved["kind"]=="resolved_history":
            view=self.store.security_view(inputs["view_id"])["view"]
            evidence=self.store.reference_report(inputs["events_id"])["result"]
            rows=view["universe"]+view["delisted"]
            if inputs["symbols"] is not None:rows=[row for row in rows if row["provider_symbol"] in inputs["symbols"]]
            result=module.resolve_listing(rows,evidence,view["effective_date"],knowledge_as_of=view.get("knowledge_as_of"))
        else:raise RuntimeError("Unsupported archived reference-report kind")
        return {"id":identifier,"matches":digest(result)==saved["receipt"]["result_hash"],"replay_engine":"archived","kind":saved["kind"],
                "original_hash":saved["receipt"]["result_hash"],"rerun_hash":digest(result),"verified_artifacts":len(artifacts)}

    def save_connection(self, body):
        source = self.source(body.get("source_id"))
        credentials = body.get("credentials", {})
        if not isinstance(credentials, dict) or any(not isinstance(v, str) or len(v) > 4096 or "\n" in v or "\r" in v for v in credentials.values()):
            raise ValueError("Credentials must be strings of at most 4096 characters without line breaks")
        fields = source.get("credential_fields", [])
        allowed = {field["name"] for field in fields}
        if set(credentials) - allowed:
            raise ValueError("Unknown credential field")
        preserve = body.get("preserve_credentials", False)
        if type(preserve) is not bool:
            raise ValueError("preserve_credentials must be boolean")
        if preserve:
            previous = self.store.credentials(body["source_id"])
            credentials = {**previous, **{key: value for key, value in credentials.items() if value.strip()}}
            if set(credentials) - allowed:
                raise ValueError("Saved credential fields require review against the current source")
        for field in fields:
            if field.get("required") and not credentials.get(field["name"], "").strip():
                raise ValueError("Required setup field: " + field["name"])
        entitlement = body.get("entitlement", {})
        if not isinstance(entitlement, dict) or any(type(v) is not bool for v in entitlement.values()) or not entitlement.get("personal_use"):
            raise ValueError("Confirm your permitted research use in connection setup")
        clean = {key: bool(entitlement.get(key, False)) for key in ("personal_use", "storage", "display", "redistribution")}
        from .session_setup import effective_config, prepare_config, save_config
        config = prepare_config(self.store, source, credentials, body["session_auth"]) if "session_auth" in body else None
        if config is None:
            effective_config(self.store, body["source_id"], credentials)
        saved = self.store.save_connection(body["source_id"], credentials, clean)
        if body["source_id"] == "ibkr_gateway":
            self.store.set_setting("ibkr_enabled", True)
        if config is not None:
            save_config(self.store, body["source_id"], config)
        return {**saved, "session_auth": effective_config(self.store, body["source_id"], credentials)}

    def fetch(self, body):
        from .source_status import record_ingestion, record_attempt_failure
        source_id = body.get("source_id") if isinstance(body, dict) else None
        try:
            metadata = self._fetch(body)
        except Exception as exc:
            if source_id in {source.get("id", source.get("source_id")) for source in self.catalog()}:
                record_attempt_failure(self.store, source_id, exc)
            raise
        record_ingestion(self.store, metadata)
        return metadata

    def _fetch(self, body):
        from .connectors import fetch
        source_id = body.get("source_id")
        if source_id == "ibkr_gateway" and self.store.setting("ibkr_enabled", True) is False:
            raise ValueError("IBKR is disabled. Enable it in Setup before requesting IBKR data.")
        source = self.source(source_id)
        connection = next((item for item in self.store.connections() if item["source_id"] == source_id), None)
        if not connection:
            raise ValueError("Configure this source in setup first, including free keys and research/storage entitlements")
        if not all(connection["entitlement"].get(key) for key in ("personal_use", "storage", "display")):
            raise ValueError("Connection entitlement must permit research, local storage, and display before ingestion")
        params = body.get("params", {})
        if not isinstance(params, dict):
            raise ValueError("params must be an object")
        from .reference_data import definitions as reference_definitions
        if source_id in {item["id"] for item in reference_definitions()}:
            from .reference_data import fetch as fetch_reference
            try:
                fetched = fetch_reference(source_id,params,self.store.credentials(source_id))
            except ValueError as exc:
                if (source_id=="alpha_listings" or source_id.startswith("sharadar_")) and hasattr(exc,"raw_response"):
                    raw_hash=self.store.blob(exc.raw_response) if exc.raw_response is not None else None
                    failure={"source_id":source_id,"params":params,"request":exc.request,"fetched_at":exc.fetched_at,"raw_hash":raw_hash,"raw_omitted_reason":getattr(exc,"raw_omitted_reason",None),"error":str(exc),"adapter_sha256":getattr(exc,"adapter_sha256",None)}
                    failure_setting="listing_rejections" if source_id=="alpha_listings" else "reference_rejections"
                    failures=self.store.setting(failure_setting,[])
                    self.store.set_setting(failure_setting,(failures+[failure])[-50:])
                    self.store.audit("reference.rejected",failure)
                    raise ValueError(str(exc)+("; redacted raw response retained as "+raw_hash if raw_hash else "; invalid or oversized body omitted")) from None
                raise
        else:
            fetched = fetch(source_id, params, self.store.credentials(source_id))
        modules = ["connectors.py"]
        if source_id in {item["id"] for item in reference_definitions()}:
            modules += ["reference_data.py"]
            if source_id == "deribit_options":
                modules += ["market_data.py"]
            if source_id in {"eris_sofr","nyfed_sofr_fixings","nyfed_sofr_index"}:
                modules += ["rates_data.py"]
            from .international_rates_data import SOURCE_IDS
            if source_id in SOURCE_IDS:
                modules += ["international_rates_data.py"]
            if source_id=="snb_saron":modules += ["saron_data.py","windows_http.py"]
            if source_id=="six_saron_corrections":modules += ["saron_corrections.py"]
            from .curve_market_data import SOURCE_IDS as curve_ids
            if source_id in curve_ids:modules += ["curve_market_data.py"]
            if source_id=="atlantis_cad_ois":modules += ["atlantis_curve_data.py"]
            if source_id == "ibkr_gateway":
                modules += ["ibkr.py"]
            if source_id == "sec_companyfacts":
                modules += ["fundamentals.py"]
            if source_id == "alpha_listings":
                modules += ["listings.py"]
            if source_id.startswith("sharadar_"):
                modules += ["sharadar.py"]
        module_hashes={name:hashlib.sha256((ROOT / "quantlab" / name).read_bytes()).hexdigest() for name in modules}
        module_hashes.update(fetched.get("provenance",{}).get("module_hashes",{}))
        fetched["provenance"] = {**fetched.get("provenance", {}), "terms_url": source.get("terms_url"), "docs_url": source.get("docs_url"), "entitlement_at_ingestion": connection["entitlement"], "normalizer_sha256": hashlib.sha256((ROOT / "quantlab" / "connectors.py").read_bytes()).hexdigest(), "module_hashes": module_hashes}
        empty_capable = {"alpha_listings", "world_monitor", "news_rss", "guardian", "usgs_earthquakes", "usgs_water",
                         "nasa_eonet", "noaa_ndbc", "noaa_nhc", "nws_alerts", "nasa_firms", "open_meteo",
                         "openaq", "celestrak", "noaa_space_weather", "cisa_kev", "openstreetmap",
                         "safecast", "gdacs", "ofac_sdn", "reliefweb", "usda_fas", "un_comtrade",
                         "planetary_computer", "nasa_cmr", "nasa_earthdata", "osiris_ai", "public_arcgis", "barentswatch_ais",
                         "alpha_vantage", "github", "openfda", "binance", "kraken", "coinbase", "defillama",
                         "imf_portwatch", "global_fishing_watch", "caltrans"}
        metadata = self.store.save_dataset(fetched, body.get("name"), allow_empty=source_id in empty_capable)
        return metadata

    def import_csv(self, text, name="CSV import", source_id="user_csv"):
        if len(text.encode("utf-8")) > 16 * 1024 * 1024:
            raise ValueError("CSV limit is 16 MiB")
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        if not reader.fieldnames or not {"event_time", "close"}.issubset(reader.fieldnames):
            raise ValueError("CSV must contain event_time and close columns; optional available_at must include timezone")
        records = []
        retrieved = utcnow()
        for row in reader:
            price = float(row["close"])
            if not math.isfinite(price) or price <= 0:
                raise ValueError("close must be finite and positive")
            # Dates describe observations; they are never silently used as publication times.
            event = datetime.fromisoformat(row["event_time"].replace("Z", "+00:00"))
            if event.tzinfo is None:
                # Date-only imported bars are daily labels interpreted at UTC midnight,
                # not an assertion about market close or publication.
                if len(row["event_time"]) != 10:
                    raise ValueError("Intraday event_time requires a timezone")
                event = event.replace(tzinfo=timezone.utc)
            available = row.get("available_at") or None
            if available and datetime.fromisoformat(available.replace("Z", "+00:00")).tzinfo is None:
                raise ValueError("available_at must include timezone")
            records.append({**row, "event_time": event.astimezone(timezone.utc).isoformat(), "available_at": available, "close": price, "retrieved_at": retrieved})
            if len(records) > 200000:
                raise ValueError("CSV limit is 200,000 rows")
        return self.store.save_dataset({"source_id": source_id, "fetched_at": retrieved, "raw": text, "records": records, "warnings": ["User import: adjustment, coverage, and publication times are user assertions, not provider-verified."]}, name)

    def demo(self):
        rng = random.Random(4271)
        start = datetime(2023, 1, 2, tzinfo=timezone.utc)
        price = 100.0
        records = []
        for day in range(720):
            date = start + timedelta(days=day)
            if date.weekday() >= 5:
                continue
            price *= math.exp(.00015 + rng.gauss(0, .014))
            records.append({"event_time": date.isoformat(), "available_at": (date + timedelta(hours=22)).isoformat(), "close": round(price, 6), "retrieved_at": utcnow(), "symbol": "SIMULATED"})
        dataset = self.store.save_dataset({"source_id": "simulated", "fetched_at": utcnow(), "raw": {"generator": "GBM-like synthetic path", "seed": 4271, "records": records}, "records": records, "warnings": ["SIMULATED dataset; no real market observations or trading evidence."], "simulated": True}, "Simulated research tutorial")
        return {"dataset": dataset, "prices": [r["close"] for r in records]}

    def import_records(self, records, name="JSON observations"):
        from .data_engineering import inspect_records
        from .store import canonical
        if not isinstance(records, list) or not records or len(records) > 200000 or len(canonical(records)) > 16*1024*1024:
            raise ValueError("Import requires 1 to 200,000 records, at most 16 MiB")
        diagnostics = inspect_records(records)
        if any(diagnostics[key] for key in ("missing_event_time", "invalid_event_time", "invalid_available_at", "invalid_retrieved_at", "invalid_close")):
            raise ValueError("Invalid observation timestamps or numeric close fields; inspect input schema")
        now = utcnow()
        copied = []
        for record in records:
            row = dict(record, retrieved_at=now)
            if "close" in row and (row["close"] < 0 or (row["close"] == 0 and row.get("delisted") is not True)):
                raise ValueError("Close must be positive unless an explicit delisted=true total-loss observation")
            copied.append(row)
        return self.store.save_dataset({"source_id":"user_records","records":copied,"raw":records,"fetched_at":now,"warnings":["User-supplied publication times, revisions, price adjustments and universe coverage are assertions, not independently verified provider metadata."]}, name)

    def run(self, body):
        method = body.get("method")
        definition = next((item for item in native.definitions() if item["id"] == method), None)
        if definition is None:
            raise ValueError("Unknown research method")
        if not isinstance(body.get("params", {}), dict):
            raise ValueError("params must be an object")
        params = dict(body.get("params", {}))
        dataset_id = body.get("dataset_id")
        dataset_hash = None
        data_binding = None
        warnings = []
        if method not in {"overnight_coupon","multicurve_swap","multicurve_bootstrap","multicurve_quote_risk","published_rates_curve"} and any(body.get(key) for key in ("dated_trade","rate_selection","rate_curve_fit_id","fixing_dataset_ids")):
            raise ValueError("Dated rate trade/curve/fixing controls require a rates method")
        surface_fit_id=body.get("surface_fit_id")
        if body.get("research_selection") is not None:
            conflicts = ("dataset_id", "surface_fit_id", "dated_trade", "rate_selection", "rate_curve_fit_id", "fixing_dataset_ids", "fx_selection", "planning_selection", "calibration_expiry", "calibration_selection", "surface_selection", "symbols")
            if any(body.get(key) for key in conflicts) or any(body.get(key) is not None for key in ("fx_selection", "planning_selection")) or body.get("value_field", "close") != "close":
                raise ValueError("Research selection requires its own dataset and field mappings without other data bindings")
            if not isinstance(body["research_selection"], dict):
                raise ValueError("research_selection must be an object")
            from .research_data import bind
            selection = dict(body["research_selection"])
            if body.get("as_of") is not None:
                if selection.get("as_of") is not None and selection["as_of"] != body["as_of"]:
                    raise ValueError("Conflicting research scoring cutoffs")
                selection["as_of"] = body["as_of"]
            params, data_binding = bind(self.store, method, params, selection)
            dataset_id, dataset_hash = data_binding["dataset_id"], data_binding["records_hash"]
            warnings.extend(self.store.dataset(dataset_id)["dataset"].get("warnings", []))
            warnings.extend(data_binding["warnings"])
            body = {**body, "as_of": selection.get("as_of")}
        elif body.get("planning_selection") is not None:
            if method!="multi_period_portfolio" or dataset_id or surface_fit_id or body.get("fx_selection") is not None:raise ValueError("Planning selection requires its own model without other dataset/parent bindings")
            if not isinstance(body["planning_selection"],dict):raise ValueError("planning_selection must be an object")
            from .planning import prepare
            selection=dict(body["planning_selection"])
            if body.get("as_of") is not None:
                if selection.get("as_of") is not None and selection["as_of"]!=body["as_of"]:raise ValueError("Conflicting planning valuation cutoffs")
                selection["as_of"]=body["as_of"]
            selection.setdefault("as_of",utcnow());body={**body,"as_of":selection["as_of"]}
            params,data_binding,dataset_hash,plan_warnings=prepare(self,selection,params)
            warnings.extend(plan_warnings)
        elif body.get("fx_selection") is not None:
            if method not in {"currency_consolidation","fx_attribution","fx_ledger_attribution"} or dataset_id or surface_fit_id:raise ValueError("Currency selection requires its own currency model without other dataset/parent bindings")
            if not isinstance(body["fx_selection"],dict):raise ValueError("fx_selection must be an object")
            from .fx import prepare
            selection=dict(body["fx_selection"])
            if body.get("as_of") is not None:
                if selection.get("as_of") is not None and selection["as_of"]!=body["as_of"]:raise ValueError("Conflicting currency valuation cutoffs")
                selection["as_of"]=body["as_of"]
            selection.setdefault("as_of",utcnow());body={**body,"as_of":selection["as_of"]}
            params,data_binding,dataset_hash,fx_warnings=prepare(self,method,selection,params)
            warnings.extend(fx_warnings)
        elif method in {"overnight_coupon","multicurve_swap","multicurve_bootstrap","multicurve_quote_risk","published_rates_curve"} and (dataset_id or body.get("dated_trade") or body.get("rate_curve_fit_id") or body.get("fixing_dataset_ids") or body.get("rate_selection")):
            from .rates_workflow import prepare
            params,data_binding,dataset_hash,rate_warnings=prepare(self,method,params,body)
            warnings.extend(rate_warnings)
        elif surface_fit_id:
            if method not in {"ssvi_surface","convex_surface"} or dataset_id or "surface" in params or body.get("as_of"):
                raise ValueError("surface_fit_id requires a surface evaluation method, with query parameters and no dataset or explicit surface")
            parent=self.store.experiment(surface_fit_id)
            expected={"ssvi_surface":"ssvi_calibrate","convex_surface":"convex_calibrate"}[method]
            if parent["method"]!=expected or parent["result"].get("accepted") is not True:
                raise ValueError("Bound surface evaluation requires an accepted surface calibration of the same family; inspect rejected fit diagnostics first")
            if parent.get("surface_approval",{}).get("pricing_scope")=="calibrated_expiries":
                maturities=parent["surface_approval"]["calibrated_maturities"]
                queries=params.get("queries",[])
                if not isinstance(queries,list) or any(not isinstance(query,dict) or query.get("maturity") not in maturities for query in queries):
                    raise ValueError("This accepted fit covers calibrated expiries only; no whole-expiry holdout validated interpolation. Use the exact saved maturities or an explicit surface for a separately labelled model scenario.")
            params["surface"]=parent["result"]["surface"]
            if parent.get("dataset_id"):
                source=self.store.dataset(parent["dataset_id"])
                if source["dataset"]["records_hash"]!=parent["dataset_hash"]:
                    raise RuntimeError("Source calibration dataset identity changed")
                self.store.read_blob(source["dataset"]["raw_hash"])
            data_binding={"kind":"accepted_ssvi_surface" if method=="ssvi_surface" else "accepted_convex_surface","fit_id":surface_fit_id,"fit_receipt_hash":parent["receipt_hash"],
                          "surface_hash":digest(params["surface"]),"source_dataset_id":parent.get("dataset_id"),"source_dataset_hash":parent.get("dataset_hash")}
        elif dataset_id and method in {"ssvi_calibrate","convex_calibrate"}:
            from . import vol_surface
            from . import market_data
            if body.get("as_of") or body.get("calibration_expiry"):
                raise ValueError("Surface calibration uses a received multi-expiry snapshot; historical reconstruction or a single calibration_expiry is not supported")
            if "quotes" in params or "holdout_expiries" in params:
                raise ValueError("Bound surface quotes and expiry holdouts are selected from the saved dataset; provide explicit inputs without dataset_id to control them directly")
            selection=body.get("surface_selection",{})
            if not isinstance(selection,dict) or set(selection)-{"max_quotes","max_expiries","min_days","max_days","max_relative_spread","holdout_every","holdout_expiry_every","mode"}:
                raise ValueError("Unknown surface selection controls")
            snapshot=self.store.dataset(dataset_id);metadata=snapshot["dataset"]
            if metadata["source_id"]!="deribit_options":raise ValueError("Bound surface calibration requires a Deribit inverse-option snapshot")
            self.store.read_blob(metadata["raw_hash"])
            job=vol_surface.surface_inputs(snapshot,**selection)
            if method=="convex_calibrate":
                job["params"]={key:value for key,value in job["params"].items() if key in {"quotes","holdout_expiries","extrapolation"}}
            params={**job["params"],**params}
            selector=ROOT/"quantlab/vol_surface.py"
            _,selector_hash=self.store.archive_engine(selector)
            if selector_hash!=vol_surface._SOURCE_HASH:raise RuntimeError("Surface selector changed after startup; restart before calibrating")
            _,market_hash=self.store.archive_engine(ROOT/"quantlab/market_data.py")
            if market_hash!=market_data._SOURCE_HASH:raise RuntimeError("Surface quote conventions changed after startup; restart before calibrating")
            dataset_hash=metadata["records_hash"]
            warnings.extend(metadata["warnings"])
            data_binding={"kind":"Deribit inverse-option SSVI surface calibration" if method=="ssvi_calibrate" else "Deribit inverse-option convex surface calibration","expiries":job["expiries"],"selection":job["selection"],
                          "quality":job["quality"],"provenance":job.get("provenance",{}),"selection_sha256":selector_hash,"market_data_sha256":market_hash,
                          "source_raw_hash":metadata["raw_hash"],"source_receipt":metadata["fetched_at"]}
        elif dataset_id and method in {"sabr_calibrate","heston_calibrate"}:
            from .market_data import calibration_inputs
            if body.get("as_of"):
                raise ValueError("Current-chain calibration cannot reconstruct a historical as_of market; use an observed snapshot and its retained receipt time")
            snapshot = self.store.dataset(dataset_id)
            metadata = snapshot["dataset"]
            if metadata["source_id"] != "deribit_options":
                raise ValueError("Bound calibration requires a Deribit inverse-option snapshot; other quote conventions require explicit parameters")
            if "quotes" in params:
                raise ValueError("Provide either a bound option snapshot or explicit quotes, not both")
            selection = body.get("calibration_selection",{})
            if not isinstance(selection,dict) or set(selection)-{"max_quotes","min_days","max_days","max_relative_spread","holdout_every"}:
                raise ValueError("Unknown calibration selection fields")
            jobs = calibration_inputs(snapshot,model=method.removesuffix("_calibrate"),expiry=body.get("calibration_expiry"),**selection)
            if not jobs:
                raise ValueError("No eligible two-sided option quotes for the selected expiry and fixed selection rules")
            job = jobs[0]
            params = {**job["params"],**params}
            dataset_hash = metadata["records_hash"]
            warnings.extend(metadata["warnings"])
            if len(jobs)>1:
                warnings.append("SABR selected the earliest eligible expiry; provide calibration_expiry to choose another. No expiry was chosen using its fit result.")
            data_binding = {"kind":"Deribit inverse-option calibration","expiries":job["expiries"],"selection":selection,"quality":job["quality"],"selection_sha256":hashlib.sha256((ROOT/"quantlab"/"market_data.py").read_bytes()).hexdigest()}
        elif dataset_id:
            from .data_engineering import align_prices, align_series
            snapshot = self.store.dataset(dataset_id)
            metadata, records = snapshot["dataset"], snapshot["records"]
            dataset_hash = metadata["records_hash"]
            warnings.extend(metadata["warnings"])
            series_fields = {"stationarity":"series", "ou_model":"series", "kalman_filter":"observations"}
            single_fields = {"risk":"returns", "performance":"returns", "garch":"returns", "backtest":"prices", "walk_forward":"prices"}
            matrix_methods = {"covariance_model", "risk_model", "portfolio", "multi_asset_backtest"}
            if method not in set(series_fields) | set(single_fields) | matrix_methods:
                raise ValueError("This method needs explicit inputs; use a pipeline to feed estimated covariance or model outputs into it")
            if any(key in params for key in ("prices", "returns", "series", "observations")):
                raise ValueError("Provide either dataset_id or explicit observation arrays, not both")
            field = body.get("value_field", "close")
            if not isinstance(field, str) or not field or len(field) > 100:
                raise ValueError("value_field must be a field name")
            try:
                if method in series_fields:
                    panel = align_series(records, field=field, symbols=body.get("symbols"), as_of=body.get("as_of"))
                    values = panel["values"]
                else:
                    mapped = records if field == "close" else [{**row, "close": row.get(field)} for row in records]
                    panel = align_prices(mapped, symbols=body.get("symbols"), as_of=body.get("as_of"))
                    values = panel["prices"]
            except ValueError as exc:
                if "duplicate" in str(exc).lower() or "revision" in str(exc).lower():
                    raise ValueError("A unique event_time per instrument or an unambiguous as_of revision is required: " + str(exc)) from exc
                raise
            if len(values) < 3:
                raise ValueError("At least three eligible aligned observations required")
            if method in set(single_fields) | set(series_fields) and len(panel["symbols"]) != 1:
                raise ValueError("Select exactly one symbol/series for this method")
            warnings.extend(panel["warnings"])
            data_binding = {"symbols": panel["symbols"], "timestamps": panel["timestamps"], "value_field": field, "alignment": "exact intersection, no fill", "transform_sha256": hashlib.sha256((ROOT / "quantlab" / "data_engineering.py").read_bytes()).hexdigest()}
            if method in series_fields:
                params[series_fields[method]] = [row[0] for row in values]
            elif method == "multi_asset_backtest":
                params["prices"] = values
                targets = params.get("target_weights")
                if not isinstance(targets, list) or len(targets) != len(values):
                    raise ValueError("target_weights needs one row per aligned price close (null means no new signal)")
                provided = params.get("availability_indices", list(range(len(values))))
                if not isinstance(provided, list) or len(provided) != len(values) or any(type(index) is not int or index < 0 for index in provided):
                    raise ValueError("availability_indices must contain one nonnegative integer per aligned row")
                merged = list(provided)
                for i, target in enumerate(targets):
                    if target is None:
                        continue
                    publication_indices = panel["available_indices"][i]
                    if any(index is None for index in publication_indices):
                        raise ValueError("A bound trading signal needs verified publication times for every current-row input; unknown or out-of-panel publication cannot execute")
                    merged[i] = max(merged[i], *publication_indices)
                params["availability_indices"] = merged
                warnings.append("Bound target signals are conservatively unavailable before every aligned current-row price input; additional feature dependencies remain the author's responsibility.")
            elif method in {"backtest", "walk_forward"}:
                params["prices"] = [row[0] for row in values]
            else:
                def price_return(a, b):
                    if a == 0:
                        if b != 0:
                            raise ValueError("A total-loss price cannot resurrect")
                        return 0.
                    return b/a-1
                matrix = [[price_return(a,b) for a,b in zip(previous,current)] for previous,current in zip(values,values[1:])]
                params["returns"] = [row[0] for row in matrix] if method in single_fields else matrix
        if definition.get("runtime") == "scipy-highs":
            from .solvers import dependency_info
            runtime = dependency_info()
            if not runtime["available"]:
                raise RuntimeError("Install the pinned native solver dependencies: python -m pip install -r requirements-solver.txt")
            core_path, engine_hash = self.store.archive_engine(ROOT / "quantlab" / "solvers.py")
            if engine_hash!=runtime["adapter_sha256"]:
                raise RuntimeError("Solver adapter changed after startup; restart before running a solver method")
            engine = {"language":"C++ HiGHS with Python adapter", "runtime_kind":"scipy-highs", "runtime":runtime, "sha256":engine_hash, "platform_version":__version__}
        else:
            core_path, engine_hash = self.store.archive_engine(native.engine_path())
            engine = {"language":"C++20", "sha256":engine_hash, "platform_version":__version__}
        result = native.run(method, params, engine_path=core_path)
        warnings.extend(["Local single-user research engine; model assumptions and data coverage must be assessed for the hypothesis."])
        if method == "backtest":
            warnings.append("Single-instrument educational signal model; fixed bps costs do not model market impact, delistings, or corporate actions.")
            warnings.append("as_of filters a snapshot only; this method does not enforce publication availability separately at each execution bar and is not a point-in-time event replay.")
        if method == "factor":
            warnings.append("Single-factor exploratory fit; not a multiple-testing-adjusted discovery or an out-of-sample validation.")
        if method == "event_study":
            warnings.append("Event-study t statistics assume independent events; overlapping windows and correlated issuers require additional inference controls.")
        if method == "walk_forward":
            warnings.append("Rolling-window SMA parameter selection; each fold resets to cash and liquidates at the final test close. Costs apply at fold boundaries. Price coverage and publication validity remain data requirements.")
        warnings.extend(definition.get("assumptions", []))
        receipt={"method": method, "params": params, "result": result, "hypothesis": str(body.get("hypothesis", ""))[:4000], "dataset_id": dataset_id, "dataset_hash": dataset_hash, "data_binding": data_binding, "as_of": body.get("as_of"), "input_hash": digest({"method": method, "params": params}), "model_contract": definition, "model_contract_hash": digest(definition), "engine": engine, "warnings": warnings}
        if method in {"ssvi_calibrate","convex_calibrate"} and result.get("surface"):
            held=params.get("holdout_expiries",[])
            receipt["surface_approval"]={"accepted":result.get("accepted") is True,
                "pricing_scope":"supported_model_domain_with_finite_holdout_checks" if held else "calibrated_expiries",
                "calibrated_maturities":result["surface"]["maturities"],"tested_whole_expiry_maturities":held,
                "note":"Finite held-out quote checks assess these observations only; the static-arbitrage certificate is separate from economic fit and predictive accuracy."}
        return self.store.save_experiment(receipt)

    def reproduce(self, experiment_id):
        original = self.store.experiment(experiment_id)
        original_hash = original["engine"]["sha256"]
        if original["engine"].get("runtime_kind") == "scipy-highs":
            from .solvers import dependency_info
            current_runtime = dependency_info()
            expected_runtime = original["engine"]["runtime"]
            # Adapter source is archived separately; native runtime identity must
            # still match. Never silently claim binary portability for SciPy.
            keys = ("numpy_version","scipy_version","highs_version","native_runtime_sha256","python_version")
            if not current_runtime["available"] or any(current_runtime.get(k) != expected_runtime.get(k) for k in keys):
                raise RuntimeError("Replay requires the original pinned native solver runtime; installed versions or binary identity changed")
            current_path = ROOT / "quantlab" / "solvers.py"
            archived = self.store.home / "engines" / (original_hash + ".py")
            if archived.is_file() and hashlib.sha256(archived.read_bytes()).hexdigest() != original_hash:
                raise RuntimeError("Archived solver adapter integrity failure")
            archived = archived if archived.is_file() else None
        else:
            current_path = native.engine_path()
            archived = self.store.archived_engine(original_hash)
        engine_hash = hashlib.sha256(current_path.read_bytes()).hexdigest()
        current_engine_matches = engine_hash == original_hash
        replay_engine = archived or current_path
        engine_matches = current_engine_matches or archived is not None
        data_matches = True
        if original.get("dataset_id"):
            dataset = self.store.dataset(original["dataset_id"])
            data_matches = dataset["dataset"]["records_hash"] == original["dataset_hash"]
            if (original.get("data_binding") or {}).get("kind") in {"Deribit inverse-option SSVI surface calibration","Deribit inverse-option convex surface calibration"}:
                self.store.read_blob(original["data_binding"]["source_raw_hash"])
                selector_hash=original["data_binding"]["selection_sha256"]
                selector=self.store.home/"engines"/(selector_hash+".py")
                if not selector.is_file() or hashlib.sha256(selector.read_bytes()).hexdigest()!=selector_hash:
                    raise RuntimeError("Archived surface selector integrity failure")
                market_hash=original["data_binding"]["market_data_sha256"]
                helper=self.store.home/"engines"/(market_hash+".py")
                if not helper.is_file() or hashlib.sha256(helper.read_bytes()).hexdigest()!=market_hash:
                    raise RuntimeError("Archived surface quote conventions integrity failure")
        if (original.get("data_binding") or {}).get("kind") in {"accepted_ssvi_surface","accepted_convex_surface"}:
            binding=original["data_binding"];parent=self.store.experiment(binding["fit_id"])
            data_matches=data_matches and parent["receipt_hash"]==binding["fit_receipt_hash"] and digest(parent["result"]["surface"])==binding["surface_hash"]
            if binding.get("source_dataset_id"):
                source=self.store.dataset(binding["source_dataset_id"])
                self.store.read_blob(source["dataset"]["raw_hash"])
                data_matches=data_matches and source["dataset"]["records_hash"]==binding["source_dataset_hash"]
        if (original.get("data_binding") or {}).get("kind")=="dated_multicurve_rates":
            from .rates_workflow import verify_binding
            verify_binding(self.store,original["data_binding"])
        if (original.get("data_binding") or {}).get("kind") in {"cross_currency_portfolio","fx_ledger_attribution"}:
            from .fx import verify_binding
            binding=original["data_binding"]
            if binding.get("method")!=original["method"] or binding.get("native_params_hash")!=digest(original["params"]):
                raise RuntimeError("Frozen FX calculation parameters disagree with their source binding")
            verify_binding(self.store,original["data_binding"])
        if (original.get("data_binding") or {}).get("kind")=="multi_period_portfolio_plan":
            from .planning import verify_binding
            binding=original["data_binding"]
            if original["method"]!="multi_period_portfolio" or binding.get("native_params_hash")!=digest(original["params"]):
                raise RuntimeError("Frozen planning parameters disagree with their source binding")
            verify_binding(self.store,binding)
        if (original.get("data_binding") or {}).get("kind") == "research_dataset":
            from .research_data import verify_binding
            binding = original["data_binding"]
            if binding.get("method") != original["method"] or binding.get("dataset_id") != original.get("dataset_id") or binding.get("records_hash") != original.get("dataset_hash"):
                raise RuntimeError("Frozen research method/dataset disagree with their binding")
            verify_binding(self.store, binding, original["params"])
        result = native.run(original["method"], original["params"], engine_path=replay_engine, contract=original.get("model_contract"))
        result_matches = digest(result) == digest(original["result"])
        return {"id": experiment_id, "matches": result_matches and engine_matches and data_matches, "result_matches": result_matches, "engine_matches": engine_matches, "current_engine_matches": current_engine_matches, "replay_engine": "archived" if archived else "current", "data_matches": data_matches, "original_result_hash": digest(original["result"]), "rerun_result_hash": digest(result), "result": result}

    def pipeline(self, specification):
        if isinstance(specification, dict) and isinstance(specification.get("steps"), list) and any(isinstance(step, dict) and "operation" in step for step in specification["steps"]):
            from .research_workflows import run
            return run(self, specification)
        steps = specification.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 20:
            raise ValueError("A pipeline needs 1 to 20 sequential model steps")
        seen = set()
        for step in steps:
            if not isinstance(step, dict) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", str(step.get("id", ""))) or step["id"] in seen:
                raise ValueError("Each pipeline step needs a unique identifier")
            if set(step) - {"id", "method", "params", "dataset_id", "symbols", "as_of", "hypothesis", "value_field", "calibration_expiry", "calibration_selection","surface_selection","surface_fit_id","dated_trade","rate_selection","rate_curve_fit_id","fixing_dataset_ids","fx_selection","planning_selection","research_selection"}:
                raise ValueError("Unknown pipeline step fields")
            seen.add(step["id"])
        completed = {}
        receipts = []
        failure = None
        def resolve(value, depth=0):
            if depth > 40:
                raise ValueError("Pipeline reference nesting exceeds limit")
            if isinstance(value, dict):
                if "$ref" in value:
                    if set(value) != {"$ref"} or not isinstance(value["$ref"], str):
                        raise ValueError("Reference objects must contain only a string $ref")
                    parts = value["$ref"].split(".")
                    if not 2 <= len(parts) <= 20 or parts[0] not in completed:
                        raise ValueError("References must name an earlier completed step")
                    node = completed[parts[0]]
                    for component in parts[1:]:
                        if isinstance(node, dict) and component in node:
                            node = node[component]
                        elif isinstance(node, list) and component.isdecimal() and int(component) < len(node):
                            node = node[int(component)]
                        else:
                            raise ValueError("Pipeline reference does not exist: " + value["$ref"])
                    return node
                return {key: resolve(item, depth+1) for key, item in value.items()}
            if isinstance(value, list):
                return [resolve(item, depth+1) for item in value]
            return value
        for step in steps:
            try:
                body = resolve({key: value for key, value in step.items() if key != "id"})
                receipt = self.run(body)
                completed[step["id"]] = receipt
                receipts.append({"step_id": step["id"], "experiment_id": receipt["id"], "receipt_hash": receipt["receipt_hash"], "method": receipt["method"]})
                failed_flags = [key for key,value in receipt["result"].items() if (key in {"converged","accepted","feasible"} or key.endswith(("_converged","_accepted"))) and value is False]
                if failed_flags:
                    failure = {"step_id": step["id"], "error": "Numerical acceptance failed (" + ", ".join(failed_flags) + "); downstream steps were not run."}
                    break
            except (ValueError, RuntimeError, KeyError, TypeError) as exc:
                failure = {"step_id": step["id"], "error": str(exc)}
                break
        return self.store.save_workflow({"name": str(specification.get("name", "Research pipeline"))[:300], "specification": specification, "specification_hash": digest(specification), "status": "failed" if failure else "completed", "steps": receipts, "failure": failure, "platform_version": __version__})

    def reproduce_pipeline(self, identifier):
        from .research_workflows import reproduce
        return reproduce(self, identifier)

    def workflow(self, identifier):
        receipt = self.store.workflow(identifier)
        if receipt.get("schema") == "quantlab2.research-workflow.v1":
            from .research_workflows import get
            return get(self.store, identifier)
        return receipt

    def compile_custom_node(self, body):
        from . import custom_nodes
        return custom_nodes.compile_node(self, body)

    def execute_compiled_custom_node(self, body):
        from . import custom_nodes
        return custom_nodes.execute_compiled(self, body)

    def compiler_status(self):
        from . import python_to_cpp
        return python_to_cpp.compiler_status()

    def evaluate_signal_node(self, body):
        from . import listeners
        return listeners.evaluate_signal_node(self, body)

    def _hydrate_table(self, value, dataset_id=None):
        if isinstance(value, dict) and isinstance(value.get("rows"), list):
            return value
        if isinstance(value, dict) and isinstance(value.get("id"), str) and len(value["id"]) == 32:
            dataset_id = value["id"]
        elif isinstance(value, str) and len(value) == 32:
            dataset_id = value
        if dataset_id:
            loaded = self.store.dataset(dataset_id)
            return {"kind": "table", "dataset_id": dataset_id, "rows": loaded.get("records") or []}
        return value

    def run_logic_step(self, body):
        from . import logic_nodes
        inputs = dict(body.get("inputs") or {})
        for k in ("a", "b", "table"):
            if k in body and body[k] is not None:
                inputs[k] = body[k]
        if "table" in inputs or body.get("dataset_id"):
            inputs["table"] = self._hydrate_table(inputs.get("table"), body.get("dataset_id"))
        return logic_nodes.run_logic_node(body.get("op", "compare"), inputs, body.get("params"))

    def run_control_step(self, body):
        from . import logic_nodes
        inputs = dict(body.get("inputs") or {})
        for k in ("condition", "if_true", "if_false", "value", "selector", "items", "a", "b"):
            if k in body and body[k] is not None:
                inputs[k] = body[k]
        return logic_nodes.run_logic_node(body.get("op", "if_else"), inputs, body.get("params"))

    def run_indicator_step(self, body):
        from . import indicators
        return indicators.compute_indicator(
            body.get("indicator", "sma"),
            body.get("series"),
            body.get("params"),
            secondary_input=body.get("secondary"),
        )

    def run_data_op_step(self, body):
        from . import data_ops
        inputs = {"table": self._hydrate_table(body.get("table"), body.get("dataset_id"))}
        if body.get("table_b") is not None:
            inputs["table_b"] = self._hydrate_table(body.get("table_b"))
        return data_ops.run_data_op(body.get("op", "filter"), inputs, body.get("params"))

    def run_stats_step(self, body):
        from . import stats_nodes
        inputs = dict(body.get("inputs") or {})
        for k in ("series", "series_b", "table"):
            if k in body and body[k] is not None:
                inputs[k] = body[k]
        if "table" in inputs or body.get("dataset_id"):
            inputs["table"] = self._hydrate_table(inputs.get("table"), body.get("dataset_id"))
        return stats_nodes.run_stats_node(body.get("op", "descriptive"), inputs, body.get("params"))

    def run_ml_step(self, body):
        from . import ml_nodes
        inputs = dict(body.get("inputs") or {})
        for k in ("table", "model", "y_true", "y_pred"):
            if k in body and body[k] is not None:
                inputs[k] = body[k]
        if "table" in inputs or body.get("dataset_id"):
            inputs["table"] = self._hydrate_table(inputs.get("table"), body.get("dataset_id"))
        return ml_nodes.run_ml_node(
            body.get("op", "train"), inputs, body.get("params"),
            model_dir=self.store.home / "engines" / "models",
        )

    def run_vision_step(self, body):
        from . import vision_nlp_nodes
        inputs = dict(body.get("inputs") or {})
        for k in ("image", "image_b", "band_a", "band_b"):
            if k in body and body[k] is not None:
                inputs[k] = body[k]
        return vision_nlp_nodes.run_vision_node(
            body.get("op", "inspect"), inputs, body.get("params"),
            export_dir=self.store.home / "exports" / "vision",
        )

    def run_nlp_step(self, body):
        from . import vision_nlp_nodes
        inputs = dict(body.get("inputs") or {})
        for k in ("documents", "table", "text"):
            if k in body and body[k] is not None:
                inputs[k] = body[k]
        if "table" in inputs or body.get("dataset_id"):
            inputs["table"] = self._hydrate_table(inputs.get("table"), body.get("dataset_id"))
        return vision_nlp_nodes.run_nlp_node(body.get("op", "tfidf"), inputs, body.get("params"))

    def run_listener_action_step(self, body):
        from . import listener_nodes
        return listener_nodes.run_listener_action(self, body)

    def run_data_value_step(self, body):
        from . import data_display_nodes
        return data_display_nodes.run_data_value_node(self, body)

    def run_display_step(self, body):
        from . import data_display_nodes
        return data_display_nodes.run_display_node(self, body)

    def workflow_step_output(self, workflow_id, step_id):
        from .research_workflows import get as get_workflow, _original_result
        wf = get_workflow(self.store, workflow_id)
        step = next((s for s in wf.get("steps") or [] if s.get("step_id") == step_id), None)
        if step is None:
            raise KeyError("Workflow step not found")
        if step.get("status") != "completed" or not step.get("output"):
            return {"step_id": step_id, "operation": step.get("operation"), "status": step.get("status"), "payload": None}
        payload = _original_result(self.store, step["operation"], step["output"])
        return {"step_id": step_id, "operation": step["operation"], "status": step["status"], "payload": payload}

    def listeners_overview(self):
        from . import listeners
        return listeners.overview(self.store.home)

    def save_listener(self, body):
        from . import listeners
        return listeners.save_listener(self, body)

    def delete_listener(self, listener_id):
        from . import listeners
        return listeners.delete_listener(self.store.home, listener_id)

    def evaluate_listener(self, listener_id, *, notify=True, force=False):
        from . import listeners
        return listeners.evaluate_listener(self, listener_id, notify=notify, force=force)

    def tick_listeners(self, *, notify=True, force=False):
        from . import listeners
        return listeners.tick_due_listeners(self, notify=notify, force=force)

    def listener_daemon(self, action, enabled=None):
        from . import listeners
        if action == "start":
            return listeners.start_daemon(self.store.home)
        if action == "stop":
            return listeners.stop_daemon(self.store.home)
        if action == "autostart":
            return listeners.set_autostart(self.store.home, bool(enabled))
        if action == "status":
            return listeners.daemon_status(self.store.home)
        raise ValueError("Daemon action must be start, stop, status, or autostart")

    def test_listener_notification(self, body=None):
        from . import listeners
        body = body if isinstance(body, dict) else {}
        return listeners.send_windows_notification(
            body.get("title", "QuantLab2 Signal Listener Test"),
            body.get("message", "Windows background notifications are active for your node-based signal listeners."),
            severity=body.get("severity", "info"),
        )
