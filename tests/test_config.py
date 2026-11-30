from pathlib import Path

from moji.config import AppConfig, load_config, payment_button_visible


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
