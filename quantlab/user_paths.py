"""Resolve one user-content home for desktop, web and terminal sessions."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .resources import bundle_root
ROOT = bundle_root()
SETTINGS = "quantlab-installed.json"
USER_FOLDERS = ("saves", "cache", "workflows", "custom_nodes", "listeners", "config", "exports", "blobs", "engines")


def cache_dir(home):
    return Path(home) / "cache"


def dotenv_path(home):
    return Path(home) / ".env"


def compute_config_path(home):
    return Path(home) / "config" / "compute.json"


def listeners_dir(home):
    return Path(home) / "listeners"


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate user-folder setting")
        result[key] = value
    return result


def installed_home(app_root):
    """Read data-only launcher settings; a broken selection must not open a new home."""
    settings = Path(app_root) / SETTINGS
    if not settings.exists() and not settings.is_symlink():
        return None
    try:
        if settings.is_symlink() or not settings.is_file() or settings.stat().st_size > 16384:
            raise ValueError
        document = json.loads(settings.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)
        value = document["state_directory"]
        if (set(document) != {"schema", "state_directory"} or document.get("schema") != "quantlab2.installed.v1" or not isinstance(value, str)
                or not value or any(ord(c) < 32 for c in value) or not Path(value).is_absolute()):
            raise ValueError
        return Path(value).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("Installed user-folder settings are invalid; choose an explicit --home.") from None


def resolve_home(home=None, *, app_root=None, environ=None):
    root = ROOT if app_root is None else Path(app_root)
    environment = os.environ if environ is None else environ
    selected = home or environment.get("QUANTLAB_HOME")
    if selected:
        return Path(selected).expanduser().resolve()
    installed = installed_home(root)
    if installed is not None:
        return installed
    if (root / ".git").exists() or os.name != "nt":
        return (root / ".quantlab").resolve()
    local = Path(environment.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    return (local / "QuantLab2/state").resolve()


def ensure_user_layout(home):
    """Create missing folders without relocating or replacing existing content."""
    home = Path(home)
    folders = [home / name for name in USER_FOLDERS]
    for path in [home, *folders]:
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError("A user-content folder is occupied by a file or link.")
    home.mkdir(parents=True, exist_ok=True)
    for folder in folders:
        folder.mkdir(exist_ok=True)
    return home
