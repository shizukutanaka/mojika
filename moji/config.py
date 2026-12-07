"""Local configuration loading. No remote configuration is fetched."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .constants import CONFIG_FILE_NAME, SUPPORTED_LANGUAGES
from .paths import runtime_root


@dataclass(frozen=True)
class AppConfig:
    store_url: str = ""
    language: str = ""


def _valid_store_url(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def load_config(path: str | Path | None = None) -> AppConfig:
    config_path = Path(path) if path is not None else runtime_root() / CONFIG_FILE_NAME
    if not config_path.exists():
        return AppConfig()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, RecursionError):
        return AppConfig()
    if not isinstance(raw, dict):
        return AppConfig()
    store_url = raw.get("store_url", "")
    if not isinstance(store_url, str):
        store_url = ""
    language = raw.get("language", "")
    if not isinstance(language, str) or language not in SUPPORTED_LANGUAGES:
        language = ""
    return AppConfig(store_url=store_url.strip(), language=language)


def save_config(config: AppConfig, path: str | Path | None = None) -> None:
    """Persist local configuration while preserving unrelated existing keys."""
    config_path = Path(path) if path is not None else runtime_root() / CONFIG_FILE_NAME
    data: dict[str, object] = {}
    if config_path.exists():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, RecursionError):
            raw = None
        if isinstance(raw, dict):
            data = raw
    data["store_url"] = config.store_url
    if config.language:
        data["language"] = config.language
    else:
        data.pop("language", None)
    temporary_path = config_path.with_name(config_path.name + ".tmp")
    temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_path.replace(config_path)


def payment_button_visible(config: AppConfig) -> bool:
    """The payment button exists only when a safe HTTPS store URL is configured."""
    return _valid_store_url(config.store_url)
