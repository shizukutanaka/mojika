import pytest

from moji.formats import TranscriptSegment, segments_to_srt, segments_to_txt, segments_to_vtt, timestamp_srt, timestamp_vtt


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
