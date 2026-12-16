from pathlib import Path

from moji.formats import TranscriptSegment, WordTiming
from moji.pipeline import write_outputs
from moji.transcriber import TranscriptionResult


def test_write_outputs_creates_txt_srt_vtt_without_overwrite(tmp_path: Path):
    source = tmp_path / "sample.wav"
    source.write_bytes(b"wav")
    result = TranscriptionResult(
        segments=[TranscriptSegment(0, 1, "hello")],
        duration_seconds=1,
        detected_language="en",
        language_probability=0.9,
    )
    first = write_outputs(result, source)
    second = write_outputs(result, source)
    assert set(first) == {"txt", "srt", "vtt"}
    assert first["txt"].name == "sample.txt"
    assert second["txt"].name == "sample_1.txt"
    assert first["txt"].read_text(encoding="utf-8") == "hello\n"
    assert first["srt"].read_text(encoding="utf-8").startswith("1\n00:00:00,000")
    assert first["vtt"].read_text(encoding="utf-8").startswith("WEBVTT")


def test_write_outputs_passes_detected_language_to_subtitle_renderers(tmp_path: Path):
    source = tmp_path / "japanese.wav"
    source.write_bytes(b"wav")
    word_texts = ("今日は", "良い", "天気ですね。", "明日も", "良い", "天気に", "なるでしょう。")
    words = tuple(WordTiming(i * 0.6, (i + 1) * 0.6, text) for i, text in enumerate(word_texts))
    result = TranscriptionResult(
        segments=[TranscriptSegment(0.0, 4.2, "".join(word_texts), words=words)],
        duration_seconds=4.2,
        detected_language="ja",
        language_probability=0.95,
    )

    paths = write_outputs(result, source)
    expected = "今日は良い天気ですね。\n明日も良い天気になるでしょう。"
    assert expected in paths["srt"].read_text(encoding="utf-8")
    assert expected in paths["vtt"].read_text(encoding="utf-8")
    assert "\n" not in paths["txt"].read_text(encoding="utf-8").strip()
