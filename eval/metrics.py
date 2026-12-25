"""Pure scoring functions for the Mojika evaluation set.

No model access: these functions are unit-tested by
tests/test_eval_metrics.py and used by eval/run_eval.py. Japanese word
segmentation for WER uses the pinned development dependency janome, imported
lazily so the character and boundary metrics stay standard-library only.

The yardstick is the same for every language:

* Text is normalized (case folded, katakana folded to hiragana, punctuation
  and whitespace removed) and scored with character error rate (CER).
  Accuracy reports also use token-based word error rate (WER); Japanese
  tokens are janome surface forms under the same token normalization.
* Boundary cases additionally check each sentence's unique keyword
  ("marker"): a marker that never appears is a suspected drop, a marker
  that appears more than once is a suspected repetition, and the overall
  output/reference length ratio catches repetition loops that markers miss.
* Omission runs measure what per-sentence markers cannot: a long
  consecutive span of the reference that never reaches the output (a
  dropped passage inside a sentence, or several sentences dropped
  together), counted with longest_omission_run / count_long_omissions.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any

_PUNCT_OR_SPACE = re.compile(r"[\s\W_]+", re.UNICODE)
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_JANOME_TOKENIZER = None


def _katakana_to_hiragana(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        # Katakana ァ (U+30A1) .. ヶ (U+30F6) map to hiragana by -0x60.
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


def normalize(text: str) -> str:
    """Fold text to the comparable form used by every metric below."""
    text = unicodedata.normalize("NFKC", text)
    text = _katakana_to_hiragana(text)
    text = text.lower()
    return _PUNCT_OR_SPACE.sub("", text)


def edit_distance(a: Sequence[Any], b: Sequence[Any]) -> int:
    """Levenshtein distance between two sequences."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(
                min(
                    previous[j] + 1,  # deletion
                    current[j - 1] + 1,  # insertion
                    previous[j - 1] + (0 if ca == cb else 1),  # substitution
                )
            )
        previous = current
    return previous[-1]


def character_error_stats(reference: str, hypothesis: str) -> dict:
    """Detailed CER over normalized text."""
    ref = normalize(reference)
    hyp = normalize(hypothesis)
    errors = edit_distance(ref, hyp)
    if not ref:
        cer = 0.0 if not hyp else 1.0
    else:
        cer = errors / len(ref)
    return {
        "reference_units": len(ref),
        "hypothesis_units": len(hyp),
        "errors": errors,
        "cer": cer,
    }


def character_error_rate(reference: str, hypothesis: str) -> float:
    """CER over normalized text. 0.0 is a perfect match."""
    return character_error_stats(reference, hypothesis)["cer"]


#: An omission run of this many normalized characters is roughly a full
#: sentence of speech: its absence is a dropped passage, not noise.
LONG_OMISSION_MIN_RUN = 30

#: Maximum normalized characters accepted on either side of an omission
#: comparison. The exact frontier search grows super-linearly on long or
#: repetitive text, so larger non-identical inputs are rejected by name
#: instead of tying up the evaluation run.
OMISSION_MAX_INPUT_CHARS = 800


def _prune_frontier(
    states: list[tuple[int, int, int]], min_run: int
) -> list[tuple[int, int, int]]:
    """Drop states that another state is at least as good as in every way.

    A state is (deletion run ending here, runs that reached min_run so
    far, longest run so far). Dominance is only claimed inside one class:
    a run that has already reached min_run has paid its count, so
    extending it is free, while a shorter run that has not reached
    min_run yet may still pay — a small run is therefore NOT at least as
    good as a crossed run. Inside a class (both runs < min_run, or both
    >= min_run), a state that is <= in all three components is at least
    as good under any continuation: extending grows its longest no
    faster, and its count and longest so far are already no larger.
    """
    unique = list(dict.fromkeys(states))
    return [
        state
        for state in unique
        if not any(
            other != state
            and (other[0] < min_run) == (state[0] < min_run)
            and other[0] <= state[0]
            and other[1] <= state[1]
            and other[2] <= state[2]
            for other in unique
        )
    ]


def _omission_frontier(ref: str, hyp: str, min_run: int) -> list[tuple[int, int, int]]:
    """Pareto frontier of omission states over all minimum-cost alignments.

    ``ref`` and ``hyp`` must already be normalized. A deletion run is a
    maximal consecutive span of reference characters an alignment deletes;
    a run is counted at the moment it reaches ``min_run`` characters, so
    a run still open at the end is already counted. Costs follow the
    ordinary edit distance; per cell only the states reachable by a
    minimum-cost path survive, pruned by _prune_frontier. The frontier
    grows with text length even on ordinary prose (tens of states per
    cell at fixture scale, hundreds on long repetitive text), so the
    cost grows faster than the plain edit-distance grid; that is
    acceptable for the shipped evaluation fixtures (a few hundred
    characters per side) but long or highly repetitive inputs can get
    slow. To bound that cost, _omission_stats rejects non-identical
    inputs when either normalized side exceeds OMISSION_MAX_INPUT_CHARS
    (800 characters) before calling this function. Identical texts exit
    early in _omission_stats.
    """
    if not ref:
        return [(0, 0, 0)]
    # First row: insertions only, the empty state carries across.
    prev_costs = list(range(len(hyp) + 1))
    prev_states: list[list[tuple[int, int, int]]] = [[(0, 0, 0)]] * (len(hyp) + 1)
    for i, ca in enumerate(ref, start=1):
        cur_costs = [i]
        # First column: deletions only — one path, one state.
        cur_states: list[list[tuple[int, int, int]]] = [
            [(i, 1 if i >= min_run else 0, i)]
        ]
        for j, cb in enumerate(hyp, start=1):
            moves = [
                (prev_costs[j - 1] + (0 if ca == cb else 1), prev_states[j - 1], False),
                (cur_costs[j - 1] + 1, cur_states[j - 1], False),
                (prev_costs[j] + 1, prev_states[j], True),
            ]
            best_cost = min(cost for cost, _, _ in moves)
            reached: list[tuple[int, int, int]] = []
            for cost, states, is_deletion in moves:
                if cost != best_cost:
                    continue
                for run, counted, longest in states:
                    if is_deletion:
                        run += 1
                        if run == min_run:
                            counted += 1
                        longest = max(longest, run)
                    else:
                        run = 0
                    reached.append((run, counted, longest))
            cur_costs.append(best_cost)
            cur_states.append(_prune_frontier(reached, min_run))
        prev_costs, prev_states = cur_costs, cur_states
    return prev_states[len(hyp)]


def _omission_stats(ref: str, hyp: str, min_run: int) -> tuple[int, int]:
    """(longest run, count of runs >= min_run), each minimized on its own.

    Both numbers are minima over all minimum-cost alignments of the
    normalized texts, so an omission is only reported when every optimal
    alignment has it: the measure never overstates omissions. The two
    minima need not come from the same alignment.
    """
    if ref == hyp:
        return 0, 0
    if len(ref) > OMISSION_MAX_INPUT_CHARS or len(hyp) > OMISSION_MAX_INPUT_CHARS:
        raise ValueError(
            "omission metrics input exceeds the size limit: "
            f"reference={len(ref)} normalized characters, "
            f"hypothesis={len(hyp)} normalized characters, "
            f"limit={OMISSION_MAX_INPUT_CHARS} characters per side"
        )
    frontier = _omission_frontier(ref, hyp, min_run)
    longest = min(state[2] for state in frontier)
    count = min(state[1] for state in frontier)
    return longest, count


def longest_omission_run(reference: str, hypothesis: str) -> int:
    """Longest consecutive span of the reference missing from the output.

    The minimum over minimum-cost alignments (see _omission_stats), over
    normalized text. 0 when nothing is omitted. Non-identical inputs with
    either normalized side over OMISSION_MAX_INPUT_CHARS raise ValueError.
    """
    return _omission_stats(normalize(reference), normalize(hypothesis), 1)[0]


def count_long_omissions(
    reference: str, hypothesis: str, min_run: int = LONG_OMISSION_MIN_RUN
) -> int:
    """How many omission runs of at least ``min_run`` characters occur.

    The minimum over minimum-cost alignments (see _omission_stats): a
    run is counted only when every optimal alignment drops a span of
    that length somewhere. Non-identical inputs with either normalized
    side over OMISSION_MAX_INPUT_CHARS raise ValueError.
    """
    if min_run < 1:
        raise ValueError("min_run must be at least 1")
    return _omission_stats(normalize(reference), normalize(hypothesis), min_run)[1]


def _janome_tokenizer():
    global _JANOME_TOKENIZER
    if _JANOME_TOKENIZER is None:
        try:
            from janome.tokenizer import Tokenizer
        except ImportError as exc:
            raise RuntimeError(
                "Japanese WER requires janome; install the development dependencies "
                "with: python -m pip install -r requirements-dev.txt"
            ) from exc
        _JANOME_TOKENIZER = Tokenizer()
    return _JANOME_TOKENIZER


def japanese_word_tokens(text: str) -> list[str]:
    """Tokenize Japanese with the fixed janome convention used for WER."""
    tokens = []
    for token in _janome_tokenizer().tokenize(unicodedata.normalize("NFKC", text)):
        surface = normalize(token.surface)
        if surface:
            tokens.append(surface)
    return tokens


def word_tokens(text: str, language: str) -> list[str]:
    """Tokenize text using the per-language convention fixed for WER."""
    if language.lower().startswith("ja"):
        return japanese_word_tokens(text)
    folded = unicodedata.normalize("NFKC", _katakana_to_hiragana(text)).lower()
    return _WORD.findall(folded)


def word_error_stats(reference: str, hypothesis: str, language: str) -> dict:
    """Detailed WER using the fixed per-language tokenization convention."""
    ref = word_tokens(reference, language)
    hyp = word_tokens(hypothesis, language)
    errors = edit_distance(ref, hyp)
    if not ref:
        wer = 0.0 if not hyp else 1.0
    else:
        wer = errors / len(ref)
    return {
        "reference_units": len(ref),
        "hypothesis_units": len(hyp),
        "errors": errors,
        "wer": wer,
    }


def word_error_rate(reference: str, hypothesis: str, language: str) -> float:
    """WER over normalized tokens. 0.0 is a perfect match."""
    return word_error_stats(reference, hypothesis, language)["wer"]


def count_marker_occurrences(normalized_hypothesis: str, markers: list[str]) -> int:
    """Total occurrences of any surface variant of a marker.

    Both the hypothesis and the markers must already be normalized.
    Overlapping variants (e.g. a short variant contained in a longer one)
    are counted longest-first so one surface form is not double counted.
    """
    total = 0
    haystack = normalized_hypothesis
    for marker in sorted(markers, key=len, reverse=True):
        if not marker:
            continue
        found = haystack.count(marker)
        if found:
            total += found
            haystack = haystack.replace(marker, "\x00")
    return total


def summarize_nonspeech(segments: list) -> dict:
    """Summarize transcription output over audio that contains no speech.

    Used by the nonspeech cases (silence / music fixtures): any text the
    engine produces there is invented, so the check is not what the text
    says but whether it is flagged as likely not speech. Segments are
    duck-typed objects with ``text`` and ``likely_not_speech``
    attributes. Returns a dict with:
    - text_segments: number of segments carrying non-empty text
    - flagged: how many of those are flagged as likely not speech
    - unflagged_text: the texts presented without a flag (the failures
      this case exists to catch)
    """
    text_segments = 0
    flagged = 0
    unflagged_text: list[str] = []
    for segment in segments:
        text = str(getattr(segment, "text", "") or "").strip()
        if not text:
            continue
        text_segments += 1
        if getattr(segment, "likely_not_speech", False):
            flagged += 1
        else:
            unflagged_text.append(text)
    return {
        "text_segments": text_segments,
        "flagged": flagged,
        "unflagged_text": unflagged_text,
    }


def check_boundary(reference_sentences: list[dict], hypothesis: str) -> dict:
    """Check a long-form transcript for dropped / repeated sentences.

    reference_sentences is a list of dicts with a "markers" list (surface
    variants of the sentence's unique keyword). Returns a dict with:
    - missing: indices of sentences whose marker never appears
    - repeated: indices of sentences whose marker appears more than once
    - length_ratio: len(normalized hypothesis) / len(normalized reference)
    - long_omissions: omission runs of LONG_OMISSION_MIN_RUN+ characters
      (see count_long_omissions); catches dropped passages the
      per-sentence markers cannot see, e.g. inside a sentence whose
      marker survives
    - longest_omission: the longest single omission run, in characters
    """
    hyp = normalize(hypothesis)
    reference_text = "".join(s.get("text", "") for s in reference_sentences)
    ref_len = len(normalize(reference_text))
    missing: list[int] = []
    repeated: list[int] = []
    for index, sentence in enumerate(reference_sentences):
        markers = [normalize(m) for m in sentence.get("markers", [])]
        occurrences = count_marker_occurrences(hyp, markers)
        if occurrences == 0:
            missing.append(index)
        elif occurrences > 1:
            repeated.append(index)
    longest_omission, long_omissions = _omission_stats(
        normalize(reference_text), hyp, LONG_OMISSION_MIN_RUN
    )
    return {
        "missing": missing,
        "repeated": repeated,
        "length_ratio": (len(hyp) / ref_len) if ref_len else 0.0,
        "long_omissions": long_omissions,
        "longest_omission": longest_omission,
    }
