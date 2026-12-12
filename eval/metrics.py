"""Pure scoring functions for the Mojika evaluation set.

Standard library only, no model access: these functions are unit-tested by
tests/test_eval_metrics.py and used by eval/run_eval.py.

The yardstick is the same for every language:

* Text is normalized (case folded, katakana folded to hiragana, punctuation
  and whitespace removed) and scored with character error rate (CER).
* Boundary cases additionally check each sentence's unique keyword
  ("marker"): a marker that never appears is a suspected drop, a marker
  that appears more than once is a suspected repetition, and the overall
  output/reference length ratio catches repetition loops that markers miss.
"""

from __future__ import annotations

import re
import unicodedata

_PUNCT_OR_SPACE = re.compile(r"[\s\W_]+", re.UNICODE)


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


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance between two strings."""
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


def character_error_rate(reference: str, hypothesis: str) -> float:
    """CER over normalized text. 0.0 is a perfect match."""
    ref = normalize(reference)
    hyp = normalize(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return edit_distance(ref, hyp) / len(ref)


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
    return {
        "missing": missing,
        "repeated": repeated,
        "length_ratio": (len(hyp) / ref_len) if ref_len else 0.0,
    }
