"""Measure one transcription configuration as paired RTF and error rates.

This is the measurement harness for speed knobs. It is intentionally
separate from the pass/fail regression runner: every run records the
configuration, the environment, per-case RTF, and token-based WER/CER in
one JSON Lines artifact. See eval/RTF-WER-PROCEDURE.md before changing a
speed-related knob.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVAL_DIR.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(EVAL_DIR))

import run_eval  # noqa: E402

from moji.constants import MODEL_COMPUTE_TYPE  # noqa: E402
from moji.transcriber import Transcriber  # noqa: E402

SCHEMA_VERSION = 1
DEFAULT_CASE_IDS = ("en-accuracy", "en-boundary", "ja-accuracy", "ja-boundary")
DEFAULT_OUTPUT = EVAL_DIR / "measurements" / "rtf-wer.jsonl"


def load_cases() -> list[dict]:
    loaded_cases = run_eval.load_cases_detailed(EVAL_DIR / "cases.json")
    for problem in loaded_cases.problems:
        print(f"cases.json: {problem}", file=sys.stderr)
    return loaded_cases.cases


def select_cases(case_ids: list[str] | None) -> list[dict]:
    cases = load_cases()
    by_id = {case["id"]: case for case in cases}
    selected_ids = list(case_ids or DEFAULT_CASE_IDS)
    unknown = [case_id for case_id in selected_ids if case_id not in by_id]
    if unknown:
        known = ", ".join(sorted(by_id))
        raise ValueError(f"unknown case id(s): {', '.join(unknown)}; known cases: {known}")
    return [by_id[case_id] for case_id in selected_ids]


def package_version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def git_commit() -> str | None:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    commit = completed.stdout.strip()
    return commit or None



def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cpu_model() -> str:
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor()

def environment_info() -> dict:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu": cpu_model(),
        "cpu_count": os.cpu_count(),
        "faster_whisper": package_version("faster-whisper"),
        "ctranslate2": package_version("ctranslate2"),
        "av": package_version("av"),
        "janome": package_version("janome"),
    }


def measure_cases(transcriber: Transcriber, cases: list[dict], warmup: bool) -> list[dict]:
    load_model = getattr(transcriber, "_load_model", None)
    if callable(load_model):
        load_model()
    if warmup and cases:
        run_eval.evaluate_case(transcriber, cases[0])
    return [run_eval.evaluate_case(transcriber, case) for case in cases]


def _rate(errors: int, units: int) -> float | None:
    return errors / units if units else None


def _combined_accuracy(reports: list[dict], language: str) -> dict:
    selected = [
        report
        for report in reports
        if report["kind"] == "accuracy" and report["language"].lower().startswith(language)
    ]
    audio_seconds = sum(float(report.get("audio_seconds") or 0.0) for report in selected)
    elapsed_seconds = sum(float(report.get("elapsed_seconds") or 0.0) for report in selected)
    cer_errors = sum(int(report.get("cer_errors", 0)) for report in selected)
    cer_units = sum(int(report.get("cer_reference_units", 0)) for report in selected)
    wer_errors = sum(int(report.get("wer_errors", 0)) for report in selected)
    wer_units = sum(int(report.get("wer_reference_units", 0)) for report in selected)
    return {
        "case_ids": [report["id"] for report in selected],
        "audio_seconds": round(audio_seconds, 3),
        "elapsed_seconds": round(elapsed_seconds, 3),
        "rtf": round(elapsed_seconds / audio_seconds, 4) if audio_seconds else None,
        "cer_errors": cer_errors,
        "cer_reference_units": cer_units,
        "cer": _rate(cer_errors, cer_units),
        "wer_errors": wer_errors,
        "wer_reference_units": wer_units,
        "wer": _rate(wer_errors, wer_units),
    }


def aggregate_reports(reports: list[dict]) -> dict:
    audio_seconds = sum(float(report.get("audio_seconds") or 0.0) for report in reports)
    elapsed_seconds = sum(float(report.get("elapsed_seconds") or 0.0) for report in reports)
    return {
        "audio_seconds": round(audio_seconds, 3),
        "elapsed_seconds": round(elapsed_seconds, 3),
        "rtf": round(elapsed_seconds / audio_seconds, 4) if audio_seconds else None,
        "ja": _combined_accuracy(reports, "ja"),
        "en": _combined_accuracy(reports, "en"),
    }


def measurement_case_report(report: dict) -> dict:
    sanitized = dict(report)
    sanitized.pop("hypothesis", None)
    return sanitized


def build_record(
    *,
    label: str,
    quantization: str,
    configuration: dict,
    reports: list[dict],
    warmup: bool,
    notes: str,
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "label": label,
        "quantization": quantization,
        "git_commit": git_commit(),
        "environment": environment_info(),
        "configuration": {**configuration, "warmup_first_case": warmup},
        "aggregate": aggregate_reports(reports),
        "cases": [measurement_case_report(report) for report in reports],
        "notes": notes,
    }


def _number(value: float | None, digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def markdown_row(record: dict, artifact_path: Path | None = None) -> str:
    config = record["configuration"]
    aggregate = record["aggregate"]
    artifact = str(artifact_path) if artifact_path is not None else "stdout"
    cells = [
        record["recorded_at"],
        record["label"],
        record["quantization"],
        config["compute_type"],
        str(config["beam_size"]),
        "on" if config["vad_filter"] else "off",
        str(config["cpu_threads"]),
        str(config["num_workers"]),
        _number(aggregate["rtf"]),
        _number(aggregate["ja"]["rtf"]),
        _number(aggregate["ja"]["wer"]),
        _number(aggregate["ja"]["cer"]),
        _number(aggregate["en"]["wer"]),
        _number(aggregate["en"]["cer"]),
        ",".join(case["id"] for case in record["cases"]),
        artifact,
    ]
    return "| " + " | ".join(_cell(cell) for cell in cells) + " |"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure paired RTF and WER for one transcription configuration."
    )
    parser.add_argument(
        "--label", required=True, help="short measurement label, for example baseline or beam1"
    )
    parser.add_argument(
        "--quantization",
        required=True,
        help="model weight storage label, for example float16 or int8_float16",
    )
    parser.add_argument("--model-path", default=None, help="local faster-whisper model directory")
    parser.add_argument(
        "--case", dest="case_ids", action="append", default=None, help="case id; repeat for several cases"
    )
    parser.add_argument("--compute-type", default=MODEL_COMPUTE_TYPE)
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument("--vad-filter", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--vad-threshold",
        type=float,
        default=None,
        help="VAD speech threshold between 0.0 and 1.0 (default: engine default)",
    )
    parser.add_argument("--cpu-threads", type=int, default=0, help="0 keeps faster-whisper's automatic default")
    parser.add_argument("--num-workers", type=int, default=1)
    parser.add_argument("--warmup", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--notes", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.vad_threshold is not None and not 0.0 <= args.vad_threshold <= 1.0:
        parser.error("vad threshold must be a number between 0.0 and 1.0")
    try:
        cases = select_cases(args.case_ids)
    except ValueError as exc:
        parser.error(str(exc))

    transcriber = Transcriber(
        model_path=args.model_path,
        compute_type=args.compute_type,
        beam_size=args.beam_size,
        vad_filter=args.vad_filter,
        vad_threshold=args.vad_threshold,
        cpu_threads=args.cpu_threads,
        num_workers=args.num_workers,
    )
    model_bin = Path(transcriber.model_path) / "model.bin"
    configuration = {
        "model_path": transcriber.model_path,
        "model_size_bytes": model_bin.stat().st_size if model_bin.is_file() else None,
        "model_sha256": file_sha256(model_bin),
        "compute_type": args.compute_type,
        "beam_size": args.beam_size,
        "vad_filter": args.vad_filter,
        "vad_threshold": args.vad_threshold,
        "cpu_threads": args.cpu_threads,
        "num_workers": args.num_workers,
        "language": "auto",
        "word_timestamps": True,
    }
    reports = measure_cases(transcriber, cases, warmup=args.warmup)
    record = build_record(
        label=args.label,
        quantization=args.quantization,
        configuration=configuration,
        reports=reports,
        warmup=args.warmup,
        notes=args.notes,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    aggregate = record["aggregate"]
    print(
        "PAIR "
        f"label={record['label']} "
        f"RTF={_number(aggregate['rtf'])} "
        f"jaRTF={_number(aggregate['ja']['rtf'])} "
        f"jaWER={_number(aggregate['ja']['wer'])} "
        f"jaCER={_number(aggregate['ja']['cer'])}"
    )
    for report in reports:
        wer = f" WER={report['wer']:.4f}" if report["kind"] == "accuracy" else ""
        print(f"  {report['id']}: RTF={report['rtf']:.4f}{wer}")
    print(f"artifact: {args.output}")
    print("markdown row:")
    print(markdown_row(record, args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
