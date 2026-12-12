"""Filesystem locations that work in source checkouts and PyInstaller onedir builds."""

from __future__ import annotations

import sys
from pathlib import Path


def runtime_root() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def executable_dir() -> Path | None:
    """Directory containing the packaged executable, or None from source.

    This is where an externally supplied model package belongs: in a
    one-file build ``runtime_root()`` is a temporary extraction folder,
    so the bundled-location lookup alone cannot find a model the user
    placed next to the app.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None
