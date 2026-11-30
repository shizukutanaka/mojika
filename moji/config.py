"""Local configuration loading. No remote configuration is fetched."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .constants import CONFIG_FILE_NAME
from .paths import runtime_root


@dataclass(frozen=True)
class AppConfig:
    store_url: str = ""


def _valid_store_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def load_config(path: str | Path | None = None) -> AppConfig:
    config_path = Path(path) if path is not None else runtime_root() / CONFIG_FILE_NAME
    if not config_path.exists():
        return AppConfig()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return AppConfig()
    if not isinstance(raw, dict):
        return AppConfig()
    store_url = raw.get("store_url", "")
    if not isinstance(store_url, str):
        store_url = ""
    return AppConfig(store_url=store_url.strip())


def payment_button_visible(config: AppConfig) -> bool:
    """The payment button exists only when a safe HTTPS store URL is configured."""
    return _valid_store_url(config.store_url)
