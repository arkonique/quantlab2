"""Hardware capability detection and persisted compute-budget configuration.

Stores CPU thread limits, memory budgets, GPU DirectCompute selection, and
Python-to-C++ compilation preferences under <UserData>/config/compute.json.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile

from . import user_paths

SCHEMA = "quantlab2.compute-config.v1"


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _total_ram_mb() -> int:
    if os.name == "nt":
        try:
            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return max(512, int(status.ullTotalPhys // (1024 * 1024)))
        except Exception:
            pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and size > 0:
            return max(512, int((pages * size) // (1024 * 1024)))
    except Exception:
        pass
    return 8192


def _detect_gpus() -> list[dict]:
    """Enumerate GPU adapters via native C++ DXGI probe when built, falling back to CIM."""
    try:
        from . import native
        if native.available():
            info = native.run("hardware_info", {})
            if isinstance(info, dict) and isinstance(info.get("gpus"), list):
                return info["gpus"]
    except Exception:
        pass
    if os.name == "nt":
        try:
            cmd = [
                "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress",
            ]
            out = subprocess.check_output(
                cmd, stderr=subprocess.DEVNULL, timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).decode("utf-8", errors="replace").strip()
            if out:
                parsed = json.loads(out)
                items = parsed if isinstance(parsed, list) else [parsed]
                gpus = []
                for idx, item in enumerate(items):
                    name = str(item.get("Name") or "").strip()
                    if not name:
                        continue
                    vram = item.get("AdapterRAM") or 0
                    gpus.append({
                        "index": idx,
                        "name": name,
                        "dedicated_vram_mb": max(0, int(vram // (1024 * 1024))) if isinstance(vram, (int, float)) else 0,
                        "backend": "DirectCompute (D3D11)",
                    })
                return gpus
        except Exception:
            pass
    return []


def detect_hardware() -> dict:
    logical = max(1, os.cpu_count() or 4)
    total_ram = _total_ram_mb()
    gpus = _detect_gpus()
    cpu_name = platform.processor() or platform.machine() or "x64 CPU"
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                cpu_name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except Exception:
            pass
    return {
        "cpu_name": cpu_name,
        "logical_cores": logical,
        "total_ram_mb": total_ram,
        "gpus": gpus,
        "directcompute_supported": os.name == "nt" and len(gpus) > 0,
    }


def default_config(hardware: dict | None = None) -> dict:
    hw = detect_hardware() if hardware is None else hardware
    cores = max(1, int(hw.get("logical_cores", 4)))
    ram = max(1024, int(hw.get("total_ram_mb", 8192)))
    gpus = hw.get("gpus", [])
    # Prefer discrete GPU (highest VRAM or non-integrated name) when present.
    preferred = -1
    preferred_name = "Auto"
    if gpus:
        best = max(gpus, key=lambda g: (0 if "graphics" in g["name"].lower() and "radeon rx" not in g["name"].lower() else 1, g.get("dedicated_vram_mb", 0)))
        preferred = int(best["index"])
        preferred_name = str(best["name"])
    return {
        "schema": SCHEMA,
        "cpu_threads": max(1, cores - 1) if cores > 4 else cores,
        "max_memory_mb": min(max(1024, int(ram * 0.65)), max(1024, ram - 1024)),
        "gpu_enabled": bool(gpus),
        "gpu_mode": "auto" if gpus else "cpu_only",
        "gpu_device_index": preferred,
        "gpu_device_name": preferred_name if gpus else "CPU Only",
        "compile_user_python": True,
    }


def validate_config(raw: dict, hardware: dict | None = None) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Compute configuration must be a JSON object")
    hw = detect_hardware() if hardware is None else hardware
    max_cores = max(1, int(hw.get("logical_cores", 64)))
    max_ram = max(1024, int(hw.get("total_ram_mb", 65536)))
    base = default_config(hw)
    cpu_threads = raw.get("cpu_threads", base["cpu_threads"])
    if type(cpu_threads) is not int or not 1 <= cpu_threads <= max(max_cores, 256):
        raise ValueError(f"cpu_threads must be an integer between 1 and {max(max_cores, 256)}")
    max_memory_mb = raw.get("max_memory_mb", base["max_memory_mb"])
    if type(max_memory_mb) is not int or not 256 <= max_memory_mb <= max(max_ram, 1024 * 1024):
        raise ValueError("max_memory_mb must be an integer of at least 256 MB")
    gpu_mode = str(raw.get("gpu_mode", base["gpu_mode"])).lower()
    if gpu_mode not in {"auto", "gpu", "cpu_only"}:
        raise ValueError("gpu_mode must be auto, gpu, or cpu_only")
    gpu_enabled = bool(raw.get("gpu_enabled", gpu_mode != "cpu_only"))
    if gpu_mode == "cpu_only":
        gpu_enabled = False
    gpu_device_index = raw.get("gpu_device_index", base["gpu_device_index"])
    if type(gpu_device_index) is not int or not -1 <= gpu_device_index <= 32:
        raise ValueError("gpu_device_index must be -1 (auto) or a valid adapter index")
    gpu_device_name = str(raw.get("gpu_device_name", base["gpu_device_name"]) or "Auto")[:200]
    compile_user_python = bool(raw.get("compile_user_python", True))
    return {
        "schema": SCHEMA,
        "cpu_threads": cpu_threads,
        "max_memory_mb": max_memory_mb,
        "gpu_enabled": gpu_enabled,
        "gpu_mode": gpu_mode,
        "gpu_device_index": gpu_device_index,
        "gpu_device_name": gpu_device_name,
        "compile_user_python": compile_user_python,
    }


def load_config(home: Path | str | None = None) -> dict:
    resolved = user_paths.resolve_home(home)
    path = user_paths.compute_config_path(resolved)
    if path.is_file() and not path.is_symlink():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return validate_config(data)
        except Exception:
            pass
    return default_config()


def save_config(home: Path | str, config: dict) -> dict:
    resolved = user_paths.resolve_home(home)
    user_paths.ensure_user_layout(resolved)
    validated = validate_config(config)
    target = user_paths.compute_config_path(resolved)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(validated, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".compute-", delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(payload)
    try:
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return validated


def engine_env(home: Path | str | None = None) -> dict[str, str]:
    """Read compute.json without spawning subprocesses or calling native.run."""
    resolved = user_paths.resolve_home(home)
    path = user_paths.compute_config_path(resolved)
    cfg = {}
    if path.is_file() and not path.is_symlink():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            cfg = {}
    cores = max(1, os.cpu_count() or 4)
    threads = int(cfg.get("cpu_threads", max(1, cores - 1) if cores > 4 else cores))
    mem_mb = int(cfg.get("max_memory_mb", max(1024, int(_total_ram_mb() * 0.65))))
    gpu_enabled = bool(cfg.get("gpu_enabled", os.name == "nt"))
    gpu_device = int(cfg.get("gpu_device_index", -1))
    env = dict(os.environ)
    env["OMP_NUM_THREADS"] = str(max(1, threads))
    env["QUANTLAB_MAX_THREADS"] = str(max(1, threads))
    env["QUANTLAB_MAX_MEMORY_MB"] = str(max(256, mem_mb))
    env["QUANTLAB_GPU_ENABLED"] = "1" if gpu_enabled else "0"
    env["QUANTLAB_GPU_DEVICE"] = str(gpu_device)
    return env
