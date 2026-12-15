"""Automatic User Python -> C++20 Transpiler, MSVC Native Compiler & Cython Tier.

Tier 1 (Default, zero extra Python deps):
  Static Python AST -> C++20 transpiler compiled with MSVC `cl.exe /std:c++20 /O2 /openmp /arch:AVX2`
  using QuantLab2's zero-dependency `core/json.hpp`, cached in `<UserData>/cache/compiled_nodes/`.

Tier 2 (Optional):
  If a user script uses dynamic Python features unsupported by the static AST transpiler
  and Cython is installed, compiles via `cython --cplus` into a cached native extension.

Tier 3 (Transparent Fallback):
  Executes in bounded Python and records `execution_tier = "python_interpreted"`.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from .resources import bundle_root
from . import compute_config, user_paths

ROOT = bundle_root()
CORE_INCLUDE_DIR = ROOT / "core"

_MSVC_LOCK = threading.Lock()
_MSVC_ENV_CACHE: dict[str, str] | None = None
_MSVC_CHECKED = False


class TranspileUnsupported(ValueError):
    """Raised when Python source uses constructs outside the static C++20 subset."""


def cython_available() -> bool:
    return importlib.util.find_spec("Cython") is not None or shutil.which("cython") is not None


def find_msvc_env() -> dict[str, str] | None:
    """Locate MSVC x64 compiler environment via vswhere + vcvars64.bat (cached once)."""
    global _MSVC_ENV_CACHE, _MSVC_CHECKED
    if os.name != "nt":
        return None
    with _MSVC_LOCK:
        if _MSVC_CHECKED:
            return dict(_MSVC_ENV_CACHE) if _MSVC_ENV_CACHE is not None else None
        _MSVC_CHECKED = True
        if shutil.which("cl.exe"):
            _MSVC_ENV_CACHE = dict(os.environ)
            return dict(_MSVC_ENV_CACHE)
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if not vswhere.is_file():
            return None
        try:
            proc = subprocess.run(
                [str(vswhere), "-latest", "-products", "*",
                 "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                 "-property", "installationPath"],
                capture_output=True, text=True, timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            install_dir = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
            if not install_dir:
                return None
            dev_cmd = Path(install_dir) / "Common7" / "Tools" / "VsDevCmd.bat"
            vcvars = Path(install_dir) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
            if dev_cmd.is_file():
                cmd_str = f'cmd.exe /d /s /c "call "{dev_cmd}" -no_logo -arch=x64 > nul && set"'
            elif vcvars.is_file():
                cmd_str = f'cmd.exe /d /s /c "call "{vcvars}" > nul && set"'
            else:
                return None
            env_proc = subprocess.run(
                cmd_str,
                capture_output=True, text=True, timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if env_proc.returncode != 0:
                return None
            parsed: dict[str, str] = {}
            for line in env_proc.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    if k:
                        parsed[k] = v
            if parsed:
                _MSVC_ENV_CACHE = parsed
                return dict(parsed)
        except Exception:
            return None
        return None


def compiler_status() -> dict:
    msvc = find_msvc_env() is not None
    return {
        "msvc_cpp20_available": msvc,
        "cython_available": cython_available(),
        "default_tier": "python_transpiled_cpp20" if msvc else ("python_cython_cpp" if cython_available() else "python_interpreted"),
    }


def _schema_to_cpp_type(schema: dict) -> str:
    if schema.get("nullable"):
        raise TranspileUnsupported("Nullable scalar/collection arguments use fallback tier")
    kind = schema.get("type")
    if kind == "number":
        return "double"
    if kind == "integer":
        return "int64_t"
    if kind == "boolean":
        return "bool"
    if kind == "string":
        return "std::string"
    if kind == "array":
        if "prefixItems" in schema:
            inner = ", ".join(_schema_to_cpp_type(item) for item in schema["prefixItems"])
            return f"std::tuple<{inner}>"
        item_schema = schema.get("items")
        if not isinstance(item_schema, dict) or item_schema.get("type") not in {"number", "integer", "boolean", "string"}:
            raise TranspileUnsupported("Only typed numeric/boolean/string arrays are statically transpiled")
        return f"std::vector<{_schema_to_cpp_type(item_schema)}>"
    raise TranspileUnsupported(f"Type '{kind}' is outside the static C++20 transpiler subset")


def _cpp_string_literal(text: str) -> str:
    escaped = (text.replace("\\", "\\\\").replace('"', '\\"')
               .replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t"))
    return f'std::string("{escaped}")'


_MATH_FUNCS = {
    "sqrt": "std::sqrt", "exp": "std::exp", "log": "std::log", "log10": "std::log10",
    "log1p": "std::log1p", "expm1": "std::expm1", "sin": "std::sin", "cos": "std::cos",
    "tan": "std::tan", "asin": "std::asin", "acos": "std::acos", "atan": "std::atan",
    "atan2": "std::atan2", "sinh": "std::sinh", "cosh": "std::cosh", "tanh": "std::tanh",
    "erf": "std::erf", "erfc": "std::erfc", "pow": "std::pow", "floor": "std::floor",
    "ceil": "std::ceil", "fabs": "std::fabs", "isfinite": "std::isfinite", "isnan": "std::isnan",
    "hypot": "std::hypot", "fmod": "std::fmod",
}
_MATH_CONSTS = {
    "pi": "3.14159265358979323846",
    "e": "2.71828182845904523536",
    "tau": "6.28318530717958647692",
    "inf": "std::numeric_limits<double>::infinity()",
}


class _CppEmitter:
    def __init__(self, math_aliases: set[str], imported_math_names: set[str], helper_names: set[str]):
        self.math_aliases = math_aliases
        self.imported_math_names = imported_math_names
        self.helper_names = helper_names
        self.declared: list[set[str]] = []
        self.temp_counter = 0

    def _fresh(self, prefix: str = "_ql_tmp") -> str:
        self.temp_counter += 1
        return f"{prefix}_{self.temp_counter}"

    def _is_declared(self, name: str) -> bool:
        return any(name in scope for scope in self.declared)

    def _declare(self, name: str):
        self.declared[-1].add(name)

    def _indent(self, level: int) -> str:
        return "    " * level

    def emit_function(self, func: ast.FunctionDef, param_types: dict[str, str], return_cpp: str) -> str:
        self.declared = [set(param_types.keys())]
        sig_params = []
        for arg in func.args.args + func.args.kwonlyargs:
            ctype = param_types[arg.arg]
            if ctype.startswith("std::vector<") or ctype == "std::string":
                sig_params.append(f"const {ctype}& {arg.arg}")
            else:
                sig_params.append(f"{ctype} {arg.arg}")
        lines = [f"{return_cpp} {func.name}({', '.join(sig_params)}) {{"]
        body = list(func.body)
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            body = body[1:]
        for stmt in body:
            lines.extend(self.emit_stmt(stmt, 1, return_cpp))
        lines.append("}")
        return "\n".join(lines)

    def emit_stmt(self, stmt: ast.stmt, indent: int, return_cpp: str) -> list[str]:
        pad = self._indent(indent)
        if isinstance(stmt, ast.Pass):
            return [f"{pad}// pass"]
        if isinstance(stmt, ast.Break):
            return [f"{pad}break;"]
        if isinstance(stmt, ast.Continue):
            return [f"{pad}continue;"]
        if isinstance(stmt, ast.Return):
            if stmt.value is None:
                return [f"{pad}return;"]
            if return_cpp.startswith("std::tuple<") and isinstance(stmt.value, ast.Tuple):
                elts = ", ".join(self.emit_expr(e) for e in stmt.value.elts)
                return [f"{pad}return {return_cpp}({elts});"]
            expr_code = self.emit_expr(stmt.value)
            if return_cpp == "double":
                return [f"{pad}return static_cast<double>({expr_code});"]
            if return_cpp == "int64_t":
                return [f"{pad}return static_cast<int64_t>({expr_code});"]
            if return_cpp == "bool":
                return [f"{pad}return static_cast<bool>({expr_code});"]
            return [f"{pad}return {expr_code};"]
        if isinstance(stmt, ast.Assign):
            if len(stmt.targets) != 1:
                raise TranspileUnsupported("Chained assignment targets are not supported")
            target = stmt.targets[0]
            rhs = self.emit_expr(stmt.value)
            if isinstance(target, ast.Name):
                if not self._is_declared(target.id):
                    self._declare(target.id)
                    if isinstance(stmt.value, ast.List) and not stmt.value.elts:
                        return [f"{pad}std::vector<double> {target.id};"]
                    return [f"{pad}auto {target.id} = {rhs};"]
                return [f"{pad}{target.id} = {rhs};"]
            if isinstance(target, ast.Subscript):
                container = self.emit_expr(target.value)
                index = self.emit_expr(target.slice)
                return [f"{pad}ql_at_ref({container}, {index}) = {rhs};"]
            if isinstance(target, ast.Tuple) and isinstance(stmt.value, ast.Tuple) and len(target.elts) == len(stmt.value.elts):
                out = []
                tmps = []
                for val in stmt.value.elts:
                    t = self._fresh("_tup")
                    tmps.append(t)
                    out.append(f"{pad}auto {t} = {self.emit_expr(val)};")
                for tgt, t in zip(target.elts, tmps):
                    if not isinstance(tgt, ast.Name):
                        raise TranspileUnsupported("Only simple names supported in tuple unpacking")
                    if not self._is_declared(tgt.id):
                        self._declare(tgt.id)
                        out.append(f"{pad}auto {tgt.id} = {t};")
                    else:
                        out.append(f"{pad}{tgt.id} = {t};")
                return out
            raise TranspileUnsupported("Unsupported assignment target")
        if isinstance(stmt, ast.AnnAssign):
            if not isinstance(stmt.target, ast.Name) or stmt.value is None:
                raise TranspileUnsupported("Unsupported annotated assignment")
            ctype = self._ann_to_cpp(stmt.annotation)
            rhs = self.emit_expr(stmt.value)
            if not self._is_declared(stmt.target.id):
                self._declare(stmt.target.id)
                if isinstance(stmt.value, ast.List) and not stmt.value.elts:
                    return [f"{pad}{ctype} {stmt.target.id};"]
                return [f"{pad}{ctype} {stmt.target.id} = {rhs};"]
            return [f"{pad}{stmt.target.id} = {rhs};"]
        if isinstance(stmt, ast.AugAssign):
            if isinstance(stmt.target, ast.Name):
                lhs = stmt.target.id
            elif isinstance(stmt.target, ast.Subscript):
                lhs = f"ql_at_ref({self.emit_expr(stmt.target.value)}, {self.emit_expr(stmt.target.slice)})"
            else:
                raise TranspileUnsupported("Unsupported augmented assignment target")
            rhs = self.emit_expr(stmt.value)
            if isinstance(stmt.op, ast.Add):
                return [f"{pad}{lhs} += {rhs};"]
            if isinstance(stmt.op, ast.Sub):
                return [f"{pad}{lhs} -= {rhs};"]
            if isinstance(stmt.op, ast.Mult):
                return [f"{pad}{lhs} *= {rhs};"]
            if isinstance(stmt.op, ast.Div):
                return [f"{pad}{lhs} = static_cast<double>({lhs}) / static_cast<double>({rhs});"]
            raise TranspileUnsupported("Unsupported augmented assignment operator")
        if isinstance(stmt, ast.If):
            lines = [f"{pad}if ({self.emit_expr(stmt.test)}) {{"]
            self.declared.append(set())
            for s in stmt.body:
                lines.extend(self.emit_stmt(s, indent + 1, return_cpp))
            self.declared.pop()
            if stmt.orelse:
                lines.append(f"{pad}}} else {{")
                self.declared.append(set())
                for s in stmt.orelse:
                    lines.extend(self.emit_stmt(s, indent + 1, return_cpp))
                self.declared.pop()
            lines.append(f"{pad}}}")
            return lines
        if isinstance(stmt, ast.While):
            if stmt.orelse:
                raise TranspileUnsupported("while...else is not supported")
            lines = [f"{pad}while ({self.emit_expr(stmt.test)}) {{"]
            self.declared.append(set())
            for s in stmt.body:
                lines.extend(self.emit_stmt(s, indent + 1, return_cpp))
            self.declared.pop()
            lines.append(f"{pad}}}")
            return lines
        if isinstance(stmt, ast.For):
            if stmt.orelse:
                raise TranspileUnsupported("for...else is not supported")
            if not isinstance(stmt.target, ast.Name):
                raise TranspileUnsupported("Only simple loop variables are supported in for loops")
            var = stmt.target.id
            lines: list[str] = []
            if isinstance(stmt.iter, ast.Call) and isinstance(stmt.iter.func, ast.Name) and stmt.iter.func.id == "range":
                args = [self.emit_expr(a) for a in stmt.iter.args]
                if len(args) == 1:
                    start, stop, step = "int64_t{0}", f"static_cast<int64_t>({args[0]})", "int64_t{1}"
                elif len(args) == 2:
                    start, stop, step = f"static_cast<int64_t>({args[0]})", f"static_cast<int64_t>({args[1]})", "int64_t{1}"
                elif len(args) == 3:
                    start, stop, step = f"static_cast<int64_t>({args[0]})", f"static_cast<int64_t>({args[1]})", f"static_cast<int64_t>({args[2]})"
                else:
                    raise TranspileUnsupported("range() takes 1 to 3 arguments")
                s_var, e_var, st_var = self._fresh("_rstart"), self._fresh("_rstop"), self._fresh("_rstep")
                lines.append(f"{pad}const int64_t {s_var} = {start}, {e_var} = {stop}, {st_var} = {step};")
                lines.append(f"{pad}for (int64_t {var} = {s_var}; {st_var} > 0 ? ({var} < {e_var}) : ({var} > {e_var}); {var} += {st_var}) {{")
            else:
                lines.append(f"{pad}for (const auto& {var} : {self.emit_expr(stmt.iter)}) {{")
            self.declared.append({var})
            for s in stmt.body:
                lines.extend(self.emit_stmt(s, indent + 1, return_cpp))
            self.declared.pop()
            lines.append(f"{pad}}}")
            return lines
        if isinstance(stmt, ast.Expr):
            if isinstance(stmt.value, ast.Call) and isinstance(stmt.value.func, ast.Attribute) and stmt.value.func.attr == "append":
                obj = self.emit_expr(stmt.value.func.value)
                arg = self.emit_expr(stmt.value.args[0])
                return [f"{pad}{obj}.push_back({arg});"]
            return [f"{pad}(void)({self.emit_expr(stmt.value)});"]
        raise TranspileUnsupported(f"Statement {type(stmt).__name__} is not supported in static C++20 mode")

    def _ann_to_cpp(self, ann: ast.expr) -> str:
        if isinstance(ann, ast.Name):
            return {"float": "double", "int": "int64_t", "bool": "bool", "str": "std::string"}.get(ann.id, "double")
        if isinstance(ann, ast.Subscript) and isinstance(ann.value, ast.Name) and ann.value.id in {"list", "List"}:
            return f"std::vector<{self._ann_to_cpp(ann.slice)}>"
        raise TranspileUnsupported("Unsupported local type annotation")

    def emit_expr(self, expr: ast.expr) -> str:
        if isinstance(expr, ast.Constant):
            val = expr.value
            if isinstance(val, bool):
                return "true" if val else "false"
            if isinstance(val, int):
                return f"int64_t{{{val}}}"
            if isinstance(val, float):
                if not math.isfinite(val):
                    raise TranspileUnsupported("Non-finite float literal")
                return repr(val)
            if isinstance(val, str):
                return _cpp_string_literal(val)
            raise TranspileUnsupported(f"Unsupported constant {type(val).__name__}")
        if isinstance(expr, ast.Name):
            if expr.id in self.imported_math_names and expr.id in _MATH_CONSTS:
                return _MATH_CONSTS[expr.id]
            return expr.id
        if isinstance(expr, ast.Attribute):
            if isinstance(expr.value, ast.Name) and expr.value.id in self.math_aliases:
                if expr.attr in _MATH_CONSTS:
                    return _MATH_CONSTS[expr.attr]
            raise TranspileUnsupported(f"Attribute access '.{expr.attr}' is not supported")
        if isinstance(expr, ast.UnaryOp):
            operand = self.emit_expr(expr.operand)
            if isinstance(expr.op, ast.USub):
                return f"(-({operand}))"
            if isinstance(expr.op, ast.UAdd):
                return f"(+({operand}))"
            if isinstance(expr.op, ast.Not):
                return f"(!({operand}))"
            raise TranspileUnsupported(f"Unary operator {type(expr.op).__name__} not supported")
        if isinstance(expr, ast.BinOp):
            left, right = self.emit_expr(expr.left), self.emit_expr(expr.right)
            if isinstance(expr.op, ast.Add):
                return f"(({left}) + ({right}))"
            if isinstance(expr.op, ast.Sub):
                return f"(({left}) - ({right}))"
            if isinstance(expr.op, ast.Mult):
                return f"(({left}) * ({right}))"
            if isinstance(expr.op, ast.Div):
                return f"(static_cast<double>({left}) / static_cast<double>({right}))"
            if isinstance(expr.op, ast.FloorDiv):
                return f"static_cast<int64_t>(std::floor(static_cast<double>({left}) / static_cast<double>({right})))"
            if isinstance(expr.op, ast.Mod):
                return f"ql_mod({left}, {right})"
            if isinstance(expr.op, ast.Pow):
                return f"std::pow(static_cast<double>({left}), static_cast<double>({right}))"
            raise TranspileUnsupported(f"Binary operator {type(expr.op).__name__} not supported")
        if isinstance(expr, ast.BoolOp):
            op = " && " if isinstance(expr.op, ast.And) else " || "
            return "(" + op.join(f"({self.emit_expr(v)})" for v in expr.values) + ")"
        if isinstance(expr, ast.Compare):
            parts = []
            lhs = self.emit_expr(expr.left)
            op_map = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}
            for op, comp in zip(expr.ops, expr.comparators):
                sym = op_map.get(type(op))
                if sym is None:
                    raise TranspileUnsupported(f"Comparison {type(op).__name__} not supported")
                rhs = self.emit_expr(comp)
                parts.append(f"(({lhs}) {sym} ({rhs}))")
                lhs = rhs
            return "(" + " && ".join(parts) + ")"
        if isinstance(expr, ast.IfExp):
            return f"(({self.emit_expr(expr.test)}) ? ({self.emit_expr(expr.body)}) : ({self.emit_expr(expr.orelse)}))"
        if isinstance(expr, ast.Subscript):
            container = self.emit_expr(expr.value)
            if isinstance(expr.slice, ast.Slice):
                if expr.slice.step is not None:
                    raise TranspileUnsupported("Stepped slicing is not supported")
                lo = self.emit_expr(expr.slice.lower) if expr.slice.lower is not None else "int64_t{0}"
                hi = self.emit_expr(expr.slice.upper) if expr.slice.upper is not None else f"static_cast<int64_t>({container}.size())"
                return f"ql_slice({container}, {lo}, {hi})"
            return f"ql_at({container}, {self.emit_expr(expr.slice)})"
        if isinstance(expr, ast.List):
            if not expr.elts:
                return "std::vector<double>{}"
            elts = [self.emit_expr(e) for e in expr.elts]
            if all(isinstance(e, ast.Constant) and type(e.value) is int for e in expr.elts):
                return f"std::vector<int64_t>{{{', '.join(elts)}}}"
            if all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in expr.elts):
                return f"std::vector<std::string>{{{', '.join(elts)}}}"
            return f"std::vector<double>{{{', '.join(f'static_cast<double>({x})' for x in elts)}}}"
        if isinstance(expr, ast.ListComp):
            if len(expr.generators) != 1:
                raise TranspileUnsupported("Only single-generator list comprehensions are supported")
            gen = expr.generators[0]
            if not isinstance(gen.target, ast.Name):
                raise TranspileUnsupported("Only simple target names supported in list comprehensions")
            var = gen.target.id
            iter_code = self.emit_expr(gen.iter)
            cond_parts = [f"if (!({self.emit_expr(c)})) continue;" for c in gen.ifs]
            cond_str = " ".join(cond_parts)
            elem_code = self.emit_expr(expr.elt)
            return (f"([&]() {{ std::vector<double> _lc; "
                    f"for (const auto& {var} : {iter_code}) {{ {cond_str} _lc.push_back(static_cast<double>({elem_code})); }} "
                    f"return _lc; }})()")
        if isinstance(expr, ast.Call):
            return self._emit_call(expr)
        raise TranspileUnsupported(f"Expression {type(expr).__name__} is not supported in static C++20 mode")

    def _emit_call(self, call: ast.Call) -> str:
        if call.keywords:
            raise TranspileUnsupported("Keyword call arguments inside body are not supported")
        args = [self.emit_expr(a) for a in call.args]
        if isinstance(call.func, ast.Attribute):
            if isinstance(call.func.value, ast.Name) and call.func.value.id in self.math_aliases:
                fn = _MATH_FUNCS.get(call.func.attr)
                if fn is None:
                    raise TranspileUnsupported(f"math.{call.func.attr} is not supported")
                return f"{fn}({', '.join(f'static_cast<double>({a})' for a in args)})"
            raise TranspileUnsupported(f"Method call '.{call.func.attr}()' is not supported")
        if isinstance(call.func, ast.Name):
            name = call.func.id
            if name in self.imported_math_names and name in _MATH_FUNCS:
                return f"{_MATH_FUNCS[name]}({', '.join(f'static_cast<double>({a})' for a in args)})"
            if name == "len" and len(args) == 1:
                return f"static_cast<int64_t>(({args[0]}).size())"
            if name == "abs" and len(args) == 1:
                return f"std::abs({args[0]})"
            if name == "float" and len(args) == 1:
                return f"static_cast<double>({args[0]})"
            if name == "int" and len(args) == 1:
                return f"static_cast<int64_t>({args[0]})"
            if name == "bool" and len(args) == 1:
                return f"static_cast<bool>({args[0]})"
            if name == "round" and len(args) == 1:
                return f"std::round(static_cast<double>({args[0]}))"
            if name == "sum" and len(args) == 1:
                return f"ql_sum({args[0]})"
            if name == "min":
                return f"ql_min({args[0]})" if len(args) == 1 else f"ql_min_pair({args[0]}, {args[1]})"
            if name == "max":
                return f"ql_max({args[0]})" if len(args) == 1 else f"ql_max_pair({args[0]}, {args[1]})"
            if name == "range":
                if len(args) == 1:
                    return f"ql_range(int64_t{{0}}, static_cast<int64_t>({args[0]}), int64_t{{1}})"
                if len(args) == 2:
                    return f"ql_range(static_cast<int64_t>({args[0]}), static_cast<int64_t>({args[1]}), int64_t{{1}})"
                if len(args) == 3:
                    return f"ql_range(static_cast<int64_t>({args[0]}), static_cast<int64_t>({args[1]}), static_cast<int64_t>({args[2]}))"
            if name in self.helper_names:
                return f"{name}({', '.join(args)})"
        raise TranspileUnsupported("Unsupported function call in static C++20 mode")


def _extract_value_code(ctype: str, expr: str) -> str:
    if ctype == "double":
        return f"({expr}).as_number()"
    if ctype == "int64_t":
        return f"static_cast<int64_t>(std::llround(({expr}).as_number()))"
    if ctype == "bool":
        return f"({expr}).as_bool()"
    if ctype == "std::string":
        return f"({expr}).as_string()"
    if ctype == "std::vector<double>":
        return f"ql_from_json_vec_double({expr})"
    if ctype == "std::vector<int64_t>":
        return f"ql_from_json_vec_int({expr})"
    if ctype == "std::vector<bool>":
        return f"ql_from_json_vec_bool({expr})"
    if ctype == "std::vector<std::string>":
        return f"ql_from_json_vec_str({expr})"
    raise TranspileUnsupported(f"Cannot deserialize C++ type {ctype}")


def _to_json_code(ctype: str, expr: str) -> str:
    if ctype == "double":
        return f"ql_to_json_double({expr})"
    if ctype == "int64_t":
        return f"ql::Value(static_cast<double>({expr}))"
    if ctype == "bool":
        return f"ql::Value(static_cast<bool>({expr}))"
    if ctype == "std::string":
        return f"ql::Value({expr})"
    if ctype.startswith("std::vector<"):
        return f"ql_to_json_vec({expr})"
    raise TranspileUnsupported(f"Cannot serialize C++ type {ctype}")


def transpile_python_to_cpp(definition: dict) -> str:
    """Transpile a validated QuantLab2 Python custom-node definition to standalone C++20."""
    code = definition["code"].lstrip("\ufeff")
    entry_name = definition["function"]
    tree = ast.parse(code)

    math_aliases: set[str] = set()
    imported_math_names: set[str] = set()
    functions: dict[str, ast.FunctionDef] = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name != "math":
                    raise TranspileUnsupported(f"Import '{alias.name}' requires Cython or Python tier")
                math_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module != "math":
                raise TranspileUnsupported(f"Import from '{node.module}' requires Cython or Python tier")
            for alias in node.names:
                if alias.name == "*":
                    raise TranspileUnsupported("Wildcard imports are not supported")
                imported_math_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.FunctionDef):
            functions[node.name] = node
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        else:
            raise TranspileUnsupported(f"Top-level {type(node).__name__} requires Cython or Python tier")

    if entry_name not in functions:
        raise TranspileUnsupported(f"Function '{entry_name}' not found")

    param_types = {p["name"]: _schema_to_cpp_type(p["schema"]) for p in definition["parameters"]}
    if definition["return_style"] == "tuple":
        out_types = [_schema_to_cpp_type(o["schema"]) for o in definition["outputs"]]
        return_cpp = f"std::tuple<{', '.join(out_types)}>"
    else:
        out_types = [_schema_to_cpp_type(definition["outputs"][0]["schema"])]
        return_cpp = out_types[0]

    emitter = _CppEmitter(math_aliases, imported_math_names, set(functions.keys()))
    emitted_functions: list[str] = []

    # Emit helper functions first if present (assuming numeric types when unannotated).
    for fname, fnode in functions.items():
        if fname == entry_name:
            continue
        h_params = {}
        for arg in fnode.args.args:
            if arg.annotation is None:
                h_params[arg.arg] = "double"
            else:
                h_params[arg.arg] = emitter._ann_to_cpp(arg.annotation)
        h_ret = "double" if fnode.returns is None else emitter._ann_to_cpp(fnode.returns)
        emitted_functions.append(emitter.emit_function(fnode, h_params, h_ret))

    emitted_functions.append(emitter.emit_function(functions[entry_name], param_types, return_cpp))

    # Generate main() JSON bridge
    deser_lines = []
    call_args = []
    for p in definition["parameters"]:
        pname = p["name"]
        ctype = param_types[pname]
        deser_lines.append(f'        auto arg_{pname} = {_extract_value_code(ctype, f"args.at(\"{pname}\")")};')
        call_args.append(f"arg_{pname}")

    ser_lines = []
    if definition["return_style"] == "tuple":
        for idx, (o, otype) in enumerate(zip(definition["outputs"], out_types)):
            ser_lines.append(f'        outputs["{o["name"]}"] = {_to_json_code(otype, f"std::get<{idx}>(res)")};')
    else:
        oname = definition["outputs"][0]["name"]
        ser_lines.append(f'        outputs["{oname}"] = {_to_json_code(out_types[0], "res")};')

    cpp_source = f"""// Auto-generated by QuantLab2 Python->C++20 Compiler
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cctype>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <type_traits>
#include <vector>
#ifdef _OPENMP
#include <omp.h>
#endif

namespace ql {{
struct Value {{
    enum Kind {{ Null, Bool, Number, String, Array, Object }} kind = Null;
    bool b = false;
    double n = 0.0;
    std::string s;
    std::vector<Value> a;
    std::map<std::string, Value> o;
    Value() = default;
    Value(bool v) : kind(Bool), b(v) {{}}
    Value(double v) : kind(Number), n(v) {{}}
    Value(int v) : kind(Number), n(static_cast<double>(v)) {{}}
    Value(std::string v) : kind(String), s(std::move(v)) {{}}
    Value(const char* v) : kind(String), s(v) {{}}
    static Value array() {{ Value v; v.kind = Array; return v; }}
    static Value object() {{ Value v; v.kind = Object; return v; }}
    Value& operator[](const std::string& k) {{ return o[k]; }}
    const Value& at(const std::string& k) const {{
        auto it = o.find(k);
        if (it == o.end()) throw std::invalid_argument("Missing key: " + k);
        return it->second;
    }}
    double as_number() const {{
        if (kind != Number) throw std::invalid_argument("Expected number");
        return n;
    }}
    bool as_bool() const {{
        if (kind != Bool) throw std::invalid_argument("Expected boolean");
        return b;
    }}
    const std::string& as_string() const {{
        if (kind != String) throw std::invalid_argument("Expected string");
        return s;
    }}
}};

struct Parser {{
    const std::string& src;
    size_t i = 0;
    void ws() {{ while (i < src.size() && std::isspace(static_cast<unsigned char>(src[i]))) ++i; }}
    char peek() {{ ws(); return i < src.size() ? src[i] : '\\0'; }}
    Value parse() {{
        char c = peek();
        if (c == '{{') return obj();
        if (c == '[') return arr();
        if (c == '"') return Value(str());
        if (c == 't') {{ i += 4; return Value(true); }}
        if (c == 'f') {{ i += 5; return Value(false); }}
        if (c == 'n') {{ i += 4; return Value(); }}
        return num();
    }}
    std::string str() {{
        ++i;
        std::string out;
        while (i < src.size() && src[i] != '"') {{
            if (src[i] == '\\\\' && i + 1 < src.size()) {{
                char e = src[++i];
                if (e == 'n') out.push_back('\\n');
                else if (e == 'r') out.push_back('\\r');
                else if (e == 't') out.push_back('\\t');
                else out.push_back(e);
            }} else out.push_back(src[i]);
            ++i;
        }}
        if (i < src.size()) ++i;
        return out;
    }}
    Value num() {{
        size_t start = i;
        if (src[i] == '-') ++i;
        while (i < src.size() && (std::isdigit(static_cast<unsigned char>(src[i])) || src[i]=='.' || src[i]=='e' || src[i]=='E' || src[i]=='+' || src[i]=='-')) ++i;
        return Value(std::stod(src.substr(start, i - start)));
    }}
    Value arr() {{
        ++i;
        Value v = Value::array();
        if (peek() == ']') {{ ++i; return v; }}
        while (true) {{
            v.a.push_back(parse());
            char c = peek();
            if (c == ',') {{ ++i; continue; }}
            if (c == ']') {{ ++i; break; }}
            throw std::invalid_argument("Malformed JSON array");
        }}
        return v;
    }}
    Value obj() {{
        ++i;
        Value v = Value::object();
        if (peek() == '}}') {{ ++i; return v; }}
        while (true) {{
            if (peek() != '"') throw std::invalid_argument("Expected string key");
            std::string k = str();
            if (peek() != ':') throw std::invalid_argument("Expected ':'");
            ++i;
            v.o[std::move(k)] = parse();
            char c = peek();
            if (c == ',') {{ ++i; continue; }}
            if (c == '}}') {{ ++i; break; }}
            throw std::invalid_argument("Malformed JSON object");
        }}
        return v;
    }}
}};

inline Value parse_json(const std::string& s) {{ Parser p{{s}}; return p.parse(); }}

inline void dump_rec(const Value& v, std::ostringstream& os) {{
    if (v.kind == Value::Null) os << "null";
    else if (v.kind == Value::Bool) os << (v.b ? "true" : "false");
    else if (v.kind == Value::Number) os << std::setprecision(17) << v.n;
    else if (v.kind == Value::String) {{
        os << '"';
        for (char c : v.s) {{
            if (c == '"') os << "\\\\\\"";
            else if (c == '\\\\') os << "\\\\\\\\";
            else if (c == '\\n') os << "\\\\n";
            else if (c == '\\r') os << "\\\\r";
            else if (c == '\\t') os << "\\\\t";
            else os << c;
        }}
        os << '"';
    }} else if (v.kind == Value::Array) {{
        os << '[';
        for (size_t i = 0; i < v.a.size(); ++i) {{ if (i) os << ','; dump_rec(v.a[i], os); }}
        os << ']';
    }} else if (v.kind == Value::Object) {{
        os << '{{';
        bool first = true;
        for (const auto& kv : v.o) {{
            if (!first) os << ',';
            first = false;
            dump_rec(Value(kv.first), os);
            os << ':';
            dump_rec(kv.second, os);
        }}
        os << '}}';
    }}
}}

inline std::string dump_json(const Value& v) {{ std::ostringstream os; dump_rec(v, os); return os.str(); }}
}} // namespace ql

namespace {{

template <typename T>
inline const T& ql_at(const std::vector<T>& v, int64_t idx) {{
    if (idx < 0) idx += static_cast<int64_t>(v.size());
    if (idx < 0 || idx >= static_cast<int64_t>(v.size())) throw std::out_of_range("Index out of range");
    return v[static_cast<size_t>(idx)];
}}

template <typename T>
inline T& ql_at_ref(std::vector<T>& v, int64_t idx) {{
    if (idx < 0) idx += static_cast<int64_t>(v.size());
    if (idx < 0 || idx >= static_cast<int64_t>(v.size())) throw std::out_of_range("Index out of range");
    return v[static_cast<size_t>(idx)];
}}

template <typename T>
inline std::vector<T> ql_slice(const std::vector<T>& v, int64_t lo, int64_t hi) {{
    int64_t n = static_cast<int64_t>(v.size());
    if (lo < 0) lo += n;
    if (hi < 0) hi += n;
    lo = std::clamp<int64_t>(lo, 0, n);
    hi = std::clamp<int64_t>(hi, lo, n);
    return std::vector<T>(v.begin() + lo, v.begin() + hi);
}}

inline std::vector<int64_t> ql_range(int64_t start, int64_t stop, int64_t step) {{
    if (step == 0) throw std::invalid_argument("range() step cannot be zero");
    std::vector<int64_t> out;
    for (int64_t i = start; step > 0 ? (i < stop) : (i > stop); i += step) out.push_back(i);
    return out;
}}

template <typename A, typename B>
inline double ql_mod(A a, B b) {{
    double r = std::fmod(static_cast<double>(a), static_cast<double>(b));
    if (r != 0.0 && ((r < 0.0) != (static_cast<double>(b) < 0.0))) r += static_cast<double>(b);
    return r;
}}

template <typename T>
inline double ql_sum(const std::vector<T>& v) {{
    double s = 0.0;
    const int n = static_cast<int>(v.size());
#ifdef _OPENMP
#pragma omp parallel for reduction(+:s) if(n >= 16384)
#endif
    for (int i = 0; i < n; ++i) s += static_cast<double>(v[i]);
    return s;
}}

template <typename T>
inline T ql_min(const std::vector<T>& v) {{
    if (v.empty()) throw std::invalid_argument("min() arg is empty");
    return *std::min_element(v.begin(), v.end());
}}

template <typename T>
inline T ql_max(const std::vector<T>& v) {{
    if (v.empty()) throw std::invalid_argument("max() arg is empty");
    return *std::max_element(v.begin(), v.end());
}}

template <typename A, typename B>
inline double ql_min_pair(A a, B b) {{ return std::min(static_cast<double>(a), static_cast<double>(b)); }}
template <typename A, typename B>
inline double ql_max_pair(A a, B b) {{ return std::max(static_cast<double>(a), static_cast<double>(b)); }}

inline std::vector<double> ql_from_json_vec_double(const ql::Value& v) {{
    if (v.kind != ql::Value::Array) throw std::invalid_argument("Expected numeric array");
    std::vector<double> out; out.reserve(v.a.size());
    for (const auto& item : v.a) out.push_back(item.as_number());
    return out;
}}

inline std::vector<int64_t> ql_from_json_vec_int(const ql::Value& v) {{
    if (v.kind != ql::Value::Array) throw std::invalid_argument("Expected integer array");
    std::vector<int64_t> out; out.reserve(v.a.size());
    for (const auto& item : v.a) out.push_back(static_cast<int64_t>(std::llround(item.as_number())));
    return out;
}}

inline std::vector<bool> ql_from_json_vec_bool(const ql::Value& v) {{
    if (v.kind != ql::Value::Array) throw std::invalid_argument("Expected boolean array");
    std::vector<bool> out; out.reserve(v.a.size());
    for (const auto& item : v.a) out.push_back(item.as_bool());
    return out;
}}

inline std::vector<std::string> ql_from_json_vec_str(const ql::Value& v) {{
    if (v.kind != ql::Value::Array) throw std::invalid_argument("Expected string array");
    std::vector<std::string> out; out.reserve(v.a.size());
    for (const auto& item : v.a) out.push_back(item.as_string());
    return out;
}}

inline ql::Value ql_to_json_double(double x) {{
    if (!std::isfinite(x)) throw std::runtime_error("Non-finite numeric output");
    return ql::Value(x);
}}

template <typename T>
inline ql::Value ql_to_json_vec(const std::vector<T>& vec) {{
    ql::Value arr = ql::Value::array();
    arr.a.reserve(vec.size());
    for (const auto& x : vec) {{
        if constexpr (std::is_same_v<T, double>) arr.a.push_back(ql_to_json_double(x));
        else if constexpr (std::is_same_v<T, int64_t>) arr.a.push_back(ql::Value(static_cast<double>(x)));
        else if constexpr (std::is_same_v<T, bool>) arr.a.push_back(ql::Value(static_cast<bool>(x)));
        else arr.a.push_back(ql::Value(x));
    }}
    return arr;
}}

{chr(10).join(emitted_functions)}

}} // namespace

int main() {{
    try {{
        std::ostringstream buffer;
        buffer << std::cin.rdbuf();
        ql::Value root = ql::parse_json(buffer.str());
        const ql::Value& args = root.at("arguments");
{chr(10).join(deser_lines)}
        auto t0 = std::chrono::steady_clock::now();
        auto res = {entry_name}({', '.join(call_args)});
        auto t1 = std::chrono::steady_clock::now();
        double exec_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
        ql::Value outputs = ql::Value::object();
{chr(10).join(ser_lines)}
        ql::Value resp = ql::Value::object();
        resp["ok"] = true;
        resp["outputs"] = outputs;
        resp["exec_ms"] = exec_ms;
        resp["engine"] = "python_transpiled_cpp20";
        std::cout << ql::dump_json(resp) << "\\n";
        return 0;
    }} catch (const std::exception& ex) {{
        ql::Value resp = ql::Value::object();
        resp["ok"] = false;
        resp["error"] = std::string(ex.what());
        std::cout << ql::dump_json(resp) << "\\n";
        return 1;
    }}
}}
"""
    return cpp_source


def _cache_dir(home: Path | str | None = None) -> Path:
    resolved = user_paths.resolve_home(home)
    target = user_paths.cache_dir(resolved) / "compiled_nodes"
    target.mkdir(parents=True, exist_ok=True)
    return target


def compile_python_node(definition: dict, home: Path | str | None = None) -> dict:
    """Transpile and compile a Python custom node to a cached native C++20 binary."""
    cpp_source = transpile_python_to_cpp(definition)
    flags = ["/nologo", "/std:c++20", "/O2", "/DNDEBUG", "/openmp", "/arch:AVX2", "/EHsc"]
    cache_key = hashlib.sha256((cpp_source + "\n" + " ".join(flags)).encode("utf-8")).hexdigest()[:32]
    cdir = _cache_dir(home)
    exe_path = cdir / f"pycpp_{cache_key}.exe"
    cpp_path = cdir / f"pycpp_{cache_key}.cpp"
    meta_path = cdir / f"pycpp_{cache_key}.meta.json"

    if exe_path.is_file():
        return {
            "compiled": True,
            "cached": True,
            "execution_tier": "python_transpiled_cpp20",
            "binary_path": str(exe_path),
            "cpp_path": str(cpp_path),
            "cache_key": cache_key,
            "compile_ms": 0.0,
        }

    msvc_env = find_msvc_env()
    if msvc_env is None:
        raise TranspileUnsupported("MSVC C++20 compiler (cl.exe) not found on this machine")

    cl_exe = shutil.which("cl.exe", path=msvc_env.get("PATH") or msvc_env.get("Path") or "")
    if not cl_exe:
        raise TranspileUnsupported("MSVC cl.exe was not found in resolved toolchain PATH")

    cpp_path.write_text(cpp_source, encoding="utf-8")
    obj_path = cdir / f"pycpp_{cache_key}.obj"
    tmp_exe = cdir / f".tmp_{cache_key}_{os.getpid()}.exe"
    t0 = time.perf_counter()
    try:
        cmd = [cl_exe, *flags, f"/I{CORE_INCLUDE_DIR}", str(cpp_path), f"/Fo:{obj_path}", f"/Fe:{tmp_exe}"]
        proc = subprocess.run(
            cmd, cwd=str(cdir), env=msvc_env, capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not tmp_exe.is_file():
            diag = (proc.stderr or proc.stdout or "Compilation failed").strip()[:600]
            raise TranspileUnsupported(f"MSVC C++20 compilation failed: {diag}")
        os.replace(tmp_exe, exe_path)
    finally:
        obj_path.unlink(missing_ok=True)
        tmp_exe.unlink(missing_ok=True)
    compile_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    meta = {
        "cache_key": cache_key,
        "function": definition["function"],
        "source_sha256": definition["source_sha256"],
        "definition_sha256": definition["definition_sha256"],
        "compile_ms": compile_ms,
        "flags": flags,
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return {
        "compiled": True,
        "cached": False,
        "execution_tier": "python_transpiled_cpp20",
        "binary_path": str(exe_path),
        "cpp_path": str(cpp_path),
        "cache_key": cache_key,
        "compile_ms": compile_ms,
    }


def _execute_python_fallback(definition: dict, inputs: dict, reason: str) -> dict:
    """Bounded local Python execution fallback when C++20/Cython compilation is unavailable."""
    t0 = time.perf_counter()
    ns = {"__name__": "quantlab_custom_function", "math": math}
    exec(compile(definition["code"].lstrip("\ufeff"), definition["filename"], "exec"), ns)
    raw = ns[definition["function"]](**inputs)
    exec_ms = round((time.perf_counter() - t0) * 1000.0, 4)
    if definition["return_style"] == "tuple":
        if not isinstance(raw, (list, tuple)) or len(raw) != len(definition["outputs"]):
            raise ValueError("Return tuple length differs from declared outputs")
        outputs = {item["name"]: val for item, val in zip(definition["outputs"], raw)}
    else:
        outputs = {definition["outputs"][0]["name"]: raw}
    outputs = json.loads(json.dumps(outputs, allow_nan=False))
    return {
        "outputs": outputs,
        "execution_tier": "python_interpreted",
        "cached": False,
        "compile_ms": 0.0,
        "exec_ms": exec_ms,
        "fallback_reason": reason,
    }


def _coerce_outputs(definition: dict, outputs: dict) -> dict:
    """Ensure integer outputs parsed from JSON numbers remain exact Python ints."""
    result = dict(outputs)
    for item in definition["outputs"]:
        name = item["name"]
        schema = item["schema"]
        if name not in result:
            continue
        val = result[name]
        if schema["type"] == "integer" and isinstance(val, float) and val.is_integer():
            result[name] = int(val)
        elif schema["type"] == "array" and isinstance(val, list) and schema.get("items", {}).get("type") == "integer":
            result[name] = [int(x) if isinstance(x, float) and x.is_integer() else x for x in val]
    return result


def execute_python_node(definition: dict, inputs: dict, home: Path | str | None = None,
                        timeout_seconds: int = 30, allow_fallback: bool = True) -> dict:
    """Compile (or load cached) user Python custom node to native C++20 and execute it."""
    cfg = compute_config.load_config(home)
    if not cfg.get("compile_user_python", True):
        return _execute_python_fallback(definition, inputs, "compile_user_python disabled in compute settings")
    try:
        build = compile_python_node(definition, home=home)
        payload = json.dumps({"arguments": inputs}, allow_nan=False).encode("utf-8")
        env = compute_config.engine_env(home)
        proc = subprocess.run(
            [build["binary_path"]],
            input=payload,
            capture_output=True,
            timeout=timeout_seconds,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        stdout = proc.stdout.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 or not stdout:
            detail = (proc.stderr.decode("utf-8", errors="replace").strip() or stdout or "Compiled node execution failed")
            raise RuntimeError(detail[:500])
        resp = json.loads(stdout)
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error", "Compiled node returned an error"))
        return {
            "outputs": _coerce_outputs(definition, resp["outputs"]),
            "execution_tier": build["execution_tier"],
            "cached": build["cached"],
            "compile_ms": build["compile_ms"],
            "exec_ms": round(float(resp.get("exec_ms", 0.0)), 4),
            "cache_key": build["cache_key"],
            "binary_path": build["binary_path"],
        }
    except TranspileUnsupported as err:
        if not allow_fallback:
            raise
        return _execute_python_fallback(definition, inputs, str(err))
