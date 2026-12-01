import ctypes
import locale
import sys
from types import SimpleNamespace

import pytest

from moji.constants import SUPPORTED_LANGUAGES
from moji.i18n import TRANSLATIONS, Translator, detect_system_language, normalize_language


def test_language_dictionaries_have_same_keys():
    english_keys = set(TRANSLATIONS["en"])
    for language, translations in TRANSLATIONS.items():
        assert set(translations) == english_keys, language


def test_translations_cover_exactly_supported_languages():
    assert set(TRANSLATIONS) == set(SUPPORTED_LANGUAGES)


def test_placeholders_and_drop_subtitle_are_consistent():
    for language, translations in TRANSLATIONS.items():
        assert translations["drop_subtitle"] == "mp3 / wav / m4a / mp4 / mov / webm", language
        assert translations["cloud_value"].count("{cost}") == 1, language
        assert translations["error"].count("{message}") == 1, language
        assert translations["progress_percent"] == "{percent:.0f}%", language


def test_japanese_lookup_and_formatting():
    tr = Translator("ja")
    assert tr.t("support_button") == "任意の金額で応援する"
    assert tr.t("cloud_value", cost="$1.00 / ¥150") == "この音声をクラウドの分単位課金で文字起こしすると約 $1.00 / ¥150 です。"


def test_unknown_language_falls_back_to_english_constructor():
    tr = Translator("xx")
    assert tr.language == "en"
    assert tr.t("open_file") == "Open file…"


def test_unknown_key_returns_key_and_invalid_switch_raises():
    tr = Translator("en")
    assert tr.t("missing_key") == "missing_key"
    with pytest.raises(ValueError):
        tr.set_language("xx")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ja_JP", "ja"),
        ("en-US", "en"),
        ("zh_TW", "zh-Hant"),
        ("zh_CN", "zh"),
        ("pt_BR", "pt"),
        ("xx_YY", "en"),
        ("", "en"),
    ],
)
def test_normalize_language(raw, expected):
    assert normalize_language(raw) == expected


def test_new_language_spot_checks():
    ko = Translator("ko")
    assert ko.t("cancel") == "취소"
    ar = Translator("ar")
    assert ar.t("language") == "اللغة"


def test_detect_system_language_uses_posix_locale(monkeypatch):
    monkeypatch.setattr(locale, "getlocale", lambda: ("ja_JP", "UTF-8"))
    for variable in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        monkeypatch.delenv(variable, raising=False)
    assert detect_system_language() == "ja"


def test_detect_system_language_uses_posix_environment(monkeypatch):
    monkeypatch.setattr(locale, "getlocale", lambda: (None, None))
    monkeypatch.setenv("LC_ALL", "fr_FR.UTF-8")
    for variable in ("LC_MESSAGES", "LANGUAGE", "LANG"):
        monkeypatch.delenv(variable, raising=False)
    assert detect_system_language() == "fr"


def test_detect_system_language_falls_back_on_locale_error(monkeypatch):
    def raise_error():
        raise RuntimeError("locale unavailable")

    monkeypatch.setattr(locale, "getlocale", raise_error)
    for variable in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        monkeypatch.delenv(variable, raising=False)
    assert detect_system_language() == "en"


@pytest.mark.parametrize(("langid", "expected"), [(0x0404, "zh-Hant"), (0x0804, "zh"), (0x0411, "ja")])
def test_detect_system_language_uses_windows_langid(monkeypatch, langid, expected):
    monkeypatch.setattr(sys, "platform", "win32")
    kernel32 = SimpleNamespace(GetUserDefaultUILanguage=lambda: langid)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=kernel32), raising=False)
    assert detect_system_language() == expected
