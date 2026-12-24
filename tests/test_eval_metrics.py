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


def test_omission_identical_text_has_no_omission():
    text = "a" * 40 + "b" * 40
    assert metrics.longest_omission_run(text, text) == 0
    assert metrics.count_long_omissions(text, text) == 0


def test_omission_empty_hypothesis_is_one_run():
    reference = "a" * 40
    assert metrics.longest_omission_run(reference, "") == 40
    assert metrics.count_long_omissions(reference, "") == 1
    assert metrics.count_long_omissions("short", "") == 0


def test_omission_dropped_middle_block_counts_once():
    reference = "a" * 35 + "b" * 35 + "c" * 35
    hypothesis = "a" * 35 + "c" * 35
    assert metrics.longest_omission_run(reference, hypothesis) == 35
    assert metrics.count_long_omissions(reference, hypothesis) == 1


def test_omission_short_drop_is_below_the_long_threshold():
    reference = "a" * 35 + "b" * 5 + "c" * 35
    hypothesis = "a" * 35 + "c" * 35
    assert metrics.longest_omission_run(reference, hypothesis) == 5
    assert metrics.count_long_omissions(reference, hypothesis) == 0
    assert metrics.count_long_omissions(reference, hypothesis, min_run=5) == 1


def test_omission_two_separate_drops_count_twice():
    reference = "a" * 35 + "b" * 35 + "c" * 35 + "d" * 35
    hypothesis = "a" * 35 + "c" * 35
    assert metrics.longest_omission_run(reference, hypothesis) == 35
    assert metrics.count_long_omissions(reference, hypothesis) == 2


def test_omission_substitutions_are_not_omissions():
    assert metrics.longest_omission_run("a" * 40, "b" * 40) == 0
    assert metrics.count_long_omissions("a" * 40, "b" * 40) == 0


def test_omission_repetition_does_not_create_an_omission():
    reference = "a" * 35 + "b" * 35
    hypothesis = "a" * 35 + "b" * 35 + "b" * 35
    assert metrics.longest_omission_run(reference, hypothesis) == 0
    assert metrics.count_long_omissions(reference, hypothesis) == 0


def test_omission_rejects_invalid_min_run():
    import pytest

    with pytest.raises(ValueError):
        metrics.count_long_omissions("abc", "abc", min_run=0)


def test_boundary_check_reports_long_omission_for_dropped_sentence():
    sentences = [
        {"text": "a" * 35 + " apple", "markers": ["apple"]},
        {"text": "b" * 35 + " banana", "markers": ["banana"]},
        {"text": "c" * 35 + " cherry", "markers": ["cherry"]},
    ]
    result = metrics.check_boundary(
        sentences, "a" * 35 + " apple " + "c" * 35 + " cherry"
    )
    assert result["missing"] == [1]
    assert result["long_omissions"] == 1
    assert result["longest_omission"] == 41


def test_boundary_check_clean_transcript_has_no_long_omission():
    sentences = [
        {"text": "a" * 35 + " apple", "markers": ["apple"]},
        {"text": "b" * 35 + " banana", "markers": ["banana"]},
    ]
    result = metrics.check_boundary(
        sentences, "a" * 35 + " apple " + "b" * 35 + " banana"
    )
    assert result["long_omissions"] == 0
    assert result["longest_omission"] == 0


def test_omission_ambiguous_alignment_uses_the_conservative_minimum():
    # "aaa" vs "a": matching the middle "a" leaves two runs of 1, so no
    # run of 2 is forced; the measure must not report one.
    assert metrics.count_long_omissions("aaa", "a", min_run=2) == 0
    assert metrics.longest_omission_run("aaa", "a") == 1
    # "aab" vs "a": one run is forced, but a run of 2 is not.
    assert metrics.count_long_omissions("aab", "a", min_run=1) == 1
    assert metrics.longest_omission_run("aab", "a") == 1


def test_omission_repetitive_text_does_not_coalesce_runs():
    # 30 of 40 identical characters are missing, but the 10 matches can
    # be spread evenly through the reference, splitting the deletions
    # into runs of 3 — no long run is forced, so none is reported.
    assert metrics.count_long_omissions("a" * 40, "a" * 10) == 0
    assert metrics.longest_omission_run("a" * 40, "a" * 10) == 3


def test_omission_exactly_at_threshold_counts_and_one_below_does_not():
    reference_at = "a" * 35 + "b" * 30 + "c" * 35
    reference_below = "a" * 35 + "b" * 29 + "c" * 35
    hypothesis = "a" * 35 + "c" * 35
    assert metrics.count_long_omissions(reference_at, hypothesis) == 1
    assert metrics.count_long_omissions(reference_below, hypothesis) == 0
    assert metrics.longest_omission_run(reference_below, hypothesis) == 29


def test_omission_leading_and_trailing_runs():
    assert metrics.longest_omission_run("a" * 35 + "b" * 35, "b" * 35) == 35
    assert metrics.count_long_omissions("a" * 35 + "b" * 35, "b" * 35) == 1
    assert metrics.longest_omission_run("a" * 35 + "b" * 35, "a" * 35) == 35
    assert metrics.count_long_omissions("a" * 35 + "b" * 35, "a" * 35) == 1


def test_omission_exactly_at_size_limit_is_computed():
    reference = "a" * metrics.OMISSION_MAX_INPUT_CHARS
    assert metrics.longest_omission_run(reference, "") == metrics.OMISSION_MAX_INPUT_CHARS
    assert metrics.count_long_omissions(reference, "") == 1
    assert metrics.longest_omission_run("", reference) == 0
    assert metrics.count_long_omissions("", reference) == 0


def test_omission_over_size_limit_is_rejected_with_size_and_limit():
    import pytest

    oversized = "a" * (metrics.OMISSION_MAX_INPUT_CHARS + 1)
    for pair in ((oversized, ""), ("", oversized)):
        for function in (metrics.longest_omission_run, metrics.count_long_omissions):
            with pytest.raises(ValueError) as excinfo:
                function(*pair)
            message = str(excinfo.value)
            assert f"reference={len(metrics.normalize(pair[0]))}" in message
            assert f"hypothesis={len(metrics.normalize(pair[1]))}" in message
            assert f"limit={metrics.OMISSION_MAX_INPUT_CHARS}" in message


def test_omission_uses_the_same_normalization_as_cer():
    assert metrics.longest_omission_run("Hello, World!", "hello world") == 0
    reference = "あ" * 35 + "い" * 35
    assert metrics.longest_omission_run(reference, "い" * 35) == 35
    assert metrics.count_long_omissions(reference, "イ" * 35) == 1


def test_boundary_check_sees_drop_inside_a_sentence_whose_marker_survives():
    sentences = [
        {"text": "apple " + "x" * 40, "markers": ["apple"]},
        {"text": "b" * 35 + " banana", "markers": ["banana"]},
    ]
    result = metrics.check_boundary(sentences, "apple " + "b" * 35 + " banana")
    assert result["missing"] == []
    assert result["long_omissions"] == 1
    assert result["longest_omission"] == 40
