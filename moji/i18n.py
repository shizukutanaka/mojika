"""Small dictionary-backed i18n layer. Add languages by adding one dictionary."""

from __future__ import annotations

from .constants import APP_NAME, DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": f"{APP_NAME} — Local Transcription",
        "drop_prompt": "Drop an audio or video file here",
        "drop_subtitle": "mp3 / wav / m4a / mp4 / mov / webm",
        "open_file": "Open file…",
        "ready": "Ready. Files are transcribed locally on this device.",
        "transcribing": "Transcribing locally…",
        "converting": "Converting audio…",
        "cancel": "Cancel",
        "cancelled": "Transcription cancelled.",
        "success_title": "Transcription complete",
        "success_detail": "TXT, SRT, and VTT files were saved next to the source file.",
        "cloud_value": "Cloud per-minute transcription would cost about {cost} for this audio.",
        "support_prompt": "If this saved you time or money, you can support the project with any amount.",
        "support_button": "Support with any amount",
        "copy": "Copy text",
        "copied": "Copied to clipboard.",
        "error": "Error: {message}",
        "invalid_file": "Choose a supported audio or video file.",
        "missing_file": "The selected file does not exist.",
        "no_store_url": "Payment link is not configured.",
        "language": "Language",
        "progress_percent": "{percent:.0f}%",
    },
    "ja": {
        "app_title": f"{APP_NAME} — ローカル文字起こし",
        "drop_prompt": "音声・動画ファイルをここにドロップ",
        "drop_subtitle": "mp3 / wav / m4a / mp4 / mov / webm",
        "open_file": "ファイルを開く…",
        "ready": "準備完了。ファイルはこの端末内だけで文字起こしされます。",
        "transcribing": "端末内で文字起こし中…",
        "converting": "音声を変換中…",
        "cancel": "キャンセル",
        "cancelled": "文字起こしをキャンセルしました。",
        "success_title": "文字起こしが完了しました",
        "success_detail": "TXT・SRT・VTT を元ファイルと同じ場所に保存しました。",
        "cloud_value": "この音声をクラウドの分単位課金で文字起こしすると約 {cost} です。",
        "support_prompt": "時間や費用の節約になったら、任意の金額で応援できます。",
        "support_button": "任意の金額で応援する",
        "copy": "テキストをコピー",
        "copied": "クリップボードにコピーしました。",
        "error": "エラー: {message}",
        "invalid_file": "対応している音声・動画ファイルを選んでください。",
        "missing_file": "選択したファイルが存在しません。",
        "no_store_url": "支払いリンクは未設定です。",
        "language": "言語",
        "progress_percent": "{percent:.0f}%",
    },
}


class Translator:
    def __init__(self, language: str = DEFAULT_LANGUAGE):
        self.language = language if language in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE

    def set_language(self, language: str) -> None:
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError(f"unsupported language: {language}")
        self.language = language

    def t(self, key: str, **kwargs: object) -> str:
        template = TRANSLATIONS.get(self.language, {}).get(key)
        if template is None:
            template = TRANSLATIONS[DEFAULT_LANGUAGE].get(key, key)
        return template.format(**kwargs) if kwargs else template
