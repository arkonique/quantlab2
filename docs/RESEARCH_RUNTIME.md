# Isolated Research Runtime

QuantLab2's optional Docker research runtime executes user-authored **Python**, **DuckDB SQL**, and **C++20** code against explicitly selected saved datasets and binary assets. It is distinct from both QuantLab2's built-in native C++20 compute engine (`quantlab-core.exe`, which powers the 60 shipped quantitative methods and native canvas nodes without Docker) and the lightweight standard-library-only `quantlab.sandbox` runner documented in [SCRIPT_SANDBOX.md](SCRIPT_SANDBOX.md). The runtime operates strictly on staged dataset bytes rather than host paths, with no provider credentials, no network access, and no host execution fallback.

## Building and verifying the image

Docker must already be installed and running with Linux `amd64` container support. QuantLab2 never installs Docker or modifies Windows features, services, startup settings, registry keys, or certificate stores.

Build the image explicitly from the application directory:

```powershell
python scripts/build_research_runtime.py --home C:/path/to/QuantLab2-state
```

The build pulls only a digest-pinned base image, compiler packages from a dated Debian snapshot, and SHA-256-locked binary wheels from official PyPI specified in `runtime/research/requirements-linux-amd64.lock`. Neither source distributions nor user scripts execute during the build.

After building, the builder verifies offline imports for all sixteen primary Python packages and writes the local image ID, recipe hashes, and exact package versions to `<state>/research-runtime/image-receipt.json`. Every runtime job requires that receipt, a matching recipe label, and the exact verified image ID—a mutable local tag alone is never trusted. Readiness checks and job runs never automatically pull or rebuild the image.

While the receipt proves exactly which image bytes executed a run, rebuilding the image independently does not guarantee byte-identical Docker layers, and stochastic user algorithms remain responsible for fixing their own random seeds.

## Included toolchains and libraries

- **Python**: NumPy, SciPy, pandas, statsmodels, scikit-learn, CVXPY, DuckDB, matplotlib, PyArrow, Pillow, OpenCV, rasterio, Shapely, pyproj, GeoPandas, and NLTK. Pretrained models, downloaded tokenizers, and NLTK corpora are not bundled, though offline tokenization and staged user data work normally.
- **C++20**: GCC 14.2 with Eigen and `nlohmann/json`, compiled and executed inside the same restricted container with no external package manager.
- **SQL**: In-memory DuckDB with automatic extension download and loading disabled.

## Staged inputs and language examples

All selected inputs are mounted read-only inside the container:

| Container path | Contents |
| --- | --- |
| `/data/input.json` | Explicit user parameters |
| `/data/manifest.json` | Selected dataset/asset identities, SHA-256 hashes, staged paths, and SQL aliases |
| `/data/datasets/<id>/records.json` | Saved normalized records |
| `/data/datasets/<id>/raw.json` | Exact saved raw JSON envelope |
| `/data/assets/<name>` | Explicitly selected binary asset bytes |

Before staging, the host verifies raw, record, and asset byte hashes and confirms that every selected asset belongs to a selected parent dataset. Staging never scans the user's home folder, project directory, or credential store.

### Python

```python
import json
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

manifest = json.loads(Path('/data/manifest.json').read_text())
rows = json.loads(Path(manifest['datasets'][0]['records_path']).read_text())
frame = pd.DataFrame(rows)
frame.to_csv('/outputs/features.csv', index=False)
frame.select_dtypes('number').plot()
plt.savefig('/outputs/plot.png')
```

Libraries such as `rasterio` and Pillow can open staged imagery via `manifest['assets']`. Original raw envelopes stay separate from normalized records so provider clocks, georeferencing, and provenance metadata remain intact; scripts decide which extracted quantities become features, and raw image bytes are never treated as trading signals on their own.

### DuckDB SQL

Selected datasets are registered as `dataset_1`, `dataset_2`, and so on in manifest order, and the final query writes its output automatically to `/outputs/result.csv`:

```sql
SELECT * FROM dataset_1 LIMIT 100
```

### C++20

C++ scripts can include `<nlohmann/json.hpp>` and `<Eigen/Dense>` and are compiled with a fixed command:

```text
g++ -std=c++20 -O2 -pthread -I/usr/include/eigen3 /data/script.cpp -o /work/program
```

## Outputs, collector isolation, and publication

Write script outputs under `/outputs` (also exported as `QUANTLAB_OUTPUT`). Supported output types are CSV, finite JSON, GeoJSON, PNG, JPEG, TIFF, and Parquet. HTML, SVG, executables, pickle files, archives, symlinks, and device nodes are rejected. Artifact paths must be canonical relative paths without reserved Windows device names, case-insensitive collisions, or file/directory prefix conflicts.

The host validates CSV structure and finite scalar-column JSON tables directly. Image, TIFF, and Parquet outputs undergo magic-byte signature, size, and SHA-256 checks as inert artifacts without pixel decoding or full Parquet schema verification, and GeoJSON receives finite JSON and top-level type checks rather than full CRS or topology validation. Downstream research steps must apply their own domain checks before relying on those files.

Outputs are discovered automatically, and an optional `/outputs/manifest.json` can mark validated CSV/JSON tables as feature tables and attach finite scalar metrics:

```json
{"artifacts": [{"name": "features.csv", "kind": "feature_table"}], "metrics": {"sample_count": 100}}
```

To prevent untrusted code from tampering with host extraction, `/outputs` lives on a per-job Docker-managed 128 MiB tmpfs volume. Once the script finishes, QuantLab2 pauses the producer container, attaches the volume read-only to a separate fixed-image collector container, validates the streamed tar bytes strictly in memory on the host, and removes both containers and the volume without ever extracting an untrusted archive to host disk. Jobs that fail, time out, or emit invalid outputs publish no artifacts. Checked output bytes are persisted by content hash alongside the exact code, parameters, and frozen parent dataset identities needed for reruns.

## Resource limits and receipts

Every container executes under a fixed isolation policy:

- **Identity & filesystem**: UID/GID `65534`, read-only root filesystem, read-only `/data` mount, writable storage restricted to container tmpfs directories, and no host mounts for the Docker socket, application state directory, credential vault, or project tree.
- **Security & compute caps**: `--network none`, all Linux capabilities dropped, `no-new-privileges`, 2 CPUs, 2 GiB RAM+swap, and a 128-process PID limit.
- **Time & payload budgets**: 30-second default timeout (configurable from 1 to 300 seconds, shared with C++ compilation), 1 MiB each for source code and parameters, 512 MiB total staged inputs (256 MiB per asset), up to 128 output files (32 MiB per file, 64 MiB total), and 1 MiB combined stdout/stderr.

Run receipts seal the resource policy, exact image ID, recipe/runtime/code/input hashes, exit status, bounded logs, artifact metadata, metrics, and container cleanup result. Receipts certify which exact bytes ran and what outputs they produced; they do not establish predictive validity, correct entity mapping, source completeness, or point-in-time historical availability, which remain enforced separately during publication and native model binding.
