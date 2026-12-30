"""faster-whisper transcription wrapper with cooperative cancellation."""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .config import valid_vad_threshold
from .constants import MODEL_COMPUTE_TYPE
from .formats import TranscriptSegment, WordTiming
from .media import probe_duration
from .paths import executable_dir, runtime_root

MODEL_DIR_NAME = "faster-whisper-small"


class ModelNotFoundError(RuntimeError):
    """Raised when the bundled/local faster-whisper model is unavailable."""


def model_candidates() -> list[Path]:
    """Places the transcription model is looked for, in priority order.

    The packaged app ships without the model; the user places the model
    package's ``models`` folder next to the executable, so that location
    is searched explicitly instead of relying on the bundle root or the
    working directory happening to coincide with it.
    """
    candidates = [runtime_root() / "models" / MODEL_DIR_NAME]
    exe_dir = executable_dir()
    if exe_dir is not None:
        beside_exe = exe_dir / "models" / MODEL_DIR_NAME
        if beside_exe not in candidates:
            candidates.append(beside_exe)
    cwd_candidate = Path.cwd() / "models" / MODEL_DIR_NAME
    if cwd_candidate not in candidates:
        candidates.append(cwd_candidate)
    return candidates


def default_model_path() -> Path:
    candidates = model_candidates()
    for candidate in candidates:
        if (candidate / "model.bin").is_file():
            return candidate
    expected = candidates[1] if len(candidates) > 1 and executable_dir() is not None else candidates[0]
    raise ModelNotFoundError(
        "The transcription model is not installed. Place the 'models' folder "
        "from the Mojika model package next to the app — the model is expected at: "
        f"{expected}"
    )


class TranscriptionCancelled(Exception):
    """Raised when the user cancels transcription."""


def _optional_float(value: object) -> float | None:
    """Best-effort float for an engine-reported numeric value.

    Missing or non-finite values become None so callers can tell
    "not reported" apart from a real measurement.
    """
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _word_timings(segment: object) -> tuple[WordTiming, ...]:
    """Word timings from an engine segment, skipping unusable entries."""
    words: list[WordTiming] = []
    for word in getattr(segment, "words", None) or []:
        start = _optional_float(getattr(word, "start", None))
        end = _optional_float(getattr(word, "end", None))
        if start is None or end is None:
            continue
        words.append(WordTiming(start=start, end=end, word=str(getattr(word, "word", ""))))
    return tuple(words)


@dataclass(frozen=True)
class TranscriptionResult:
    segments: list[TranscriptSegment]
    duration_seconds: float
    detected_language: str
    language_probability: float


class Transcriber:
    def __init__(
        self,
        model_path: str | Path | None = None,
        *,
        compute_type: str = MODEL_COMPUTE_TYPE,
        beam_size: int = 5,
        vad_filter: bool = True,
        vad_threshold: float | None = None,
        cpu_threads: int = 0,
        num_workers: int = 1,
    ):
        if vad_threshold is not None and valid_vad_threshold(vad_threshold) is None:
            raise ValueError("vad_threshold must be a number between 0.0 and 1.0")
        path = Path(model_path).expanduser() if model_path else default_model_path()
        if not path.is_dir() or not (path / "model.bin").is_file():
            raise ModelNotFoundError(f"local faster-whisper model directory not found: {path}")
        self.model_path = str(path.resolve())
        self.compute_type = compute_type
        self.beam_size = beam_size
        self.vad_filter = vad_filter
        self.vad_threshold = valid_vad_threshold(vad_threshold)
        self.cpu_threads = cpu_threads
        self.num_workers = num_workers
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
                        compute_type=getattr(self, "compute_type", MODEL_COMPUTE_TYPE),
                        cpu_threads=getattr(self, "cpu_threads", 0),
                        num_workers=getattr(self, "num_workers", 1),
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
        # vad_parameters is passed only when a threshold was configured:
        # leaving it out entirely keeps the engine's own defaults, so the
        # unconfigured call is exactly the one from before this knob existed.
        vad_options: dict[str, object] = {}
        raw_threshold = getattr(self, "vad_threshold", None)
        threshold = valid_vad_threshold(raw_threshold)
        if raw_threshold is not None and threshold is None:
            raise ValueError("vad_threshold must be a number between 0.0 and 1.0")
        if threshold is not None:
            vad_options["vad_parameters"] = {"threshold": threshold}
        segments_iter, info = model.transcribe(
            str(wav_path),
            beam_size=getattr(self, "beam_size", 5),
            vad_filter=getattr(self, "vad_filter", True),
            **vad_options,
            # Word timings let the subtitle renderers split long segments
            # into readable cues on word boundaries; the segments also
            # keep the engine's per-segment confidence signals
            # (no_speech_prob / avg_logprob) so likely hallucinated
            # passages can be flagged instead of silently trusted.
            word_timestamps=True,
        )
        segments: list[TranscriptSegment] = []
        for segment in segments_iter:
            if cancel_event and cancel_event.is_set():
                raise TranscriptionCancelled()
            start = _optional_float(getattr(segment, "start", None))
            end = _optional_float(getattr(segment, "end", None))
            segments.append(
                TranscriptSegment(
                    start=start if start is not None else float("nan"),
                    end=end if end is not None else float("nan"),
                    text=str(segment.text).strip(),
                    words=_word_timings(segment),
                    no_speech_prob=_optional_float(getattr(segment, "no_speech_prob", None)),
                    avg_logprob=_optional_float(getattr(segment, "avg_logprob", None)),
                )
            )
            if progress_callback and duration and duration > 0 and end is not None:
                progress_callback(min(0.99, max(0.0, end / duration)))

        if cancel_event and cancel_event.is_set():
            raise TranscriptionCancelled()
        if progress_callback:
            progress_callback(1.0)
        final_duration = duration
        if final_duration is None:
            final_duration = 0.0
            for segment in reversed(segments):
                if math.isfinite(segment.end) and segment.end >= 0:
                    final_duration = segment.end
                    break
        language_probability = _optional_float(getattr(info, "language_probability", None))
        return TranscriptionResult(
            segments=segments,
            duration_seconds=float(final_duration),
            detected_language=str(getattr(info, "language", "") or ""),
            language_probability=language_probability if language_probability is not None else 0.0,
        )
