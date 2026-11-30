"""Input validation and fixed-argument ffmpeg/ffprobe helpers."""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .constants import SUPPORTED_EXTENSIONS
from .paths import runtime_root


class MediaError(Exception):
    """Raised when media input or conversion is invalid."""


class ConversionCancelled(Exception):
    """Raised when conversion is cancelled before transcription starts."""


def validate_input_file(path: str | Path) -> Path:
    candidate = Path(path).expanduser()
    if not candidate.exists():
        raise MediaError("missing_file")
    if not candidate.is_file():
        raise MediaError("invalid_file")
    if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise MediaError("invalid_file")
    try:
        if candidate.stat().st_size <= 0:
            raise MediaError("invalid_file")
    except OSError as exc:
        raise MediaError("invalid_file") from exc
    return candidate.resolve()


def _binary_names(base: str) -> list[str]:
    return [f"{base}.exe", base] if os.name == "nt" else [base]


def find_media_binary(base: str) -> str:
    """Find a bundled binary first, then PATH. Returns a binary path/name only."""
    bundle_root = runtime_root()
    for name in _binary_names(base):
        for relative in (Path("bin") / name, Path(base) / name):
            candidate = bundle_root / relative
            if candidate.is_file():
                return str(candidate)
    found = shutil.which(base)
    if found:
        return found
    raise MediaError(f"{base} not found")


def probe_duration(path: str | Path) -> float | None:
    try:
        ffprobe = find_media_binary("ffprobe")
        completed = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired, MediaError):
        return None
    if completed.returncode != 0:
        return None
    try:
        duration = float(completed.stdout.strip())
    except ValueError:
        return None
    return duration if math.isfinite(duration) and duration >= 0 else None


def convert_to_wav16k(
    input_path: str | Path,
    work_dir: str | Path | None = None,
    cancel_event=None,
) -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    """Convert media to mono 16 kHz WAV using a fixed argv list (never a shell).

    Returns (wav_path, temporary_directory). The caller owns and must clean up the
    TemporaryDirectory object when one is returned.
    """
    source = validate_input_file(input_path)
    owned_tempdir = None
    if work_dir is None:
        owned_tempdir = tempfile.TemporaryDirectory(prefix="moji-")
        output_dir = Path(owned_tempdir.name)
    else:
        output_dir = Path(work_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "moji-input-16k.wav"
    ffmpeg = find_media_binary("ffmpeg")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_path),
    ]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError as exc:
        raise MediaError(str(exc)) from exc

    while True:
        try:
            _stdout, stderr = process.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if cancel_event and cancel_event.is_set():
                process.kill()
                process.communicate()
                raise ConversionCancelled()

    if process.returncode != 0 or not output_path.is_file():
        message = stderr.strip() or "ffmpeg conversion failed"
        raise MediaError(message)
    return output_path, owned_tempdir
