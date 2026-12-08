# Isolated Python research scripts

`quantlab.sandbox.run_script(script, inputs=None, timeout_seconds=10)` runs research Python in a restricted Linux Docker container. There is no host Python fallback. Docker must be installed and running, and the exact image must already exist locally. The runner never downloads an image or installs packages.

The pinned image is:

```
python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
```

Before creating a container the runner inspects this reference, requires a Linux image and the exact repository digest, and records its immutable image ID. If Docker cannot resolve the combined tag/digest reference locally, the runner may inspect the existing local `python:3.13-slim` tag; that lookup must still prove the same exact repository digest and Linux image. A resolved image with the wrong identity is rejected immediately. Neither lookup pulls an image. The container starts from the verified immutable ID with `--pull=never`. A missing Docker executable, unavailable daemon or wrong/missing image raises `SandboxUnavailable`; user code never runs locally to compensate.

## Script interface

The script receives two read-only files: `/task/script.py` and `/task/input.json`. The environment variable `QUANTLAB_INPUT` also identifies the input file. It can read finite JSON data with the Python standard library:

```python
import json
from pathlib import Path

inputs = json.loads(Path('/task/input.json').read_text())
values = inputs['values']
print(json.dumps({'average': sum(values) / len(values)}))
```

The runner returns bounded stdout/stderr and a structured execution receipt. It does not interpret stdout as a numerical model result or execute commands printed by the script. Python runs with `-I -B -u`; the image supplies its standard library. Additional packages and external API calls are not available in this environment. Supply a prepared data extract as `inputs`.

Limits are checked before invoking Docker:

- Script: 1–65,536 UTF-8 bytes.
- JSON input: at most 1 MiB, finite JSON values only.
- Execution timeout: greater than zero and at most 30 seconds; default 10 seconds.
- Captured stdout plus stderr: at most 65,536 raw bytes. Invalid UTF-8 is decoded with replacement characters.

Only the temporary directory containing the script and input is mounted, read-only at `/task`. The script cannot access the project tree, credential files or Docker socket through this mount. Script output is user-controlled data and may repeat supplied input; the runner does not automatically redact text the script chooses to print. Avoid putting credentials into research inputs.

## Container policy

| Control | Applied setting |
|---|---|
| Network | `--network none` |
| User | `65534:65534` |
| Root filesystem | Read-only |
| Host mount | One ephemeral task directory, read-only |
| Writable scratch | `/tmp` tmpfs, 64 MiB, noexec/nosuid/nodev |
| Linux capabilities | Drop all |
| Privilege escalation | `no-new-privileges:true` |
| Processes/threads | PID limit 64 |
| Memory and memory+swap | Both 256 MiB |
| CPU | One CPU quota |
| Open files | 128 |
| IPC | None |
| Docker logging | Disabled |

The runner drains stdout and stderr concurrently with a shared retained-byte budget. On timeout or excess output it kills the Docker attach client and reaches forced container removal in a `finally` block. It also attempts removal after partial creation or inspection failure. Temporary task files are removed when the call ends. Cleanup success is reported explicitly; if Docker cannot remove the container, the receipt status is `cleanup_failed` and includes the cleanup error. A daemon failure cannot be represented as successful cleanup.

These are Docker isolation and resource controls, not a separate virtual machine or a claim of immunity to host-kernel/container-runtime vulnerabilities. The application should limit simultaneous script submissions as well as applying these per-container limits.

## Receipt

The receipt records:

- `status`: `succeeded`, `failed`, `timeout`, `output_limit`, `infrastructure_error` or `cleanup_failed`.
- Container process `exit_code` when available, `oom_killed`, timeout/output-limit flags and bounded stdout/stderr.
- Script/input SHA-256 hashes and byte counts, rather than script/input contents.
- Exact image reference, repository digest, immutable image ID, OS and architecture.
- Applied resource policy, requested timeout, duration and cleanup status.
- The create command with ephemeral container name and temporary host mount path replaced by placeholders.

Container exit status comes from inspected Docker state, independently of the attach client's return code. Zero container exit is not treated as success when attach itself failed. A script may legitimately exit nonzero; that is a failed research script, not permission to retry it on the host.

## Verification

Offline policy and bounded-process tests:

```
python -m unittest discover -s tests -p test_sandbox.py -v
```

There are 17 offline tests, including exact command/resource assertions, digest identity checks and fail-closed local-tag lookup, validation-before-execution, no-host-fallback behavior, timeout/output cleanup, create/cleanup failures, container exit/OOM handling and real trusted test processes checking the pipe budget and timeout helper. Two additional integration tests require an explicit local opt-in:

```powershell
$env:QUANTLAB_DOCKER_TEST = '1'
python -m unittest discover -s tests -p test_sandbox.py -v
```

The integration tests use the existing pinned image and check JSON input, non-root UID, read-only task/root filesystems, writable scratch, blocked external network, script exit status, timeout removal and output-limit removal. They create and remove short-lived test containers. Their result is separate from the offline suite; skipped integration tests do not establish live Docker isolation.
