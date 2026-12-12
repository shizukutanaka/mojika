"""Product-wide constants. The final product name can be changed here only."""

APP_NAME = "Mojika"
APP_VERSION = "0.1.0"

MODEL_SIZE = "small"
MODEL_COMPUTE_TYPE = "int8"
DEFAULT_MODEL_REPO = "Systran/faster-whisper-small"

CLOUD_RATE_USD_PER_MINUTE = 0.25  # Rev per-minute benchmark from the product spec.
USD_JPY_RATE = 150.0  # Fixed display conversion rate; update before release if needed.

# Segment confidence flags. Whisper is known to invent plausible text over
# silence or music ("hallucination"); the engine reports two confidence
# signals per segment, and a segment at or beyond either bound is flagged
# as likely not speech. The bounds are the ones Whisper's own reference
# decoding uses (no_speech_threshold / logprob_threshold). Flags are
# advisory only: flagged text is never removed from any output.
NO_SPEECH_PROB_THRESHOLD = 0.6
AVG_LOGPROB_THRESHOLD = -1.0

# Subtitle cue splitting, applied when word timestamps are available: a
# cue is closed at a word boundary once it would exceed either limit
# (roughly two 42-character lines, a common subtitle readability guide).
SUBTITLE_MAX_CUE_SECONDS = 7.0
SUBTITLE_MAX_CUE_CHARS = 84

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
    "af",
    "am",
    "as",
    "az",
    "bg",
    "bn",
    "bs",
    "ca",
    "chr",
    "cs",
    "cy",
    "da",
    "el",
    "et",
    "eu",
    "fa",
    "fi",
    "fil",
    "ga",
    "gl",
    "gu",
    "ha",
    "he",
    "hr",
    "hu",
    "hy",
    "ig",
    "is",
    "ka",
    "kk",
    "km",
    "kn",
    "kok",
    "lb",
    "lo",
    "lt",
    "lv",
    "mi",
    "mk",
    "ml",
    "mn",
    "mr",
    "ms",
    "mt",
    "my",
    "nb",
    "ne",
    "nn",
    "nso",
    "or",
    "pa",
    "ps",
    "qu",
    "ro",
    "rw",
    "si",
    "sk",
    "sl",
    "sq",
    "sr",
    "st",
    "sv",
    "sw",
    "ta",
    "te",
    "tg",
    "tk",
    "tn",
    "tt",
    "ug",
    "ur",
    "uz",
    "xh",
    "yo",
    "zu",
)
SUPPORTED_EXTENSIONS = frozenset({".mp3", ".wav", ".m4a", ".mp4", ".mov", ".webm"})
