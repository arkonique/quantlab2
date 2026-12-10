# Custom function nodes and user files

Custom nodes let you turn plain `.py` and `.cpp` functions into first-class typed nodes inside both the **Research** and **Listeners** workbenches. When you import or scan a file, QuantLab2 inspects its AST or C++ signature statically without executing a line of code; execution happens only when you run a graph, evaluate a deployed listener, or invoke `custom-node-run` from the terminal.

## 1. Add a custom node

Open **Research** (or **Listeners → Signal Studio**), expand **Code & Custom** in the node library, and click **Import custom node** to select a `.py` or `.cpp` file. Alternatively, save files directly into `<UserData>\custom_nodes` and click **Rescan folder**.

Here is a minimal Python example taking two floats and returning a float:

```python
def price_change(current: float, previous: float) -> float:
    if previous <= 0:
        raise ValueError("previous must be positive")
    return current / previous - 1.0
```

Here is the equivalent native C++20 function (no `main()` required—QuantLab2 generates the JSON bridge automatically):

```cpp
#include <stdexcept>

double price_change(double current, double previous) {
    if (previous <= 0.0) throw std::invalid_argument("previous must be positive");
    return current / previous - 1.0;
}
```

Type annotations map directly onto QuantLab2's color-coded socket types (`float`, `int`, `bool`, `str`, `list`, `dict`, `"Dataset"`), and fixed tuple return types automatically expand into separate named output ports. Imported files are bounded to UTF-8 text up to 256 KiB, with up to 64 files (128 functions) per folder and up to 32 inputs and 16 outputs per function.

## 2. Automatic Python-to-C++20 compilation

When **Compile user Python to C++20** is enabled under **Setup → Compute Engine, GPU & C++20 Compiler** (on by default), QuantLab2 runs Python custom nodes through a three-tier pipeline:

1. **Tier 1 — Native C++20 (`AST → C++20 + MSVC /O2 /openmp /arch:AVX2`):** Typed functions using scalars, `list[float]`, `list[int]`, `tuple[...]`, loops, comprehensions, and `math.*` are transpiled to standalone C++20, compiled with MSVC `cl.exe`, and cached by content hash under `<UserData>\cache\compiled_nodes\`. Subsequent calls run natively without recompiling.
2. **Tier 2 — Optional Cython:** If you opted into Cython during installation, dynamic Python functions outside the static C++20 subset can compile into native Cython extensions.
3. **Tier 3 — Bounded Python fallback:** Dynamic scripts that rely on broader Python container libraries execute in bounded Python and record `execution_tier = "python_interpreted"` inside the run receipt.

Hand-written `.cpp` files always compile and run directly as native C++20.

## 3. Connect saved datasets and listeners

Annotate a parameter with `"Dataset"` to wire any **Saved dataset** or upstream table directly into your custom node:

```python
def observation_count(data: "Dataset") -> int:
    return len(data["records"])
```

At runtime the node receives only the connected dataset's `id`, `records`, `raw`, `records_hash`, and `raw_hash`—never your API keys or `.env` file. Enable **Publish output** to save a returned table as a new immutable dataset (unknown historical publication timestamps remain unknown by default). Numeric, boolean, or series outputs from custom nodes can also wire directly into **Metric Notification** or **Signal Notification (Bullish / Bearish / Hold)** nodes inside **Listeners**.

## 4. Isolated execution and reproducibility

Containerized custom-node executions run inside the offline Linux **research runtime** (requiring an existing local Docker Linux engine: no network access, read-only inputs, bounded CPU/memory/runtime, and no silent fallback to host execution). Build the runtime image once per workspace:

```powershell
python -m quantlab --home "D:\QuantLab2 user files" research-runtime --build
```

Every custom node dropped onto a canvas pins its exact source bytes, signature, and content hash. Editing the source file and rescanning updates the node library entry for future graphs without mutating existing saved graph revisions, and every run receipt records the generated wrapper, input hashes, runtime identity, and output artifacts for exact replay.

## 5. User data folder behavior

The Windows installer places your workspace in the **User content** directory you choose (default `%LOCALAPPDATA%\QuantLab2\state`), keeping `registry.sqlite3`, `blobs/`, `custom_nodes/`, `workflows/`, `listeners/`, `saves/`, `config/`, `cache/`, and any local `.env` separate from versioned application binaries. Desktop (`QuantLab2.exe`), the background Listener daemon (`quantlab-listener.exe`), and **QuantLab2 Terminal** all share this location, and you can target another directory for a single command by passing global `--home`.

## 6. CLI and SDK

```powershell
python -m quantlab --home "D:\QuantLab2 user files" custom-node-import .\price_change.py
python -m quantlab --home "D:\QuantLab2 user files" custom-nodes
python -m quantlab --home "D:\QuantLab2 user files" custom-node-run .\request.json
python -m quantlab --home "D:\QuantLab2 user files" custom-node-result SAVED_RUN_ID
```

Both `LocalClient` and `APIClient` expose matching methods: `custom_nodes()`, `import_custom_node()`, `run_custom_node()`, and `custom_node_result()`.
