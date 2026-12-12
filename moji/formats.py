"""Pure formatting functions for transcript text and subtitle files."""

from __future__ import annotations

import math
from dataclasses import dataclass
from html import escape
from typing import Iterable


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str


def _milliseconds(seconds: float) -> int:
    return max(0, int(round(float(seconds) * 1000.0)))


def timestamp_srt(seconds: float) -> str:
    ms = _milliseconds(seconds)
    hours, remainder = divmod(ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def timestamp_vtt(seconds: float) -> str:
    return timestamp_srt(seconds).replace(",", ".")


def _is_valid_cue(segment: TranscriptSegment) -> bool:
    """A cue is usable only if its time range is finite and positive.

    A non-finite timestamp would raise inside _milliseconds and abort the
    whole export; a reversed or zero-width range is written out but silently
    dropped by subtitle players, so the text would vanish from the subtitles
    while remaining in the plain-text output. Such segments are skipped for
    subtitle output only (the text output keeps every segment).
    """
    try:
        start = float(segment.start)
        end = float(segment.end)
        if not (math.isfinite(start) and math.isfinite(end)):
            return False
        return _milliseconds(end) > _milliseconds(start)
    except (TypeError, ValueError, OverflowError):
        return False


def segments_to_txt(segments: Iterable[TranscriptSegment]) -> str:
    lines = [segment.text.strip() for segment in segments if segment.text.strip()]
    return "\n".join(lines) + ("\n" if lines else "")


def segments_to_srt(segments: Iterable[TranscriptSegment]) -> str:
    blocks = []
    index = 0
    for segment in segments:
        text = segment.text.strip()
        if not text or not _is_valid_cue(segment):
            continue
        index += 1
        blocks.append(
            f"{index}\n"
            f"{timestamp_srt(segment.start)} --> {timestamp_srt(segment.end)}\n"
            f"{text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def segments_to_vtt(segments: Iterable[TranscriptSegment]) -> str:
    cues = []
    for segment in segments:
        text = segment.text.strip()
        if not text or not _is_valid_cue(segment):
            continue
        cues.append(f"{timestamp_vtt(segment.start)} --> {timestamp_vtt(segment.end)}\n{escape(text, quote=False)}")
    return "WEBVTT\n\n" + ("\n\n".join(cues) + "\n" if cues else "")
