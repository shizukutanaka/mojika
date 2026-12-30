"""Unit tests for the paired RTF/WER measurement harness.

These tests use fabricated reports and a fake transcriber; no model files
are loaded. The real measurement command is eval/measure_rtf_wer.py.
"""

import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "measure_rtf_wer", Path(__file__).resolve().parent.parent / "eval" / "measure_rtf_wer.py"
)
measure = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(measure)


def _accuracy_report(case_id, language, cer_errors, cer_units, wer_errors, wer_units):
    return {
        "id": case_id,
        "kind": "accuracy",
        "language": language,
        "audio_seconds": 10.0,
        "elapsed_seconds": 5.0,
        "cer_errors": cer_errors,
        "cer_reference_units": cer_units,
        "wer_errors": wer_errors,
        "wer_reference_units": wer_units,
    }


def test_vad_threshold_argument_defaults_to_engine_default_and_parses():
    parser = measure.build_parser()
    base = ["--label", "unit", "--quantization", "int8_float16"]
    assert parser.parse_args(base).vad_threshold is None
    assert parser.parse_args(base + ["--vad-threshold", "0.3"]).vad_threshold == 0.3


def test_select_cases_defaults_to_speech_cases_not_nonspeech():
    selected = measure.select_cases(None)
    assert [case["id"] for case in selected] == [
        "en-accuracy",
        "en-boundary",
        "ja-accuracy",
        "ja-boundary",
    ]


def test_aggregate_reports_micro_averages_errors_and_rtf():
    reports = [
        _accuracy_report("ja-a", "ja", cer_errors=1, cer_units=10, wer_errors=1, wer_units=5),
        _accuracy_report("ja-b", "ja", cer_errors=3, cer_units=10, wer_errors=1, wer_units=5),
        _accuracy_report("en-a", "en", cer_errors=2, cer_units=20, wer_errors=2, wer_units=10),
    ]
    aggregate = measure.aggregate_reports(reports)
    assert aggregate["audio_seconds"] == 30.0
    assert aggregate["elapsed_seconds"] == 15.0
    assert aggregate["rtf"] == 0.5
    assert aggregate["ja"]["rtf"] == 0.5
    assert aggregate["ja"]["cer"] == 0.2
    assert aggregate["ja"]["wer"] == 0.2
    assert aggregate["en"]["cer"] == 0.1
    assert aggregate["en"]["wer"] == 0.2


def test_aggregate_reports_absent_language_is_not_zero_error():
    aggregate = measure.aggregate_reports([
        _accuracy_report("en-a", "en", cer_errors=0, cer_units=10, wer_errors=0, wer_units=5)
    ])
    assert aggregate["ja"]["case_ids"] == []
    assert aggregate["ja"]["cer"] is None
    assert aggregate["ja"]["wer"] is None


def test_markdown_row_contains_required_pair_and_configuration():
    report = _accuracy_report("ja-a", "ja", cer_errors=1, cer_units=10, wer_errors=1, wer_units=5)
    record = {
        "recorded_at": "2026-12-15T00:00:00+00:00",
        "label": "baseline",
        "quantization": "int8_float16",
        "configuration": {
            "compute_type": "int8",
            "beam_size": 5,
            "vad_filter": True,
            "cpu_threads": 0,
            "num_workers": 1,
        },
        "aggregate": measure.aggregate_reports([report]),
        "cases": [report],
    }
    row = measure.markdown_row(record, Path("eval/measurements/rtf-wer.jsonl"))
    assert row.startswith("| 2026-12-15T00:00:00+00:00 | baseline | int8_float16 | int8 | 5 | on |")
    assert "| 0.5000 | 0.5000 | 0.2000 | 0.1000 |" in row
    assert "eval/measurements/rtf-wer.jsonl" in row


def test_measure_cases_discards_one_warmup_measurement_before_all_cases(monkeypatch):
    calls = []

    def fake_evaluate(transcriber, case):
        calls.append(case["id"])
        return {"id": case["id"], "kind": "accuracy", "language": case["language"]}

    monkeypatch.setattr(measure.run_eval, "evaluate_case", fake_evaluate)
    cases = [
        {"id": "en-accuracy", "language": "en"},
        {"id": "ja-accuracy", "language": "ja"},
    ]
    reports = measure.measure_cases(object(), cases, warmup=True)
    assert calls == ["en-accuracy", "en-accuracy", "ja-accuracy"]
    assert [report["id"] for report in reports] == ["en-accuracy", "ja-accuracy"]


def test_measurement_case_report_omits_hypothesis_text():
    sanitized = measure.measurement_case_report({"id": "ja-a", "hypothesis": "private words", "rtf": 0.5})
    assert sanitized == {"id": "ja-a", "rtf": 0.5}


def test_build_record_schema_omits_case_hypotheses():
    report = _accuracy_report("ja-a", "ja", cer_errors=1, cer_units=10, wer_errors=1, wer_units=5)
    report["hypothesis"] = "fixture transcript"
    record = measure.build_record(
        label="unit",
        quantization="int8_float16",
        configuration={
            "compute_type": "int8",
            "beam_size": 5,
            "vad_filter": True,
            "cpu_threads": 0,
            "num_workers": 1,
        },
        reports=[report],
        warmup=True,
        notes="",
    )
    assert record["schema_version"] == 1
    assert record["configuration"]["warmup_first_case"] is True
    assert record["aggregate"]["ja"]["wer"] == 0.2
    assert "hypothesis" not in record["cases"][0]


def test_select_cases_skips_malformed_cases_with_reason(monkeypatch, tmp_path, capsys):
    source = json.loads((Path(__file__).resolve().parent.parent / "eval" / "cases.json").read_text(encoding="utf-8"))
    source["cases"].append(None)
    (tmp_path / "cases.json").write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setattr(measure, "EVAL_DIR", tmp_path)

    selected = measure.select_cases(None)

    assert [case["id"] for case in selected] == [
        "en-accuracy",
        "en-boundary",
        "ja-accuracy",
        "ja-boundary",
    ]
    broken_index = len(source["cases"]) - 1
    assert f"skipping cases[{broken_index}]: must be a JSON object" in capsys.readouterr().err
