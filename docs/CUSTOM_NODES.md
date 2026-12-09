# Custom function nodes and user files

Custom nodes turn functions in `.py` and `.cpp` files into workflow nodes. Importing or discovering a file inspects its source; it does not execute it. Running the node executes the selected function with its connected or entered inputs.

## Add a function

Open **Workflow**, then **Custom nodes** in the node library. Choose **Import .py / .cpp**, inspect the file preview and import it. Alternatively, put the file in the displayed `custom_nodes` folder and choose **Rescan folder**. Discovered functions appear in the searchable **Custom nodes** category. Drag one onto the canvas and connect its inputs and outputs like other nodes.

For example, this complete Python file defines a two-input node with one numeric output:

```python
def price_change(current: float, previous: float) -> float:
    if previous <= 0:
        raise ValueError("previous must be positive")
    return current / previous - 1.0
```

Type annotations describe controls and output values. Unannotated Python values use finite JSON. A fixed tuple return annotation creates separate outputs. Complex values can be JSON objects or arrays; tabular output can be a list of row objects.

### Automatic Python-to-C++20 Compilation

When **Compile user Python to C++20** is enabled in **Setup → Compute Engine** (default on):

1. **Tier 1 (AST → C++20 + MSVC `/O2 /openmp /arch:AVX2`)**: Typed Python custom nodes (scalars, `list[float]`, `list[int]`, `tuple[...]`, loops, list comprehensions, and `math.*`) are automatically transpiled into standalone C++20, compiled with MSVC `cl.exe`, and cached in `<UserData>\cache\compiled_nodes\`. Subsequent executions hit the cached native binary directly with zero recompile overhead (typically 10–30× faster than CPython loops).
2. **Tier 2 (Optional Cython)**: If you opted to install optional Cython in the installer, dynamic Python nodes outside the static C++20 subset can accelerate through Cython C++ extensions.
3. **Tier 3 (Transparent Fallback)**: Any dynamic Python code using unsupported libraries falls back seamlessly to bounded Python execution and tags `execution_tier = "python_interpreted"` in its receipt.

A simple C++ function also needs no command-line entry point:

```cpp
double price_change(double current, double previous) {
    if (previous <= 0.0) throw std::invalid_argument("previous must be positive");
    return current / previous - 1.0;
}
```

Include any standard headers your file needs, such as `<stdexcept>` in this example. The importer generates the entry point and JSON transport. Unsupported signatures produce a diagnostic instead of an empty node. The installed examples describe the supported C++ types and the explicit metadata format for more complex functions.

Use UTF-8 source files up to 256 KiB each. Discovery accepts at most 64 files and 128 functions, with 32 arguments and 16 outputs per function. The folder is scanned directly; module trees are not automatically imported. A same-name file is replaced only when you explicitly select replacement in the import dialog.

## Connect saved research data

Use the Python annotation `"Dataset"` for a saved-data input:

```python
def observation_count(data: "Dataset") -> int:
    return len(data["records"])
```

Connect a **Saved dataset** node to this argument. The graph retains the exact saved dataset ID. Inside the isolated runtime, the function receives an object containing `id`, `records`, `raw`, `records_hash` and `raw_hash`. It receives only selected retained inputs. Provider keys and the user's `.env` are not passed to it.

Numeric, text, array and object inputs accept literal controls or JSON result wires. Named outputs can feed another custom node or a built-in model parameter. Use **Publish output** to turn a returned table into a saved dataset, then connect it to preparation, plotting or analysis nodes. Publication keeps unknown historical availability unknown by default; a custom function does not establish when its inputs were available to traders.

## Run and inspect

Custom functions use the existing isolated research runtime. Docker must be running, and the research image must have been explicitly built for the selected user folder. In the terminal:

```powershell
python -m quantlab --home "D:\QuantLab2 user files" research-runtime --build
```

Select the custom node, enter or connect its inputs, save the workflow and run it. Review the returned values, artifacts and execution status. Compilation errors, exceptions, type mismatches and timeouts stop dependent nodes. The app does not retry user code on the host.

The container has no network connection. Its inputs are read-only; it has bounded CPU, memory, process count, output size and execution time. A function can use the libraries already in the image. Files requiring other local modules, external headers, a network service or extra packages need to be made self-contained or adapted to that environment; importing a file does not install its dependencies.

## Editing and reproducibility

Every node on the canvas includes its function, exact source, signature and hashes. Editing a file and rescanning creates an updated library definition. Existing saved workflows continue to use their retained version. Add the updated library node when you want the new code, then save a new graph revision.

Run receipts retain the generated wrapper, selected input hashes, container identity and checked artifacts. Reopening a result reads those artifacts without executing the function. Reproduction actually reruns the retained source and compares outputs; stochastic or changed outputs are reported honestly.

## User-file location

The Windows installer asks for a **User content** folder. The default is `%LOCALAPPDATA%\QuantLab2\state`. This folder holds the registry and saved research, encrypted connections, `custom_nodes`, `workflows`, `saves`, `config`, `cache`, and the private `.env` when supplied. Individual keys entered in setup are kept in encrypted connection records; setup does not generate a plaintext `.env` for every key entry. Installer upgrades remember the chosen location. Installed desktop (`QuantLab2.exe`), background signal listener (`quantlab-listener.exe`), and terminal launchers use that same folder.

Application versions live separately. Choosing a different user folder starts or opens that folder; it does not move or delete the old one. Existing profiles remain intact. Back up the complete user folder, including the registry and content-addressed blobs. Credentials encrypted to a Windows account may require re-entry on another account or computer.

An already installed version keeps its launcher settings. To install that same version with a separate user home, choose a different installation root. A new version can select a different home explicitly; it never migrates the previous home automatically.

For source-checkout work, `--home` selects an explicit folder; `QUANTLAB_HOME` is the next override. An installed application's settings supply its saved location. The development checkout retains its existing `.quantlab` default. A selected home's `.env` takes priority over the development project's `.env` when loading setup credentials.

A portable Windows copy without installed settings uses `%LOCALAPPDATA%\QuantLab2\state` by default in both the native window and Python terminal. Pass `--home` to open an existing home elsewhere; no content is moved automatically.

## Terminal and SDK

```powershell
python -m quantlab --home "D:\QuantLab2 user files" custom-node-import .\price_change.py
python -m quantlab --home "D:\QuantLab2 user files" custom-nodes
python -m quantlab --home "D:\QuantLab2 user files" custom-node-run .\request.json
python -m quantlab --home "D:\QuantLab2 user files" custom-node-result SAVED_RUN_ID
```

The run request contains `definition` copied from a discovered node, `inputs` by argument name, and optional `dataset_ids`, `asset_selections`, `timeout_seconds` and `name`. Save that complete request rather than referring to a mutable filename. The local and authenticated HTTP SDKs expose `custom_nodes`, `import_custom_node`, `run_custom_node` and `custom_node_result`.

## C++ computation policy

The built-in numerical registry has 60 methods: 58 run in the standalone C++20 + OpenMP + AVX2 + DirectCompute GPU engine; two use native C++ HiGHS through the pinned solver adapter. Python handles application orchestration, data formats, plotting, and optional library integrations. Typed user-authored Python functions are automatically transpiled to C++20 and compiled with MSVC (with optional Cython and transparent bounded Python fallback for dynamic code); user-authored C++ functions compile and execute directly as C++.
