"""Pure formatting functions for transcript text and subtitle files."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from html import escape
from typing import Iterable

from .constants import (
    AVG_LOGPROB_THRESHOLD,
    NO_SPEECH_PROB_THRESHOLD,
    SUBTITLE_DEFAULT_MAX_LINE_CHARS,
    SUBTITLE_MAX_CUE_SECONDS,
    SUBTITLE_MAX_LINES,
    SUBTITLE_MAX_LINE_CHARS_BY_LANGUAGE,
    SUBTITLE_MIN_CUE_SECONDS,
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


_SUBTITLE_BREAK_CHARS = frozenset("。、！？!?,.;；:：")
_CJK_LINE_CHARS = SUBTITLE_MAX_LINE_CHARS_BY_LANGUAGE["ja"]


def _max_line_chars(language: str | None, text: str) -> int:
    if language:
        normalized = language.lower()
        return SUBTITLE_MAX_LINE_CHARS_BY_LANGUAGE.get(
            normalized,
            SUBTITLE_MAX_LINE_CHARS_BY_LANGUAGE.get(normalized.split("-", 1)[0], SUBTITLE_DEFAULT_MAX_LINE_CHARS),
        )
    if any(
        "\u3040" <= char <= "\u30ff" or "\u4e00" <= char <= "\u9fff" or "\uac00" <= char <= "\ud7af"
        for char in text
    ):
        return _CJK_LINE_CHARS
    return SUBTITLE_DEFAULT_MAX_LINE_CHARS


def _group_stats(words: list[WordTiming], start: int, end: int) -> tuple[float, int]:
    group = words[start:end]
    duration = max(word.end for word in group) - min(word.start for word in group)
    chars = sum(len(word.word) for word in group)
    return duration, chars


def _ends_at_preferred_break(word: WordTiming) -> bool:
    return bool(word.word.strip().endswith(tuple(_SUBTITLE_BREAK_CHARS)))


def _split_word_groups(
    words: list[WordTiming],
    *,
    max_seconds: float,
    max_chars: int,
    min_seconds: float,
    max_line_chars: int,
) -> list[list[WordTiming]]:
    """Choose cue boundaries with the readability limits as hard constraints.

    The search first avoids cues shorter than the minimum display time,
    then avoids line breaks that cannot be placed at a word boundary,
    keeps the cue count low, and prefers boundaries at punctuation among
    otherwise equivalent choices. A single over-limit word remains a cue
    by itself, as before, because there is no word boundary at which it
    can be divided.
    """
    count = len(words)
    total_duration, total_chars = _group_stats(words, 0, count)
    if total_duration <= max_seconds and total_chars <= max_chars:
        return [words]

    best_cost: list[tuple[int, int, int, int] | None] = [None] * (count + 1)
    best_end = [count] * (count + 1)
    best_cost[count] = (0, 0, 0, 0)
    for start in range(count - 1, -1, -1):
        minimum_start = float("inf")
        maximum_end = float("-inf")
        chars = 0
        for end in range(start + 1, count + 1):
            word = words[end - 1]
            minimum_start = min(minimum_start, word.start)
            maximum_end = max(maximum_end, word.end)
            chars += len(word.word)
            duration = maximum_end - minimum_start
            over_limit = duration > max_seconds or chars > max_chars
            if over_limit and end > start + 1:
                break
            tail = best_cost[end]
            if tail is None:
                continue
            group_words = words[start:end]
            group_text = "".join(item.word for item in group_words).strip()
            hard_wrap = _wrap_two_lines_with_status(group_text, group_words, max_line_chars)[1]
            short_count = tail[0] + (1 if duration < min_seconds else 0)
            hard_wrap_count = tail[1] + (1 if hard_wrap else 0)
            cue_count = tail[2] + 1
            punctuation_breaks = tail[3] + (1 if _ends_at_preferred_break(words[end - 1]) else 0)
            cost = (short_count, hard_wrap_count, cue_count, -punctuation_breaks)
            if best_cost[start] is None or cost < best_cost[start] or (cost == best_cost[start] and end > best_end[start]):
                best_cost[start] = cost
                best_end[start] = end

    groups: list[list[WordTiming]] = []
    start = 0
    while start < count:
        end = best_end[start]
        groups.append(words[start:end])
        start = end
    return groups


def _word_boundary_positions(words: list[WordTiming], text: str) -> list[int]:
    raw = "".join(word.word for word in words)
    leading_trimmed = len(raw) - len(raw.lstrip())
    positions: list[int] = []
    raw_position = 0
    for word in words[:-1]:
        raw_position += len(word.word)
        position = raw_position - leading_trimmed
        if 0 < position < len(text):
            positions.append(position)
    return positions


def _newline_as_space(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")


def _wrap_two_lines_with_status(text: str, words: list[WordTiming], max_line_chars: int) -> tuple[str, bool]:
    """Wrap text, reporting whether a non-word-boundary fallback was needed."""
    text = _newline_as_space(text)
    words = [WordTiming(word.start, word.end, _newline_as_space(word.word)) for word in words]
    if len(text) <= max_line_chars:
        return text, False

    boundaries = _word_boundary_positions(words, text)
    candidates = []
    for position in boundaries:
        first = text[:position].rstrip()
        second = text[position:].lstrip()
        if not first or not second:
            continue
        if len(first) > max_line_chars or len(second) > max_line_chars:
            continue
        punctuation_rank = 0 if first[-1] in _SUBTITLE_BREAK_CHARS else 1
        candidates.append((punctuation_rank, abs(len(first) - len(second)), position, first, second))
    if candidates:
        _, _, _, first, second = min(candidates)
        return first + "\n" + second, False

    # A very long token can leave no usable word boundary. In that case
    # prefer a punctuation or whitespace break near the limit, and finally
    # break at the limit itself; inserting a newline never drops text.
    fallback_positions = [
        index + 1
        for index, char in enumerate(text)
        if char in _SUBTITLE_BREAK_CHARS or char.isspace()
    ]
    fallback_positions = [
        position for position in fallback_positions if 0 < position <= max_line_chars and len(text) - position <= max_line_chars
    ]
    if fallback_positions:
        position = min(fallback_positions, key=lambda item: (abs(item - max_line_chars), item))
    elif len(text) <= max_line_chars * 2:
        position = max_line_chars
    else:
        return text, True
    return text[:position].rstrip() + "\n" + text[position:].lstrip(), True


def _wrap_two_lines(text: str, words: list[WordTiming], max_line_chars: int) -> str:
    return _wrap_two_lines_with_status(text, words, max_line_chars)[0]


def _format_cue_lines(cue: TranscriptSegment, *, max_line_chars: int, max_lines: int) -> TranscriptSegment:
    if max_lines != 2 or not cue.words:
        return cue
    wrapped = _wrap_two_lines(cue.text, list(cue.words), max_line_chars)
    if wrapped == cue.text:
        return cue
    return TranscriptSegment(
        start=cue.start,
        end=cue.end,
        text=wrapped,
        words=cue.words,
        no_speech_prob=cue.no_speech_prob,
        avg_logprob=cue.avg_logprob,
    )


def split_segment_cues(
    segment: TranscriptSegment,
    max_seconds: float = SUBTITLE_MAX_CUE_SECONDS,
    max_chars: int | None = None,
    *,
    max_lines: int = SUBTITLE_MAX_LINES,
    min_seconds: float = SUBTITLE_MIN_CUE_SECONDS,
    language: str | None = None,
) -> list[TranscriptSegment]:
    """Split one segment into readable subtitle cues on word boundaries.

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
    max_line_chars = _max_line_chars(language, segment.text)
    if max_chars is None:
        max_chars = max_line_chars * max_lines
    groups = _split_word_groups(
        words,
        max_seconds=max_seconds,
        max_chars=max_chars,
        min_seconds=min_seconds,
        max_line_chars=max_line_chars,
    )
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
    return [_format_cue_lines(cue, max_line_chars=max_line_chars, max_lines=max_lines) for cue in repaired] or [segment]


def _expand_cues(segments: Iterable[TranscriptSegment], language: str | None = None) -> list[TranscriptSegment]:
    cues: list[TranscriptSegment] = []
    for segment in segments:
        cues.extend(split_segment_cues(segment, language=language))
    return cues


def segments_to_txt(segments: Iterable[TranscriptSegment]) -> str:
    lines = [segment.text.strip() for segment in segments if segment.text.strip()]
    return "\n".join(lines) + ("\n" if lines else "")


def segments_to_srt(segments: Iterable[TranscriptSegment], *, language: str | None = None) -> str:
    blocks = []
    index = 0
    for cue in _expand_cues(segments, language=language):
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


def segments_to_vtt(segments: Iterable[TranscriptSegment], *, language: str | None = None) -> str:
    cues = []
    flagged: list[TranscriptSegment] = []
    for cue in _expand_cues(segments, language=language):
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
