# Research runtime

The optional research image runs Python, SQL and C++ against explicitly selected
saved datasets and binary assets. It accepts data bytes, not arbitrary host
paths. It has no provider credentials, network access or host execution fallback.
The existing lightweight Python runner remains a separate interface.

## Build and readiness

Docker must already be installed and running with Linux amd64 containers.
QuantLab2 does not install Docker or change Windows features, services, startup
settings, registry entries or certificate stores.

Build explicitly from the application directory:

```powershell
python scripts/build_research_runtime.py --home C:/path/to/QuantLab2-state
```

The build downloads only the fixed recipe's Debian snapshot packages and
SHA-256-locked binary wheels from official PyPI. The base image is pinned by
digest; compiler packages use a dated Debian snapshot. Every resolved Python
dependency has an exact version and wheel hash in
`runtime/research/requirements-linux-amd64.lock`. No source distributions or
user scripts run during the build.

The builder imports all sixteen primary packages offline, then records the
exact local image ID, recipe hashes and installed package versions under
`<state>/research-runtime/image-receipt.json`. Jobs require that receipt, a
matching recipe label and the exact image ID. A mutable local image tag alone
does not establish readiness. Checking readiness and running a job never pull
or build an image automatically.

The receipt identifies the environment that actually ran. It does not claim
that independently rebuilding an image produces byte-identical image layers.
User algorithms must set their own random seeds for repeatable stochastic fits.

## Available tools

Python includes NumPy, SciPy, pandas, statsmodels, scikit-learn, CVXPY, DuckDB,
matplotlib, PyArrow, Pillow, OpenCV, rasterio, Shapely, pyproj, GeoPandas and NLTK.
NLTK corpora, pretrained models and downloaded tokenizers are not bundled;
offline tokenization and user-provided data remain available.

C++ uses GCC 14.2, C++20, Eigen and nlohmann/json. It compiles and executes inside
the same restricted container, without an external package manager. SQL uses an
in-memory DuckDB database, with automatic extension installation/loading disabled.

## Script inputs

All selected inputs are read-only:

| Path | Content |
| --- | --- |
| `/data/input.json` | User parameters |
| `/data/manifest.json` | Dataset/asset identities, hashes, paths and SQL aliases |
| `/data/datasets/<id>/records.json` | Saved normalized records |
| `/data/datasets/<id>/raw.json` | Exact saved raw JSON envelope |
| `/data/assets/<name>` | Explicitly selected binary asset bytes |

Dataset raw/record hashes and asset byte hashes are checked before staging.
An asset must reference a selected parent dataset. Selection does not discover
files in the user's home, project directory or credential store.

Python example:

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

Rasterio and Pillow can read a selected image using its manifest asset path.
The full raw envelope remains separate from normalized rows, including imagery
georeferencing and provider clock/provenance fields when the source supplies them.
Scripts choose which fields become features; image bytes are not a trading signal.

SQL exposes each selected dataset as `dataset_1`, `dataset_2`, and so on, in
manifest order. The final query result is written to `/outputs/result.csv`:

```sql
SELECT * FROM dataset_1 LIMIT 100
```

C++ can read JSON with `#include <nlohmann/json.hpp>` and use
`#include <Eigen/Dense>`. The compiler command is fixed:

```text
g++ -std=c++20 -O2 -pthread -I/usr/include/eigen3 /data/script.cpp -o /work/program
```

## Outputs and publication

Write outputs under `/outputs`, also available as `QUANTLAB_OUTPUT`.
CSV, finite JSON, GeoJSON, PNG, JPEG, TIFF and Parquet files are allowed.
HTML, SVG, executable code, pickle files, archives, links and device nodes are
rejected. Artifact names must be canonical relative paths without device names,
case collisions or file/directory prefix conflicts.

The host validates CSV structure and finite scalar-column JSON tables. Image,
TIFF and Parquet files receive signature, size and hash checks and remain inert
artifacts; these checks do not decode image pixels or validate a Parquet schema.
GeoJSON receives finite JSON and top-level type checks, not a complete geometry
or coordinate-system validation. Downstream analysis must apply its own domain
checks before using these files.

Files are discovered automatically. An optional `/outputs/manifest.json` can
mark a validated CSV/JSON table as features and attach finite scalar metrics:

```json
{"artifacts":[{"name":"features.csv","kind":"feature_table"}],"metrics":{"sample_count":100}}
```

The producer stays alive after the script exits. Its output directory is a
per-job Docker-managed, 128 MiB tmpfs volume. QuantLab2 pauses the producer and
starts a separate fixed-image collector with that volume mounted read-only.
The host validates the collector's tar stream in memory, then removes both
containers and the volume. It never extracts an untrusted archive into a host
directory. Failed, timed-out or invalid-output jobs publish no artifacts.
The caller persists checked artifact bytes by their hashes and retains the code,
parameters and frozen dataset identities needed for reruns.

## Resource limits

Jobs run as UID/GID 65534, with a read-only root, read-only data mount, no network,
no Linux capabilities, no privilege escalation, two CPUs, 2 GiB RAM/swap and 128
processes. Writable storage is limited to container tmpfs directories. The
Docker socket, application home, credential vault and project tree are not mounted.

The default deadline is 30 seconds, configurable from 1 to 300 seconds; C++
compilation shares that deadline. Code and parameters each allow 1 MiB. Inputs
allow 512 MiB total, with 256 MiB per selected asset. Outputs allow 128 files,
32 MiB per file and 64 MiB total; stdout/stderr share a 1 MiB budget.

Run receipts record the policy, exact image ID, recipe/runtime/code/input hashes,
exit status, bounded logs, artifact metadata, metrics and cleanup result. These
prove which bytes ran and were produced. They do not establish predictive
validity, a correct entity mapping, source completeness or historical availability.
Feature publication and native-model validation must preserve those separate
checks and their explicit source/author assertions.
