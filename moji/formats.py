"""Pure formatting functions for transcript text and subtitle files."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from html import escape
from typing import Iterable

from .constants import (
    AVG_LOGPROB_THRESHOLD,
    NO_SPEECH_PROB_THRESHOLD,
    SUBTITLE_MAX_CUE_CHARS,
    SUBTITLE_MAX_CUE_SECONDS,
)


@dataclass(frozen=True)
class WordTiming:
    """One word with its time range, as reported by the engine."""

    start: float
    end: float
    word: str


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    words: tuple[WordTiming, ...] = ()
    no_speech_prob: float | None = None
    avg_logprob: float | None = None
    likely_not_speech: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        """Materialize the advisory not-speech flag on the structured data.

        The engine's confidence signals mark segments that are likely not
        speech (silence, music or noise that Whisper filled with invented
        text). The text is kept in every output; the stored boolean exists
        so structured consumers do not need to reimplement the threshold
        logic. Segments without confidence data are never flagged.
        """
        object.__setattr__(self, "likely_not_speech", self._confidence_indicates_not_speech())

    def _confidence_indicates_not_speech(self) -> bool:
        if self.no_speech_prob is not None and self.no_speech_prob >= NO_SPEECH_PROB_THRESHOLD:
            return True
        if self.avg_logprob is not None and self.avg_logprob <= AVG_LOGPROB_THRESHOLD:
            return True
        return False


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


def _usable_words(segment: TranscriptSegment) -> list[WordTiming]:
    """The segment's word timings that can anchor a subtitle cue.

    Words with non-finite times or no visible text are dropped; the words
    keep their text even when their own range is degenerate, because the
    cue built around them takes its range from its usable neighbours.
    """
    words: list[WordTiming] = []
    for word in segment.words:
        try:
            start = float(word.start)
            end = float(word.end)
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(start) and math.isfinite(end)):
            continue
        text = str(word.word)
        if not text.strip():
            continue
        words.append(WordTiming(start=start, end=end, word=text))
    return words


def _cue_from_words(segment: TranscriptSegment, words: list[WordTiming]) -> TranscriptSegment:
    text = "".join(word.word for word in words).strip()
    return TranscriptSegment(
        start=min(word.start for word in words),
        end=max(word.end for word in words),
        text=text,
        words=tuple(words),
        no_speech_prob=segment.no_speech_prob,
        avg_logprob=segment.avg_logprob,
    )


def _merge_cues(first: TranscriptSegment, second: TranscriptSegment) -> TranscriptSegment:
    if first.words and second.words:
        return _cue_from_words(first, list(first.words) + list(second.words))
    return TranscriptSegment(
        start=min(first.start, second.start),
        end=max(first.end, second.end),
        text=first.text + second.text,
        no_speech_prob=first.no_speech_prob,
        avg_logprob=first.avg_logprob,
    )


def _word_text_matches_segment(segment: TranscriptSegment, words: list[WordTiming]) -> bool:
    return "".join(word.word for word in words).strip() == segment.text.strip()


def split_segment_cues(
    segment: TranscriptSegment,
    max_seconds: float = SUBTITLE_MAX_CUE_SECONDS,
    max_chars: int = SUBTITLE_MAX_CUE_CHARS,
) -> list[TranscriptSegment]:
    """Split one segment into subtitle cues on word boundaries.

    A cue is closed before the word that would push it past the duration
    or character limit (a single word longer than a limit forms its own
    cue). When the segment carries no usable word timings, or the timed
    words do not reproduce the segment text exactly, the segment itself is
    returned unchanged, so subtitle output degrades to the historical
    segment-per-cue behaviour rather than losing untimed words. No cue
    text is ever dropped: a cue whose time range is unusable is merged
    into a neighbour instead of being left for the renderers to skip.
    """
    words = _usable_words(segment)
    if not words or not _word_text_matches_segment(segment, words):
        return [segment]
    groups: list[list[WordTiming]] = []
    current: list[WordTiming] = []
    current_chars = 0
    for word in words:
        if current:
            start = min(w.start for w in current)
            end = max(max(w.end for w in current), word.end)
            if end - start > max_seconds or current_chars + len(word.word) > max_chars:
                groups.append(current)
                current = []
                current_chars = 0
        current.append(word)
        current_chars += len(word.word)
    if current:
        groups.append(current)
    cues = [_cue_from_words(segment, group) for group in groups]
    repaired: list[TranscriptSegment] = []
    pending: TranscriptSegment | None = None
    for cue in cues:
        if pending is not None:
            cue = _merge_cues(pending, cue)
            pending = None
        if _is_valid_cue(cue):
            repaired.append(cue)
        else:
            pending = cue
    if pending is not None:
        if repaired:
            repaired[-1] = _merge_cues(repaired[-1], pending)
        else:
            return [segment]
    return repaired or [segment]


def _expand_cues(segments: Iterable[TranscriptSegment]) -> list[TranscriptSegment]:
    cues: list[TranscriptSegment] = []
    for segment in segments:
        cues.extend(split_segment_cues(segment))
    return cues


def segments_to_txt(segments: Iterable[TranscriptSegment]) -> str:
    lines = [segment.text.strip() for segment in segments if segment.text.strip()]
    return "\n".join(lines) + ("\n" if lines else "")


def segments_to_srt(segments: Iterable[TranscriptSegment]) -> str:
    blocks = []
    index = 0
    for cue in _expand_cues(segments):
        text = cue.text.strip()
        if not text or not _is_valid_cue(cue):
            continue
        index += 1
        blocks.append(
            f"{index}\n"
            f"{timestamp_srt(cue.start)} --> {timestamp_srt(cue.end)}\n"
            f"{text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _vtt_flag_note(flagged: list[TranscriptSegment]) -> str:
    """A WebVTT comment block naming the flagged cue ranges.

    NOTE blocks are part of the WebVTT format and are ignored by
    players, so this surfaces the "likely not speech" flag inside the
    subtitle file without changing any cue. (SRT has no comment form,
    and the plain-text output stays verbatim, so neither carries the
    flag; it always remains available on the segment data itself.)
    """
    shown = flagged[:20]
    ranges = ", ".join(f"{timestamp_vtt(cue.start)}-{timestamp_vtt(cue.end)}" for cue in shown)
    suffix = f" and {len(flagged) - len(shown)} more" if len(flagged) > len(shown) else ""
    return (
        "NOTE\n"
        "Cues flagged as likely not speech (engine confidence below threshold; "
        f"text kept, verify before trusting): {ranges}{suffix}"
    )


def segments_to_vtt(segments: Iterable[TranscriptSegment]) -> str:
    cues = []
    flagged: list[TranscriptSegment] = []
    for cue in _expand_cues(segments):
        text = cue.text.strip()
        if not text or not _is_valid_cue(cue):
            continue
        cues.append(f"{timestamp_vtt(cue.start)} --> {timestamp_vtt(cue.end)}\n{escape(text, quote=False)}")
        if cue.likely_not_speech:
            flagged.append(cue)
    parts = []
    if flagged and cues:
        parts.append(_vtt_flag_note(flagged))
    parts.extend(cues)
    return "WEBVTT\n\n" + ("\n\n".join(parts) + "\n" if parts else "")
