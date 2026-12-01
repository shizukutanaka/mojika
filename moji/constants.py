"""Product-wide constants. The final product name can be changed here only."""

APP_NAME = "Mojika"
APP_VERSION = "0.1.0"

MODEL_SIZE = "small"
MODEL_COMPUTE_TYPE = "int8"
DEFAULT_MODEL_REPO = "Systran/faster-whisper-small"

CLOUD_RATE_USD_PER_MINUTE = 0.25  # Rev per-minute benchmark from the product spec.
USD_JPY_RATE = 150.0  # Fixed display conversion rate; update before release if needed.

CONFIG_FILE_NAME = "moji_config.json"
DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = (
    "en",
    "ja",
    "es",
    "pt",
    "fr",
    "de",
    "it",
    "nl",
    "pl",
    "ru",
    "uk",
    "tr",
    "ar",
    "hi",
    "zh",
    "zh-Hant",
    "ko",
    "th",
    "vi",
    "id",
)
SUPPORTED_EXTENSIONS = frozenset({".mp3", ".wav", ".m4a", ".mp4", ".mov", ".webm"})
