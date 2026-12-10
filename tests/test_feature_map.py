"""Drift checks for FEATURE-MAP.md.

The feature map cites identifiers (files, module attributes, GUI element
names, config fields, CLI flags, i18n keys, extensions) in backticks.
These tests resolve every citation against the real code, so the map
cannot silently go stale: when it fails, either the map or the code moved
and one of them must be brought back in line.

Citation conventions are documented at the top of FEATURE-MAP.md.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAP_PATH = ROOT / "FEATURE-MAP.md"

_PATH_SUFFIXES = (".py", ".json", ".md", ".bat", ".toml", ".txt", ".wav")


def _map_text() -> str:
    assert MAP_PATH.is_file(), "FEATURE-MAP.md is missing"
    return MAP_PATH.read_text(encoding="utf-8")


def _backticked() -> list[str]:
    return re.findall(r"`([^`\n]+)`", _map_text())


def _is_path_token(token: str) -> bool:
    if " " in token or "(" in token or "://" in token:
        return False
    if re.fullmatch(r"\.[a-z0-9]+", token):
        return False  # bare extension citation, checked by the extension test
    if "/" in token:
        return True
    if token.endswith(_PATH_SUFFIXES):
        return True
    # Extension-less root files such as LICENSE.
    return bool(re.fullmatch(r"[A-Z][A-Z_]{3,}", token))


def test_feature_map_cited_files_exist():
    missing = [token for token in _backticked() if _is_path_token(token) and not (ROOT / token).exists()]
    assert missing == [], f"FEATURE-MAP.md cites files that do not exist: {missing}"


def _resolve_dotted(token: str) -> object:
    parts = token.split(".")
    for split in range(len(parts) - 1, 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:split]))
        except ImportError:
            continue
        try:
            for attr in parts[split:]:
                obj = getattr(obj, attr)
        except AttributeError:
            continue
        return obj
    raise AssertionError(f"cannot resolve cited identifier: {token}")


def test_feature_map_cited_module_attributes_exist():
    tokens = [
        token
        for token in _backticked()
        if token.startswith("moji.") and "/" not in token and not token.endswith(_PATH_SUFFIXES)
    ]
    assert tokens, "FEATURE-MAP.md should cite module attributes"
    for token in tokens:
        _resolve_dotted(token)


def test_feature_map_cited_config_fields_exist():
    from moji.config import AppConfig

    fields = {field.name for field in dataclasses.fields(AppConfig)}
    cited = {token.split(".", 1)[1] for token in _backticked() if token.startswith("AppConfig.")}
    assert cited, "FEATURE-MAP.md should cite AppConfig fields"
    assert cited <= fields, f"FEATURE-MAP.md cites unknown AppConfig fields: {cited - fields}"


def _mojiapp_identifiers() -> set[str]:
    tree = ast.parse((ROOT / "moji" / "app.py").read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "MojiApp":
            for sub in ast.walk(node):
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.add(sub.name)
                elif isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) and sub.value.id == "self":
                    names.add(sub.attr)
    return names


def test_feature_map_cited_gui_identifiers_exist():
    known = _mojiapp_identifiers()
    cited = {token.split(".", 1)[1] for token in _backticked() if token.startswith("MojiApp.")}
    assert cited, "FEATURE-MAP.md should cite MojiApp identifiers"
    assert cited <= known, f"FEATURE-MAP.md cites unknown MojiApp identifiers: {cited - known}"


def test_feature_map_cited_cli_flags_exist():
    from moji.cli import build_parser

    option_strings = {option for action in build_parser()._actions for option in action.option_strings}
    cited = {token for token in _backticked() if token.startswith("--")}
    assert cited, "FEATURE-MAP.md should cite CLI flags"
    assert cited <= option_strings, f"FEATURE-MAP.md cites unknown CLI flags: {cited - option_strings}"


def test_feature_map_cited_i18n_keys_exist():
    from moji.i18n import TRANSLATIONS

    cited = set(re.findall(r't\("([a-z_]+)"\)', _map_text()))
    assert cited, "FEATURE-MAP.md should cite i18n keys"
    assert cited <= set(TRANSLATIONS["en"]), f"FEATURE-MAP.md cites unknown i18n keys: {cited - set(TRANSLATIONS['en'])}"


def test_feature_map_cited_extensions_match_supported():
    from moji.constants import SUPPORTED_EXTENSIONS

    cited = {token for token in _backticked() if re.fullmatch(r"\.[a-z0-9]+", token)}
    assert cited == set(SUPPORTED_EXTENSIONS), (
        f"FEATURE-MAP.md extension list drifted: cited {sorted(cited)} vs supported {sorted(SUPPORTED_EXTENSIONS)}"
    )


def test_feature_map_headline_facts_match_constants():
    from moji.constants import APP_VERSION, SUPPORTED_LANGUAGES

    text = _map_text()
    # The map states the language count in prose; pin reality so a change
    # forces a map update.
    assert len(SUPPORTED_LANGUAGES) == 95
    assert "95" in text
    assert APP_VERSION in text
