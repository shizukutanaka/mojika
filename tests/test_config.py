import os
import stat
from pathlib import Path

from moji.config import AppConfig, load_config, load_config_detailed, payment_button_visible, save_config


def test_payment_button_hidden_when_store_url_empty():
    assert not payment_button_visible(AppConfig(store_url=""))


def test_payment_button_hidden_for_insecure_or_credential_urls():
    assert not payment_button_visible(AppConfig(store_url="http://example.com/pay"))
    assert not payment_button_visible(AppConfig(store_url="https://user:pass@example.com/pay"))
    assert not payment_button_visible(AppConfig(store_url="javascript:alert(1)"))


def test_payment_button_visible_for_https_store_url():
    assert payment_button_visible(AppConfig(store_url="https://store.example.com/product"))


def test_load_config_missing_malformed_and_valid(tmp_path: Path):
    assert load_config(tmp_path / "missing.json").store_url == ""
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    assert load_config(bad).store_url == ""
    good = tmp_path / "good.json"
    good.write_text('{"store_url":" https://store.example.com/x "}', encoding="utf-8")
    assert load_config(good).store_url == "https://store.example.com/x"


def test_load_config_detailed_reports_malformed_json(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text("not json", encoding="utf-8")
    result = load_config_detailed(path)
    assert result.config == AppConfig()
    assert result.error

    invalid_utf8 = tmp_path / "invalid-utf8.json"
    invalid_utf8.write_bytes(b"\xff")
    result = load_config_detailed(invalid_utf8)
    assert result.config == AppConfig()
    assert result.error


def test_load_config_detailed_reports_values_that_cannot_be_used(tmp_path: Path):
    path = tmp_path / "invalid-values.json"
    path.write_text('{"store_url":false,"language":"xx"}', encoding="utf-8")
    result = load_config_detailed(path)
    assert result.config == AppConfig()
    assert "store_url must be a string" in result.error
    assert "unsupported language: xx" in result.error


def test_language_round_trips_and_preserves_store_url(tmp_path: Path):
    path = tmp_path / "config.json"
    original = AppConfig(store_url="https://store.example.com/product", language="nb")
    save_config(original, path)
    loaded = load_config(path)
    assert loaded.store_url == original.store_url
    assert loaded.language == "nb"


def test_invalid_saved_language_is_ignored(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text('{"store_url":"https://store.example.com/x","language":"xx"}', encoding="utf-8")
    assert load_config(path).language == ""


def test_save_config_preserves_unrelated_keys(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text('{"store_url":"https://store.example.com/x","custom":true}', encoding="utf-8")
    save_config(AppConfig(store_url="https://store.example.com/x", language="fil"), path)
    text = path.read_text(encoding="utf-8")
    assert '"custom": true' in text
    assert load_config(path).language == "fil"


def test_save_config_backs_up_malformed_existing_file(tmp_path: Path):
    path = tmp_path / "config.json"
    original = b'{"store_url":"https://store.example.com/x","custom":true,'
    path.write_bytes(original)

    save_config(AppConfig(store_url="https://store.example.com/new", language="en"), path)

    assert load_config(path) == AppConfig(store_url="https://store.example.com/new", language="en")
    assert path.with_name("config.json.bak").read_bytes() == original


def test_save_config_backs_up_invalid_utf8_existing_file(tmp_path: Path):
    path = tmp_path / "config.json"
    original = b"\xff"
    path.write_bytes(original)

    save_config(AppConfig(store_url="https://store.example.com/new", language="en"), path)

    assert load_config(path) == AppConfig(store_url="https://store.example.com/new", language="en")
    assert path.with_name("config.json.bak").read_bytes() == original


def test_save_config_does_not_overwrite_an_existing_backup(tmp_path: Path):
    path = tmp_path / "config.json"
    original = b"not json"
    previous_backup = b"previous backup"
    path.write_bytes(original)
    path.with_name("config.json.bak").write_bytes(previous_backup)

    save_config(AppConfig(store_url="https://store.example.com/new", language="en"), path)

    assert path.with_name("config.json.bak").read_bytes() == previous_backup
    assert path.with_name("config.json.bak.1").read_bytes() == original


def test_malformed_saved_store_url_is_hidden_instead_of_crashing(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text('{"store_url":"https://[::1"}', encoding="utf-8")
    assert not payment_button_visible(load_config(path))


def _deeply_nested_config_payload(depth: int = 10_000) -> str:
    return '{"unrelated":' + "[" * depth + "0" + "]" * depth + "}"


def test_deeply_nested_config_is_treated_as_malformed_on_load(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(_deeply_nested_config_payload(), encoding="utf-8")
    assert load_config(path) == AppConfig()


def test_deeply_nested_config_is_replaced_on_save(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(_deeply_nested_config_payload(), encoding="utf-8")
    save_config(AppConfig(store_url="https://store.example.com/x", language="en"), path)
    assert load_config(path) == AppConfig(store_url="https://store.example.com/x", language="en")


def test_save_config_preserves_existing_file_mode_on_config_and_backup(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_bytes(b"not json")
    os.chmod(path, 0o600)
    original_mode = stat.S_IMODE(path.stat().st_mode)
    if os.name != "nt":
        assert original_mode == 0o600

    save_config(AppConfig(store_url="https://store.example.com/new", language="en"), path)

    assert stat.S_IMODE(path.stat().st_mode) == original_mode
    assert stat.S_IMODE(path.with_name("config.json.bak").stat().st_mode) == original_mode

    save_config(AppConfig(store_url="https://store.example.com/new", language="ja"), path)
    assert stat.S_IMODE(path.stat().st_mode) == original_mode


def test_vad_filter_defaults_on_and_loads_explicit_false(tmp_path: Path):
    assert load_config(tmp_path / "missing.json").vad_filter is True
    path = tmp_path / "vad-off.json"
    path.write_text(
        '{"store_url":"https://store.example.com/x","vad_filter":false}',
        encoding="utf-8",
    )
    loaded = load_config(path)
    assert loaded.vad_filter is False
    assert loaded.store_url == "https://store.example.com/x"


def test_invalid_vad_filter_is_reported_and_falls_back_to_default(tmp_path: Path):
    path = tmp_path / "invalid-vad.json"
    path.write_text('{"vad_filter":"off"}', encoding="utf-8")
    result = load_config_detailed(path)
    assert result.config.vad_filter is True
    assert "vad_filter must be a boolean" in result.error


def test_vad_filter_false_round_trips_and_true_uses_the_default(tmp_path: Path):
    path = tmp_path / "config.json"
    save_config(AppConfig(vad_filter=False), path)
    assert load_config(path).vad_filter is False
    assert '"vad_filter": false' in path.read_text(encoding="utf-8")

    save_config(AppConfig(vad_filter=True), path)
    assert load_config(path).vad_filter is True
    assert "vad_filter" not in path.read_text(encoding="utf-8")


def test_vad_threshold_defaults_to_none_and_loads_explicit_value(tmp_path: Path):
    assert load_config(tmp_path / "missing.json").vad_threshold is None
    path = tmp_path / "vad-threshold.json"
    path.write_text('{"vad_threshold":0.3}', encoding="utf-8")
    assert load_config(path).vad_threshold == 0.3


def test_invalid_vad_threshold_is_reported_and_falls_back_to_none(tmp_path: Path):
    for index, raw_value in enumerate(['"0.3"', "1.5", "-0.1", "true", "NaN"]):
        path = tmp_path / f"invalid-vad-threshold-{index}.json"
        path.write_text('{"vad_threshold":' + raw_value + "}", encoding="utf-8")
        result = load_config_detailed(path)
        assert result.config.vad_threshold is None
        assert "vad_threshold must be a number between 0.0 and 1.0" in result.error


def test_vad_threshold_round_trips_and_none_uses_the_default(tmp_path: Path):
    path = tmp_path / "config.json"
    save_config(AppConfig(vad_threshold=0.3), path)
    assert load_config(path).vad_threshold == 0.3
    assert '"vad_threshold": 0.3' in path.read_text(encoding="utf-8")

    save_config(AppConfig(vad_threshold=None), path)
    assert load_config(path).vad_threshold is None
    assert "vad_threshold" not in path.read_text(encoding="utf-8")
