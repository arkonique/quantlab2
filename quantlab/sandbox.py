"""Run untrusted research Python only in a restricted, pinned Linux container.

There is deliberately no local Python fallback and no package/network installer.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import uuid


IMAGE_DIGEST = "sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"
IMAGE = "python:3.13-slim@" + IMAGE_DIGEST
LOCAL_IMAGE_TAG = "python:3.13-slim"
MAX_SCRIPT_BYTES = 64 * 1024
MAX_INPUT_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
MAX_TIMEOUT_SECONDS = 30
POLICY = {
    "network": "none", "user": "65534:65534", "read_only_root": True,
    "task_mount": "read_only", "tmpfs_bytes": 64 * 1024 * 1024,
    "drop_capabilities": "ALL", "no_new_privileges": True,
    "pids_limit": 64, "memory_bytes": 256 * 1024 * 1024,
    "memory_swap_bytes": 256 * 1024 * 1024, "cpus": 1,
    "open_file_limit": 128, "stdout_stderr_combined_bytes": MAX_OUTPUT_BYTES,
    "max_timeout_seconds": MAX_TIMEOUT_SECONDS,
    "host_fallback": False, "container_logging": "none",
}


class SandboxUnavailable(RuntimeError):
    """Required container isolation or the pinned image is unavailable."""


def _bounded_process(command: list[str], timeout: float, limit: int = MAX_OUTPUT_BYTES) -> dict:
    """Drain both pipes concurrently, retaining at most a combined byte budget."""
    started = time.monotonic()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               stdin=subprocess.DEVNULL, shell=False)
    buffers = [bytearray(), bytearray()]
    total = [0]
    lock = threading.Lock()
    over = threading.Event()

    def drain(stream, index):
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                with lock:
                    retained = len(buffers[0])+len(buffers[1])
                    remaining = max(0, limit-retained)
                    buffers[index].extend(chunk[:remaining])
                    total[0] += len(chunk)
                    if total[0] > limit:
                        over.set()
        finally:
            stream.close()

    readers = [threading.Thread(target=drain, args=(process.stdout, 0), daemon=True),
               threading.Thread(target=drain, args=(process.stderr, 1), daemon=True)]
    for reader in readers:
        reader.start()
    timed_out = False
    try:
        while process.poll() is None:
            if over.is_set():
                break
            if time.monotonic()-started >= timeout:
                timed_out = True
                break
            over.wait(.01)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        for reader in readers:
            reader.join(timeout=5)
    return {"returncode": process.returncode,
            "stdout": buffers[0].decode("utf-8", errors="replace"),
            "stderr": buffers[1].decode("utf-8", errors="replace"),
            "observed_output_bytes": total[0], "output_truncated": over.is_set(),
            "timed_out": timed_out, "duration_seconds": time.monotonic()-started}


def _control(command: list[str], *, timeout: float = 10) -> dict:
    result = _bounded_process(command, timeout)
    if result["timed_out"] or result["output_truncated"] or result["returncode"] != 0:
        detail = result["stderr"].strip() or result["stdout"].strip() or "command failed"
        raise SandboxUnavailable("Container isolation command failed: " + detail[:1000])
    return result


def _image_identity(docker: str) -> dict:
    identity = None
    lookup_reference = IMAGE
    last_error = None
    # Some Docker containerd stores expose an existing RepoDigest only through
    # its local tag. Inspecting that tag never pulls or runs it; the exact
    # digest below remains mandatory before using the immutable image ID.
    for lookup_reference in (IMAGE, LOCAL_IMAGE_TAG):
        try:
            response = _control([docker, "image", "inspect", "--format", "{{json .}}", lookup_reference])
            identity = json.loads(response["stdout"])
            break
        except (OSError, ValueError, KeyError, SandboxUnavailable) as exc:
            last_error = exc
    if not isinstance(identity, dict):
        raise SandboxUnavailable("Install/start Docker and pre-pull the pinned research image: " + IMAGE) from last_error
    image_id = identity.get("Id", "")
    repo_digests = identity.get("RepoDigests", [])
    if (identity.get("Os") != "linux" or not isinstance(image_id, str)
            or not image_id.startswith("sha256:") or len(image_id) != 71
            or not isinstance(repo_digests, list)
            or not any(isinstance(value, str) and value.endswith("@"+IMAGE_DIGEST) for value in repo_digests)):
        raise SandboxUnavailable("The local image identity does not match the pinned Linux research image")
    return {"reference": IMAGE, "lookup_reference": lookup_reference,
            "repository_digest": IMAGE_DIGEST, "image_id": image_id,
            "os": identity["Os"], "architecture": identity.get("Architecture")}


def _create_command(docker: str, container: str, task: Path, image_id: str) -> list[str]:
    return [docker, "create", "--name", container, "--pull=never",
            "--network", "none", "--user", "65534:65534", "--read-only",
            "--mount", "type=bind,source="+str(task)+",target=/task,readonly",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--pids-limit", "64", "--memory", "256m", "--memory-swap", "256m",
            "--cpus", "1", "--ulimit", "nofile=128:128", "--ipc", "none",
            "--log-driver", "none", "--stop-timeout", "1",
            "--workdir", "/task", "--env", "QUANTLAB_INPUT=/task/input.json",
            "--entrypoint", "python", image_id, "-I", "-B", "-u", "/task/script.py"]


def run_script(script: str, inputs=None, timeout_seconds: float = 10) -> dict:
    """Run Python with JSON inputs and return a bounded output/isolation receipt.

    The script reads JSON from ``/task/input.json`` (also QUANTLAB_INPUT). Only
    stdout/stderr are returned. No script/input contents or host mount path are
    included in the receipt. Callers must treat script-produced output as data.
    """
    if not isinstance(script, str):
        raise ValueError("script must be text")
    script_bytes = script.encode("utf-8")
    if not script_bytes or len(script_bytes) > MAX_SCRIPT_BYTES:
        raise ValueError("script must contain 1..65536 UTF-8 bytes")
    if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= MAX_TIMEOUT_SECONDS):
        raise ValueError("timeout_seconds must be within (0,30]")
    try:
        input_bytes = json.dumps(inputs, allow_nan=False, sort_keys=True,
                                 separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("inputs must be finite JSON data") from exc
    if len(input_bytes) > MAX_INPUT_BYTES:
        raise ValueError("inputs exceed 1 MiB")
    docker = shutil.which("docker")
    if not docker:
        raise SandboxUnavailable("Docker is required; research scripts never run on the host")
    identity = _image_identity(docker)
    started = time.monotonic()
    container = "quantlab-research-"+uuid.uuid4().hex
    receipt = {"status": "infrastructure_error", "exit_code": None, "timed_out": False,
               "output_truncated": False, "stdout": "", "stderr": "",
               "observed_output_bytes": 0,
               "script_sha256": hashlib.sha256(script_bytes).hexdigest(),
               "input_sha256": hashlib.sha256(input_bytes).hexdigest(),
               "script_bytes": len(script_bytes), "input_bytes": len(input_bytes),
               "image": identity, "resource_policy": dict(POLICY),
               "timeout_seconds": timeout_seconds, "cleanup_complete": False,
               "oom_killed": False}
    with tempfile.TemporaryDirectory(prefix="quantlab-research-") as directory:
        task = Path(directory)
        (task / "script.py").write_bytes(script_bytes)
        (task / "input.json").write_bytes(input_bytes)
        if os.name != "nt":
            task.chmod(0o755)
            (task / "script.py").chmod(0o444)
            (task / "input.json").chmod(0o444)
        command = _create_command(docker, container, task, identity["image_id"])
        public_command = command.copy()
        public_command[public_command.index("--name")+1] = "<ephemeral-container>"
        public_command[public_command.index("--mount")+1] = "type=bind,source=<task-directory>,target=/task,readonly"
        receipt["command"] = public_command
        try:
            _control(command)
            result = _bounded_process([docker, "start", "--attach", container], timeout_seconds)
            for key in ("stdout", "stderr", "timed_out", "output_truncated", "observed_output_bytes"):
                receipt[key] = result[key]
            if result["timed_out"]:
                receipt["status"] = "timeout"
            elif result["output_truncated"]:
                receipt["status"] = "output_limit"
            else:
                state = json.loads(_control([docker, "inspect", "--format", "{{json .State}}", container])["stdout"])
                if state.get("Running") or not isinstance(state.get("ExitCode"), int):
                    raise SandboxUnavailable("Attached container did not report a completed process")
                receipt["exit_code"] = state["ExitCode"]
                receipt["oom_killed"] = bool(state.get("OOMKilled", False))
                receipt["status"] = "succeeded" if state["ExitCode"] == 0 and not receipt["oom_killed"] else "failed"
                if result["returncode"] != 0 and state["ExitCode"] == 0:
                    receipt["status"] = "infrastructure_error"
                    receipt["infrastructure_error"] = "Docker attach failed despite a zero container exit code"
        except (OSError, ValueError, SandboxUnavailable) as exc:
            receipt["infrastructure_error"] = str(exc)[:1000]
        finally:
            try:
                _control([docker, "rm", "--force", container])
                receipt["cleanup_complete"] = True
            except (OSError, SandboxUnavailable) as exc:
                receipt["cleanup_error"] = str(exc)[:1000]
                receipt["status"] = "cleanup_failed"
    receipt["duration_seconds"] = time.monotonic()-started
    return receipt
