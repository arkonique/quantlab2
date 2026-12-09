# Custom function nodes

Use **Import custom node** to choose a `.py` or `.cpp` file, or save it in the active state directory's `custom_nodes/` folder and rescan. Discovery reads syntax and metadata. It never imports Python, evaluates defaults, compiles C++, or runs a function. Existing graph nodes retain their exact source, signature and hashes when the folder changes.

The examples are small user functions, not replacements for the native model library:

- `price_tools.py`: required/default arguments, a two-output tuple and one explicitly connected dataset.
- `price_tools.cpp`: ordinary typed scalar/vector functions, with no metadata boilerplate.
- `table_tools.cpp`: the explicit JSON contract for a multi-output C++ dataset function.

Python accepts ordinary top-level synchronous functions. Scalar, `list`, `dict`, fixed `tuple`, nullable and unannotated finite-JSON values are supported. Fixed tuple returns create separate output ports. A single-line `# quantlab-node:` comment can supply a display name, category, description and `output_names` matching the tuple length. Decorators, variadic/positional-only arguments, expression defaults and unsupported annotations produce diagnostics.

`Dataset` is a special **direct argument** annotation. Connect a saved dataset ID to that port; the runner stages only the selected dataset and supplies `{id, records, raw, records_hash, raw_hash}` inside the container. Collections such as `list[Dataset]` are unsupported. Additional explicitly selected datasets are available to Python as `QUANTLAB_DATASETS`, and container asset paths are in `QUANTLAB_CONTEXT`. No app state directory, credentials, whole library directory or arbitrary host paths are mounted.

Simple C++ free functions support `double`, `float`, `int`, `long long`, `bool`, `std::string` and vectors of these scalar types. Signed integer and float32 conversion bounds are checked before execution. Complex C++ functions use one `// quantlab-node:` JSON line with `abi: "json"`, `parameters` and `outputs`; the function receives a single JSON argument object and returns an object keyed by the declared output names. Classes, templates and overloaded automatic signatures need a supported self-contained JSON wrapper. Do not supply `main()`.

Explicit **Run** uses the existing pinned Python/C++ research image: no network, non-root execution, read-only inputs, bounded resources and no host fallback. Build that optional runtime explicitly before execution. Source-level imports and initializers execute only inside this environment. Standard image libraries are available; sibling files and arbitrary local packages are not automatically copied.

Each named result is checked against its declared type. A returned list of row objects has a retained JSON table artifact that can feed **Publish**; scalar results also remain directly wireable JSON. Publication is a separate reviewed step. These examples preserve observation labels where present and leave output availability unknown; a function or retained file does not certify historical publication or causal validity.

Limits: 64 top-level source files, 128 discovered functions, 256 KiB UTF-8 per source file, 8 MiB total folder code, 32 arguments, 16 outputs, 32 explicitly selected datasets/assets, 512 KiB explicit argument JSON, 4 MiB returned JSON, and a 1–300 second timeout. Larger data belongs in selected retained datasets or bounded research artifacts. Replacing an imported file requires an explicit replacement choice. Symlinks, reparse points, unsafe filenames and ambiguous signatures are rejected.

Backend contract:

```python
from quantlab import custom_nodes

entry = next(node for node in custom_nodes.catalog(service)["nodes"]
             if node["function"] == "simple_return")
request = entry["template"]  # includes the full pinned definition
request["inputs"] = {"current": 30.0, "previous": 33.0}
result = custom_nodes.execute(service, request)
saved = custom_nodes.get_result(service.store, result["script_id"])
assert saved["outputs"] == result["outputs"]
```

Choose the intended function entry before assigning arguments; the catalog order is not a function-selection contract. `outputs.NAME` ports carry JSON, with the inferred value type shown in the node. Dataset input ports carry a saved dataset ID.
