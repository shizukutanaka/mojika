"""Run the Mojika evaluation set with the production transcription engine.

Loads the local faster-whisper model once (through moji.transcriber, with
the same settings the app ships: beam_size=5, vad_filter=True, automatic
language detection) and transcribes every fixture in eval/cases.json.

Scoring (same yardstick for every language, see eval/metrics.py):

* accuracy cases: character error rate (CER) over normalized text, plus
  token-based word error rate (WER) using the fixed per-language
  tokenization convention in eval/metrics.py.
* boundary cases: per-sentence keyword checks for drops ("missing") and
  repetitions ("repeated"), plus the output/reference length ratio.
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
import sys
import time
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVAL_DIR.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(EVAL_DIR))

import metrics  # noqa: E402

from moji.transcriber import Transcriber  # noqa: E402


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
    elif case["kind"] == "nonspeech":
        summary = metrics.summarize_nonspeech(result.segments)
        report["text_segments"] = summary["text_segments"]
        report["flagged_segments"] = summary["flagged"]
        report["unflagged_text"] = summary["unflagged_text"]
        report["flagged_ranges"] = [
            [round(segment.start, 2), round(segment.end, 2)]
            for segment in result.segments
            if segment.text.strip() and segment.likely_not_speech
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

    cases = json.loads((EVAL_DIR / "cases.json").read_text(encoding="utf-8"))["cases"]
    selected = [c for c in cases if args.only is None or c["id"] in args.only]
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
                f"length_ratio={report['length_ratio']:.2f}"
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
    report_path.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report: {report_path}")
    return 0 if all(r["passed"] for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
