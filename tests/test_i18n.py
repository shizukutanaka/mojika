import pytest

from moji.i18n import TRANSLATIONS, Translator


def test_language_dictionaries_have_same_keys():
    assert set(TRANSLATIONS["en"]) == set(TRANSLATIONS["ja"])


def test_japanese_lookup_and_formatting():
    tr = Translator("ja")
    assert tr.t("support_button") == "任意の金額で応援する"
    assert tr.t("cloud_value", cost="$1.00 / ¥150") == "この音声をクラウドの分単位課金で文字起こしすると約 $1.00 / ¥150 です。"


def test_unknown_language_falls_back_to_english_constructor():
    tr = Translator("fr")
    assert tr.language == "en"
    assert tr.t("open_file") == "Open file…"


def test_unknown_key_returns_key_and_invalid_switch_raises():
    tr = Translator("en")
    assert tr.t("missing_key") == "missing_key"
    with pytest.raises(ValueError):
        tr.set_language("fr")
