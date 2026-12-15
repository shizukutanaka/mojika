"""Report-shape tests for eval/run_eval.py using a fake transcriber."""

import importlib.util
from pathlib import Path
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
