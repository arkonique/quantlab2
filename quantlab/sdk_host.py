"""Private local JSON-lines host for the full QuantLab2 application API.

Run as: python -m quantlab.sdk_host --home EXPLICIT_DIRECTORY
The stdin/stdout pipes are the entire transport; no HTTP port is opened.
"""
import argparse
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import os
from pathlib import Path
import sys

from . import sdk_protocol as wire
from .platform_api import InvalidArguments, UnknownOperation, invoke
from .service import Service


def handle(service, payload):
    identifier = None
    try:
        document = wire.request(payload)
        identifier = document["id"]
        result = invoke(service, document["method"], document["args"], document["kwargs"])
        try:
            return wire.success(identifier, result)
        except wire.ProtocolError:
            return wire.failure(identifier, "invalid_result", "ProtocolError", "Application result violates the declared SDK value contract.")
    except wire.ProtocolError:
        return wire.failure(identifier, "invalid_request", "ProtocolError", "Message violates the SDK protocol or value limits.")
    except UnknownOperation:
        return wire.failure(identifier, "unknown_operation", "UnknownOperation", "Choose an operation listed by sdk.capabilities.")
    except InvalidArguments:
        return wire.failure(identifier, "invalid_arguments", "InvalidArguments", "Arguments do not match the declared operation signature.")
    except Exception as error:
        # Provider errors may contain credentials or URLs. Never echo request
        # values, tracebacks or exception messages over diagnostics/log streams.
        return wire.failure(identifier, "operation_failed", type(error).__name__,
                            "Application operation failed; inspect its retained state or validate the supplied arguments.")


def serve(service, source, destination):
    """Process complete sequential frames, retaining no transport log."""
    with open(os.devnull, "w", encoding="utf-8") as quiet:
        while True:
            payload = source.readline(wire.MAX_REQUEST_BYTES + 2)
            if not payload:
                return
            if len(payload.rstrip(b"\r\n")) > wire.MAX_REQUEST_BYTES:
                while payload and not payload.endswith(b"\n"):
                    payload = source.readline(64 * 1024)
                response = wire.failure(None, "request_too_large", "ProtocolError", "SDK request exceeds 128 MiB.")
            else:
                with redirect_stdout(quiet), redirect_stderr(quiet):
                    response = handle(service, payload.rstrip(b"\r\n"))
            try:
                encoded = wire.dumps(response)
            except wire.ProtocolError:
                encoded = wire.dumps(wire.failure(response.get("id"), "response_too_large", "ProtocolError",
                                                 "SDK result cannot be encoded within the declared transport limits."))
            destination.write(encoded + b"\n")
            destination.flush()


@contextmanager
def _machine_output():
    """Reserve a private stdout descriptor and suppress extension/subprocess noise."""
    sys.stdout.flush()
    sys.stderr.flush()
    original_stdout, original_stderr = os.dup(1), os.dup(2)
    with os.fdopen(os.dup(original_stdout), "wb", buffering=0) as destination, \
            open(os.devnull, "wb") as null_binary, open(os.devnull, "w", encoding="utf-8") as quiet:
        try:
            os.dup2(null_binary.fileno(), 1)
            os.dup2(null_binary.fileno(), 2)
            with redirect_stdout(quiet), redirect_stderr(quiet):
                yield destination
        finally:
            os.dup2(original_stdout, 1)
            os.dup2(original_stderr, 2)
            os.close(original_stdout)
            os.close(original_stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True, help="Explicit private QuantLab2 user-data directory")
    args = parser.parse_args(argv)
    try:
        # Keep Python prints, native extension output and inherited child output
        # away from the protocol. Credentials are never written to diagnostics.
        with _machine_output() as destination:
            service = Service(args.home.expanduser().resolve())
            serve(service, sys.stdin.buffer, destination)
    except (BrokenPipeError, KeyboardInterrupt):
        return 0
    except Exception:
        # No traceback or potentially private path is written by a machine host.
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
