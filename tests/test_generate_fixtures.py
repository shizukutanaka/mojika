"""Input-validation tests for eval/generate_fixtures.py."""

import importlib.util
import json
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "eval_generate_fixtures", Path(__file__).resolve().parent.parent / "eval" / "generate_fixtures.py"
)
generate_fixtures = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(generate_fixtures)


def _valid_case(case_id="en-test"):
    return {
        "id": case_id,
        "kind": "nonspeech",
        "language": "en",
        "fixture": "fixtures/test.wav",
        "sentences": [],
        "synth": "silence",
        "duration_seconds": 0.01,
    }


def _write_cases(tmp_path, cases):
    (tmp_path / "cases.json").write_text(
        json.dumps({"cases": cases}), encoding="utf-8"
    )


def test_shipped_cases_all_validate_for_fixture_generation():
    raw = json.loads((Path(__file__).resolve().parent.parent / "eval" / "cases.json").read_text(encoding="utf-8"))

    loaded = generate_fixtures.load_fixture_cases_detailed()

    assert loaded.problems == []
    assert len(loaded.cases) == len(raw["cases"])


def test_main_rejects_null_case_with_reason_before_generating_anything(monkeypatch, tmp_path, capsys):
    _write_cases(tmp_path, [_valid_case(), None])
    monkeypatch.setattr(generate_fixtures, "EVAL_DIR", tmp_path)

    def fail_if_generated(case, work_dir):
        raise AssertionError("fixture generation must not start when cases.json is invalid")

    monkeypatch.setattr(generate_fixtures, "build_fixture", fail_if_generated)

    exit_code = generate_fixtures.main([])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "cases[1]" in captured.err
    assert "must be a JSON object" in captured.err
    assert "no fixtures were generated" in captured.err
    assert not (tmp_path / "fixtures" / "test.wav").exists()


def test_main_generates_valid_nonspeech_fixture(monkeypatch, tmp_path, capsys):
    _write_cases(tmp_path, [_valid_case()])
    monkeypatch.setattr(generate_fixtures, "EVAL_DIR", tmp_path)

    exit_code = generate_fixtures.main([])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert "fixtures/test.wav" in captured.out
    assert (tmp_path / "fixtures" / "test.wav").is_file()


def test_main_reports_each_broken_case_index_before_generating_anything(monkeypatch, tmp_path, capsys):
    missing_synth = _valid_case()
    del missing_synth["synth"]
    _write_cases(tmp_path, [None, missing_synth])
    monkeypatch.setattr(generate_fixtures, "EVAL_DIR", tmp_path)

    def fail_if_generated(case, work_dir):
        raise AssertionError("fixture generation must not start when cases.json is invalid")

    monkeypatch.setattr(generate_fixtures, "build_fixture", fail_if_generated)

    exit_code = generate_fixtures.main([])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "cases[0]" in captured.err
    assert "must be a JSON object" in captured.err
    assert "cases[1]" in captured.err
    assert "missing required key(s): synth" in captured.err
    assert not (tmp_path / "fixtures" / "test.wav").exists()


def test_generation_validation_rejects_missing_and_unknown_synth():
    missing = _valid_case()
    del missing["synth"]
    unknown = _valid_case()
    unknown["synth"] = "unknown"

    missing_loaded = generate_fixtures.validate_generation_case(missing, 0)
    unknown_loaded = generate_fixtures.validate_generation_case(unknown, 0)

    assert missing_loaded == ["skipping cases[0] ('en-test'): missing required key(s): synth"]
    assert unknown_loaded == ["skipping cases[0] ('en-test'): unknown synth: unknown"]


def test_generation_validation_rejects_unusable_tts_text():
    case = _valid_case()
    case.update(
        {
            "kind": "accuracy",
            "sentences": [{"text": "こんにちは", "tts_text": None}],
            "synth": "espeak-ng",
        }
    )
    del case["duration_seconds"]

    problems = generate_fixtures.validate_generation_case(case, 0)

    assert problems == ["skipping cases[0] ('en-test'): sentences[0].tts_text must be a string"]


def test_generation_validation_rejects_nonnumeric_duration():
    case = _valid_case()
    case["duration_seconds"] = "0.01"

    problems = generate_fixtures.validate_generation_case(case, 0)

    assert problems == ["skipping cases[0] ('en-test'): duration_seconds must be a finite number when present"]


@pytest.mark.parametrize("duration", [-1.0, 0.0, 0.000001])
def test_generation_validation_rejects_durations_that_silently_generate_empty_audio(duration):
    case = _valid_case()
    case["duration_seconds"] = duration

    problems = generate_fixtures.validate_generation_case(case, 0)

    assert problems == [
        "skipping cases[0] ('en-test'): duration_seconds must produce at least one audio sample when present"
    ]


def test_failed_nonspeech_fixture_write_preserves_the_existing_fixture(monkeypatch, tmp_path):
    fixture = tmp_path / "fixtures" / "test.wav"
    fixture.parent.mkdir()
    fixture.write_bytes(b"previous complete fixture")
    monkeypatch.setattr(generate_fixtures, "EVAL_DIR", tmp_path)

    def fail_after_partial_write(path, mode):
        Path(path).write_bytes(b"truncated fixture")
        raise OSError("simulated disk full during fixture write")

    monkeypatch.setattr(generate_fixtures.wave, "open", fail_after_partial_write)

    with pytest.raises(OSError, match="simulated disk full during fixture write"):
        generate_fixtures.build_fixture(_valid_case(), tmp_path / "work")

    assert fixture.read_bytes() == b"previous complete fixture"
    assert [path.name for path in fixture.parent.iterdir()] == ["test.wav"]


@pytest.mark.parametrize("duration", [1_000_000.0, 10**1000])
def test_generation_validation_rejects_durations_that_do_not_fit_in_wav(duration):
    case = _valid_case()
    case["duration_seconds"] = duration

    problems = generate_fixtures.validate_generation_case(case, 0)

    assert problems == [
        "skipping cases[0] ('en-test'): duration_seconds must fit within the WAV format when present"
    ]


@pytest.mark.parametrize("synth", ["silence", "tones"])
def test_nonspeech_fixture_generation_peak_memory_is_bounded(synth, tmp_path):
    import tracemalloc

    case = _valid_case()
    case["synth"] = synth
    case["duration_seconds"] = 5.0
    out_path = tmp_path / "out.wav"

    tracemalloc.start()
    try:
        if synth == "silence":
            generate_fixtures._synthesize_silence(case, out_path)
        else:
            generate_fixtures._synthesize_tones(case, out_path)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 200_000
