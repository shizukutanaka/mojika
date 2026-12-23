"""Report-shape tests for eval/run_eval.py using a fake transcriber."""

import importlib.util
import json
import os
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "eval_run_eval", Path(__file__).resolve().parent.parent / "eval" / "run_eval.py"
)
run_eval = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(run_eval)

from moji.formats import TranscriptSegment
from moji.transcriber import TranscriptionResult


class FakeTranscriber:
    def transcribe(self, path):
        return TranscriptionResult(
            segments=[TranscriptSegment(start=0.0, end=2.0, text="hello world")],
            duration_seconds=10.0,
            detected_language="en",
            language_probability=0.99,
        )


def test_accuracy_report_carries_rtf_wer_and_cer_counts(monkeypatch):
    ticks = iter([100.0, 101.0])
    monkeypatch.setattr(run_eval.time, "perf_counter", lambda: next(ticks))
    case = {
        "id": "en-test",
        "kind": "accuracy",
        "language": "en",
        "fixture": "unused.wav",
        "sentences": [{"text": "hello world"}],
        "thresholds": {"cer_max": 0.15},
    }

    report = run_eval.evaluate_case(FakeTranscriber(), case)

    assert report["elapsed_seconds"] == 1.0
    assert report["rtf"] == 0.1
    assert report["cer"] == 0.0
    assert report["cer_errors"] == 0
    assert report["cer_reference_units"] == 10
    assert report["wer"] == 0.0
    assert report["wer_errors"] == 0
    assert report["wer_reference_units"] == 2
    assert report["wer_tokenizer"] == "unicode-word"
    assert report["passed"] is True


def test_nonspeech_report_omits_flagged_ranges_that_have_no_usable_time():
    class NanRangeTranscriber:
        def transcribe(self, path):
            return TranscriptionResult(
                segments=[
                    TranscriptSegment(
                        start=float("nan"),
                        end=1.0,
                        text="invented",
                        no_speech_prob=0.9,
                    )
                ],
                duration_seconds=1.0,
                detected_language="en",
                language_probability=0.9,
            )

    case = {
        "id": "noise-test",
        "kind": "nonspeech",
        "language": "en",
        "fixture": "unused.wav",
        "sentences": [],
    }

    report = run_eval.evaluate_case(NanRangeTranscriber(), case)

    assert report["flagged_ranges"] == []
    json.dumps(report, allow_nan=False)


def _valid_case(case_id="en-test"):
    return {
        "id": case_id,
        "kind": "accuracy",
        "language": "en",
        "fixture": "unused.wav",
        "sentences": [{"text": "hello world"}],
        "thresholds": {"cer_max": 0.15},
    }


def _write_cases(tmp_path, cases):
    (tmp_path / "cases.json").write_text(
        json.dumps({"cases": cases}), encoding="utf-8"
    )


def test_shipped_cases_all_validate():
    raw = json.loads((Path(__file__).resolve().parent.parent / "eval" / "cases.json").read_text(encoding="utf-8"))
    loaded = run_eval.load_cases_detailed()
    assert loaded.problems == []
    assert len(loaded.cases) == len(raw["cases"])


def test_validate_cases_rejects_null_and_missing_id_with_reasons():
    valid = _valid_case()
    loaded = run_eval.validate_cases(
        [valid, None, {"kind": "accuracy", "language": "en", "fixture": "x.wav", "sentences": []}]
    )
    assert loaded.cases == [valid]
    assert len(loaded.problems) == 2
    assert "cases[1]" in loaded.problems[0]
    assert "object" in loaded.problems[0]
    assert "cases[2]" in loaded.problems[1]
    assert "id" in loaded.problems[1]


def test_main_skips_malformed_unselected_cases_and_runs_valid_case(monkeypatch, tmp_path, capsys):
    valid = _valid_case("selected-ok")
    _write_cases(tmp_path, [valid, None, {"kind": "accuracy"}])
    monkeypatch.setattr(run_eval, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(run_eval, "Transcriber", lambda model_path=None: FakeTranscriber())

    exit_code = run_eval.main(["--only", "selected-ok", "--model-path", "unused"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "[PASS] selected-ok" in captured.out
    assert "cases[1]" in captured.err
    assert "cases[2]" in captured.err
    reports = json.loads((tmp_path / "last-report.json").read_text(encoding="utf-8"))
    assert [report["id"] for report in reports] == ["selected-ok"]


def test_main_reports_reason_and_fails_cleanly_when_every_case_is_invalid(monkeypatch, tmp_path, capsys):
    _write_cases(tmp_path, [None])
    monkeypatch.setattr(run_eval, "EVAL_DIR", tmp_path)

    def fail_if_constructed(model_path=None):
        raise AssertionError("transcriber must not be constructed when no valid case remains")

    monkeypatch.setattr(run_eval, "Transcriber", fail_if_constructed)

    exit_code = run_eval.main([])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "cases[0]" in captured.err
    assert "no cases selected" in captured.err


def test_validate_cases_rejects_malformed_optional_fields_the_runner_consumes():
    case = _valid_case()
    case["report_only"] = "false"
    case["thresholds"] = {"cer_max": "0.15"}

    loaded = run_eval.validate_cases([case])

    assert loaded.cases == []
    assert len(loaded.problems) == 2
    assert "report_only must be a boolean" in loaded.problems[0]
    assert "thresholds.cer_max must be a finite number" in loaded.problems[1]


def test_validate_case_handles_non_scalar_kind_without_raising():
    case = _valid_case()
    case["kind"] = []

    loaded = run_eval.validate_cases([case])

    assert loaded.cases == []
    assert loaded.problems == ["skipping cases[0] ('en-test'): kind must be a string"]


def test_validate_cases_rejects_fixture_paths_that_escape_the_eval_root():
    for fixture in ("", "../escape.wav", "/tmp/escape.wav", "C:/tmp/escape.wav", "..\\escape.wav"):
        case = _valid_case()
        case["fixture"] = fixture

        loaded = run_eval.validate_cases([case])

        assert loaded.cases == []
        assert loaded.problems == [
            "skipping cases[0] ('en-test'): fixture must be a non-empty relative path that stays inside the eval directory"
        ]


def test_validate_cases_accepts_a_normal_nested_fixture_path():
    case = _valid_case()
    case["fixture"] = "fixtures/nested/input.wav"

    loaded = run_eval.validate_cases([case])

    assert loaded.cases == [case]
    assert loaded.problems == []


def test_main_preserves_previous_report_when_the_report_write_fails(monkeypatch, tmp_path, capsys):
    _write_cases(tmp_path, [_valid_case("selected-ok")])
    report_path = tmp_path / "last-report.json"
    report_path.write_text("previous complete report", encoding="utf-8")
    monkeypatch.setattr(run_eval, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(run_eval, "Transcriber", lambda model_path=None: FakeTranscriber())

    def fail_report_flush(fd):
        raise OSError("simulated disk full during report write")

    monkeypatch.setattr(os, "fsync", fail_report_flush)

    with pytest.raises(OSError, match="simulated disk full during report write"):
        run_eval.main(["--only", "selected-ok", "--model-path", "unused"])

    capsys.readouterr()
    assert report_path.read_text(encoding="utf-8") == "previous complete report"
    assert not list(tmp_path.glob("moji-output-*.tmp"))


class _BoundaryTranscriber:
    """Returns the first sentence whole and drops the second entirely."""

    def transcribe(self, path):
        return TranscriptionResult(
            segments=[
                TranscriptSegment(start=0.0, end=2.0, text="a" * 35 + " apple")
            ],
            duration_seconds=10.0,
            detected_language="en",
            language_probability=0.99,
        )


def _boundary_case(thresholds):
    return {
        "id": "en-boundary-omission",
        "kind": "boundary",
        "language": "en",
        "fixture": "unused.wav",
        "sentences": [
            {"text": "a" * 35 + " apple", "markers": ["apple"]},
            {"text": "b" * 35 + " banana", "markers": ["banana"]},
        ],
        "thresholds": thresholds,
    }


def test_boundary_report_carries_omission_fields_without_threshold():
    report = run_eval.evaluate_case(
        _BoundaryTranscriber(), _boundary_case({"missing_max": 1})
    )
    assert report["long_omissions"] == 1
    assert report["longest_omission"] == 41
    assert report["passed"] is True


def test_boundary_long_omissions_max_threshold_fails_the_case():
    report = run_eval.evaluate_case(
        _BoundaryTranscriber(),
        _boundary_case({"missing_max": 1, "long_omissions_max": 0}),
    )
    assert report["passed"] is False
    assert any("long omissions" in failure for failure in report["failures"])
