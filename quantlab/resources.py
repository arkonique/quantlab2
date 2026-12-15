"""Locate immutable application resources in a checkout or installed wheel."""
from __future__ import annotations

import json
from pathlib import Path

PACKAGE_DIRECTORY = Path(__file__).resolve().parent
BUNDLE_SCHEMA = "quantlab2.python-bundle.v1"


def bundle_root() -> Path:
    """Use packaged resources when present; never depend on the caller's cwd."""
    bundled = PACKAGE_DIRECTORY / "_bundle"
    if not bundled.exists():
        return PACKAGE_DIRECTORY.parent
    marker = bundled / "python-bundle.json"
    try:
        if bundled.is_symlink() or not bundled.is_dir() or marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 1024 * 1024:
            raise ValueError
        document = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or document.get("schema") != BUNDLE_SCHEMA:
            raise ValueError
    except (OSError, UnicodeError, ValueError):
        raise RuntimeError("QuantLab2 packaged resources are incomplete or invalid; reinstall the wheel.") from None
    return bundled
