"""Local configuration loading. No remote configuration is fetched."""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .constants import CONFIG_FILE_NAME, SUPPORTED_LANGUAGES
from .paths import runtime_root


@dataclass(frozen=True)
class AppConfig:
    store_url: str = ""
    language: str = ""
    vad_filter: bool = True
    vad_threshold: float | None = None


def valid_vad_threshold(value: object) -> float | None:
    """Return value as a VAD threshold, or None when it is not usable.

    A usable threshold is a real number (booleans do not count) that is
    finite and inside [0.0, 1.0]. Anything else returns None so callers
    can reject it explicitly instead of silently substituting a value.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        return None
    return number


@dataclass(frozen=True)
class ConfigLoadResult:
    config: AppConfig
    error: str = ""


def _valid_store_url(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def load_config_detailed(path: str | Path | None = None) -> ConfigLoadResult:
    config_path = Path(path) if path is not None else runtime_root() / CONFIG_FILE_NAME
    try:
        text = config_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ConfigLoadResult(AppConfig())
    except (OSError, UnicodeDecodeError) as exc:
        return ConfigLoadResult(AppConfig(), str(exc))
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        return ConfigLoadResult(AppConfig(), str(exc))
    if not isinstance(raw, dict):
        return ConfigLoadResult(AppConfig(), "configuration file must contain a JSON object")

    errors = []
    store_url = raw.get("store_url", "")
    if not isinstance(store_url, str):
        errors.append("store_url must be a string")
        store_url = ""
    language = raw.get("language", "")
    if not isinstance(language, str):
        errors.append("language must be a string")
        language = ""
    elif language and language not in SUPPORTED_LANGUAGES:
        errors.append(f"unsupported language: {language}")
        language = ""
    vad_filter = raw.get("vad_filter", True)
    if not isinstance(vad_filter, bool):
        errors.append("vad_filter must be a boolean")
        vad_filter = True
    vad_threshold: float | None = None
    if "vad_threshold" in raw:
        vad_threshold = valid_vad_threshold(raw["vad_threshold"])
        if vad_threshold is None:
            errors.append("vad_threshold must be a number between 0.0 and 1.0")
    return ConfigLoadResult(
        AppConfig(
            store_url=store_url.strip(),
            language=language,
            vad_filter=vad_filter,
            vad_threshold=vad_threshold,
        ),
        "; ".join(errors),
    )


def load_config(path: str | Path | None = None) -> AppConfig:
    return load_config_detailed(path).config


def _copy_to_unique_backup(config_path: Path) -> Path:
    backup_path = config_path.with_name(config_path.name + ".bak")
    index = 1
    while backup_path.exists():
        backup_path = config_path.with_name(f"{config_path.name}.bak.{index}")
        index += 1
    shutil.copy2(config_path, backup_path)
    return backup_path


def save_config(config: AppConfig, path: str | Path | None = None) -> None:
    """Persist local configuration while preserving unrelated existing keys."""
    config_path = Path(path) if path is not None else runtime_root() / CONFIG_FILE_NAME
    data: dict[str, object] = {}
    back_up_existing = False
    if config_path.exists():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            raw = None
        if isinstance(raw, dict):
            data = raw
        else:
            back_up_existing = True
    data["store_url"] = config.store_url
    if config.language:
        data["language"] = config.language
    else:
        data.pop("language", None)
    if config.vad_filter:
        data.pop("vad_filter", None)
    else:
        data["vad_filter"] = False
    if config.vad_threshold is None:
        data.pop("vad_threshold", None)
    else:
        data["vad_threshold"] = config.vad_threshold
    temporary_path = config_path.with_name(config_path.name + ".tmp")
    temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if config_path.exists():
        shutil.copymode(config_path, temporary_path)
    if back_up_existing:
        _copy_to_unique_backup(config_path)
    temporary_path.replace(config_path)


def payment_button_visible(config: AppConfig) -> bool:
    """The payment button exists only when a safe HTTPS store URL is configured."""
    return _valid_store_url(config.store_url)
