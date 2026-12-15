"""The complete trusted-local application API, with discoverable signatures.

This is a direct SDK for the current user's application privileges. It exposes
public application operations, not arbitrary attributes or storage internals.
"""
from copy import deepcopy
import functools
import inspect

from . import __version__
from .service import Service
from . import sdk_protocol as wire


class UnknownOperation(ValueError):
    """The requested name is not a public application operation."""


class InvalidArguments(TypeError):
    """Arguments do not match the advertised public method signature."""


class _ApplicationOperations:
    """Application entry points whose HTTP/terminal handlers use modules or Store."""
    def __init__(self, service):
        self.service = service

    def methods(self):
        """List all native calculation definitions and parameter contracts."""
        from .native import definitions
        return definitions()

    def datasets(self):
        """List retained dataset metadata."""
        return self.service.store.datasets()

    def dataset(self, dataset_id, as_of=None):
        """Read a retained dataset, optionally using its knowledge-time cutoff."""
        return self.service.store.dataset(dataset_id, as_of)

    def dataset_raw(self, dataset_id):
        """Read the verified original retained dataset payload."""
        return self.service.store.dataset_raw(dataset_id)

    def dataset_quality(self, dataset_id):
        """Inspect retained observations using the application's data-quality checks."""
        from .data_engineering import inspect_records
        return inspect_records(self.service.store.dataset(dataset_id)["records"])

    def experiments(self):
        """List retained calculation experiment receipts."""
        return self.service.store.experiments()

    def experiment(self, experiment_id):
        """Read one retained calculation experiment receipt."""
        return self.service.store.experiment(experiment_id)

    def workflows(self):
        """List retained workflow receipts."""
        return self.service.store.workflows()

    def scripts(self):
        """List retained script execution receipts."""
        return self.service.store.scripts()

    def security_views(self):
        """List retained security-master universe views."""
        return self.service.store.security_views()

    def reference_reports(self):
        """List retained security-event and coverage reports."""
        return self.service.store.reference_reports()

    def jobs(self):
        """List bounded local jobs and their execution states."""
        from .jobs import Jobs
        return Jobs(self.service.store).list()

    def job(self, identifier):
        """Read one job and its retained attempt history."""
        from .jobs import Jobs
        return Jobs(self.service.store).get(identifier)

    def cancel_job(self, identifier):
        """Cancel a queued job; an executing job retains its original receipt."""
        from .jobs import Jobs
        return Jobs(self.service.store).cancel(identifier)

    def run_next_job(self):
        """Run at most one due local job using the normal lease and schedule rules."""
        from .jobs import Jobs
        return Jobs(self.service.store).run_next(self.service)

    def import_setup_config(self, document, *, env_text=None, dry_run=False):
        """Apply a setup configuration through the same private credential importer."""
        from .setup_config import import_document
        return import_document(self.service, document, env_text=env_text, dry_run=dry_run)

    def import_setup_file(self, filename, *, dry_run=False):
        """Import a local setup configuration file using normal retention controls."""
        from .setup_config import import_file
        return import_file(self.service, filename, dry_run=dry_run)

    def setup_state(self, complete=None):
        """Read or explicitly set only the application's setup-complete flag."""
        if complete is not None:
            if type(complete) is not bool:
                raise ValueError("complete must be Boolean")
            self.service.store.set_setting("setup_complete", complete)
        return {"setup_complete": self.service.store.setting("setup_complete", False)}

    def manual_pdfs(self):
        """List the available illustrated PDF manuals."""
        from .manual_pdfs import inventory
        return inventory()

    def manual_pdf(self, identifier):
        """Read a bundled PDF as a (filename, bytes) tuple."""
        from .manual_pdfs import read
        return read(identifier)

    def manual_image(self, name):
        """Read an allowed bundled manual image as (filename, bytes, media_type)."""
        from .learning import manual_image
        return manual_image(name)

    def create_backup(self, destination):
        """Create the same consistent, verified state backup as the terminal command."""
        from .backup import create
        return create(self.service.store, destination)


def _public_functions(cls):
    return {name: value for name, value in vars(cls).items()
            if not name.startswith("_") and inspect.isfunction(value)}


_SERVICE = _public_functions(Service)
_EXTRAS = {name: value for name, value in _public_functions(_ApplicationOperations).items() if name not in _SERVICE}


def _signature(function):
    signature = inspect.signature(function)
    return signature.replace(parameters=list(signature.parameters.values())[1:])


def _description(name, function):
    return inspect.getdoc(function) or f"Invoke Service.{name} with the same signature and behavior used by the application."


def operations_manifest():
    """Describe every public Service operation plus explicit application helpers."""
    operations = []
    for origin, functions in (("Service", _SERVICE), ("application", _EXTRAS)):
        for name, function in sorted(functions.items()):
            signature = _signature(function)
            parameters = []
            for parameter in signature.parameters.values():
                item = {"name": parameter.name, "kind": parameter.kind.name.lower(),
                        "required": parameter.default is inspect.Parameter.empty
                        and parameter.kind not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)}
                if parameter.default is not inspect.Parameter.empty:
                    item["default"] = wire.encode_value(parameter.default)
                parameters.append(item)
            operations.append({"name": name, "origin": origin, "signature": str(signature),
                               "parameters": parameters, "description": _description(name, function)})
    operations += [{"name": name, "origin": "sdk", "signature": "()", "parameters": [],
                    "description": "Discover the complete operation, signature and transport contract."}
                   for name in ("operations", "sdk.capabilities")]
    return {"protocol": wire.PROTOCOL, "package_version": __version__,
            "service_operations": sorted(_SERVICE), "operations": sorted(operations, key=lambda item: item["name"]),
            "limits": {"request_bytes": wire.MAX_REQUEST_BYTES, "response_bytes": wire.MAX_RESPONSE_BYTES,
                       "binary_bytes": wire.MAX_BINARY_BYTES, "max_depth": wire.MAX_DEPTH},
            "wire_types": {
                "bytes": {wire.TYPE_KEY: "bytes", "encoding": "base64", "data": "base64 text", "size": "byte count", "sha256": "hex digest"},
                "tuple": {wire.TYPE_KEY: "tuple", "items": "encoded ordered values"},
                "integer": {wire.TYPE_KEY: "integer", "decimal": "exact signed decimal integer; at most 4096 digits; used outside the IEEE-754 exact-integer range"},
                "escaped_dictionary": {wire.TYPE_KEY: "dict", "items": "ordered [key, encoded value] pairs"}},
            "request_schema": deepcopy(wire.REQUEST_SCHEMA), "response_schema": deepcopy(wire.RESPONSE_SCHEMA),
            "security": "Trusted local user privileges. No network listener. Private attributes and arbitrary Store methods are not exposed."}


def invoke(service, method, args=(), kwargs=None):
    """Invoke one declared method; never evaluate names or traverse attributes."""
    if not isinstance(method, str) or method not in {*_SERVICE, *_EXTRAS, "operations", "sdk.capabilities"}:
        raise UnknownOperation("Choose an operation listed by operations()")
    if not isinstance(args, (tuple, list)) or not isinstance(kwargs if kwargs is not None else {}, dict):
        raise InvalidArguments("Use positional arguments and a keyword object")
    kwargs = {} if kwargs is None else kwargs
    if method in {"operations", "sdk.capabilities"}:
        if args or kwargs:
            raise InvalidArguments("Operation discovery accepts no arguments")
        return operations_manifest()
    function = _SERVICE.get(method, _EXTRAS.get(method))
    try:
        _signature(function).bind(*args, **kwargs)
    except TypeError:
        raise InvalidArguments("Arguments do not match the declared operation signature") from None
    target = service if method in _SERVICE else _ApplicationOperations(service)
    return function(target, *args, **kwargs)


class PlatformClient:
    """Complete direct Python API with exact public Service method signatures.

    Existing LocalClient convenience wrappers remain available separately. Use
    this client when sharing exact call contracts with the C++ platform SDK.
    """
    def __init__(self, home=None):
        self._service = Service(home)

    def operations(self):
        return operations_manifest()

    def call(self, method, *args, **kwargs):
        return invoke(self._service, method, args, kwargs)

    def __getattr__(self, name):
        function = _SERVICE.get(name, _EXTRAS.get(name))
        if function is None or name.startswith("_"):
            raise AttributeError(name)
        @functools.wraps(function)
        def operation(*args, **kwargs):
            return self.call(name, *args, **kwargs)
        operation.__signature__ = _signature(function)
        return operation

    def __dir__(self):
        return sorted({*super().__dir__(), *_SERVICE, *_EXTRAS})
