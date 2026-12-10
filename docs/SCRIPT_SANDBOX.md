# Isolated Python Script Sandbox

`quantlab.sandbox.run_script(script, inputs=None, timeout_seconds=10)` executes short, standard-library-only Python research scripts inside a tightly locked-down Linux Docker container. It is a lightweight companion to the full multi-language [research runtime](RESEARCH_RUNTIME.md) (Python scientific libraries, DuckDB SQL, and C++20) and completely separate from QuantLab2's native C++20 compute engine (`quantlab-core.exe`). There is never a host Python fallback: Docker must already be installed and running, the exact pinned image must exist locally, and the runner never pulls images or installs packages.

## Image verification

The sandbox pins a single Linux base image by digest:

```text
python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
```

Before starting a container, the runner inspects this reference, verifies that it resolves to a Linux image matching the exact repository digest, and captures its immutable image ID. If Docker cannot resolve the combined tag-and-digest reference directly, the runner falls back to inspecting the local `python:3.13-slim` tag only to confirm that it matches the exact same repository digest and Linux OS—never pulling from a registry. Any digest mismatch, missing Docker binary, or unavailable daemon raises `SandboxUnavailable` immediately rather than executing untrusted code on the host. Containers always launch from the verified immutable image ID with `--pull=never`.

## Script interface and input limits

Each run mounts two read-only files inside `/task`: `/task/script.py` and `/task/input.json` (also exposed via `QUANTLAB_INPUT`). Scripts use the Python standard library to read finite JSON inputs and write results to stdout:

```python
import json
from pathlib import Path

inputs = json.loads(Path('/task/input.json').read_text())
values = inputs['values']
print(json.dumps({'average': sum(values) / len(values)}))
```

The runner returns bounded stdout, bounded stderr, and a structured execution receipt without interpreting stdout as a numerical model output or executing printed commands. Python launches with `-I -B -u` (isolated mode, no `.pyc` writes, unbuffered output), so only the Python standard library is available and outbound network calls are blocked; pass any required prepared extract through `inputs`.

All input and runtime caps are validated before invoking Docker:

- **Script size**: 1 to 65,536 UTF-8 bytes.
- **JSON input**: up to 1 MiB of strictly finite JSON values.
- **Timeout**: greater than 0 and at most 30 seconds (default 10 seconds).
- **Combined stdout + stderr**: up to 65,536 raw bytes, with invalid UTF-8 sequences decoded using replacement characters.

Only the ephemeral task directory containing `script.py` and `input.json` is mounted read-only at `/task`, preventing access to the project tree, credential vault, or Docker socket. Because stdout and stderr are user-controlled and never automatically redacted, do not place credentials inside research inputs.

## Container isolation policy

| Control | Applied setting |
| --- | --- |
| Network | `--network none` |
| User | `65534:65534` |
| Root filesystem | Read-only |
| Host mount | One ephemeral task directory, read-only at `/task` |
| Writable scratch | `/tmp` tmpfs, 64 MiB, `noexec`/`nosuid`/`nodev` |
| Linux capabilities | Drop all (`ALL`) |
| Privilege escalation | `no-new-privileges:true` |
| Processes/threads | PID limit `64` |
| Memory and memory+swap | Both `256 MiB` |
| CPU | One CPU quota |
| Open files | `128` |
| IPC | None |
| Docker logging | Disabled (`none`) |

Stdout and stderr are drained concurrently under a shared retained-byte budget. If the script hits the timeout or output ceiling, the runner terminates the attach process and forces container removal inside a `finally` block (and also cleans up after partial creation or inspection errors), removing temporary task files once the call concludes. Cleanup status is recorded honestly: if Docker fails to remove the container, the receipt reports `cleanup_failed` together with the cleanup error rather than masking a daemon failure.

These settings enforce strong Docker resource and namespace isolation, not a hardware virtual machine or immunity to host-kernel or container-runtime bugs. Callers should also bound concurrent script submissions at the application layer.

## Execution receipt

Every invocation returns a receipt capturing:

- `status`: `succeeded`, `failed`, `timeout`, `output_limit`, `infrastructure_error`, or `cleanup_failed`.
- `exit_code` (inspected directly from Docker container state rather than trusting the attach client's return code), `oom_killed`, timeout/output-limit flags, and bounded stdout/stderr.
- SHA-256 hashes and byte sizes of the script and input payload rather than storing raw input/script bodies.
- Verified image reference, repository digest, immutable image ID, OS, and architecture.
- Applied resource policy, requested timeout, elapsed duration, and container cleanup status.
- The sanitized `docker create` command with ephemeral container name and temporary host mount path replaced by placeholders.

A zero container exit code is never treated as success if attaching itself failed, and a nonzero script exit represents a failed research script rather than grounds to retry on the host.

## Verification

Run the 17 offline unit tests covering command and resource-policy checks, digest verification, fail-closed local-tag lookup, pre-execution validation, no-host-fallback behavior, timeout and output-limit cleanup, creation/cleanup errors, exit/OOM handling, and real bounded-pipe subprocess tests:

```powershell
python -m unittest discover -s tests -p test_sandbox.py -v
```

Two additional live Docker integration tests require an explicit local opt-in:

```powershell
$env:QUANTLAB_DOCKER_TEST = '1'
python -m unittest discover -s tests -p test_sandbox.py -v
```

Using the already-present pinned image, those integration tests verify JSON input reading, non-root UID execution, read-only root and `/task` mounts, writable `/tmp` scratch, blocked outbound networking, script exit status propagation, and forced container removal on timeout and excess output. Live integration outcomes are tracked separately from the offline suite; skipped integration tests do not prove live Docker isolation.
