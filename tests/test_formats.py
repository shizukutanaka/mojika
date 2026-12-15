import pytest

from dataclasses import asdict, fields

from moji.formats import (
    TranscriptSegment,
    WordTiming,
    segments_to_srt,
    segments_to_txt,
    segments_to_vtt,
    split_segment_cues,
    timestamp_srt,
    timestamp_vtt,
)


def sample_segments():
    return [
        TranscriptSegment(0.0, 1.5, " Hello world. "),
        TranscriptSegment(61.25, 63.0, "Second line."),
    ]


def test_txt_generation():
    assert segments_to_txt(sample_segments()) == "Hello world.\nSecond line.\n"


def test_srt_generation_exact():
    assert segments_to_srt(sample_segments()) == (
        "1\n"
        "00:00:00,000 --> 00:00:01,500\n"
        "Hello world.\n"
        "\n"
        "2\n"
        "00:01:01,250 --> 00:01:03,000\n"
        "Second line.\n"
    )


def test_vtt_generation_exact():
    assert segments_to_vtt(sample_segments()) == (
        "WEBVTT\n"
        "\n"
        "00:00:00.000 --> 00:00:01.500\n"
        "Hello world.\n"
        "\n"
        "00:01:01.250 --> 00:01:03.000\n"
        "Second line.\n"
    )


def test_empty_segments():
    assert segments_to_txt([]) == ""
    assert segments_to_srt([]) == ""
    assert segments_to_vtt([]) == "WEBVTT\n\n"


def test_vtt_escapes_cue_text_markup_characters():
    segments = [TranscriptSegment(0.0, 1.0, "Fish & Chips <b>bold</b> 1 < 2 --> end")]

    assert segments_to_vtt(segments) == (
        "WEBVTT\n"
        "\n"
        "00:00:00.000 --> 00:00:01.000\n"
        "Fish &amp; Chips &lt;b&gt;bold&lt;/b&gt; 1 &lt; 2 --&gt; end\n"
    )


def test_timestamps_clamp_negative_and_round_milliseconds():
    assert timestamp_srt(-1) == "00:00:00,000"
    assert timestamp_vtt(3661.2345) == "01:01:01.234"


def test_srt_skips_invalid_cue_ranges_but_keeps_valid_cues():
    segments = [
        TranscriptSegment(0.0, 1.0, "valid"),
        TranscriptSegment(5.0, 2.0, "reversed range"),
        TranscriptSegment(3.0, 3.0, "zero width"),
        TranscriptSegment(4.0, 5.0, "also valid"),
    ]
    assert segments_to_srt(segments) == (
        "1\n"
        "00:00:00,000 --> 00:00:01,000\n"
        "valid\n"
        "\n"
        "2\n"
        "00:00:04,000 --> 00:00:05,000\n"
        "also valid\n"
    )


def test_vtt_skips_invalid_cue_ranges_but_keeps_valid_cues():
    segments = [
        TranscriptSegment(5.0, 2.0, "reversed range"),
        TranscriptSegment(0.0, 1.0, "valid"),
    ]
    assert segments_to_vtt(segments) == (
        "WEBVTT\n"
        "\n"
        "00:00:00.000 --> 00:00:01.000\n"
        "valid\n"
    )


def test_subtitles_skip_nonfinite_timestamps_without_crashing():
    segments = [
        TranscriptSegment(float("nan"), 1.0, "nan start"),
        TranscriptSegment(0.0, float("inf"), "infinite end"),
        TranscriptSegment(0.0, 1.0, "valid"),
    ]
    srt = segments_to_srt(segments)
    vtt = segments_to_vtt(segments)
    assert "valid" in srt
    assert "valid" in vtt
    assert "nan start" not in srt
    assert "infinite end" not in srt
    assert "nan start" not in vtt
    assert "infinite end" not in vtt
    # The plain-text output is not a subtitle format and keeps every segment.
    assert segments_to_txt(segments) == "nan start\ninfinite end\nvalid\n"


def test_subtitles_skip_cues_that_become_zero_width_after_rounding_or_clamping():
    segments = [
        TranscriptSegment(1.0001, 1.0004, "zero width after rounding"),
        TranscriptSegment(-2.0, -1.0, "zero width after clamping"),
        TranscriptSegment(0.0, 1.0, "valid"),
    ]
    srt = segments_to_srt(segments)
    vtt = segments_to_vtt(segments)
    assert "zero width" not in srt
    assert "zero width" not in vtt
    assert "valid" in srt
    assert "valid" in vtt


def test_subtitles_skip_overflow_timestamps_without_crashing():
    segments = [
        TranscriptSegment(0.0, 1e308, "overflowing end"),
        TranscriptSegment(0.0, 1.0, "valid"),
    ]
    srt = segments_to_srt(segments)
    assert "overflowing end" not in srt
    assert "valid" in srt


def _words(count, start=0.0, step=1.0, template=" w{}"):
    return tuple(
        WordTiming(start + i * step, start + (i + 1) * step, template.format(i))
        for i in range(count)
    )


def _joined_words(words):
    return "".join(word.word for word in words).strip()


def test_confidence_flag_thresholds():
    def seg(**kwargs):
        return TranscriptSegment(0.0, 1.0, "text", **kwargs)

    assert seg().likely_not_speech is False
    assert seg(no_speech_prob=0.6).likely_not_speech is True
    assert seg(no_speech_prob=0.59).likely_not_speech is False
    assert seg(avg_logprob=-1.0).likely_not_speech is True
    assert seg(avg_logprob=-0.99).likely_not_speech is False
    # Either signal alone is enough; a good value on one does not clear
    # a bad value on the other.
    assert seg(no_speech_prob=0.9, avg_logprob=-0.2).likely_not_speech is True
    assert seg(no_speech_prob=0.1, avg_logprob=-1.4).likely_not_speech is True
    assert seg(no_speech_prob=0.1, avg_logprob=-0.2).likely_not_speech is False


def test_confidence_flag_is_materialized_in_structured_segment_data():
    segment = TranscriptSegment(0.0, 2.0, "invented over silence", no_speech_prob=0.95)

    assert "likely_not_speech" in {field.name for field in fields(TranscriptSegment)}
    assert asdict(segment)["likely_not_speech"] is True


def test_unflagged_segment_materializes_false_in_structured_segment_data():
    segment = TranscriptSegment(0.0, 2.0, "plain speech", no_speech_prob=0.05, avg_logprob=-0.2)

    assert asdict(segment)["likely_not_speech"] is False


def test_flagged_segment_text_is_kept_in_every_output():
    segments = [TranscriptSegment(0.0, 2.0, "invented over silence", no_speech_prob=0.95)]
    assert "invented over silence" in segments_to_txt(segments)
    assert "invented over silence" in segments_to_srt(segments)
    assert "invented over silence" in segments_to_vtt(segments)


def test_vtt_note_lists_flagged_ranges_and_srt_stays_plain():
    segments = [
        TranscriptSegment(0.0, 2.0, "real speech", no_speech_prob=0.05, avg_logprob=-0.3),
        TranscriptSegment(12.0, 15.5, "invented over music", no_speech_prob=0.9),
    ]
    vtt = segments_to_vtt(segments)
    assert "NOTE" in vtt
    assert "00:00:12.000-00:00:15.500" in vtt
    assert "00:00:00.000-00:00:02.000" not in vtt
    assert "invented over music" in vtt
    srt = segments_to_srt(segments)
    assert "NOTE" not in srt
    assert "invented over music" in srt
    # The plain-text output is verbatim: no flag markers are woven in.
    assert segments_to_txt(segments) == "real speech\ninvented over music\n"


def test_no_note_when_nothing_is_flagged():
    assert "NOTE" not in segments_to_vtt(sample_segments())


def test_srt_splits_long_segment_on_word_boundaries():
    words = _words(20)
    segment = TranscriptSegment(0.0, 20.0, _joined_words(words), words=words)
    srt = segments_to_srt([segment])
    blocks = srt.strip().split("\n\n")
    # 20 one-second words with a 7-second cap: cues of 7, 7 and 6 words.
    assert len(blocks) == 3
    assert blocks[0].startswith("1\n00:00:00,000 --> 00:00:07,000\nw0 w1 w2 w3 w4 w5 w6")
    assert blocks[1].startswith("2\n00:00:07,000 --> 00:00:14,000")
    assert blocks[2].startswith("3\n00:00:14,000 --> 00:00:20,000")
    assert "".join(f"w{i}" for i in range(20)) == "".join(
        word for block in blocks for word in block.splitlines()[2:] if word.strip()
    ).replace(" ", "")


def test_vtt_splits_long_segment_on_word_boundaries():
    words = _words(20)
    segment = TranscriptSegment(0.0, 20.0, _joined_words(words), words=words)
    vtt = segments_to_vtt([segment])
    assert vtt.count("-->") == 3
    assert "00:00:07.000 --> 00:00:14.000" in vtt


def test_cue_split_respects_character_limit():
    words = tuple(WordTiming(i * 0.1, (i + 1) * 0.1, " abcdefghij") for i in range(30))
    segment = TranscriptSegment(0.0, 3.0, _joined_words(words), words=words)
    cues = split_segment_cues(segment)
    assert len(cues) > 1
    assert all(len(cue.text) <= 84 for cue in cues)
    assert "".join(cue.text for cue in cues).replace(" ", "") == "abcdefghij" * 30


def test_cue_split_falls_back_to_segment_without_words():
    segment = TranscriptSegment(0.0, 30.0, "a very long segment without word timings")
    assert split_segment_cues(segment) == [segment]
    srt = segments_to_srt([segment])
    assert srt.count("-->") == 1
    assert "a very long segment without word timings" in srt


def test_cue_split_falls_back_when_timed_words_do_not_cover_segment_text():
    words = (WordTiming(0.0, 1.0, " Hello"), WordTiming(2.0, 3.0, " world"))
    segment = TranscriptSegment(0.0, 3.0, "Hello missing world", words=words)

    assert split_segment_cues(segment) == [segment]
    srt = segments_to_srt([segment])
    assert srt.count("-->") == 1
    assert "Hello missing world" in srt


def test_txt_output_is_identical_with_and_without_word_timings():
    words = tuple(WordTiming(i, i + 1, f" w{i}") for i in range(9))
    text = _joined_words(words)
    timed = TranscriptSegment(0.0, 9.0, text, words=words)
    untimed = TranscriptSegment(0.0, 9.0, text)

    assert segments_to_txt([timed]) == segments_to_txt([untimed]) == text + "\n"


def test_cue_split_falls_back_when_word_times_are_unusable():
    segment = TranscriptSegment(
        0.0,
        5.0,
        "kept whole",
        words=(WordTiming(float("nan"), float("inf"), " junk"), WordTiming(2.0, 1.0, "")),
    )
    assert split_segment_cues(segment) == [segment]


def test_cue_split_never_loses_text_to_unusable_word_ranges():
    # Every word has a zero-width range, so no split cue is usable on its
    # own; the splitter must fall back rather than emit cues the
    # renderers would skip.
    words = tuple(WordTiming(1.0, 1.0, f" w{i}") for i in range(10))
    segment = TranscriptSegment(0.0, 9.0, "segment text", words=words)
    cues = split_segment_cues(segment)
    assert cues == [segment]
    assert "segment text" in segments_to_srt([segment])


def test_cue_split_merges_zero_width_words_into_neighbouring_cue():
    words = (
        WordTiming(0.0, 3.0, " start"),
        WordTiming(3.0, 3.0, " stuck"),
        WordTiming(3.0, 6.0, " end"),
    )
    segment = TranscriptSegment(0.0, 6.0, _joined_words(words), words=words)
    cues = split_segment_cues(segment)
    assert len(cues) == 1
    assert cues[0].text == "start stuck end"
    assert (cues[0].start, cues[0].end) == (0.0, 6.0)


def test_split_cues_inherit_confidence_flag():
    words = _words(20)
    segment = TranscriptSegment(0.0, 20.0, _joined_words(words), words=words, avg_logprob=-1.5)
    cues = split_segment_cues(segment)
    assert len(cues) == 3
    assert all(cue.likely_not_speech for cue in cues)
    vtt = segments_to_vtt([segment])
    assert vtt.count("NOTE") == 1
    assert "00:00:00.000-00:00:07.000" in vtt
