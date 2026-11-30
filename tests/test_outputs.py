from pathlib import Path

from moji.formats import TranscriptSegment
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
