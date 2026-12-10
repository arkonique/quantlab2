# Custom function nodes

Use **Import custom node** in the **Research** or **Listeners** node library to import a `.py` or `.cpp` file, or save files directly inside `<UserData>\custom_nodes\` and click **Rescan folder**. Discovery inspects syntax and type signatures statically without importing Python modules, compiling C++, or executing user code, and nodes already placed on saved canvases retain their pinned source hashes even if the file on disk later changes.

Included starter examples:

- `price_tools.py`: scalar parameters with defaults, a multi-output tuple return, and a direct `"Dataset"` binding.
- `price_tools.cpp`: ordinary typed C++20 scalar and vector functions with zero wrapper boilerplate.
- `table_tools.cpp`: explicit JSON ABI contract for multi-output C++20 dataset transformations.

## Python and C++20 contracts

- **Python**: Top-level synchronous functions accepting scalars, `list`, `dict`, fixed `tuple`, nullable, or finite-JSON values. Fixed tuple returns generate named output sockets; an optional single-line `# quantlab-node:` JSON comment sets display name, category, description, and `output_names`. Annotating a parameter as `"Dataset"` wires any saved dataset directly into the node (`{id, records, raw, records_hash, raw_hash}`), never exposing API credentials or arbitrary host paths. Eligible typed Python functions automatically compile to cached native C++20 binaries via AST-to-C++20 + MSVC under `<UserData>\cache\compiled_nodes\`.
- **C++20**: Free functions using `double`, `float`, `int`, `long long`, `bool`, `std::string`, and vectors of those types compile directly without `main()`. Complex multi-output functions declare a single `// quantlab-node:` comment with `abi: "json"`, `parameters`, and `outputs`.
- **Containerized execution & bounds**: Isolated runs use the offline Docker Linux research runtime (no network access, read-only inputs, no silent host fallback). Limits: 64 files, 128 functions, 256 KiB per file (8 MiB total folder), 32 inputs, 16 outputs, 512 KiB argument JSON, 4 MiB output JSON, and 1–300 s timeout. Symlinks and unsafe filenames are rejected.

## Python SDK invocation

```python
from quantlab import custom_nodes

entry = next(node for node in custom_nodes.catalog(service)["nodes"] if node["function"] == "simple_return")
request = entry["template"]
request["inputs"] = {"current": 30.0, "previous": 33.0}
result = custom_nodes.execute(service, request)
saved = custom_nodes.get_result(service.store, result["script_id"])
assert saved["outputs"] == result["outputs"]
```

Always select functions by explicit name rather than relying on catalog order. See the full [Custom Nodes Guide](../../docs/CUSTOM_NODES.md) ([PDF](../../docs/manuals/pdf/CUSTOM_NODES_GUIDE.pdf)).
