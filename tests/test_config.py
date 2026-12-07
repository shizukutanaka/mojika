from pathlib import Path

from moji.config import AppConfig, load_config, payment_button_visible, save_config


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
