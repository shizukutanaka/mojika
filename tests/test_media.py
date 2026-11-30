from pathlib import Path

import pytest

from moji.media import MediaError, convert_to_wav16k, probe_duration, validate_input_file


def test_validate_rejects_missing_and_unsupported(tmp_path: Path):
    with pytest.raises(MediaError, match="missing_file"):
        validate_input_file(tmp_path / "missing.mp3")
    unsupported = tmp_path / "input.txt"
    unsupported.write_text("x", encoding="utf-8")
    with pytest.raises(MediaError, match="invalid_file"):
        validate_input_file(unsupported)


def test_validate_accepts_supported_file(tmp_path: Path):
    source = tmp_path / "input.wav"
    source.write_bytes(b"RIFF")
    assert validate_input_file(source) == source.resolve()


def test_ffmpeg_conversion_is_fixed_argument_and_outputs_16k_wav(tmp_path: Path):
    source = tmp_path / "tone.wav"
    # Create a valid WAV using ffmpeg itself; this is test setup, not application runtime input.
    import subprocess

    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.2", str(source)],
        check=True,
    )
    output, tempdir = convert_to_wav16k(source)
    try:
        assert output.name == "moji-input-16k.wav"
        assert output.is_file()
        duration = probe_duration(output)
        assert duration is not None
        assert 0.1 < duration < 0.5
    finally:
        if tempdir is not None:
            tempdir.cleanup()
