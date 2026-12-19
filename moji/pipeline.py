"""End-to-end local transcription pipeline and output writing."""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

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


def _create_output_temporary(directory: Path) -> tuple[Path, int]:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(100):
        temporary_path = directory / f"moji-output-{uuid.uuid4().hex}.tmp"
        try:
            descriptor = os.open(temporary_path, flags, 0o666)
        except FileExistsError:
            continue
        return temporary_path, descriptor
    raise OSError("could not create a unique temporary output file")


def _write_output_temporarily(directory: Path, text: str) -> Path:
    temporary_path, descriptor = _create_output_temporary(directory)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temporary:
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise
    return temporary_path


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
    try:
        for kind, path in paths.items():
            staged.append((kind, path, _write_output_temporarily(directory, rendered[kind])))
        for _kind, path, temporary_path in staged:
            temporary_path.replace(path)
    except Exception:
        for _kind, _path, temporary_path in staged:
            temporary_path.unlink(missing_ok=True)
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
        engine = transcriber or Transcriber(model_path=model_path, vad_filter=vad_filter)

        def progress(fraction: float) -> None:
            if progress_callback:
                progress_callback(0.02 + (fraction * 0.98), "transcribing")

        transcript = engine.transcribe(wav_path, cancel_event=cancel_event, progress_callback=progress)
        output_paths = write_outputs(transcript, source, output_dir=output_dir)
        return PipelineResult(transcript=transcript, output_paths=output_paths)
    finally:
        if tempdir is not None:
            tempdir.cleanup()
