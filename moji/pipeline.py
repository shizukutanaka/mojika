"""End-to-end local transcription pipeline and output writing."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .atomic_io import discard_temporary_file, write_text_to_temporary_file
from .formats import segments_to_srt, segments_to_txt, segments_to_vtt
from .media import ConversionCancelled, convert_to_wav16k, validate_input_file
from .transcriber import Transcriber, TranscriptionCancelled, TranscriptionResult


@dataclass(frozen=True)
class PipelineResult:
    transcript: TranscriptionResult
    output_paths: dict[str, Path]


def _available_path(directory: Path, stem: str, suffix: str) -> Path:
    candidate = directory / f"{stem}{suffix}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


def write_outputs(result: TranscriptionResult, source_path: str | Path, output_dir: str | Path | None = None) -> dict[str, Path]:
    source = Path(source_path)
    directory = Path(output_dir) if output_dir is not None else source.parent
    directory.mkdir(parents=True, exist_ok=True)
    renderers = {
        "txt": lambda segments: segments_to_txt(segments),
        "srt": lambda segments: segments_to_srt(segments, language=result.detected_language),
        "vtt": lambda segments: segments_to_vtt(segments, language=result.detected_language),
    }
    rendered = {kind: renderer(result.segments) for kind, renderer in renderers.items()}
    paths = {kind: _available_path(directory, source.stem, f".{kind}") for kind in renderers}
    staged: list[tuple[str, Path, Path]] = []
    committed: list[tuple[Path, int, int]] = []
    try:
        for kind, path in paths.items():
            staged.append((kind, path, write_text_to_temporary_file(directory, rendered[kind])))
        for _kind, path, temporary_path in staged:
            identity = temporary_path.stat()
            temporary_path.replace(path)
            committed.append((path, identity.st_dev, identity.st_ino))
    except Exception:
        for path, device, inode in reversed(committed):
            try:
                current = path.stat()
                if (current.st_dev, current.st_ino) == (device, inode):
                    path.unlink()
            except OSError:
                pass
        for _kind, _path, temporary_path in staged:
            discard_temporary_file(temporary_path)
        raise
    return {kind: path for kind, path, _temporary_path in staged}


def transcribe_media_file(
    input_path: str | Path,
    output_dir: str | Path | None = None,
    model_path: str | Path | None = None,
    transcriber: Transcriber | None = None,
    cancel_event: threading.Event | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
    vad_filter: bool = True,
    vad_threshold: float | None = None,
) -> PipelineResult:
    source = validate_input_file(input_path)
    if progress_callback:
        progress_callback(0.0, "converting")
    try:
        wav_path, tempdir = convert_to_wav16k(source, cancel_event=cancel_event)
    except ConversionCancelled as exc:
        raise TranscriptionCancelled() from exc
    try:
        if progress_callback:
            progress_callback(0.02, "transcribing")
        engine = transcriber or Transcriber(
            model_path=model_path, vad_filter=vad_filter, vad_threshold=vad_threshold
        )

        def progress(fraction: float) -> None:
            if progress_callback:
                progress_callback(0.02 + (fraction * 0.98), "transcribing")

        transcript = engine.transcribe(wav_path, cancel_event=cancel_event, progress_callback=progress)
        output_paths = write_outputs(transcript, source, output_dir=output_dir)
        return PipelineResult(transcript=transcript, output_paths=output_paths)
    finally:
        if tempdir is not None:
            tempdir.cleanup()
