"""Unit tests for the evaluation metrics in eval/metrics.py.

These tests pin the scoring functions only; they do not load the
transcription model. The evaluation set itself is run with
eval/run_eval.py (see eval/README.md).
"""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "eval_metrics", Path(__file__).resolve().parent.parent / "eval" / "metrics.py"
)
metrics = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(metrics)


def test_normalize_folds_case_punctuation_and_width():
    assert metrics.normalize("Hello, World!") == "helloworld"
    assert metrics.normalize("Ｈｅｌｌｏ　ワールド") == "helloわーるど"


def test_normalize_folds_katakana_to_hiragana():
    assert metrics.normalize("リンゴとバナナ") == "りんごとばなな"
    assert metrics.normalize("文字起こし") == "文字起こし"


def test_edit_distance_basics():
    assert metrics.edit_distance("", "") == 0
    assert metrics.edit_distance("abc", "abc") == 0
    assert metrics.edit_distance("abc", "abd") == 1
    assert metrics.edit_distance("", "abcd") == 4
    assert metrics.edit_distance("kitten", "sitting") == 3


def test_character_error_rate_perfect_and_empty():
    assert metrics.character_error_rate("Hello world.", "hello world") == 0.0
    assert metrics.character_error_rate("", "") == 0.0
    assert metrics.character_error_rate("", "noise") == 1.0


def test_character_error_rate_katakana_variant_is_not_an_error():
    assert metrics.character_error_rate("キーワードはりんごです", "キーワードはリンゴです") == 0.0


def test_character_error_rate_partial():
    cer = metrics.character_error_rate("あいうえお", "あいうえか")
    assert 0.0 < cer < 0.5


def _sentences():
    return [
        {"text": "The keyword is apple.", "markers": ["apple"]},
        {"text": "The keyword is banana.", "markers": ["banana"]},
        {"text": "The keyword is cherry.", "markers": ["cherry"]},
    ]


def test_boundary_check_all_present_once():
    result = metrics.check_boundary(
        _sentences(), "The keyword is apple. The keyword is banana. The keyword is cherry."
    )
    assert result["missing"] == []
    assert result["repeated"] == []
    assert 0.9 < result["length_ratio"] < 1.1


def test_boundary_check_detects_drop():
    result = metrics.check_boundary(_sentences(), "The keyword is apple. The keyword is cherry.")
    assert result["missing"] == [1]
    assert result["repeated"] == []


def test_boundary_check_detects_drops_at_either_file_edge():
    sentences = _sentences()
    assert metrics.check_boundary(sentences, "The keyword is banana. The keyword is cherry.")["missing"] == [0]
    assert metrics.check_boundary(sentences, "The keyword is apple. The keyword is banana.")["missing"] == [2]


def test_boundary_check_detects_repetition_loop():
    result = metrics.check_boundary(
        _sentences(),
        "The keyword is apple. The keyword is banana. The keyword is banana. "
        "The keyword is banana. The keyword is cherry.",
    )
    assert result["missing"] == []
    assert result["repeated"] == [1]
    assert result["length_ratio"] > 1.3


def test_summarize_nonspeech_counts_flagged_and_unflagged():
    from types import SimpleNamespace

    segments = [
        SimpleNamespace(text="invented over music", likely_not_speech=True),
        SimpleNamespace(text="  ", likely_not_speech=False),
        SimpleNamespace(text="presented as real", likely_not_speech=False),
        SimpleNamespace(text="", likely_not_speech=True),
    ]
    result = metrics.summarize_nonspeech(segments)
    assert result["text_segments"] == 2
    assert result["flagged"] == 1
    assert result["unflagged_text"] == ["presented as real"]


def test_summarize_nonspeech_empty_output_is_clean():
    assert metrics.summarize_nonspeech([]) == {
        "text_segments": 0,
        "flagged": 0,
        "unflagged_text": [],
    }


def test_boundary_check_marker_variants_and_overlap():
    sentences = [{"text": "キーワードはぶどうです", "markers": ["ぶどう", "葡萄"]}]
    assert metrics.check_boundary(sentences, "キーワードはブドウです")["missing"] == []
    assert metrics.check_boundary(sentences, "キーワードは葡萄です")["missing"] == []
    # A short variant contained in a longer one must not double count.
    sentences = [{"text": "marker", "markers": ["art", "marker art"]}]
    result = metrics.check_boundary(sentences, "marker art")
    assert result["missing"] == []
    assert result["repeated"] == []


def test_character_error_stats_counts_units_and_errors():
    stats = metrics.character_error_stats("あいうえお", "あいうえか")
    assert stats["reference_units"] == 5
    assert stats["errors"] == 1
    assert stats["cer"] == 0.2


def test_word_error_rate_english_perfect_and_substitution():
    assert metrics.word_error_rate("Hello, world again", "hello world again", "en") == 0.0
    assert metrics.word_error_rate("hello world again", "hello moon again", "en") == 1 / 3


def test_word_error_stats_english_count_tokens():
    stats = metrics.word_error_stats("hello world again", "hello brave world again", "en")
    assert stats["reference_units"] == 3
    assert stats["hypothesis_units"] == 4
    assert stats["errors"] == 1
    assert stats["wer"] == 1 / 3


def test_word_error_rate_japanese_perfect_and_punctuation_variant():
    assert metrics.word_error_rate("今日は良い天気です", "今日は良い天気です", "ja") == 0.0
    assert metrics.word_error_rate("今日は良い天気です", "今日は、良い天気です。", "ja") == 0.0


def test_word_error_rate_japanese_detects_changed_content():
    wer = metrics.word_error_rate("今日は良い天気です", "明日は良い天気です", "ja")
    assert wer > 0.0


def test_word_error_stats_japanese_use_token_units_not_characters():
    stats = metrics.word_error_stats("今日は良い天気です", "今日は良い天気です", "ja")
    assert 0 < stats["reference_units"] < len("今日は良い天気です")
    assert stats["errors"] == 0
