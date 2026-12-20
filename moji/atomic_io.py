"""Same-directory temporary-file writes followed by atomic replacement."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from pathlib import Path


def _create_temporary_file(directory: Path, suffix: str) -> tuple[Path, int]:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(100):
        temporary_path = directory / f"moji-output-{uuid.uuid4().hex}{suffix}"
        try:
            descriptor = os.open(temporary_path, flags, 0o666)
        except FileExistsError:
            continue
        return temporary_path, descriptor
    raise OSError("could not create a unique temporary output file")


def discard_temporary_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def write_text_to_temporary_file(directory: Path, text: str) -> Path:
    temporary_path, descriptor = _create_temporary_file(directory, ".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temporary:
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
    except Exception:
        discard_temporary_file(temporary_path)
        raise
    return temporary_path


def write_file_to_temporary_file(directory: Path, writer: Callable[[Path], None], *, suffix: str = ".tmp") -> Path:
    temporary_path, descriptor = _create_temporary_file(directory, suffix)
    os.close(descriptor)
    try:
        writer(temporary_path)
        with temporary_path.open("ab") as temporary:
            temporary.flush()
            os.fsync(temporary.fileno())
    except Exception:
        discard_temporary_file(temporary_path)
        raise
    return temporary_path


def _replace_temporary_file(temporary_path: Path, final_path: Path) -> None:
    try:
        temporary_path.replace(final_path)
    except Exception:
        discard_temporary_file(temporary_path)
        raise


def write_text_atomically(path: str | Path, text: str) -> None:
    final_path = Path(path)
    temporary_path = write_text_to_temporary_file(final_path.parent, text)
    _replace_temporary_file(temporary_path, final_path)


def write_file_atomically(path: str | Path, writer: Callable[[Path], None], *, suffix: str = ".tmp") -> None:
    final_path = Path(path)
    temporary_path = write_file_to_temporary_file(final_path.parent, writer, suffix=suffix)
    _replace_temporary_file(temporary_path, final_path)
