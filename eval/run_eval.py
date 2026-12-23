"""Run the Mojika evaluation set with the production transcription engine.

Loads the local faster-whisper model once (through moji.transcriber, with
the same settings the app ships: beam_size=5, vad_filter=True, automatic
language detection) and transcribes every fixture in eval/cases.json.

Scoring (same yardstick for every language, see eval/metrics.py):

* accuracy cases: character error rate (CER) over normalized text, plus
  token-based word error rate (WER) using the fixed per-language
  tokenization convention in eval/metrics.py.
* boundary cases: per-sentence keyword checks for drops ("missing") and
  repetitions ("repeated"), plus the output/reference length ratio and
  omission runs of 30+ characters ("long_omissions" / "longest_omission")
  for dropped passages the keyword checks cannot see.
* nonspeech cases: the fixture contains no speech (silence / music), so
  any text the engine returns is invented; the check is that every such
  segment carries the likely-not-speech flag (see
  TranscriptSegment.likely_not_speech), never that the text is absent —
  flags are advisory and text is never deleted.

Each case carries regression thresholds in cases.json. The thresholds are
guards against future regressions, not absolute quality claims: the
fixtures are synthetic speech (flite / espeak-ng), which bounds what the
numbers can say about real human speech. Cases marked "report_only" in
cases.json are measured and printed but never fail the run; see
eval/README.md for why (the Japanese fixtures currently cannot support a
meaningful pass/fail).

Usage (from the repository root):
    .venv/bin/python eval/run_eval.py [--only CASE_ID ...] [--model-path DIR]

Exit code is 0 when every selected case is within its thresholds, 1
otherwise. A JSON report is written to eval/last-report.json (git-ignored
in spirit: it is a run artifact, not a source file).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import NamedTuple

EVAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVAL_DIR.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(EVAL_DIR))

import metrics  # noqa: E402

from moji.atomic_io import write_text_atomically  # noqa: E402
from moji.transcriber import Transcriber  # noqa: E402


class CaseLoadResult(NamedTuple):
    cases: list[dict]
    problems: list[str]


_REQUIRED_CASE_KEYS = ("id", "fixture", "kind", "language", "sentences")
_KNOWN_CASE_KINDS = ("accuracy", "boundary", "nonspeech")
_THRESHOLD_NUMBER_KEYS = {
    "accuracy": ("cer_max",),
    "boundary": ("missing_max", "repeated_max", "length_ratio_max", "long_omissions_max"),
    "nonspeech": ("unflagged_segments_max",),
}


def _finite_number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _fixture_stays_inside_eval(fixture: str) -> bool:
    if not fixture or "\x00" in fixture:
        return False
    posix_path = PurePosixPath(fixture)
    windows_path = PureWindowsPath(fixture)
    if posix_path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
        return False
    return ".." not in posix_path.parts and ".." not in windows_path.parts


def validate_case(case: object, index: int) -> list[str]:
    label = f"cases[{index}]"
    if not isinstance(case, dict):
        return [f"skipping {label}: must be a JSON object"]
    if isinstance(case.get("id"), str):
        label = f"{label} ({case['id']!r})"

    missing = [key for key in _REQUIRED_CASE_KEYS if key not in case]
    if missing:
        return [f"skipping {label}: missing required key(s): {', '.join(missing)}"]

    problems = []
    if not isinstance(case["id"], str):
        problems.append("id must be a string")
    if not isinstance(case["fixture"], str):
        problems.append("fixture must be a string")
    elif not _fixture_stays_inside_eval(case["fixture"]):
        problems.append("fixture must be a non-empty relative path that stays inside the eval directory")
    if not isinstance(case["language"], str):
        problems.append("language must be a string")
    if not isinstance(case["kind"], str):
        problems.append("kind must be a string")
    elif case["kind"] not in _KNOWN_CASE_KINDS:
        problems.append(f"unknown case kind: {case['kind']}")

    sentences = case["sentences"]
    if not isinstance(sentences, list):
        problems.append("sentences must be an array")
    else:
        for sentence_index, sentence in enumerate(sentences):
            sentence_label = f"sentences[{sentence_index}]"
            if not isinstance(sentence, dict):
                problems.append(f"{sentence_label} must be a JSON object")
                continue
            if "text" not in sentence:
                problems.append(f"{sentence_label} is missing required key: text")
            elif not isinstance(sentence["text"], str):
                problems.append(f"{sentence_label}.text must be a string")
            if case["kind"] == "boundary" and "markers" in sentence:
                markers = sentence["markers"]
                if not isinstance(markers, list) or any(not isinstance(marker, str) for marker in markers):
                    problems.append(f"{sentence_label}.markers must be an array of strings")

    if "report_only" in case and not isinstance(case["report_only"], bool):
        problems.append("report_only must be a boolean when present")

    thresholds = case.get("thresholds", {})
    if not isinstance(thresholds, dict):
        problems.append("thresholds must be a JSON object when present")
    elif isinstance(case["kind"], str) and case["kind"] in _THRESHOLD_NUMBER_KEYS:
        for key in _THRESHOLD_NUMBER_KEYS[case["kind"]]:
            if key in thresholds and not _finite_number(thresholds[key]):
                problems.append(f"thresholds.{key} must be a finite number when present")
    return [f"skipping {label}: {problem}" for problem in problems]


def validate_cases(raw_cases: list[object]) -> CaseLoadResult:
    cases = []
    problems = []
    for index, case in enumerate(raw_cases):
        case_problems = validate_case(case, index)
        if case_problems:
            problems.extend(case_problems)
        else:
            cases.append(case)
    return CaseLoadResult(cases, problems)


def load_cases_detailed(path: str | Path | None = None) -> CaseLoadResult:
    cases_path = Path(path) if path is not None else EVAL_DIR / "cases.json"
    try:
        document = json.loads(cases_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        return CaseLoadResult([], [str(exc)])
    if not isinstance(document, dict):
        return CaseLoadResult([], ["top-level value must be a JSON object"])
    if "cases" not in document:
        return CaseLoadResult([], ["top-level object is missing required key: cases"])
    raw_cases = document["cases"]
    if not isinstance(raw_cases, list):
        return CaseLoadResult([], ["cases must be an array"])
    return validate_cases(raw_cases)


def evaluate_case(transcriber: Transcriber, case: dict) -> dict:
    fixture_path = EVAL_DIR / case["fixture"]
    started = time.perf_counter()
    result = transcriber.transcribe(fixture_path)
    elapsed = time.perf_counter() - started
    hypothesis = " ".join(segment.text for segment in result.segments)
    reference = "".join(sentence["text"] for sentence in case["sentences"])
    thresholds = case.get("thresholds", {})
    report: dict = {
        "id": case["id"],
        "kind": case["kind"],
        "language": case["language"],
        "report_only": bool(case.get("report_only", False)),
        "detected_language": result.detected_language,
        "language_probability": round(result.language_probability, 3),
        "audio_seconds": round(result.duration_seconds, 3),
        "elapsed_seconds": round(elapsed, 3),
        "rtf": round(elapsed / result.duration_seconds, 4) if result.duration_seconds else None,
        "hypothesis": hypothesis,
        "failures": [],
    }
    if case["kind"] == "accuracy":
        cer_stats = metrics.character_error_stats(reference, hypothesis)
        wer_stats = metrics.word_error_stats(reference, hypothesis, case["language"])
        cer = cer_stats["cer"]
        report["cer"] = round(cer, 4)
        report["cer_errors"] = cer_stats["errors"]
        report["cer_reference_units"] = cer_stats["reference_units"]
        report["wer"] = round(wer_stats["wer"], 4)
        report["wer_errors"] = wer_stats["errors"]
        report["wer_reference_units"] = wer_stats["reference_units"]
        report["wer_tokenizer"] = (
            "janome-0.5.2" if case["language"].lower().startswith("ja") else "unicode-word"
        )
        cer_max = thresholds.get("cer_max")
        if cer_max is not None and cer > cer_max:
            report["failures"].append(f"CER {cer:.3f} exceeds threshold {cer_max}")
    elif case["kind"] == "boundary":
        check = metrics.check_boundary(case["sentences"], hypothesis)
        report["missing"] = check["missing"]
        report["repeated"] = check["repeated"]
        report["length_ratio"] = round(check["length_ratio"], 3)
        report["long_omissions"] = check["long_omissions"]
        report["longest_omission"] = check["longest_omission"]
        if len(check["missing"]) > thresholds.get("missing_max", 0):
            report["failures"].append(
                f"missing sentences {check['missing']} exceed allowance {thresholds.get('missing_max', 0)}"
            )
        if len(check["repeated"]) > thresholds.get("repeated_max", 0):
            report["failures"].append(
                f"repeated sentences {check['repeated']} exceed allowance {thresholds.get('repeated_max', 0)}"
            )
        ratio_max = thresholds.get("length_ratio_max")
        if ratio_max is not None and check["length_ratio"] > ratio_max:
            report["failures"].append(
                f"length ratio {check['length_ratio']:.2f} exceeds threshold {ratio_max}"
            )
        omissions_max = thresholds.get("long_omissions_max")
        if omissions_max is not None and check["long_omissions"] > omissions_max:
            report["failures"].append(
                f"long omissions {check['long_omissions']} (longest "
                f"{check['longest_omission']} chars) exceed allowance {omissions_max}"
            )
    elif case["kind"] == "nonspeech":
        summary = metrics.summarize_nonspeech(result.segments)
        report["text_segments"] = summary["text_segments"]
        report["flagged_segments"] = summary["flagged"]
        report["unflagged_text"] = summary["unflagged_text"]
        report["flagged_ranges"] = [
            [round(segment.start, 2), round(segment.end, 2)]
            for segment in result.segments
            if segment.text.strip()
            and segment.likely_not_speech
            and math.isfinite(segment.start)
            and math.isfinite(segment.end)
        ]
        unflagged_max = thresholds.get("unflagged_segments_max", 0)
        if len(summary["unflagged_text"]) > unflagged_max:
            report["failures"].append(
                f"{len(summary['unflagged_text'])} unflagged text segment(s) over "
                f"non-speech audio exceed allowance {unflagged_max}: "
                f"{summary['unflagged_text']}"
            )
    else:
        raise ValueError(f"unknown case kind: {case['kind']}")
    if report["report_only"] and report["failures"]:
        # Report-only cases (see cases.json) surface their threshold
        # breaches as notes instead of failures: the fixture cannot
        # support a meaningful pass/fail yet.
        report["notes"] = report["failures"]
        report["failures"] = []
    report["passed"] = not report["failures"]
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Mojika evaluation set.")
    parser.add_argument("--only", nargs="*", default=None, help="case ids to run (default: all)")
    parser.add_argument("--model-path", default=None, help="local faster-whisper model directory")
    args = parser.parse_args(argv)

    loaded_cases = load_cases_detailed()
    for problem in loaded_cases.problems:
        print(f"cases.json: {problem}", file=sys.stderr)
    selected = [c for c in loaded_cases.cases if args.only is None or c["id"] in args.only]
    if not selected:
        print("no cases selected", file=sys.stderr)
        return 1

    transcriber = Transcriber(model_path=args.model_path)
    reports = []
    for case in selected:
        report = evaluate_case(transcriber, case)
        reports.append(report)
        status = "REPORT" if report["report_only"] else ("PASS" if report["passed"] else "FAIL")
        detail = ""
        if case["kind"] == "accuracy":
            detail = (
                f"CER={report['cer']:.3f} WER={report['wer']:.3f} "
                f"RTF={report['rtf']:.3f}"
            )
        elif case["kind"] == "nonspeech":
            detail = (
                f"text_segments={report['text_segments']} "
                f"flagged={report['flagged_segments']} "
                f"unflagged={len(report['unflagged_text'])}"
            )
        else:
            detail = (
                f"missing={report['missing']} repeated={report['repeated']} "
                f"length_ratio={report['length_ratio']:.2f} "
                f"long_omissions={report['long_omissions']} "
                f"longest_omission={report['longest_omission']}"
            )
        print(
            f"[{status}] {report['id']} ({report['language']}, detected "
            f"{report['detected_language']} p={report['language_probability']:.2f}) {detail}"
        )
        for failure in report["failures"]:
            print(f"       - {failure}")
        for note in report.get("notes", []):
            print(f"       (report-only) {note}")

    report_path = EVAL_DIR / "last-report.json"
    write_text_atomically(report_path, json.dumps(reports, ensure_ascii=False, indent=2, allow_nan=False))
    print(f"report: {report_path}")
    return 0 if all(r["passed"] for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
