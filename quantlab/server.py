"""Authenticated loopback HTTP service. External hosting is deliberately gated."""
import hmac
import base64
import json
import mimetypes
import secrets
import threading
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .service import Service
from .store import ROOT
from .vault import seal, unseal

BODY_LIMIT = 8 * 1024 * 1024


def api_token(store):
    encrypted = store.setting("api_token")
    if encrypted:
        return unseal(encrypted)["token"]
    token = secrets.token_urlsafe(36)
    store.set_setting("api_token", seal({"token": token}))
    return token


def make_server(port=8765, home=None):
    service = Service(home)
    token = api_token(service.store)
    launch = secrets.token_urlsafe(32)
    launch_lock = threading.Lock()
    work_limit = threading.BoundedSemaphore(4)

    class Handler(BaseHTTPRequestHandler):
        server_version = "QuantLab2"
        protocol_version = "HTTP/1.1"

        def setup(self):
            self.request.settimeout(15)
            super().setup()

        def log_message(self, format, *args):
            # URLs may contain a one-use bootstrap ticket. Never log them.
            pass

        def safe_host(self):
            return self.headers.get("Host", "") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

        def authorized(self):
            header = self.headers.get("Authorization", "")
            if header.startswith("Bearer "):
                return hmac.compare_digest(header[7:], token)
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
                value = cookie["quantlab_session"].value if "quantlab_session" in cookie else ""
            except Exception:
                return False
            return hmac.compare_digest(value, token)

        def valid_origin(self):
            origin = self.headers.get("Origin")
            if origin and origin not in {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}:
                return False
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return False
            if self.headers.get("Authorization", "").startswith("Bearer "):
                return True
            return self.headers.get("X-QuantLab-Client") == "dashboard"

        def respond(self, status, data, content_type="application/json", extra=None, *, raw=False):
            payload = json.dumps(data, allow_nan=False).encode() if content_type == "application/json" and not raw else data
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' data:; worker-src 'self'; frame-ancestors 'none'; base-uri 'self'")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)

        def session_cookie(self):
            return {"Set-Cookie": f"quantlab_session={token}; HttpOnly; SameSite=Strict; Path=/"}

        def body(self):
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > BODY_LIMIT:
                raise ValueError("Request body limit is 8 MiB")
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Use Content-Type: application/json")
            value = json.loads(self.rfile.read(size))
            if not isinstance(value, dict):
                raise ValueError("JSON body must be an object")
            return value

        def file_body(self):
            from .research_files import MAX_BYTES, MAX_OPTIONS_BYTES, validate_filename
            if urllib.parse.urlsplit(self.path).query or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("Upload raw file bytes without query controls or transfer/content encoding")
            for header in ("Content-Length", "Content-Type", "X-QuantLab-Filename"):
                if len(self.headers.get_all(header, [])) != 1:
                    raise ValueError("Upload requires one " + header + " header")
            length = self.headers["Content-Length"]
            if not length.isascii() or not length.isdecimal() or len(length) > 12 or not 1 <= int(length) <= MAX_BYTES:
                raise ValueError("File upload must contain 1 byte to 64 MiB")
            if self.headers.get_content_type() != "application/octet-stream":
                raise ValueError("File upload uses Content-Type: application/octet-stream")
            encoded = self.headers["X-QuantLab-Filename"]
            if len(encoded) > 1024 or not encoded.isascii():
                raise ValueError("Encode the original filename as UTF-8 percent-encoded text")
            try:
                filename = validate_filename(urllib.parse.unquote_to_bytes(encoded).decode("utf-8"))
            except UnicodeError as error:
                raise ValueError("Filename must use UTF-8") from error
            option_headers = self.headers.get_all("X-QuantLab-File-Options", [])
            if len(option_headers) > 1:
                raise ValueError("Use one file-options header")
            options = {}
            if option_headers:
                encoded = option_headers[0]
                if len(encoded) > 24 * 1024:
                    raise ValueError("File options exceed 16 KiB")
                try:
                    decoded = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
                    if len(decoded) > MAX_OPTIONS_BYTES:
                        raise ValueError()
                    options = json.loads(decoded.decode("utf-8"))
                    if not isinstance(options, dict) or set(options) - {"name", "media_type", "column_types", "clock_columns", "availability_policy", "simulated"}:
                        raise ValueError()
                except (ValueError, UnicodeError, RecursionError) as error:
                    raise ValueError("File options must be bounded base64url UTF-8 JSON") from error
            data = self.rfile.read(int(length))
            if len(data) != int(length):
                raise ValueError("File upload ended before its declared byte length")
            return filename, data, options

        def do_GET(self):
            try:
                if not self.safe_host():
                    return self.respond(403, {"error": "Invalid host"})
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query)
                if path == "/" and "launch" in query:
                    nonlocal launch
                    with launch_lock:
                        if not launch or not hmac.compare_digest(query["launch"][0], launch):
                            return self.respond(401, {"error": "Launch ticket expired; use quantlab serve's new URL or API token."})
                        launch = ""
                    return self.respond(303, b"", "text/plain", {**self.session_cookie(), "Location": "/"})
                if not path.startswith("/api/"):
                    relative = urllib.parse.unquote(path).lstrip("/") or "index.html"
                    web = (ROOT / "web").resolve()
                    target = (web / relative).resolve()
                    if not target.is_relative_to(web) or not target.is_file():
                        return self.respond(404, {"error": "Not found"})
                    mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    return self.respond(200, target.read_bytes(), mime)
                if not self.authorized():
                    return self.respond(401, {"error": "Open the launch URL printed by quantlab serve, or authenticate with an API bearer token."})
                if path == "/api/health":
                    return self.respond(200, service.health())
                if path == "/api/validation":
                    return self.respond(200, service.validation_status())
                if path == "/api/session-setup":
                    return self.respond(200, service.session_setup())
                if path == "/api/ibkr-gateway":
                    return self.respond(200, service.ibkr_gateway())
                if path == "/api/setup-wizard":
                    return self.respond(200, service.setup_wizard())
                if path == "/api/compute":
                    return self.respond(200, service.compute_config())
                if path == "/api/traffic/setup":
                    if parsed.query:
                        raise ValueError("Traffic setup does not accept query controls")
                    return self.respond(200, service.traffic_setup())
                if path == "/api/learning":
                    return self.respond(200, service.learning())
                if path == "/api/manual-pdfs":
                    from .manual_pdfs import inventory
                    return self.respond(200, inventory())
                if path.startswith("/api/manual-pdfs/"):
                    from .manual_pdfs import read
                    filename, data = read(path[len("/api/manual-pdfs/"):])
                    return self.respond(200, data, "application/pdf", {"Content-Disposition": 'inline; filename="' + filename + '"'})
                if path.startswith("/api/manual-images/"):
                    from .learning import manual_image
                    filename, data, mime = manual_image(urllib.parse.unquote(path[len("/api/manual-images/"):]))
                    return self.respond(200, data, mime, {"Content-Disposition": 'inline; filename="' + filename + '"'})
                if path.startswith("/api/manuals/"):
                    return self.respond(200, service.learning_manual(urllib.parse.unquote(path[len("/api/manuals/"):])) )
                if path == "/api/strategy-exports":
                    return self.respond(200, service.export_capabilities())
                if path == "/api/paper/accounts":
                    return self.respond(200, service.paper_accounts())
                if path.startswith("/api/paper/accounts/") and path.endswith("/history"):
                    identifier = urllib.parse.unquote(path[len("/api/paper/accounts/"):-len("/history")])
                    if not identifier or "/" in identifier:
                        raise ValueError("A paper account ID is required")
                    history_query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True,
                                                         max_num_fields=3, errors="strict")
                    if set(history_query) - {"section", "limit", "cursor"} or any(len(values) != 1 for values in history_query.values()):
                        raise ValueError("History accepts one section, limit and cursor value each")
                    limit_text = history_query.get("limit", ["25"])[0]
                    if not limit_text.isascii() or not limit_text.isdecimal() or len(limit_text) > 3:
                        raise ValueError("History limit must be an integer from 1 to 100")
                    return self.respond(200, service.paper_history(identifier, history_query.get("section", ["valuations"])[0],
                                                                  int(limit_text), history_query.get("cursor", [None])[0]))
                if path.startswith("/api/paper/accounts/"):
                    return self.respond(200, service.paper_account(path.rsplit("/",1)[1]))
                if path == "/api/monitoring":
                    return self.respond(200, service.monitoring_status())
                if path == "/api/listeners":
                    return self.respond(200, service.listeners_overview())
                if path == "/api/compiler":
                    return self.respond(200, service.compiler_status())
                if path == "/api/fx":
                    return self.respond(200, service.fx_status())
                if path == "/api/planning":
                    return self.respond(200, service.planning_status())
                if path == "/api/scripts":
                    return self.respond(200, service.store.scripts())
                if path == "/api/research/runtime":
                    return self.respond(200, service.research_runtime())
                if path.startswith("/api/research/files/"):
                    if parsed.query:
                        raise ValueError("Download an exact imported file without query controls")
                    info, data = service.research_file(path[len("/api/research/files/"):])
                    return self.respond(200, data, info["media_type"], {
                        "Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(info["filename"], safe=""),
                        "X-QuantLab-SHA256": info["sha256"]}, raw=True)
                if path == "/api/research/scripts":
                    return self.respond(200, service.research_scripts())
                if path.startswith("/api/research/scripts/") and path.endswith("/export"):
                    identifier = path[len("/api/research/scripts/"):-len("/export")]
                    return self.respond(200, service.export_research_script(identifier))
                if path.startswith("/api/research/scripts/"):
                    identifier = path[len("/api/research/scripts/"):]
                    if "/" in identifier:
                        raise ValueError("Select an exact research script ID")
                    return self.respond(200, service.research_script(identifier))
                if path.startswith("/api/research/artifacts/"):
                    parts = path[len("/api/research/artifacts/"):].split("/")
                    if len(parts) != 2:
                        raise ValueError("Select a research script and artifact ID")
                    item, data = service.research_artifact(*parts)
                    name = urllib.parse.quote(item["name"], safe="")
                    return self.respond(200, data, item["media_type"], {"Content-Disposition": "attachment; filename*=UTF-8''" + name}, raw=True)
                if path == "/api/jobs":
                    from .jobs import Jobs
                    return self.respond(200, Jobs(service.store).list())
                if path.startswith("/api/jobs/"):
                    from .jobs import Jobs
                    return self.respond(200, Jobs(service.store).get(path.rsplit("/",1)[1]))
                if path == "/api/catalog":
                    return self.respond(200, service.catalog())
                if path == "/api/security-master":
                    return self.respond(200, service.security_inventory())
                if path == "/api/security-master/views":
                    return self.respond(200, service.store.security_views())
                if path == "/api/security-master/reports":
                    return self.respond(200, service.store.reference_reports())
                if path.startswith("/api/security-master/reports/"):
                    return self.respond(200, service.reference_report(path.rsplit("/",1)[1],query.get("section",["events"])[0],int(query.get("offset",["0"])[0]),int(query.get("limit",["100"])[0])))
                if path.startswith("/api/security-master/views/"):
                    return self.respond(200, service.security_view(path.rsplit("/",1)[1],query.get("section",["universe"])[0],int(query.get("offset",["0"])[0]),int(query.get("limit",["100"])[0])))
                if path == "/api/methods":
                    from .native import definitions
                    return self.respond(200, definitions())
                if path == "/api/connections":
                    return self.respond(200, {"connections": service.connections(), "setup_complete": service.store.setting("setup_complete", False), "ibkr_gateway": service.ibkr_gateway()})
                if path == "/api/datasets":
                    return self.respond(200, service.store.datasets())
                if path == "/api/research/examples":
                    if parsed.query:
                        raise ValueError("Bundled studies do not accept query controls")
                    return self.respond(200, service.bundled_studies())
                if path == "/api/research/custom-nodes":
                    if parsed.query:
                        raise ValueError("Custom-node discovery does not accept query controls")
                    return self.respond(200, service.custom_nodes())
                if path.startswith("/api/research/custom-node-runs/"):
                    identifier = path[len("/api/research/custom-node-runs/"):]
                    if not identifier or "/" in identifier or parsed.query:
                        raise ValueError("Select an exact saved custom-node run")
                    return self.respond(200, service.custom_node_result(identifier))
                if path == "/api/research/graphs/capabilities":
                    if parsed.query:
                        raise ValueError("Graph capabilities do not accept query controls")
                    return self.respond(200, service.graph_capabilities())
                if path == "/api/research/graphs":
                    if parsed.query:
                        raise ValueError("Graph listing does not accept query controls")
                    return self.respond(200, service.research_graphs())
                if path.startswith("/api/research/graphs/"):
                    suffix = path[len("/api/research/graphs/"):]
                    parts = suffix.split("/")
                    controls = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                    if len(parts) == 2 and parts[1] == "runs":
                        if parsed.query:
                            raise ValueError("Graph run listing does not accept query controls")
                        return self.respond(200, service.graph_runs(parts[0]))
                    if len(parts) not in (1, 2) or not parts[0] or (len(parts) == 2 and parts[1] != "export") or set(controls) - {"revision"} or any(len(value) != 1 for value in controls.values()):
                        raise ValueError("Select an exact saved graph and optional revision")
                    revision = controls.get("revision", [None])[0]
                    if revision is not None and (not revision.isascii() or not revision.isdecimal() or len(revision) > 5):
                        raise ValueError("Graph revision must be a positive integer")
                    operation = service.export_graph if len(parts) == 2 else service.research_graph
                    return self.respond(200, operation(parts[0], int(revision) if revision is not None else None))
                if path.startswith("/api/research/graph-runs/"):
                    identifier = path[len("/api/research/graph-runs/"):]
                    if not identifier or "/" in identifier or parsed.query:
                        raise ValueError("Select an exact saved graph-run ID")
                    return self.respond(200, service.graph_run_receipt(identifier))
                for prefix, operation in (("/api/research/documents/", service.extracted_document), ("/api/research/raster-features/", service.raster_feature)):
                    if path.startswith(prefix):
                        identifier = path[len(prefix):]
                        if not identifier or "/" in identifier or parsed.query:
                            raise ValueError("Select an exact saved extraction ID without query controls")
                        return self.respond(200, operation(identifier))
                if path == "/api/research/schedules":
                    if parsed.query:
                        raise ValueError("Schedule listing does not accept query controls")
                    return self.respond(200, service.schedules())
                if path.startswith("/api/research/schedules/"):
                    parts = path.split("/")
                    if len(parts) != 5 or not parts[4] or parsed.query:
                        raise ValueError("Select an exact saved schedule ID")
                    return self.respond(200, service.schedule(parts[4]))
                if path.startswith("/api/research/data/"):
                    parts = path.split("/")
                    if len(parts) != 5 or not parts[4] or parsed.query:
                        raise ValueError("Select an exact prepared dataset ID without query controls")
                    return self.respond(200, service.prepared(parts[4]))
                if path == "/api/plots":
                    return self.respond(200, service.plots())
                if path == "/api/projects":
                    return self.respond(200, service.projects())
                if path.startswith("/api/projects/") and path.endswith("/report"):
                    parts = path.split("/")
                    report_query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                    if len(parts) != 5 or not parts[3] or set(report_query) - {"revision"} or any(len(v) != 1 for v in report_query.values()):
                        raise ValueError("Select an exact project report and optional revision")
                    revision = report_query.get("revision", [None])[0]
                    if revision is not None and (not revision.isascii() or not revision.isdecimal() or len(revision) > 5):
                        raise ValueError("Project revision must be a positive integer")
                    return self.respond(200, service.project_report(parts[3], int(revision) if revision is not None else None))
                if path.startswith("/api/projects/"):
                    parts = path.split("/")
                    if len(parts) != 4 or not parts[3] or set(query) - {"revision"} or any(len(v) != 1 for v in query.values()):
                        raise ValueError("Select an exact project ID and optional revision")
                    revision = query.get("revision", [None])[0]
                    if revision is not None and (not revision.isascii() or not revision.isdecimal() or len(revision) > 5):
                        raise ValueError("Project revision must be a positive integer")
                    return self.respond(200, service.project(parts[3], int(revision) if revision is not None else None))
                if path.startswith("/api/plots/"):
                    parts = path.split("/")
                    if len(parts) != 4 or not parts[3]:
                        raise ValueError("Select an exact saved chart ID")
                    return self.respond(200, service.plot(parts[3]))
                if path.startswith("/api/datasets/") and path.endswith("/raw"):
                    parts = path.split("/")
                    if len(parts) != 5 or not parts[3]:
                        raise ValueError("Select an exact dataset ID")
                    return self.respond(200, service.store.dataset_raw(parts[3]))
                if path.startswith("/api/datasets/") and path.endswith("/quality"):
                    from .data_engineering import inspect_records
                    return self.respond(200, inspect_records(service.store.dataset(path.split("/")[3])["records"]))
                if path.startswith("/api/datasets/"):
                    return self.respond(200, service.store.dataset(path.rsplit("/", 1)[1], query.get("as_of", [None])[0]))
                if path == "/api/experiments":
                    return self.respond(200, service.store.experiments())
                if path == "/api/workflows":
                    return self.respond(200, service.store.workflows())
                if path.startswith("/api/workflows/"):
                    rest = path[len("/api/workflows/"):]
                    parts = rest.split("/")
                    if len(parts) == 3 and parts[1] == "step-output" and parts[0] and parts[2]:
                        return self.respond(200, service.workflow_step_output(parts[0], parts[2]))
                    if "/" in rest:
                        raise ValueError("Select an exact saved workflow ID")
                    return self.respond(200, service.workflow(rest))
                if path.startswith("/api/experiments/"):
                    return self.respond(200, service.store.experiment(path.rsplit("/", 1)[1]))
                return self.respond(404, {"error": "Unknown API endpoint"})
            except (ValueError, TypeError, OverflowError) as exc:
                self.respond(400, {"error": str(exc)})
            except KeyError as exc:
                self.respond(404, {"error": str(exc)})
            except Exception:
                self.respond(500, {"error": "Internal service failure; inspect local installation and snapshot integrity."})

        def do_POST(self):
            try:
                path = urllib.parse.urlsplit(self.path).path
                if path == "/api/research/files":
                    self.close_connection = True
                if not self.safe_host() or not self.valid_origin():
                    return self.respond(403, {"error": "Request origin/client rejected"})
                if path == "/api/auth":
                    body = self.body()
                    if not hmac.compare_digest(str(body.get("token", "")), token):
                        return self.respond(401, {"error": "Invalid token"})
                    return self.respond(200, {"authenticated": True}, extra=self.session_cookie())
                if not self.authorized():
                    return self.respond(401, {"error": "Authentication required"})
                if path == "/api/research/files":
                    if not work_limit.acquire(blocking=False):
                        return self.respond(429, {"error": "Local worker limit reached; retry later"})
                    try:
                        filename, data, options = self.file_body()
                        return self.respond(200, service.import_research_file(data, filename, **options))
                    finally:
                        work_limit.release()
                body = self.body()
                if not work_limit.acquire(blocking=False):
                    return self.respond(429, {"error": "Local worker limit reached; retry later"})
                try:
                    if path == "/api/connections":
                        return self.respond(200, service.save_connection(body))
                    if path == "/api/setup":
                        service.store.set_setting("setup_complete", bool(body.get("complete")))
                        return self.respond(200, {"setup_complete": bool(body.get("complete"))})
                    if path == "/api/setup-wizard":
                        return self.respond(200, service.setup_wizard(body))
                    if path == "/api/compute":
                        return self.respond(200, service.compute_config(body))
                    if path == "/api/compute/benchmark":
                        return self.respond(200, service.compute_benchmark(body))
                    if path == "/api/learning/progress":
                        return self.respond(200, service.learning_progress(body))
                    if path == "/api/strategy-exports":
                        return self.respond(200, service.strategy_export(body))
                    if path == "/api/signal-exports":
                        return self.respond(200, service.signal_export(body))
                    if path == "/api/setup-config":
                        from .setup_config import import_document
                        if not isinstance(body,dict) or set(body)-{"config","env_text"} or "config" not in body:
                            raise ValueError("Setup import accepts config and optional env_text")
                        return self.respond(200, import_document(service,body["config"],env_text=body.get("env_text")))
                    if path == "/api/data/fetch":
                        return self.respond(200, service.fetch(body))
                    if path.startswith("/api/research/custom-nodes/"):
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Custom-node actions accept JSON without query controls")
                        if path == "/api/research/custom-nodes/import":
                            return self.respond(200, service.import_custom_node(body))
                        if path == "/api/research/custom-nodes/run":
                            return self.respond(200, service.run_custom_node(body))
                        raise ValueError("Select import or run for a custom node")
                    if path.startswith("/api/research/examples/"):
                        suffix = path[len("/api/research/examples/"):].split("/")
                        if len(suffix) != 2 or suffix[1] != "install" or body or urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Install a named bundled study with an empty JSON body")
                        return self.respond(200, service.install_bundled_study(suffix[0]))
                    if path.startswith("/api/research/graphs"):
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Graph actions accept their JSON body without query controls")
                        if path == "/api/research/graphs":
                            if set(body) != {"graph"}:
                                raise ValueError("Create a graph with its graph document")
                            return self.respond(200, service.research_graphs(body["graph"]))
                        if path == "/api/research/graphs/validate":
                            if set(body) != {"graph"}:
                                raise ValueError("Validate a graph document")
                            return self.respond(200, service.validate_graph(body["graph"]))
                        if path == "/api/research/graphs/compile":
                            if set(body) - {"graph", "node_id"} or "graph" not in body:
                                raise ValueError("Compile a graph document and optional target node")
                            return self.respond(200, service.compile_graph(body["graph"], body.get("node_id")))
                        if path == "/api/research/graphs/import":
                            if set(body) - {"document", "project_id"} or "document" not in body:
                                raise ValueError("Import a graph export document and optional local project")
                            return self.respond(200, service.import_graph(body["document"], body.get("project_id")))
                        if path == "/api/research/graphs/run":
                            return self.respond(200, service.graph_run(body))
                        identifier = path[len("/api/research/graphs/"):]
                        if not identifier or "/" in identifier:
                            raise ValueError("Select an exact graph action")
                        return self.respond(200, service.revise_research_graph(identifier, body))
                    if path == "/api/research/schedules":
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Schedule actions accept their JSON body without query controls")
                        return self.respond(200, service.schedules(body))
                    if path == "/api/research/data/prepare":
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Preparation accepts its JSON body without query controls")
                        return self.respond(200, service.prepare(body))
                    if path == "/api/research/text-features":
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Text features accepts its JSON body without query controls")
                        return self.respond(200, service.text_features(body))
                    if path == "/api/research/raster-features":
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Raster features accept their JSON body without query controls")
                        return self.respond(200, service.raster_features(body))
                    for prefix, operation in (("/api/research/documents/", service.reproduce_document), ("/api/research/raster-features/", service.reproduce_raster_features)):
                        if path.startswith(prefix) and path.endswith("/reproduce"):
                            identifier = path[len(prefix):-len("/reproduce")]
                            if not identifier or "/" in identifier or body or urllib.parse.urlsplit(self.path).query:
                                raise ValueError("Reproduce an exact saved extraction with an empty JSON body")
                            return self.respond(200, operation(identifier))
                    if path.startswith("/api/research/data/"):
                        parts = path.split("/")
                        if len(parts) != 6 or not parts[4] or parts[5] != "reproduce" or body or urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Reproduce an exact prepared dataset with an empty JSON body")
                        return self.respond(200, service.reproduce_prepared(parts[4]))
                    if path == "/api/plots":
                        return self.respond(200, service.plots(body))
                    if path == "/api/projects":
                        return self.respond(200, service.projects(body))
                    if path.startswith("/api/projects/"):
                        parts = path.split("/")
                        if len(parts) == 4 and parts[3]:
                            return self.respond(200, service.revise_project(parts[3], body))
                        if len(parts) == 5 and parts[3] and parts[4] in {"compare", "entities"}:
                            operation = service.compare_project if parts[4] == "compare" else service.project_entities
                            return self.respond(200, operation(parts[3], body))
                        raise ValueError("Select an exact project revision, comparison or entity operation")
                    if path == "/api/data/import":
                        return self.respond(200, service.import_csv(body["csv"], body.get("name", "CSV import")))
                    if path == "/api/data/import-records":
                        return self.respond(200, service.import_records(body["records"], body.get("name", "JSON observations")))
                    if path == "/api/demo":
                        return self.respond(200, service.demo())
                    if path == "/api/research/run":
                        return self.respond(200, service.run(body))
                    if path == "/api/paper":
                        return self.respond(200, service.paper(body))
                    if path == "/api/paper/replay":
                        return self.respond(200, service.paper_replay(body))
                    if path == "/api/monitoring":
                        return self.respond(200, service.monitoring(body))
                    if path == "/api/fx":
                        return self.respond(200, service.fx(body))
                    if path == "/api/planning":
                        return self.respond(200, service.planning(body))
                    if path == "/api/validation":
                        return self.respond(200, service.validate_sources(body))
                    if path == "/api/session-setup":
                        return self.respond(200, service.session_setup(body))
                    if path == "/api/ibkr-gateway":
                        return self.respond(200, service.ibkr_gateway(body))
                    if path == "/api/instruments":
                        return self.respond(200, service.instrument(body))
                    if path == "/api/security-master":
                        return self.respond(200, service.universe(body))
                    if path == "/api/security-master/reproduce":
                        return self.respond(200, service.reproduce_security_view(body["id"]))
                    if path == "/api/security-master/events":
                        return self.respond(200, service.reconcile_events(body))
                    if path == "/api/security-master/coverage":
                        return self.respond(200, service.certify_coverage(body))
                    if path == "/api/security-master/resolve":
                        return self.respond(200, service.resolve_history(body))
                    if path == "/api/security-master/replay-report":
                        return self.respond(200, service.reproduce_reference_report(body["id"]))
                    if path == "/api/scripts":
                        return self.respond(200, service.script(body))
                    if path == "/api/research/runtime":
                        return self.respond(200, service.research_runtime(body))
                    if path == "/api/research/documents/extract":
                        if urllib.parse.urlsplit(self.path).query:
                            raise ValueError("Document extraction accepts its JSON body without query controls")
                        return self.respond(200, service.extract_document(body))
                    if path == "/api/research/scripts/save":
                        return self.respond(200, service.save_research_script(body))
                    if path == "/api/research/scripts/run":
                        return self.respond(200, service.run_research_script(body))
                    if path == "/api/research/scripts/reproduce":
                        if set(body) != {"id"}:
                            raise ValueError("Script reproduction requires an exact id")
                        return self.respond(200, service.reproduce_research_script(body["id"]))
                    if path == "/api/research/artifacts/publish":
                        return self.respond(200, service.publish_research_artifact(body))
                    if path == "/api/jobs":
                        return self.respond(200, service.queue(body))
                    if path == "/api/jobs/cancel":
                        from .jobs import Jobs
                        return self.respond(200, Jobs(service.store).cancel(body["id"]))
                    if path == "/api/research/reproduce":
                        return self.respond(200, service.reproduce(body["id"]))
                    if path == "/api/workflows":
                        return self.respond(200, service.pipeline(body))
                    if path == "/api/workflows/reproduce":
                        if set(body) != {"id"}:
                            raise ValueError("Workflow reproduction requires an exact id")
                        return self.respond(200, service.reproduce_pipeline(body["id"]))
                    if path == "/api/research/custom-nodes/compile":
                        return self.respond(200, service.compile_custom_node(body))
                    if path == "/api/research/custom-nodes/run-compiled":
                        return self.respond(200, service.execute_compiled_custom_node(body))
                    if path == "/api/listeners":
                        return self.respond(200, service.save_listener(body))
                    if path == "/api/listeners/delete":
                        return self.respond(200, service.delete_listener(body["id"]))
                    if path == "/api/listeners/evaluate":
                        return self.respond(200, service.evaluate_listener(body["id"], notify=bool(body.get("notify", True)), force=bool(body.get("force", True))))
                    if path == "/api/listeners/tick":
                        return self.respond(200, service.tick_listeners(notify=bool(body.get("notify", True)), force=bool(body.get("force", False))))
                    if path == "/api/listeners/daemon":
                        return self.respond(200, service.listener_daemon(body.get("action", "status"), body.get("enabled")))
                    if path == "/api/listeners/test-notification":
                        return self.respond(200, service.test_listener_notification(body))
                    return self.respond(404, {"error": "Unknown API endpoint"})
                finally:
                    work_limit.release()
            except (ValueError, TypeError, OverflowError) as exc:
                self.respond(400, {"error": str(exc)})
            except KeyError as exc:
                self.respond(404, {"error": str(exc)})
            except RuntimeError as exc:
                self.respond(422, {"error": str(exc)})
            except Exception:
                self.respond(500, {"error": "Internal service failure; inspect local installation and snapshot integrity."})

        def do_DELETE(self):
            if not self.safe_host() or not self.valid_origin() or not self.authorized():
                return self.respond(403, {"error": "Authentication and same-origin client required"})
            path = urllib.parse.urlsplit(self.path).path
            if path.startswith("/api/connections/"):
                service.remove_connection(path.rsplit("/", 1)[1])
                return self.respond(200, {"removed": True})
            return self.respond(404, {"error": "Unknown API endpoint"})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server, f"http://127.0.0.1:{server.server_port}/?launch={launch}"


def serve(port=8765, home=None, open_browser=False):
    if open_browser:
        raise ValueError("Standalone browser webapp mode has been removed; launch QuantLab2 Desktop instead.")
    Service(home).start_ibkr_gateway()
    server, url = make_server(port, home)
    from .jobs import start_worker
    worker_stop = start_worker(Service(home))
    from .monitoring import start_worker as start_monitoring
    monitor_stop = start_monitoring(Service(home))
    print("QuantLab2: authenticated local desktop backend", flush=True)
    print("Open this one-use launch URL: " + url, flush=True)
    print("Internal desktop host service only. Press Ctrl+C to stop.", flush=True)
    from .cli import print_signin_requirements
    print_signin_requirements(Service(home))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        worker_stop.set()
        monitor_stop.set()
        server.server_close()
