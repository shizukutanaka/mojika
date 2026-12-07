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
