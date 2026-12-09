"""Static custom-function discovery and pinned, isolated research execution."""
from __future__ import annotations

import ast
import base64
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import threading

from .store import canonical, digest

SCHEMA = "quantlab2.custom-function.v1"
RESULT_SCHEMA = "quantlab2.custom-result.v1"
MAX_CODE_BYTES = 256 * 1024
MAX_FILES = 64
MAX_NODES = 128
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_VALUE_BYTES = 4 * 1024 * 1024
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}\Z")
_DATASET_ID = re.compile(r"[0-9a-f]{32}\Z")
_TYPE_NAMES = {"number", "integer", "string", "boolean", "json", "array", "object", "null", "dataset"}
_IMPORT_LOCK = threading.RLock()


def _filename(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,119}", value)
            or value.endswith((" ", ".")) or Path(value).suffix.lower() not in {".py", ".cpp"}
            or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value, re.I)):
        raise ValueError("Choose a simple portable .py or .cpp filename without directories")
    return value


def _identifier(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) or value in {"__proto__", "constructor", "prototype"}:
        raise ValueError("Function, argument and output names must be simple identifiers")
    return value


def _code(value):
    if not isinstance(value, str) or "\x00" in value or not 1 <= len(value.encode("utf-8")) <= MAX_CODE_BYTES:
        raise ValueError("Source must contain 1 byte to 256 KiB of UTF-8 text without NUL")
    return value


def _is_link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def _directory(store):
    path = Path(store.home) / "custom_nodes"
    if (path.exists() or path.is_symlink()) and (_is_link(path) or not path.is_dir()):
        raise ValueError("The custom_nodes directory must be a real local directory, not a link")
    return path


def _schema(value, depth=0):
    if depth > 8 or not isinstance(value, dict) or set(value) - {"type", "items", "values", "nullable", "prefixItems"}:
        raise ValueError("Custom types must be bounded JSON type declarations")
    kind = value.get("type")
    if not isinstance(kind, str) or kind not in _TYPE_NAMES:
        raise ValueError("Unsupported custom type; use scalar, array, object, json or dataset")
    if kind == "dataset" and depth:
        raise ValueError("Dataset is supported only as a direct function argument, not inside a collection")
    result = {"type": kind}
    if "nullable" in value:
        if type(value["nullable"]) is not bool:
            raise ValueError("nullable must be boolean")
        result["nullable"] = value["nullable"]
    for key, required_kind in (("items", "array"), ("values", "object")):
        if key in value:
            if kind != required_kind:
                raise ValueError("Nested custom type does not match its collection")
            result[key] = _schema(value[key], depth + 1)
    if "prefixItems" in value:
        if kind != "array" or not isinstance(value["prefixItems"], list) or not 1 <= len(value["prefixItems"]) <= 16:
            raise ValueError("Tuple inputs need 1 to 16 fixed item types")
        result["prefixItems"] = [_schema(item, depth + 1) for item in value["prefixItems"]]
    return result


def _validate_value(value, schema, label="Value", depth=0):
    if depth > 32:
        raise ValueError(label + " nesting exceeds 32 levels")
    if value is None and (schema.get("nullable") or schema["type"] in {"json", "null"}):
        return
    kind = schema["type"]
    try:
        numeric_finite = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        numeric_finite = False
    valid = {"number": numeric_finite,
             "integer": type(value) is int, "string": isinstance(value, str),
             "boolean": type(value) is bool, "array": isinstance(value, list),
             "object": isinstance(value, dict), "null": value is None,
             "dataset": isinstance(value, str) and bool(_DATASET_ID.fullmatch(value)),
             "json": value is None or type(value) in (bool, int, float, str, list, dict)}[kind]
    if not valid or type(value) is float and not math.isfinite(value):
        raise ValueError(label + " does not match declared type " + kind)
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError(label + " requires string object keys")
        for item in value.values():
            _validate_value(item, schema.get("values", {"type": "json"}), label, depth + 1)
    elif isinstance(value, list):
        prefix = schema.get("prefixItems")
        if prefix is not None and len(value) != len(prefix):
            raise ValueError(label + " does not match fixed tuple length")
        for index, item in enumerate(value):
            _validate_value(item, prefix[index] if prefix is not None else schema.get("items", {"type": "json"}), label, depth + 1)


def _annotation(node, depth=0):
    if depth > 8:
        raise ValueError("Annotation nesting exceeds eight levels")
    if node is None:
        return {"type": "json"}
    if isinstance(node, ast.Constant):
        if node.value is None:
            return {"type": "null"}
        if isinstance(node.value, str):
            return _annotation(ast.parse(node.value, mode="eval").body, depth + 1)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left, right = _annotation(node.left, depth + 1), _annotation(node.right, depth + 1)
        if left["type"] == "null" or right["type"] == "null":
            return {**(right if left["type"] == "null" else left), "nullable": True}
        raise ValueError("Only nullable T | None unions are supported")
    if isinstance(node, ast.Name):
        names = {"float": "number", "int": "integer", "str": "string", "bool": "boolean", "list": "array", "List": "array",
                 "dict": "object", "Dict": "object", "Any": "json", "JSON": "json", "json": "json", "Dataset": "dataset"}
        if node.id in names:
            return {"type": names[node.id]}
    if isinstance(node, ast.Subscript):
        name = node.value.id if isinstance(node.value, ast.Name) else node.value.attr if isinstance(node.value, ast.Attribute) and isinstance(node.value.value, ast.Name) and node.value.value.id == "typing" else None
        args = list(node.slice.elts) if isinstance(node.slice, ast.Tuple) else [node.slice]
        if name in {"Optional"} and len(args) == 1:
            return {**_annotation(args[0], depth + 1), "nullable": True}
        if name in {"list", "List"} and len(args) == 1:
            return {"type": "array", "items": _annotation(args[0], depth + 1)}
        if name in {"dict", "Dict"} and len(args) == 2 and _annotation(args[0], depth + 1)["type"] == "string":
            return {"type": "object", "values": _annotation(args[1], depth + 1)}
        if name in {"tuple", "Tuple"} and args and not any(isinstance(arg, ast.Constant) and arg.value is Ellipsis for arg in args):
            return {"type": "array", "prefixItems": [_annotation(arg, depth + 1) for arg in args]}
    raise ValueError("Unsupported annotation; use JSON-compatible scalars, list/dict/tuple, Dataset, nullable types or omit it")


def _metadata(code):
    result = {}
    for match in re.finditer(r"(?m)^\s*(?:#|//)\s*quantlab-node:\s*(\{[^\r\n]*\})\s*$", code):
        entry = json.loads(match[1])
        if not isinstance(entry, dict):
            raise ValueError("quantlab-node metadata must be a JSON object")
        name = entry.get("function")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*", name) or name in result:
            raise ValueError("Metadata must identify one unique function")
        result[name] = entry
    return result


def _parameter(name, schema, default=...):
    result = {"name": _identifier(name), "type": schema["type"], "schema": _schema(schema), "required": default is ...}
    if default is not ...:
        _validate_value(default, result["schema"], "Default " + name)
        result["default"] = default
    return result


def _definition(filename, code, function, parameters, outputs, style, abi, metadata=None, description=""):
    metadata = metadata or {}
    for part in function.split("::"):
        _identifier(part)
    if (not outputs or len(parameters) > 32 or len(outputs) > 16
            or len({item["name"] for item in outputs}) != len(outputs)
            or len({item["name"] for item in parameters}) != len(parameters)):
        raise ValueError("Custom functions support at most 32 arguments and 16 distinct outputs")
    for item in outputs:
        item["schema"] = _schema(item["schema"])
        if item["type"] == "dataset":
            raise ValueError("Return dataset records as JSON; dataset identifiers are input selections only")
    for key in ("name", "category", "description"):
        if key in metadata and (not isinstance(metadata[key], str) or not metadata[key].strip() or len(metadata[key]) > (1000 if key == "description" else 120)):
            raise ValueError("Custom display metadata must be bounded nonempty text")
    signature = {"function": function, "parameters": parameters, "outputs": outputs, "return_style": style, "abi": abi}
    result = {"schema": SCHEMA, "filename": filename, "language": "python" if filename.lower().endswith(".py") else "cpp",
              **signature, "name": metadata.get("name", function), "category": metadata.get("category", "Custom functions"),
              "description": metadata.get("description", description[:1000]), "code": code,
              "source_sha256": digest(code), "signature_sha256": digest(signature)}
    # Source hashes use exact UTF-8 file bytes, not JSON string serialization.
    import hashlib
    result["source_sha256"] = hashlib.sha256(code.encode()).hexdigest()
    result["definition_sha256"] = digest(result)
    result["id"] = result["definition_sha256"][:32]
    return result


def _python(filename, code, metadata):
    tree = ast.parse(code.lstrip("\ufeff"))
    definitions, errors = [], []
    functions = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    duplicates = {node.name for node in functions if sum(other.name == node.name for other in functions) > 1}
    for function in tree.body:
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        try:
            if function.name in duplicates:
                raise ValueError("Duplicate function names are ambiguous; Python would replace the earlier definition")
            if isinstance(function, ast.AsyncFunctionDef) or function.args.posonlyargs or function.args.vararg or function.args.kwarg or function.decorator_list:
                raise ValueError("Use synchronous top-level functions without decorators, positional-only arguments or variadic arguments")
            names = function.args.args + function.args.kwonlyargs
            defaults = [None] * (len(function.args.args) - len(function.args.defaults)) + function.args.defaults + function.args.kw_defaults
            parameters = []
            for arg, default_node in zip(names, defaults):
                default = ... if default_node is None else json.loads(json.dumps(ast.literal_eval(default_node), allow_nan=False))
                parameters.append(_parameter(arg.arg, _annotation(arg.annotation), default))
            returned = _annotation(function.returns)
            style = "tuple" if "prefixItems" in returned else "single"
            schemas = returned["prefixItems"] if style == "tuple" else [returned]
            meta = metadata.get(function.name, {})
            if set(meta) - {"function", "name", "category", "description", "output_names"}:
                raise ValueError("Python metadata accepts display fields and output_names only")
            labels = meta.get("output_names", ["result_" + str(i+1) for i in range(len(schemas))] if style == "tuple" else ["result"])
            if not isinstance(labels, list) or len(labels) != len(schemas):
                raise ValueError("output_names must match the annotated return count")
            outputs = [{"name": _identifier(name), "type": schema["type"], "schema": schema} for name, schema in zip(labels, schemas)]
            definitions.append(_definition(filename, code, function.name, parameters, outputs, style, "python", meta, ast.get_docstring(function) or ""))
        except (ValueError, TypeError, SyntaxError, OverflowError) as error:
            errors.append({"filename": filename, "function": function.name, "message": str(error)[:500]})
    return definitions, errors


_CPP_TYPE = r"(?:double|float|int|long\s+long|bool|std::string|std::vector\s*<\s*(?:double|float|int|bool|std::string)\s*>|nlohmann::json|json)"
_CPP_FUNCTION = re.compile(r"\b(" + _CPP_TYPE + r")\s+([A-Za-z_]\w*)\s*\(([^()]*)\)\s*\{")
_CPP_COMMENT_STRING = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)


def _cpp_schema(type_name):
    name = re.sub(r"\s+", "", type_name.replace("const", "").replace("&", ""))
    scalars = {"double": "number", "float": "number", "int": "integer", "longlong": "integer", "bool": "boolean", "std::string": "string", "nlohmann::json": "json", "json": "json"}
    if name in scalars:
        return {"type": scalars[name]}
    vector = re.fullmatch(r"std::vector<(.+)>", name)
    if vector:
        return {"type": "array", "items": _cpp_schema(vector[1])}
    raise ValueError("Unsupported C++ type; use scalar/std::vector types or explicit JSON ABI metadata")


def _cpp(filename, code, metadata):
    cleaned = _CPP_COMMENT_STRING.sub(lambda match: "\n" * match.group().count("\n") + " " * (len(match.group()) - match.group().count("\n")), code)
    found = list(_CPP_FUNCTION.finditer(cleaned))
    definitions, errors = [], []
    duplicated = {match[2] for match in found if sum(other[2] == match[2] for other in found) > 1}
    for match in found:
        function = match[2]
        if function == "main":
            errors.append({"filename": filename, "function": function, "message": "Provide functions without main(); the isolated runner supplies main"})
            continue
        # Automatic inference is conservative: ordinary free functions only.
        if cleaned[:match.start()].count("{") != cleaned[:match.start()].count("}") or function in metadata:
            continue
        try:
            if function in duplicated:
                raise ValueError("Overloaded functions need a single explicit JSON ABI entry")
            params, declarations = [], []
            original_arguments = code[match.start(3):match.end(3)]
            for argument in ([] if original_arguments.strip() in {"", "void"} else original_arguments.split(",")):
                parsed = re.fullmatch(r"\s*((?:const\s+)?" + _CPP_TYPE + r"\s*&?)\s+([A-Za-z_]\w*)\s*(?:=\s*(.+))?\s*", argument)
                if parsed is None:
                    raise ValueError("C++ arguments need supported named scalar/vector types; complex signatures use JSON ABI metadata")
                type_name, name, default_text = parsed.groups()
                default = ... if default_text is None else json.loads(default_text)
                params.append(_parameter(name, _cpp_schema(type_name), default))
                declarations.append(re.sub(r"\bconst\s+|&", "", type_name).strip())
            output = _cpp_schema(match[1])
            definition = _definition(filename, code, function, params, [{"name": "result", "type": output["type"], "schema": output}], "single", {"kind": "cpp_typed", "argument_types": declarations})
            definitions.append(definition)
        except (ValueError, TypeError) as error:
            errors.append({"filename": filename, "function": function, "message": str(error)[:500]})
    for function, meta in metadata.items():
        try:
            if set(meta) - {"function", "name", "category", "description", "parameters", "outputs", "abi"} or meta.get("abi") != "json":
                raise ValueError("Complex C++ metadata requires abi:'json', parameters and outputs")
            if not any(match[2] == function.split("::")[-1] for match in found):
                raise ValueError("The declared C++ JSON function was not found")
            parameters, outputs = [], []
            for entry in meta.get("parameters", []):
                if not isinstance(entry, dict) or set(entry) - {"name", "type", "items", "values", "nullable", "default"}:
                    raise ValueError("Invalid JSON ABI parameter declaration")
                parameters.append(_parameter(entry.get("name"), _schema({k:v for k,v in entry.items() if k not in {"name", "default"}}), entry.get("default", ...)))
            for entry in meta.get("outputs", []):
                if not isinstance(entry, dict) or "name" not in entry:
                    raise ValueError("JSON ABI outputs require names and types")
                schema = _schema({key:value for key,value in entry.items() if key != "name"})
                outputs.append({"name": _identifier(entry["name"]), "type": schema["type"], "schema": schema})
            definitions.append(_definition(filename, code, function, parameters, outputs, "object", {"kind": "cpp_json"}, meta))
        except (ValueError, TypeError) as error:
            errors.append({"filename": filename, "function": function, "message": str(error)[:500]})
    return definitions, errors


def discover(filename, code):
    """Read source syntax only. Never import, compile, evaluate or execute it."""
    filename, code = _filename(filename), _code(code)
    try:
        metadata = _metadata(code.lstrip("\ufeff"))
        nodes, errors = _python(filename, code, metadata) if filename.lower().endswith(".py") else _cpp(filename, code, metadata)
    except (ValueError, TypeError, SyntaxError, RecursionError) as error:
        return [], [{"filename": filename, "message": "Unsupported source: " + str(error)[:400]}]
    if not nodes and not errors:
        errors.append({"filename": filename, "message": "No supported top-level function found; Python needs ordinary functions, C++ needs supported named types or a JSON ABI contract"})
    return nodes, errors


def validate_definition(definition):
    if not isinstance(definition, dict) or definition.get("schema") != SCHEMA:
        raise ValueError("Select a pinned custom function definition")
    nodes, _ = discover(definition.get("filename"), definition.get("code"))
    match = next((node for node in nodes if node["id"] == definition.get("id")), None)
    if match is None or set(match) != set(definition):
        raise ValueError("Custom source/signature/definition hash or metadata changed")
    try:
        equal = canonical(match) == canonical(definition)
    except (ValueError, TypeError, RecursionError, OverflowError):
        equal = False
    if not equal:
        raise ValueError("Custom source/signature/definition hash or metadata changed")
    return deepcopy(match)


def _entry(definition):
    def port(item, direction):
        return {"port": direction + "." + item["name"], "name": item["name"], "label": item["name"],
                "type": "dataset_id" if item["type"] == "dataset" else "json", "value_type": item["schema"],
                **{key:item[key] for key in ("required", "default") if key in item}}
    template = {"definition": definition, "inputs": {item["name"]: deepcopy(item.get("default")) for item in definition["parameters"]},
                "dataset_ids": [], "asset_selections": [], "timeout_seconds": 30}
    return {**{key:definition[key] for key in ("id", "name", "category", "description", "language", "filename", "function", "source_sha256", "signature_sha256", "definition_sha256")},
            "definition": definition, "template": template,
            "inputs": [port(item, "inputs") for item in definition["parameters"]],
            "outputs": [port(item, "outputs") for item in definition["outputs"]]}


def catalog(service):
    directory = _directory(service.store)
    nodes, errors = [], []
    if not directory.exists():
        return {"nodes": nodes, "errors": errors, "directory": str(directory), "exists": False}
    paths = sorted((path for path in directory.iterdir() if path.suffix.lower() in {".py", ".cpp"}), key=lambda path:path.name.casefold())
    total, seen = 0, set()
    if len(paths) > MAX_FILES:
        return {"nodes": [], "errors": [{"message": "Custom folder exceeds 64 source files; narrow the folder"}], "directory": str(directory), "exists": True}
    for path in paths:
        try:
            _filename(path.name)
            if path.name.casefold() in seen or _is_link(path) or not path.is_file() or path.stat().st_size > MAX_CODE_BYTES:
                raise ValueError("Source must be a distinct real UTF-8 file up to 256 KiB, not a link")
            seen.add(path.name.casefold())
            with path.open("rb") as stream:
                before = path.lstat(); payload = stream.read(MAX_CODE_BYTES + 1)
                if _is_link(path) or (before.st_dev, before.st_ino) != (os.fstat(stream.fileno()).st_dev, os.fstat(stream.fileno()).st_ino):
                    raise ValueError("Custom source changed during its read")
            total += len(payload)
            if total > MAX_TOTAL_BYTES or len(payload) > MAX_CODE_BYTES:
                raise ValueError("Custom source folder exceeds the bounded code budget")
            found, issues = discover(path.name, payload.decode("utf-8"))
            nodes.extend(_entry(node) for node in found)
            errors.extend(issues)
            if len(nodes) > MAX_NODES:
                raise ValueError("Custom folder exceeds 128 discovered functions")
        except (OSError, UnicodeError, ValueError) as error:
            errors.append({"filename": path.name, "message": str(error)[:500]})
    return {"nodes": nodes[:MAX_NODES], "errors": errors, "directory": str(directory), "exists": True}


def import_source(service, body):
    with _IMPORT_LOCK:
        return _import_source(service, body)


def _import_source(service, body):
    if not isinstance(body, dict) or set(body) - {"filename", "code", "replace"} or type(body.get("replace", False)) is not bool:
        raise ValueError("Import accepts filename, code and optional explicit replace boolean")
    filename, code = _filename(body.get("filename")), _code(body.get("code"))
    found, errors = discover(filename, code)
    if not found or errors:
        return {**catalog(service), "imported": [], "filename": filename, "import_errors": errors}
    current = catalog(service)
    other_nodes = sum(node["filename"].casefold() != filename.casefold() for node in current["nodes"])
    if len(found) + other_nodes > MAX_NODES:
        raise ValueError("Import would exceed 128 discovered functions; narrow the source selection")
    directory = _directory(service.store)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    candidates = [path for path in directory.iterdir() if path.suffix.lower() in {".py", ".cpp"}]
    if any(_is_link(path) or not path.is_file() for path in candidates):
        raise ValueError("Custom source folder must not contain source links or directories")
    if len(candidates) + (not target.exists()) > MAX_FILES or sum(path.stat().st_size for path in candidates if path != target) + len(code.encode()) > MAX_TOTAL_BYTES:
        raise ValueError("Import would exceed 64 source files or the 8 MiB folder code budget")
    for path in directory.iterdir():
        if path.name.casefold() == filename.casefold() and path.name != filename:
            raise ValueError("Filename collides on a case-insensitive filesystem")
    payload = code.encode("utf-8")
    if target.exists() or target.is_symlink():
        if _is_link(target) or not target.is_file():
            raise ValueError("Custom source target must not be a link")
        if target.stat().st_size <= MAX_CODE_BYTES and target.read_bytes() == payload:
            return {**catalog(service), "imported": [node["id"] for node in found], "filename": filename}
        if not body.get("replace", False):
            raise ValueError("Source already exists; explicitly choose replace to change it")
        # Replacement is an explicit author edit. Existing graphs retain old code.
        import tempfile
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".import-", delete=False) as stream:
            temporary = Path(stream.name); stream.write(payload)
        try:
            if _is_link(directory) or _is_link(target):
                raise ValueError("Custom import target changed to a link")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        with target.open("xb") as stream:
            stream.write(payload)
    return {**catalog(service), "imported": [node["id"] for node in found], "filename": filename}


def _reference(value):
    return isinstance(value, dict) and set(value) == {"$ref"} and isinstance(value["$ref"], str) and 1 <= len(value["$ref"]) <= 512


def _cpp_bound(value, type_name):
    """JSON conversion must not silently narrow integers or float magnitudes."""
    name = re.sub(r"\s+", "", type_name)
    vector = re.fullmatch(r"std::vector<(.+)>", name)
    if vector:
        for item in value:
            _cpp_bound(item, vector[1])
    elif name in {"int", "longlong"}:
        bits = 32 if name == "int" else 64
        if not -(2**(bits-1)) <= value < 2**(bits-1):
            raise ValueError("C++ " + type_name + " argument exceeds its signed " + str(bits) + "-bit range")
    elif name == "float" and value != 0 and not 1.401298464324817e-45 <= abs(value) <= 3.4028234663852886e38:
        raise ValueError("C++ float argument exceeds its finite nonzero float32 range")


def validate_request(body, *, allow_refs=False, allow_incomplete=False):
    if not isinstance(body, dict) or set(body) - {"definition", "inputs", "dataset_ids", "asset_selections", "timeout_seconds", "name"}:
        raise ValueError("Custom run accepts a pinned definition, inputs and explicitly selected datasets/assets")
    definition = validate_definition(body.get("definition"))
    supplied = body.get("inputs", {})
    if not isinstance(supplied, dict) or set(supplied) - {item["name"] for item in definition["parameters"]}:
        raise ValueError("Custom inputs contain unknown arguments")
    inputs = {}
    for parameter in definition["parameters"]:
        name = parameter["name"]
        if name not in supplied:
            if parameter["required"]:
                if allow_incomplete:
                    continue
                raise ValueError("Custom argument is required: " + name)
            value = deepcopy(parameter["default"])
        else:
            value = supplied[name]
        if allow_refs and _reference(value):
            pass
        elif allow_incomplete and value is None and parameter["required"]:
            continue
        else:
            _validate_value(value, parameter["schema"], "Argument " + name)
            if definition["language"] == "cpp" and definition["abi"]["kind"] == "cpp_typed":
                _cpp_bound(value, definition["abi"]["argument_types"][definition["parameters"].index(parameter)])
        inputs[name] = value
    selected = body.get("dataset_ids", [])
    if (not isinstance(selected, list) or len(selected) > 32 or len(set(map(str, selected))) != len(selected)
            or any(not (isinstance(item, str) and _DATASET_ID.fullmatch(item) or allow_refs and _reference(item)) for item in selected)):
        raise ValueError("Select at most 32 distinct saved datasets")
    selected = list(selected)
    for parameter in definition["parameters"]:
        value = inputs.get(parameter["name"])
        if parameter["type"] == "dataset" and isinstance(value, str) and value not in selected:
            selected.append(value)
    if len(selected) > 32:
        raise ValueError("Custom dataset selections exceed 32")
    assets = body.get("asset_selections", [])
    if not isinstance(assets, list) or len(assets) > 32:
        raise ValueError("Custom asset selections exceed 32")
    for asset in assets:
        if (not isinstance(asset, dict) or set(asset) - {"dataset_id", "name"}
                or not (asset.get("dataset_id") in selected or allow_refs and _reference(asset.get("dataset_id")))):
            raise ValueError("Custom assets must belong to explicitly selected datasets")
        if "name" in asset and (not isinstance(asset["name"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", asset["name"])
                or asset["name"].endswith(".") or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", asset["name"], re.I)):
            raise ValueError("Custom asset names must be simple portable filenames")
    timeout = body.get("timeout_seconds", 30)
    if type(timeout) is not int or not 1 <= timeout <= 300:
        raise ValueError("Custom timeout must be an integer from 1 to 300")
    name = body.get("name", definition["name"])
    if not isinstance(name, str) or not name.strip() or len(name) > 300:
        raise ValueError("Custom run name must be bounded text")
    if len(canonical(inputs)) > 512 * 1024:
        raise ValueError("Custom argument JSON exceeds 512 KiB; select a retained dataset instead")
    return {"definition": definition, "inputs": inputs, "dataset_ids": selected, "asset_selections": deepcopy(assets), "timeout_seconds": timeout, "name": name}


_PY_RUNNER = '''import base64, json, math, typing
from pathlib import Path
_payload=json.loads(Path('/data/input.json').read_text())
_definition=_payload['custom_node_definition']
_manifest=json.loads(Path('/data/manifest.json').read_text())
_datasets={item['id']:{'id':item['id'],'records':json.loads(Path(item['records_path']).read_text()),'raw':json.loads(Path(item['raw_path']).read_text()),'records_hash':item['records_hash'],'raw_hash':item['raw_hash']} for item in _manifest['datasets']}
_arguments=_payload['arguments']
for _parameter in _definition['parameters']:
    if _parameter['type']=='dataset' and _arguments[_parameter['name']] is not None:_arguments[_parameter['name']]=_datasets[_arguments[_parameter['name']]]
_namespace={'__name__':'quantlab_custom_function','Dataset':dict,'JSON':typing.Any,'Any':typing.Any,'QUANTLAB_DATASETS':_datasets,'QUANTLAB_CONTEXT':_manifest}
exec(compile(base64.b64decode(SOURCE),_definition['filename'],'exec'),_namespace)
_value=_namespace[_definition['function']](**_arguments)
if _definition['return_style']=='tuple':
    if not isinstance(_value,(list,tuple)) or len(_value)!=len(_definition['outputs']):raise ValueError('Return tuple length differs from declared outputs')
    _outputs={item['name']:value for item,value in zip(_definition['outputs'],_value)}
else:_outputs={_definition['outputs'][0]['name']:_value}
def _finite(value,depth=0):
    if depth>32:raise ValueError('Return nesting exceeds32')
    if isinstance(value,dict):
        if any(not isinstance(key,str) for key in value):raise ValueError('Return object keys must be strings')
        for item in value.values():_finite(item,depth+1)
    elif isinstance(value,(list,tuple)):
        for item in value:_finite(item,depth+1)
    elif value is not None and type(value) not in (bool,int,float,str):raise ValueError('Return must contain JSON data')
    elif type(value) is float and not math.isfinite(value):raise ValueError('Return must be finite')
_finite(_outputs)
_outputs=json.loads(json.dumps(_outputs,allow_nan=False))
_result={'schema':'quantlab2.custom-result.v1','definition_sha256':_definition['definition_sha256'],'outputs':_outputs}
def _write(name,value):Path('/outputs/'+name).write_text(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\\n')
_write('custom-result.json',_result)
for _name,_value in _outputs.items():
    _records=_value if isinstance(_value,list) and all(isinstance(row,dict) for row in _value) else [_value] if isinstance(_value,dict) else [{'value':_value}]
    _write('node-output-'+_name+'.json',{'records':_records})
'''


def _wrapper(definition):
    if definition["language"] == "python":
        return "SOURCE=" + repr(base64.b64encode(definition["code"].encode()).decode()) + "\n" + _PY_RUNNER
    arguments = []
    if definition["abi"]["kind"] == "cpp_typed":
        arguments = ["arguments.at(" + json.dumps(parameter["name"]) + ").get<" + type_name + ">()" for parameter, type_name in zip(definition["parameters"], definition["abi"]["argument_types"])]
    call = definition["function"] + "(" + (", ".join(arguments) if arguments else "arguments" if definition["abi"]["kind"] == "cpp_json" else "") + ")"
    if definition["return_style"] == "object":
        outputs = "json outputs=value;"
    else:
        outputs = "json outputs=json::object();outputs[" + json.dumps(definition["outputs"][0]["name"]) + "]=value;"
    return ("#include <nlohmann/json.hpp>\n#include <algorithm>\n#include <cmath>\n#include <fstream>\n#include <string>\n#include <vector>\n#include <iostream>\nusing json=nlohmann::json;\n" + definition["code"].lstrip("\ufeff") + "\nint main(){try{\n"
            "json payload;std::ifstream(\"/data/input.json\")>>payload;json manifest;std::ifstream(\"/data/manifest.json\")>>manifest;json arguments=payload.at(\"arguments\");auto definition=payload.at(\"custom_node_definition\");\n"
            "for(const auto& p:definition.at(\"parameters\")){if(p.at(\"type\")==\"dataset\"&&!arguments.at(p.at(\"name\").get<std::string>()).is_null()){bool found=false;for(const auto& d:manifest.at(\"datasets\")){if(d.at(\"id\")==arguments.at(p.at(\"name\").get<std::string>())){json r,w;std::ifstream(d.at(\"records_path\").get<std::string>())>>r;std::ifstream(d.at(\"raw_path\").get<std::string>())>>w;arguments[p.at(\"name\").get<std::string>()]=json{{\"id\",d.at(\"id\")},{\"records\",r},{\"raw\",w},{\"records_hash\",d.at(\"records_hash\")},{\"raw_hash\",d.at(\"raw_hash\")}};found=true;break;}}if(!found)throw std::runtime_error(\"Dataset selection missing\");}}\n"
            "auto value=" + call + ";" + outputs + "\n"
            "auto finite=[](auto&& self,const json& v)->void{if(v.is_number_float()&&!std::isfinite(v.get<double>()))throw std::runtime_error(\"Nonfinite custom output\");if(v.is_structured())for(const auto& item:v)self(self,item);};finite(finite,outputs);\n"
            "json result={{\"schema\",\"quantlab2.custom-result.v1\"},{\"definition_sha256\",definition.at(\"definition_sha256\")},{\"outputs\",outputs}};std::ofstream(\"/outputs/custom-result.json\")<<result.dump()<<'\\n';\n"
            "for(auto it=outputs.begin();it!=outputs.end();++it){json records=json::array();if(it.value().is_array()&&std::all_of(it.value().begin(),it.value().end(),[](const json& r){return r.is_object();}))records=it.value();else if(it.value().is_object())records.push_back(it.value());else records.push_back(json{{\"value\",it.value()}});std::ofstream(\"/outputs/node-output-\"+it.key()+\".json\")<<json{{\"records\",records}}.dump()<<'\\n';}\nreturn 0;}catch(const std::exception& e){std::cerr<<e.what();return 1;}}\n")


def execute(service, body):
    request = validate_request(body)
    definition = request["definition"]
    script = service.run_research_script({"name": request["name"], "language": definition["language"], "code": _wrapper(definition),
        "inputs": {"custom_node_definition": definition, "arguments": request["inputs"]},
        "dataset_ids": request["dataset_ids"], "asset_selections": request["asset_selections"], "timeout_seconds": request["timeout_seconds"]})
    if script["status"] != "succeeded":
        raise RuntimeError("Custom function failed in the isolated research runtime; retained script " + script["id"])
    return get_result(service.store, script["id"], definition)


def compile_node(service, body):
    """Compile a validated Python custom-node definition to a cached native C++20 binary."""
    from . import python_to_cpp
    definition = validate_definition(body.get("definition") if isinstance(body, dict) and "definition" in body else body)
    if definition["language"] != "python":
        return {"compiled": False, "execution_tier": "native_cpp", "message": "Source is already native C++"}
    return python_to_cpp.compile_python_node(definition, home=service.store.home)


def execute_compiled(service, body):
    """Execute a Python custom node via the native C++20 transpiler + MSVC compiler (with fallback)."""
    from . import python_to_cpp
    request = validate_request(body)
    definition = request["definition"]
    if definition["language"] != "python":
        return execute(service, body)
    res = python_to_cpp.execute_python_node(
        definition,
        request["inputs"],
        home=service.store.home,
        timeout_seconds=request["timeout_seconds"],
    )
    outputs = res["outputs"]
    for item in definition["outputs"]:
        _validate_value(outputs[item["name"]], item["schema"], "Output " + item["name"])
    return {
        "kind": "custom_node",
        "status": "succeeded",
        "definition_sha256": definition["definition_sha256"],
        "source_sha256": definition["source_sha256"],
        "signature_sha256": definition["signature_sha256"],
        "outputs": outputs,
        "result": outputs,
        "outputs_hash": digest(outputs),
        "execution_tier": res["execution_tier"],
        "cached": res["cached"],
        "compile_ms": res["compile_ms"],
        "exec_ms": res["exec_ms"],
    }


def get_result(store, script_id, definition=None):
    from . import research_scripts
    script = research_scripts.get(store, script_id)
    if script["status"] != "succeeded" or not isinstance(script.get("inputs"), dict):
        raise ValueError("Select a successful retained custom function run")
    pinned = validate_definition(script["inputs"].get("custom_node_definition"))
    request = validate_request({"definition": pinned, "inputs": script["inputs"].get("arguments"),
        "dataset_ids": script["dataset_ids"], "asset_selections": script["asset_selections"], "timeout_seconds": script["timeout_seconds"], "name": script["name"]})
    if request["dataset_ids"] != script["dataset_ids"]:
        raise RuntimeError("Custom dataset selection binding integrity failure")
    if definition is not None and canonical(validate_definition(definition)) != canonical(pinned):
        raise RuntimeError("Retained custom function differs from the expected pinned definition")
    if script["code"] != _wrapper(pinned) or script["language"] != pinned["language"]:
        raise RuntimeError("Retained custom wrapper/source binding integrity failure")
    main = next((item for item in script["artifacts"] if item["name"] == "custom-result.json"), None)
    if main is None or main["bytes"] > MAX_VALUE_BYTES:
        raise ValueError("Custom result is missing or exceeds 4 MiB")
    _, payload = research_scripts.artifact(store, script_id, main["id"])
    result = json.loads(payload)
    if set(result) != {"schema", "definition_sha256", "outputs"} or result["schema"] != RESULT_SCHEMA or result["definition_sha256"] != pinned["definition_sha256"]:
        raise RuntimeError("Retained custom result/definition binding integrity failure")
    outputs = result["outputs"]
    if not isinstance(outputs, dict) or set(outputs) != {item["name"] for item in pinned["outputs"]}:
        raise ValueError("Custom return names differ from their declared outputs")
    output_artifacts = {}
    for item in pinned["outputs"]:
        value = outputs[item["name"]]
        _validate_value(value, item["schema"], "Output " + item["name"])
        artifact = next((a for a in script["artifacts"] if a["name"] == "node-output-" + item["name"] + ".json"), None)
        if artifact is None:
            raise RuntimeError("Retained named output artifact is missing")
        _, encoded = research_scripts.artifact(store, script_id, artifact["id"])
        rows = value if isinstance(value, list) and all(isinstance(row, dict) for row in value) else [value] if isinstance(value, dict) else [{"value": value}]
        if canonical(json.loads(encoded)) != canonical({"records": rows}):
            raise RuntimeError("Named custom output artifact differs from its result")
        output_artifacts[item["name"]] = artifact
    return {"kind": "custom_node", "status": "succeeded", "id": script_id, "script_id": script_id,
            "receipt_hash": script["receipt_hash"], "definition_sha256": pinned["definition_sha256"],
            "source_sha256": pinned["source_sha256"], "signature_sha256": pinned["signature_sha256"],
            "outputs": outputs, "result": outputs, "outputs_hash": digest(outputs),
            "artifact_id": output_artifacts[pinned["outputs"][0]["name"]]["id"],
            "result_artifact_id": main["id"], "output_artifacts": output_artifacts}
