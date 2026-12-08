"""Authenticated loopback HTTP service. External hosting is deliberately gated."""
import hmac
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

        def respond(self, status, data, content_type="application/json", extra=None):
            payload = json.dumps(data, allow_nan=False).encode() if content_type == "application/json" else data
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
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
                if path == "/api/setup-wizard":
                    return self.respond(200, service.setup_wizard())
                if path == "/api/learning":
                    return self.respond(200, service.learning())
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
                if path == "/api/fx":
                    return self.respond(200, service.fx_status())
                if path == "/api/planning":
                    return self.respond(200, service.planning_status())
                if path == "/api/scripts":
                    return self.respond(200, service.store.scripts())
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
                    return self.respond(200, {"connections": service.connections(), "setup_complete": service.store.setting("setup_complete", False)})
                if path == "/api/datasets":
                    return self.respond(200, service.store.datasets())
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
                    return self.respond(200, service.store.workflow(path.rsplit("/", 1)[1]))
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
                if not self.safe_host() or not self.valid_origin():
                    return self.respond(403, {"error": "Request origin/client rejected"})
                path = urllib.parse.urlsplit(self.path).path
                if path == "/api/auth":
                    body = self.body()
                    if not hmac.compare_digest(str(body.get("token", "")), token):
                        return self.respond(401, {"error": "Invalid token"})
                    return self.respond(200, {"authenticated": True}, extra=self.session_cookie())
                if not self.authorized():
                    return self.respond(401, {"error": "Authentication required"})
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
                    if path == "/api/learning/progress":
                        return self.respond(200, service.learning_progress(body))
                    if path == "/api/strategy-exports":
                        return self.respond(200, service.strategy_export(body))
                    if path == "/api/setup-config":
                        from .setup_config import import_document
                        if not isinstance(body,dict) or set(body)-{"config","env_text"} or "config" not in body:
                            raise ValueError("Setup import accepts config and optional env_text")
                        return self.respond(200, import_document(service,body["config"],env_text=body.get("env_text")))
                    if path == "/api/data/fetch":
                        return self.respond(200, service.fetch(body))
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
                    if path == "/api/jobs":
                        return self.respond(200, service.queue(body))
                    if path == "/api/jobs/cancel":
                        from .jobs import Jobs
                        return self.respond(200, Jobs(service.store).cancel(body["id"]))
                    if path == "/api/research/reproduce":
                        return self.respond(200, service.reproduce(body["id"]))
                    if path == "/api/workflows":
                        return self.respond(200, service.pipeline(body))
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
    server, url = make_server(port, home)
    from .jobs import start_worker
    worker_stop = start_worker(Service(home))
    from .monitoring import start_worker as start_monitoring
    monitor_stop = start_monitoring(Service(home))
    print("QuantLab2: authenticated local dashboard", flush=True)
    print("Open this one-use launch URL: " + url, flush=True)
    print("Local service only. Press Ctrl+C to stop.", flush=True)
    from .cli import print_signin_requirements
    print_signin_requirements(Service(home))
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        worker_stop.set()
        monitor_stop.set()
        server.server_close()
