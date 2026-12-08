"""Small Python client for trusted local scripts or authenticated API clients.

Trusted local scripts have the current user's filesystem/credential privileges.
They are not isolated research containers.
"""
import json
import urllib.parse
import urllib.request

from .service import Service


class LocalClient:
    def __init__(self, home=None):
        self.service = Service(home)

    def catalog(self):
        return self.service.catalog()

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

    def fetch(self, source_id, **params):
        return self.service.fetch({"source_id": source_id, "params": params})

    def run(self, method, params=None, *, dataset_id=None, hypothesis="", as_of=None, symbols=None, value_field="close", calibration_expiry=None, calibration_selection=None,surface_selection=None,surface_fit_id=None,dated_trade=None,rate_selection=None,rate_curve_fit_id=None,fixing_dataset_ids=None,fx_selection=None,planning_selection=None):
        return self.service.run({"method": method, "params": params or {}, "dataset_id": dataset_id, "hypothesis": hypothesis, "as_of": as_of, "symbols": symbols, "value_field": value_field,"calibration_expiry":calibration_expiry,"calibration_selection":calibration_selection or {},"surface_selection":surface_selection or {},"surface_fit_id":surface_fit_id,"dated_trade":dated_trade,"rate_selection":rate_selection or {},"rate_curve_fit_id":rate_curve_fit_id,"fixing_dataset_ids":fixing_dataset_ids or [],"fx_selection":fx_selection,"planning_selection":planning_selection})

    def methods(self):
        from .native import definitions
        return definitions()

    def dataset(self, dataset_id, as_of=None):
        return self.service.store.dataset(dataset_id, as_of)

    def reproduce(self, experiment_id):
        return self.service.reproduce(experiment_id)

    def pipeline(self, specification):
        return self.service.pipeline(specification)

    def instrument(self, operation, **params):
        return self.service.instrument({"operation":operation,"params":params})

    def script(self, script, inputs=None, timeout_seconds=10):
        return self.service.script({"script":script,"inputs":inputs,"timeout_seconds":timeout_seconds})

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

    def request(self, path, body=None):
        if not path.startswith("/api/") or ".." in path:
            raise ValueError("Use an API-relative path")
        req = urllib.request.Request(self.base_url + path, data=json.dumps(body, allow_nan=False).encode() if body is not None else None, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with self.opener.open(req, timeout=120) as response:
            return json.load(response)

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

    def run(self, method, params=None, **metadata):
        return self.request("/api/research/run", {"method": method, "params": params or {}, **metadata})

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
