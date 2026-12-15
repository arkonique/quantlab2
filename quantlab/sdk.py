"""Small Python client for trusted local scripts or authenticated API clients.

Trusted local scripts have the current user's filesystem/credential privileges.
They are not isolated research containers.
"""
import json
import base64
import hashlib
import urllib.parse
import urllib.request

from .service import Service


class LocalClient:
    def __init__(self, home=None):
        self.service = Service(home)

    def call(self, method, *args, **kwargs):
        """Invoke any exact public application operation without wrapper aliases."""
        from .platform_api import invoke
        return invoke(self.service, method, args, kwargs)

    def operations(self):
        """Discover all public application operations and their exact signatures."""
        from .platform_api import operations_manifest
        return operations_manifest()

    def catalog(self):
        return self.service.catalog()

    def plots(self):
        return self.service.plots()

    def plot(self, identifier):
        return self.service.plot(identifier)

    def save_plot(self, spec, name=None):
        return self.service.plots({"spec": spec, **({"name": name} if name is not None else {})})

    def projects(self):
        return self.service.projects()

    def create_project(self, **content):
        return self.service.projects(content)

    def project(self, identifier, revision=None):
        return self.service.project(identifier, revision)

    def project_report(self, identifier, revision=None):
        return self.service.project_report(identifier, revision)

    def revise_project(self, identifier, expected_revision, **content):
        return self.service.revise_project(identifier, {"expected_revision": expected_revision, **content})

    def compare_project(self, identifier, **selection):
        return self.service.compare_project(identifier, selection)

    def project_entities(self, identifier, effective_date, **selection):
        return self.service.project_entities(identifier, {"effective_date": effective_date, **selection})

    def schedules(self):
        return self.service.schedules()

    def schedule(self, identifier):
        return self.service.schedule(identifier)

    def save_schedule(self, **controls):
        return self.service.schedules({"action": "create", **controls})

    def schedule_action(self, action, identifier, expected_revision, **controls):
        return self.service.schedules({"action": action, "id": identifier, "expected_revision": expected_revision, **controls})

    def learning(self):
        return self.service.learning()

    def learning_progress(self,action,step_id=None):
        return self.service.learning_progress({'action':action,**({'step_id':step_id} if step_id is not None else {})})

    def manual(self,identifier):
        return self.service.learning_manual(identifier)

    def export_capabilities(self):
        return self.service.export_capabilities()

    def strategy_export(self,target,*,receipt_id=None,spec=None):
        return self.service.strategy_export({'target':target,**({'receipt_id':receipt_id} if receipt_id is not None else {}),**({'spec':spec} if spec is not None else {})})

    def signal_export(self, dataset_id, *, target, symbol, timeframe, fields):
        return self.service.signal_export(dict(dataset_id=dataset_id, target=target, symbol=symbol, timeframe=timeframe, fields=fields))

    def fetch(self, source_id, **params):
        return self.service.fetch({"source_id": source_id, "params": params})

    def run(self, method, params=None, *, dataset_id=None, hypothesis="", as_of=None, symbols=None, value_field="close", calibration_expiry=None, calibration_selection=None,surface_selection=None,surface_fit_id=None,dated_trade=None,rate_selection=None,rate_curve_fit_id=None,fixing_dataset_ids=None,fx_selection=None,planning_selection=None,research_selection=None):
        return self.service.run({"method": method, "params": params or {}, "dataset_id": dataset_id, "hypothesis": hypothesis, "as_of": as_of, "symbols": symbols, "value_field": value_field,"calibration_expiry":calibration_expiry,"calibration_selection":calibration_selection or {},"surface_selection":surface_selection or {},"surface_fit_id":surface_fit_id,"dated_trade":dated_trade,"rate_selection":rate_selection or {},"rate_curve_fit_id":rate_curve_fit_id,"fixing_dataset_ids":fixing_dataset_ids or [],"fx_selection":fx_selection,"planning_selection":planning_selection,"research_selection":research_selection})

    def methods(self):
        from .native import definitions
        return definitions()

    def dataset(self, dataset_id, as_of=None):
        return self.service.store.dataset(dataset_id, as_of)

    def dataset_raw(self, dataset_id):
        return self.service.store.dataset_raw(dataset_id)

    def prepare(self, specification):
        return self.service.prepare(specification)

    def prepared(self, dataset_id):
        return self.service.prepared(dataset_id)

    def reproduce_prepared(self, dataset_id):
        return self.service.reproduce_prepared(dataset_id)

    def reproduce(self, experiment_id):
        return self.service.reproduce(experiment_id)

    def pipeline(self, specification):
        return self.service.pipeline(specification)

    def graphs(self):
        return self.service.research_graphs()

    def graph_capabilities(self):
        return self.service.graph_capabilities()

    def create_graph(self, graph):
        return self.service.research_graphs(graph)

    def graph(self, identifier, revision=None):
        return self.service.research_graph(identifier, revision)

    def save_graph(self, identifier, graph, *, expected_revision, expected_receipt_hash):
        return self.service.revise_research_graph(identifier, {"graph": graph, "expected_revision": expected_revision, "expected_receipt_hash": expected_receipt_hash})

    def validate_graph(self, graph):
        return self.service.validate_graph(graph)

    def compile_graph(self, graph, node_id=None):
        return self.service.compile_graph(graph, node_id)

    def export_graph(self, identifier, revision=None):
        return self.service.export_graph(identifier, revision)

    def import_graph(self, document, project_id=None):
        return self.service.import_graph(document, project_id)

    def run_graph(self, graph_id, **controls):
        return self.service.graph_run({"graph_id": graph_id, **controls})

    def graph_run_receipt(self, identifier):
        return self.service.graph_run_receipt(identifier)

    def graph_runs(self, graph_id):
        return self.service.graph_runs(graph_id)

    def reproduce_pipeline(self, identifier):
        return self.service.reproduce_pipeline(identifier)

    def workflow(self, identifier):
        return self.service.workflow(identifier)

    def instrument(self, operation, **params):
        return self.service.instrument({"operation":operation,"params":params})

    def script(self, script, inputs=None, timeout_seconds=10):
        return self.service.script({"script":script,"inputs":inputs,"timeout_seconds":timeout_seconds})

    def research_runtime(self, *, build=False):
        return self.service.research_runtime({"action": "build"} if build else None)

    def research_scripts(self):
        return self.service.research_scripts()

    def custom_nodes(self):
        return self.service.custom_nodes()

    def import_custom_node(self, filename, code, *, replace=False):
        return self.service.import_custom_node({"filename": filename, "code": code, "replace": replace})

    def run_custom_node(self, definition, inputs=None, **selection):
        return self.service.run_custom_node({"definition": definition, "inputs": {} if inputs is None else inputs, **selection})

    def custom_node_result(self, script_id):
        return self.service.custom_node_result(script_id)

    def save_research_script(self, code, **selection):
        return self.service.save_research_script({"code": code, **selection})

    def run_research_script(self, code, **selection):
        return self.service.run_research_script({"code": code, **selection})

    def research_script(self, identifier):
        return self.service.research_script(identifier)

    def export_research_script(self, identifier):
        return self.service.export_research_script(identifier)

    def research_artifact(self, script_id, artifact_id):
        return self.service.research_artifact(script_id, artifact_id)[1]

    def import_research_file(self, data, filename, **options):
        return self.service.import_research_file(data, filename, **options)

    def text_features(self, action, **selection):
        return self.service.text_features({"action": action, **selection})

    def research_file(self, dataset_id):
        return self.service.research_file(dataset_id)[1]

    def extract_document(self, dataset_id, **controls):
        return self.service.extract_document({"dataset_id": dataset_id, **controls})

    def extracted_document(self, dataset_id):
        return self.service.extracted_document(dataset_id)

    def reproduce_document(self, dataset_id):
        return self.service.reproduce_document(dataset_id)

    def raster_features(self, operation, **selection):
        return self.service.raster_features({"operation": operation, **selection})

    def raster_feature(self, dataset_id):
        return self.service.raster_feature(dataset_id)

    def reproduce_raster_features(self, dataset_id):
        return self.service.reproduce_raster_features(dataset_id)

    def publish_research_artifact(self, script_id, artifact_id, **controls):
        return self.service.publish_research_artifact({"script_id": script_id, "artifact_id": artifact_id, **controls})

    def reproduce_research_script(self, identifier):
        return self.service.reproduce_research_script(identifier)

    def validation(self):
        return self.service.validation_status()

    def paper(self,action,**controls):
        return self.service.paper({"action":action,**controls})

    def paper_accounts(self):
        return self.service.paper_accounts()

    def paper_account(self,identifier):
        return self.service.paper_account(identifier)

    def paper_history(self,identifier,section="valuations",limit=25,cursor=None):
        return self.service.paper_history(identifier,section,limit,cursor)

    def paper_replay(self,**controls):
        return self.service.paper_replay(controls)

    def monitoring(self,action=None,**controls):
        return self.service.monitoring({"action":action,**controls}) if action else self.service.monitoring_status()

    def fx(self,action=None,**controls):
        return self.service.fx({"action":action or "run",**controls}) if action or controls else self.service.fx_status()

    def planning(self,action=None,**controls):
        return self.service.planning({"action":action or "run",**controls}) if action or controls else self.service.planning_status()

    def universe(self,effective_date,**controls):
        return self.service.universe({"effective_date":effective_date,**controls})

    def universe_view(self,identifier,**controls):
        return self.service.security_view(identifier,**controls)

    def reproduce_universe(self,identifier):
        return self.service.reproduce_security_view(identifier)

    def reconcile_events(self,manifest,*,artifacts=None,knowledge_as_of=None):
        return self.service.reconcile_events({"manifest":manifest,"artifacts":artifacts or {},"knowledge_as_of":knowledge_as_of})

    def certify_coverage(self,scope,bundle,*,artifacts=None,require_original_vintage=False):
        return self.service.certify_coverage({"scope":scope,"bundle":bundle,"artifacts":artifacts or {},"require_original_vintage":require_original_vintage})

    def history_report(self,identifier,**controls):
        return self.service.reference_report(identifier,**controls)

    def reproduce_history(self,identifier):
        return self.service.reproduce_reference_report(identifier)

    def resolve_history(self,view_id,events_id,*,symbols=None):
        return self.service.resolve_history({"view_id":view_id,"events_id":events_id,"symbols":symbols})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class APIClient:
    def __init__(self, base_url, token):
        url = urllib.parse.urlsplit(base_url)
        if url.username or url.password or url.query or url.fragment:
            raise ValueError("Use a plain service URL without credentials, query, or fragment")
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"}):
            raise ValueError("Remote connections require HTTPS")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.opener = urllib.request.build_opener(_NoRedirect())

    def request(self, path, body=None, *, timeout=120):
        if not path.startswith("/api/") or ".." in path:
            raise ValueError("Use an API-relative path")
        req = urllib.request.Request(self.base_url + path, data=json.dumps(body, allow_nan=False).encode() if body is not None else None, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with self.opener.open(req, timeout=timeout) as response:
            return json.load(response)

    def dataset(self, dataset_id, as_of=None):
        path = "/api/datasets/" + urllib.parse.quote(dataset_id, safe="")
        if as_of is not None:
            path += "?" + urllib.parse.urlencode({"as_of": as_of})
        return self.request(path)

    def dataset_raw(self, dataset_id):
        return self.request("/api/datasets/" + urllib.parse.quote(dataset_id, safe="") + "/raw")

    def import_research_file(self, data, filename, **options):
        from .research_files import MAX_BYTES, MAX_OPTIONS_BYTES, validate_filename
        validate_filename(filename)
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_BYTES:
            raise ValueError("A file must contain 1 byte to 64 MiB")
        encoded = json.dumps(options, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_OPTIONS_BYTES:
            raise ValueError("File options exceed 16 KiB")
        headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/octet-stream",
                   "X-QuantLab-Filename": urllib.parse.quote(filename, safe=""),
                   "X-QuantLab-File-Options": base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")}
        req = urllib.request.Request(self.base_url + "/api/research/files", data=data, headers=headers)
        with self.opener.open(req, timeout=120) as response:
            return json.load(response)

    def text_features(self, action, **selection):
        return self.request("/api/research/text-features", {"action": action, **selection})

    def research_file(self, dataset_id):
        from .research_files import MAX_BYTES
        req = urllib.request.Request(self.base_url + "/api/research/files/" + urllib.parse.quote(dataset_id, safe=""),
                                     headers={"Authorization": "Bearer " + self.token})
        with self.opener.open(req, timeout=120) as response:
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != response.headers.get("X-QuantLab-SHA256"):
                raise RuntimeError("Imported file download hash mismatch")
            return data

    def extract_document(self, dataset_id, **controls):
        return self.request("/api/research/documents/extract", {"dataset_id": dataset_id, **controls}, timeout=420)

    def extracted_document(self, dataset_id):
        return self.request("/api/research/documents/" + urllib.parse.quote(dataset_id, safe=""))

    def reproduce_document(self, dataset_id):
        return self.request("/api/research/documents/" + urllib.parse.quote(dataset_id, safe="") + "/reproduce", {}, timeout=420)

    def raster_features(self, operation, **selection):
        return self.request("/api/research/raster-features", {"operation": operation, **selection}, timeout=420)

    def raster_feature(self, dataset_id):
        return self.request("/api/research/raster-features/" + urllib.parse.quote(dataset_id, safe=""))

    def reproduce_raster_features(self, dataset_id):
        return self.request("/api/research/raster-features/" + urllib.parse.quote(dataset_id, safe="") + "/reproduce", {}, timeout=420)

    def prepare(self, specification):
        return self.request("/api/research/data/prepare", specification)

    def prepared(self, dataset_id):
        return self.request("/api/research/data/" + urllib.parse.quote(dataset_id, safe=""))

    def reproduce_prepared(self, dataset_id):
        return self.request("/api/research/data/" + urllib.parse.quote(dataset_id, safe="") + "/reproduce", {})

    def reproduce(self, experiment_id):
        return self.request("/api/research/reproduce", {"id": experiment_id})

    def plots(self):
        return self.request("/api/plots")

    def plot(self, identifier):
        return self.request("/api/plots/" + urllib.parse.quote(identifier, safe=""))

    def save_plot(self, spec, name=None):
        return self.request("/api/plots", {"spec": spec, **({"name": name} if name is not None else {})})

    def projects(self):
        return self.request("/api/projects")

    def create_project(self, **content):
        return self.request("/api/projects", content)

    def project(self, identifier, revision=None):
        path = "/api/projects/" + urllib.parse.quote(identifier, safe="")
        return self.request(path + ("?" + urllib.parse.urlencode({"revision": revision}) if revision is not None else ""))

    def project_report(self, identifier, revision=None):
        path = "/api/projects/" + urllib.parse.quote(identifier, safe="") + "/report"
        return self.request(path + ("?" + urllib.parse.urlencode({"revision": revision}) if revision is not None else ""))

    def revise_project(self, identifier, expected_revision, **content):
        return self.request("/api/projects/" + urllib.parse.quote(identifier, safe=""), {"expected_revision": expected_revision, **content})

    def compare_project(self, identifier, **selection):
        return self.request("/api/projects/" + urllib.parse.quote(identifier, safe="") + "/compare", selection)

    def project_entities(self, identifier, effective_date, **selection):
        return self.request("/api/projects/" + urllib.parse.quote(identifier, safe="") + "/entities", {"effective_date": effective_date, **selection})

    def schedules(self):
        return self.request("/api/research/schedules")

    def schedule(self, identifier):
        return self.request("/api/research/schedules/" + urllib.parse.quote(identifier, safe=""))

    def save_schedule(self, **controls):
        return self.request("/api/research/schedules", {"action": "create", **controls})

    def schedule_action(self, action, identifier, expected_revision, **controls):
        return self.request("/api/research/schedules", {"action": action, "id": identifier, "expected_revision": expected_revision, **controls})

    def learning(self):
        return self.request('/api/learning')

    def learning_progress(self,action,step_id=None):
        return self.request('/api/learning/progress',{'action':action,**({'step_id':step_id} if step_id is not None else {})})

    def manual(self,identifier):
        return self.request('/api/manuals/'+urllib.parse.quote(identifier,safe=''))

    def export_capabilities(self):
        return self.request('/api/strategy-exports')

    def strategy_export(self,target,*,receipt_id=None,spec=None):
        return self.request('/api/strategy-exports',{'target':target,**({'receipt_id':receipt_id} if receipt_id is not None else {}),**({'spec':spec} if spec is not None else {})})

    def signal_export(self, dataset_id, *, target, symbol, timeframe, fields):
        return self.request('/api/signal-exports', dict(dataset_id=dataset_id, target=target, symbol=symbol, timeframe=timeframe, fields=fields))

    def run(self, method, params=None, **metadata):
        return self.request("/api/research/run", {"method": method, "params": params or {}, **metadata})

    def research_runtime(self, *, build=False):
        return self.request("/api/research/runtime", {"action": "build"} if build else None, timeout=900 if build else 120)

    def research_scripts(self):
        return self.request("/api/research/scripts")

    def custom_nodes(self):
        return self.request("/api/research/custom-nodes")

    def import_custom_node(self, filename, code, *, replace=False):
        return self.request("/api/research/custom-nodes/import", {"filename": filename, "code": code, "replace": replace})

    def run_custom_node(self, definition, inputs=None, **selection):
        return self.request("/api/research/custom-nodes/run", {"definition": definition, "inputs": {} if inputs is None else inputs, **selection}, timeout=420)

    def custom_node_result(self, script_id):
        return self.request("/api/research/custom-node-runs/" + urllib.parse.quote(script_id, safe=""))

    def save_research_script(self, code, **selection):
        return self.request("/api/research/scripts/save", {"code": code, **selection})

    def run_research_script(self, code, **selection):
        return self.request("/api/research/scripts/run", {"code": code, **selection}, timeout=420)

    def research_script(self, identifier):
        return self.request("/api/research/scripts/" + urllib.parse.quote(identifier, safe=""))

    def export_research_script(self, identifier):
        return self.request("/api/research/scripts/" + urllib.parse.quote(identifier, safe="") + "/export")

    def research_artifact(self, script_id, artifact_id):
        path = "/api/research/artifacts/" + urllib.parse.quote(script_id, safe="") + "/" + urllib.parse.quote(artifact_id, safe="")
        req = urllib.request.Request(self.base_url + path, headers={"Authorization": "Bearer " + self.token})
        with self.opener.open(req, timeout=120) as response:
            data = response.read(64 * 1024 * 1024 + 1)
        if len(data) > 64 * 1024 * 1024:
            raise ValueError("Research artifact exceeds 64 MiB")
        return data

    def publish_research_artifact(self, script_id, artifact_id, **controls):
        return self.request("/api/research/artifacts/publish", {"script_id": script_id, "artifact_id": artifact_id, **controls})

    def reproduce_research_script(self, identifier):
        return self.request("/api/research/scripts/reproduce", {"id": identifier}, timeout=420)

    def pipeline(self, specification):
        return self.request("/api/workflows", specification, timeout=1800)

    def graphs(self):
        return self.request("/api/research/graphs")

    def graph_capabilities(self):
        return self.request("/api/research/graphs/capabilities")

    def create_graph(self, graph):
        return self.request("/api/research/graphs", {"graph": graph})

    def graph(self, identifier, revision=None):
        path = "/api/research/graphs/" + urllib.parse.quote(identifier, safe="")
        return self.request(path + ("?revision=" + str(revision) if revision is not None else ""))

    def save_graph(self, identifier, graph, *, expected_revision, expected_receipt_hash):
        return self.request("/api/research/graphs/" + urllib.parse.quote(identifier, safe=""),
                            {"graph": graph, "expected_revision": expected_revision, "expected_receipt_hash": expected_receipt_hash})

    def validate_graph(self, graph):
        return self.request("/api/research/graphs/validate", {"graph": graph})

    def compile_graph(self, graph, node_id=None):
        return self.request("/api/research/graphs/compile", {"graph": graph, **({"node_id": node_id} if node_id is not None else {})})

    def export_graph(self, identifier, revision=None):
        path = "/api/research/graphs/" + urllib.parse.quote(identifier, safe="") + "/export"
        return self.request(path + ("?revision=" + str(revision) if revision is not None else ""))

    def import_graph(self, document, project_id=None):
        return self.request("/api/research/graphs/import", {"document": document, "project_id": project_id})

    def run_graph(self, graph_id, **controls):
        return self.request("/api/research/graphs/run", {"graph_id": graph_id, **controls}, timeout=1800)

    def graph_run_receipt(self, identifier):
        return self.request("/api/research/graph-runs/" + urllib.parse.quote(identifier, safe=""))

    def graph_runs(self, graph_id):
        return self.request("/api/research/graphs/" + urllib.parse.quote(graph_id, safe="") + "/runs")

    def reproduce_pipeline(self, identifier):
        return self.request("/api/workflows/reproduce", {"id": identifier}, timeout=1800)

    def workflow(self, identifier):
        return self.request("/api/workflows/" + urllib.parse.quote(identifier, safe=""))

    def paper(self,action,**controls):
        return self.request("/api/paper",{"action":action,**controls})

    def paper_accounts(self):
        return self.request("/api/paper/accounts")

    def paper_account(self,identifier):
        return self.request("/api/paper/accounts/"+urllib.parse.quote(identifier,safe=""))

    def paper_history(self,identifier,section="valuations",limit=25,cursor=None):
        if type(limit) is not int or not 1<=limit<=100:
            # URL encoding otherwise turns a string or bool into a different
            # wire type than the strict local SDK contract.
            raise ValueError("Paper history limit must be an integer in [1,100]")
        query={"section":section,"limit":limit}
        if cursor is not None:query["cursor"]=cursor
        return self.request("/api/paper/accounts/"+urllib.parse.quote(identifier,safe="")+"/history?"+urllib.parse.urlencode(query))

    def paper_replay(self,**controls):
        return self.request("/api/paper/replay",controls)

    def monitoring(self,action=None,**controls):
        return self.request("/api/monitoring",{"action":action,**controls} if action else None)

    def fx(self,action=None,**controls):
        return self.request("/api/fx",{"action":action or "run",**controls} if action or controls else None)

    def planning(self,action=None,**controls):
        return self.request("/api/planning",{"action":action or "run",**controls} if action or controls else None)
