"""faster-whisper transcription wrapper with cooperative cancellation."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .constants import MODEL_COMPUTE_TYPE
from .formats import TranscriptSegment
from .media import probe_duration
from .paths import runtime_root


class ModelNotFoundError(RuntimeError):
    """Raised when the bundled/local faster-whisper model is unavailable."""


def default_model_path() -> Path:
    candidates = [
        runtime_root() / "models" / "faster-whisper-small",
        Path.cwd() / "models" / "faster-whisper-small",
    ]
    for candidate in candidates:
        if (candidate / "model.bin").is_file():
            return candidate
    raise ModelNotFoundError(
        "faster-whisper small model not found; download it before packaging as documented in README"
    )


class TranscriptionCancelled(Exception):
    """Raised when the user cancels transcription."""


@dataclass(frozen=True)
class TranscriptionResult:
    segments: list[TranscriptSegment]
    duration_seconds: float
    detected_language: str
    language_probability: float


class Transcriber:
    def __init__(self, model_path: str | Path | None = None):
        path = Path(model_path).expanduser() if model_path else default_model_path()
        if not path.is_dir() or not (path / "model.bin").is_file():
            raise ModelNotFoundError(f"local faster-whisper model directory not found: {path}")
        self.model_path = str(path.resolve())
        self._model = None
        self._model_lock = threading.Lock()

    def _load_model(self):
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    from faster_whisper import WhisperModel

                    self._model = WhisperModel(
                        self.model_path,
                        device="cpu",
                        compute_type=MODEL_COMPUTE_TYPE,
                    )
        return self._model

    def transcribe(
        self,
        wav_path: str | Path,
        cancel_event: threading.Event | None = None,
        progress_callback: Callable[[float], None] | None = None,
    ) -> TranscriptionResult:
        if cancel_event and cancel_event.is_set():
            raise TranscriptionCancelled()

        model = self._load_model()
        duration = probe_duration(wav_path)
        segments_iter, info = model.transcribe(
            str(wav_path),
            beam_size=5,
            vad_filter=True,
            word_timestamps=False,
        )
        segments: list[TranscriptSegment] = []
        for segment in segments_iter:
            if cancel_event and cancel_event.is_set():
                raise TranscriptionCancelled()
            segments.append(
                TranscriptSegment(
                    start=float(segment.start),
                    end=float(segment.end),
                    text=str(segment.text).strip(),
                )
            )
            if progress_callback and duration and duration > 0:
                progress_callback(min(0.99, max(0.0, float(segment.end) / duration)))

        if cancel_event and cancel_event.is_set():
            raise TranscriptionCancelled()
        if progress_callback:
            progress_callback(1.0)
        final_duration = duration if duration is not None else (segments[-1].end if segments else 0.0)
        return TranscriptionResult(
            segments=segments,
            duration_seconds=float(final_duration),
            detected_language=str(getattr(info, "language", "") or ""),
            language_probability=float(getattr(info, "language_probability", 0.0) or 0.0),
        )
