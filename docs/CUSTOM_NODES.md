# Custom function nodes and user files

Custom nodes convert functions in `.py` and `.cpp` files into typed nodes in the **Research** and **Listeners** node libraries. Importing or scanning inspects source AST/signatures without executing code; execution happens only when you run a graph or invoke `custom-node-run`.

## 1. Add a custom node

Open **Research**, expand **Code & Custom** in the node library, and choose **Import custom node** (`.py` / `.cpp`), or place files directly into `<UserData>\custom_nodes` and choose **Rescan folder**.

Python example (two numeric inputs, one numeric output):

```python
def price_change(current: float, previous: float) -> float:
    if previous <= 0:
        raise ValueError("previous must be positive")
    return current / previous - 1.0
```

C++20 example (no `main()` required; QuantLab2 generates the JSON wrapper):

```cpp
#include <stdexcept>

double price_change(double current, double previous) {
    if (previous <= 0.0) throw std::invalid_argument("previous must be positive");
    return current / previous - 1.0;
}
```

Type annotations map directly to typed ports (`float`, `int`, `bool`, `str`, `list`, `dict`, `"Dataset"`). Fixed tuple return annotations create separate named output ports. Limits: UTF-8 files up to 256 KiB, up to 64 files / 128 functions per folder, 32 inputs and 16 outputs per function.

## 2. Automatic Python-to-C++20 compilation

When **Compile user Python to C++20** is enabled under **Setup → Compute Engine, GPU & C++20 Compiler** (enabled by default):

1. **Tier 1 (AST → C++20 + MSVC `/O2 /openmp /arch:AVX2`)**: Typed Python functions using scalars, `list[float]`, `list[int]`, `tuple[...]`, loops, comprehensions, and `math.*` transpile to standalone C++20, compile with MSVC `cl.exe`, and cache under `<UserData>\cache\compiled_nodes\`. Cached runs execute natively without recompiling.
2. **Tier 2 (Optional Cython)**: If optional Cython was installed during setup, dynamic Python functions outside the static C++20 subset can compile as Cython C++ extensions.
3. **Tier 3 (Bounded Python fallback)**: Dynamic Python code using arbitrary container libraries executes in bounded Python and records `execution_tier = "python_interpreted"` in the run receipt.

User-authored `.cpp` files always compile and execute directly as C++20.

## 3. Connect saved datasets

Annotate a parameter with `"Dataset"` to wire a **Saved dataset** output directly into the node:

```python
def observation_count(data: "Dataset") -> int:
    return len(data["records"])
```

At runtime the function receives only the selected dataset's `id`, `records`, `raw`, `records_hash`, and `raw_hash`—never provider keys or `.env`. Use **Publish output** to store a returned table as a new dataset; unknown historical publication clocks remain unknown by default.

## 4. Isolated execution and reproducibility

Containerized custom-function runs use the offline Linux **research runtime** (Docker running Linux containers; no network access, read-only inputs, bounded CPU/memory/time, no silent host fallback). Build the image once per workspace:

```powershell
python -m quantlab --home "D:\QuantLab2 user files" research-runtime --build
```

Every node placed on a canvas pins its source, signature, and hashes. Editing a file and rescanning updates the library entry without mutating existing saved graph revisions. Run receipts store the generated wrapper, input hashes, runtime identity, and output artifacts for exact replay.

## 5. User data folder behavior

The installer writes user data to your chosen **User content** directory (default `%LOCALAPPDATA%\QuantLab2\state`), keeping `registry.sqlite3`, `blobs/`, `custom_nodes/`, `workflows/`, `listeners/`, `saves/`, `config/`, `cache/`, and optional `.env` separate from versioned installs. Desktop (`QuantLab2.exe`), Listener (`quantlab-listener.exe`), and Terminal share this directory. Pass global `--home` on the CLI to target another directory without moving files.

## 6. CLI and SDK

```powershell
python -m quantlab --home "D:\QuantLab2 user files" custom-node-import .\price_change.py
python -m quantlab --home "D:\QuantLab2 user files" custom-nodes
python -m quantlab --home "D:\QuantLab2 user files" custom-node-run .\request.json
python -m quantlab --home "D:\QuantLab2 user files" custom-node-result SAVED_RUN_ID
```

The local (`LocalClient`) and HTTP (`APIClient`) SDKs expose `custom_nodes`, `import_custom_node`, `run_custom_node`, and `custom_node_result`.
