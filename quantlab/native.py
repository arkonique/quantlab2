"""Thin transport to the C++20 numerical engine. No Python numerical fallback."""
from __future__ import annotations

import atexit
import json
import os
import re
from pathlib import Path
import subprocess
import threading

from .resources import bundle_root
ROOT = bundle_root()
BASE_METHODS = ("pricing", "binomial", "monte_carlo", "implied_vol", "risk", "portfolio", "backtest", "factor", "event_study", "walk_forward")
OPTION_FIELDS = {"spot", "strike", "rate", "dividend", "volatility", "maturity", "option"}
ALLOWED_FIELDS = {
    "pricing": OPTION_FIELDS,
    "binomial": OPTION_FIELDS | {"steps", "american"},
    "monte_carlo": OPTION_FIELDS | {"paths", "seed"},
    "implied_vol": OPTION_FIELDS | {"price"},
    "risk": {"returns", "confidence", "periods_per_year"},
    "portfolio": {"returns", "method", "shrinkage", "periods_per_year"},
    "backtest": {"prices", "fast", "slow", "commission_bps", "slippage_bps", "initial_cash", "periods_per_year", "confidence"},
    "factor": {"x", "y"},
    "event_study": {"abnormal_returns", "event_offset", "confidence"},
    "walk_forward": {"prices", "train_size", "test_size", "fast_windows", "slow_windows", "commission_bps", "slippage_bps", "initial_cash", "periods_per_year", "confidence"},
    "version": set(),
}
INTERNAL_METHODS = {
    "hardware_info": set(),
    "gpu_benchmark": {"paths"},
    "text_polarity_batch": {"documents", "positive_terms", "negative_terms", "terms"},
    "raster_ndvi": {"red", "nir", "valid_mask"},
    "table_transform": {"values", "operation", "window", "lag"},
    "evaluate_signal_rule": {"value", "positive_threshold", "negative_threshold", "evidence_count", "min_evidence"},
    "logic_compute": None,
    "technical_indicator": None,
    "stats_compute": None,
    "ml_train": None,
    "ml_predict": None,
    "ml_unsupervised": None,
    "ml_evaluate": None,
    "onnx_infer": None,
    "vision_compute": None,
    "nlp_compute": None,
}

_DAEMON_LOCK = threading.Lock()
_DAEMON_PROC = None
_DAEMON_KEY = None


def _close_daemon():
    global _DAEMON_PROC, _DAEMON_KEY
    proc = _DAEMON_PROC
    _DAEMON_PROC = None
    _DAEMON_KEY = None
    if proc is not None:
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


atexit.register(_close_daemon)


def _engine_env():
    try:
        from .compute_config import engine_env
        env = dict(engine_env())
    except Exception:
        env = dict(os.environ)
    build_dir = str(executable().parent)
    cur_path = env.get("PATH", "")
    if build_dir and build_dir.lower() not in cur_path.lower():
        env["PATH"] = build_dir + os.pathsep + cur_path
    return env


def _run_daemon(selected_engine: Path, payload: str, env: dict[str, str]) -> dict:
    global _DAEMON_PROC, _DAEMON_KEY
    key = (
        str(selected_engine),
        env.get("QUANTLAB_MAX_THREADS", ""),
        env.get("QUANTLAB_MAX_MEMORY_MB", ""),
        env.get("QUANTLAB_GPU_ENABLED", ""),
        env.get("QUANTLAB_GPU_DEVICE", ""),
    )
    with _DAEMON_LOCK:
        if _DAEMON_PROC is None or _DAEMON_PROC.poll() is not None or _DAEMON_KEY != key:
            _close_daemon()
            _DAEMON_PROC = subprocess.Popen(
                [str(selected_engine), "--daemon"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                cwd=ROOT,
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            _DAEMON_KEY = key
        try:
            _DAEMON_PROC.stdin.write(payload.replace("\n", " ") + "\n")
            _DAEMON_PROC.stdin.flush()
            line = _DAEMON_PROC.stdout.readline()
            if not line:
                raise RuntimeError("C++ engine daemon closed unexpectedly")
            return json.loads(line)
        except Exception:
            _close_daemon()
            raise


def definitions():
    """Discover versioned model contracts used by every client and validation layer."""
    names = {"pricing": "Black–Scholes–Merton", "binomial": "American / European CRR", "monte_carlo": "Antithetic Monte Carlo", "implied_vol": "European implied volatility", "risk": "Historical portfolio risk", "portfolio": "Baseline allocation", "backtest": "Single-asset SMA backtest", "factor": "Single-factor regression", "event_study": "Event-study aggregation", "walk_forward": "Rolling walk-forward selection"}
    categories = {"pricing": "Derivatives", "binomial": "Derivatives", "monte_carlo": "Derivatives", "implied_vol": "Derivatives", "risk": "Risk", "portfolio": "Portfolio construction", "backtest": "Simulation", "factor": "Statistics", "event_study": "Research validation", "walk_forward": "Research validation"}
    samples = {
        "pricing": {"spot":100,"strike":100,"rate":.05,"dividend":0,"volatility":.2,"maturity":1,"option":"call"},
        "binomial": {"spot":100,"strike":100,"rate":.05,"volatility":.2,"maturity":1,"option":"put","steps":500,"american":True},
        "monte_carlo": {"spot":100,"strike":100,"rate":.05,"volatility":.2,"maturity":1,"paths":100000,"seed":42},
        "implied_vol": {"spot":100,"strike":100,"rate":.05,"maturity":1,"price":10.450583572185565},
        "risk": {"returns":[.01,-.02,.005,.012,-.008,.003],"confidence":.95,"periods_per_year":252},
        "portfolio": {"returns":[[.01,.02],[-.01,.02],[.01,-.02],[-.01,-.02]],"method":"minimum_variance","shrinkage":.1},
        "backtest": {"prices":[100,101,99,102,103,100,104,102],"fast":2,"slow":3},
        "factor": {"x":[1,2,3,4,5,6],"y":[.012,.015,.008,.022,.017,.03]},
        "event_study": {"abnormal_returns":[[.01,.02,.01],[0,-.01,.03],[-.01,.01,.02]],"event_offset":1},
        "walk_forward": {"prices":[100,101,99,102,103,100,104,102,105,103,106,104],"train_size":6,"test_size":3,"fast_windows":[1,2],"slow_windows":[3,4]},
    }
    records = [{"id": method, "name": names[method], "category": categories[method], "description": "Established local workbench method; see the core reference for units and detailed assumptions.", "parameters": sorted(ALLOWED_FIELDS[method]), "sample_params": samples[method], "assumptions": ["Templates are hypothetical examples, not observations from a live feed.", "Inputs must use compatible units, timestamps, and sampling frequency."]} for method in BASE_METHODS]
    for path in sorted((ROOT / "data" / "methods").glob("*.json")):
        extension = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(extension, list):
            raise RuntimeError("Invalid model catalog: " + path.name)
        records.extend(extension)
    seen = set()
    for item in records:
        identifier = item.get("id", "")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", identifier) or identifier in seen:
            raise RuntimeError("Duplicate or invalid model identifier")
        if not isinstance(item.get("parameters"), list) or not isinstance(item.get("sample_params"), dict):
            raise RuntimeError("Invalid model contract: " + identifier)
        seen.add(identifier)
    return records


METHODS = tuple(item["id"] for item in definitions())


def executable() -> Path:
    name = "quantlab-core.exe" if os.name == "nt" else "quantlab-core"
    for candidate in (ROOT / "build" / name, ROOT / "build" / "Release" / name):
        if candidate.is_file():
            return candidate
    return ROOT / "build" / name


def available() -> bool:
    return executable().is_file()


def engine_path() -> Path:
    """Return the actual binary path for reproducibility hashing."""
    return executable()


def run(method: str, params: dict | None = None, *, engine_path: Path | None = None, contract: dict | None = None) -> dict:
    if contract is not None:
        if not isinstance(contract, dict) or contract.get("id") != method or not isinstance(contract.get("parameters"), list):
            raise ValueError("Invalid archived model contract")
        contracts = {method: contract}
    else:
        contracts = {item["id"]: item for item in definitions()}
    if method not in contracts and method != "version" and method not in INTERNAL_METHODS:
        raise ValueError(f"Unknown numerical method: {method}")
    if params is not None and not isinstance(params, dict):
        raise ValueError("params must be an object")
    if method == "version":
        allowed = set()
    elif method in INTERNAL_METHODS:
        allowed = INTERNAL_METHODS[method]
    else:
        allowed = set(contracts[method]["parameters"])
    if allowed is not None:
        unknown = set(params or {}) - allowed
        if unknown:
            raise ValueError("Unknown parameters for " + method + ": " + ", ".join(sorted(unknown)))
    try:
        payload = json.dumps({"method": method, "params": params or {}}, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("Parameters must be JSON serializable and finite") from exc
    if len(payload.encode("utf-8")) > 32 * 1024 * 1024:
        raise ValueError("Request exceeds 32 MiB")
    if method != "version" and method not in INTERNAL_METHODS and contracts[method].get("runtime") == "scipy-highs":
        if engine_path is None:
            from .solvers import run as solve
        else:
            import importlib.util
            spec = importlib.util.spec_from_file_location("quantlab_archived_solver", engine_path)
            if spec is None or spec.loader is None:
                raise RuntimeError("Archived solver adapter is unavailable")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            solve = module.run
        return solve(method, params or {})
    selected_engine = Path(engine_path) if engine_path is not None else executable()
    if not selected_engine.is_file():
        raise RuntimeError("Build the C++ core first: powershell -File scripts/build-core.ps1")
    env = _engine_env()
    if engine_path is None:
        try:
            result = _run_daemon(selected_engine, payload, env)
            if "error" in result:
                raise ValueError(result["error"])
            return result
        except ValueError:
            raise
        except Exception:
            pass
    try:
        process = subprocess.run([str(selected_engine)], input=payload, capture_output=True,
                                 encoding="utf-8", timeout=90, cwd=ROOT, env=env,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Numerical request exceeded 90 seconds") from exc
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("C++ engine returned invalid JSON") from exc
    if process.returncode or "error" in result:
        raise ValueError(result.get("error", f"C++ engine exited with {process.returncode}"))
    return result
