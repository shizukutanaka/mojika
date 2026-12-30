"""Transcriber segment capture: word timings and confidence signals.

Uses a fake engine model so no real model files are needed. The fake
records the arguments transcribe() was called with, which pins the
word_timestamps=True switch that the subtitle cue splitting relies on.
"""

import math
import sys
import threading
from types import SimpleNamespace

import pytest

import moji.transcriber as transcriber_module
from moji.transcriber import Transcriber


class _FakeModel:
    def __init__(self, segments):
        self._segments = segments
        self.calls = []

    def transcribe(self, path, **kwargs):
        self.calls.append(kwargs)
        info = SimpleNamespace(language="en", language_probability=0.98)
        return iter(self._segments), info


def _run(monkeypatch, fake_segments):
    model = _FakeModel(fake_segments)
    transcriber = object.__new__(Transcriber)
    transcriber._model = model
    transcriber._model_lock = threading.Lock()
    monkeypatch.setattr(transcriber_module, "probe_duration", lambda path: 30.0)
    result = transcriber.transcribe("unused.wav")
    return model, result


def test_transcribe_requests_word_timestamps(monkeypatch):
    model, _ = _run(monkeypatch, [])
    assert model.calls[0]["word_timestamps"] is True
    assert model.calls[0]["beam_size"] == 5
    assert model.calls[0]["vad_filter"] is True


def test_transcribe_omits_vad_parameters_when_threshold_is_unset(monkeypatch):
    model, _ = _run(monkeypatch, [])
    assert "vad_parameters" not in model.calls[0]


def _run_with_threshold(monkeypatch, threshold):
    model = _FakeModel([])
    transcriber = object.__new__(Transcriber)
    transcriber._model = model
    transcriber._model_lock = threading.Lock()
    transcriber.vad_threshold = threshold
    monkeypatch.setattr(transcriber_module, "probe_duration", lambda path: 30.0)
    transcriber.transcribe("unused.wav")
    return model


def test_transcribe_passes_vad_parameters_when_threshold_is_set(monkeypatch):
    model = _run_with_threshold(monkeypatch, 0.3)
    assert model.calls[0]["vad_parameters"] == {"threshold": 0.3}


def test_transcribe_rejects_an_invalid_threshold_instead_of_substituting(monkeypatch):
    with pytest.raises(ValueError):
        _run_with_threshold(monkeypatch, 1.5)


def test_constructor_rejects_an_invalid_vad_threshold(tmp_path):
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model.bin").write_bytes(b"stub")
    with pytest.raises(ValueError):
        Transcriber(model_dir, vad_threshold="0.3")
    with pytest.raises(ValueError):
        Transcriber(model_dir, vad_threshold=float("nan"))


def test_transcribe_keeps_words_and_confidence_signals(monkeypatch):
    fake_segment = SimpleNamespace(
        start=1.0,
        end=4.5,
        text=" Hello there. ",
        words=[
            SimpleNamespace(start=1.0, end=2.0, word=" Hello"),
            SimpleNamespace(start=2.0, end=4.5, word=" there."),
        ],
        no_speech_prob=0.03,
        avg_logprob=-0.25,
    )
    _, result = _run(monkeypatch, [fake_segment])
    (segment,) = result.segments
    assert (segment.start, segment.end, segment.text) == (1.0, 4.5, "Hello there.")
    assert [(w.start, w.end, w.word) for w in segment.words] == [
        (1.0, 2.0, " Hello"),
        (2.0, 4.5, " there."),
    ]
    assert segment.no_speech_prob == 0.03
    assert segment.avg_logprob == -0.25
    assert segment.likely_not_speech is False


def test_transcribe_flags_likely_hallucinated_segment(monkeypatch):
    fake_segment = SimpleNamespace(
        start=0.0,
        end=6.0,
        text="Thank you for watching!",
        words=[],
        no_speech_prob=0.93,
        avg_logprob=-1.8,
    )
    _, result = _run(monkeypatch, [fake_segment])
    (segment,) = result.segments
    assert segment.likely_not_speech is True


def test_transcribe_tolerates_missing_confidence_fields(monkeypatch):
    # Older or partial engine results may not carry the confidence
    # attributes at all; the segment must still transcribe, unflagged.
    fake_segment = SimpleNamespace(start=0.0, end=1.0, text="plain")
    _, result = _run(monkeypatch, [fake_segment])
    (segment,) = result.segments
    assert segment.words == ()
    assert segment.no_speech_prob is None
    assert segment.avg_logprob is None
    assert segment.likely_not_speech is False


def test_transcribe_skips_words_with_unusable_times(monkeypatch):
    fake_segment = SimpleNamespace(
        start=0.0,
        end=3.0,
        text="some words",
        words=[
            SimpleNamespace(start=float("nan"), end=1.0, word=" bad"),
            SimpleNamespace(start=1.0, end=2.0, word=" good"),
            SimpleNamespace(start=None, end=3.0, word=" ugly"),
        ],
        no_speech_prob=0.2,
        avg_logprob=-0.4,
    )
    _, result = _run(monkeypatch, [fake_segment])
    (segment,) = result.segments
    assert [(w.start, w.end, w.word) for w in segment.words] == [(1.0, 2.0, " good")]


def test_transcribe_reports_progress_from_segment_end_over_media_duration(monkeypatch):
    fake_segments = [
        SimpleNamespace(start=0.0, end=6.0, text="first"),
        SimpleNamespace(start=6.0, end=15.0, text="second"),
    ]
    model = _FakeModel(fake_segments)
    transcriber = object.__new__(Transcriber)
    transcriber._model = model
    transcriber._model_lock = threading.Lock()
    monkeypatch.setattr(transcriber_module, "probe_duration", lambda path: 30.0)
    progress = []

    transcriber.transcribe("unused.wav", progress_callback=progress.append)

    assert progress == [0.2, 0.5, 1.0]


def test_transcribe_uses_instance_speed_knobs(monkeypatch):
    model = _FakeModel([])
    transcriber = object.__new__(Transcriber)
    transcriber._model = model
    transcriber._model_lock = threading.Lock()
    transcriber.beam_size = 1
    transcriber.vad_filter = False
    monkeypatch.setattr(transcriber_module, "probe_duration", lambda path: 30.0)

    transcriber.transcribe("unused.wav")

    assert model.calls[0]["beam_size"] == 1
    assert model.calls[0]["vad_filter"] is False


def test_load_model_uses_instance_engine_knobs(monkeypatch, tmp_path):
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model.bin").write_bytes(b"stub")
    captured = {}

    class FakeWhisperModel:
        def __init__(self, path, **kwargs):
            captured["path"] = path
            captured.update(kwargs)

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=FakeWhisperModel))
    transcriber = Transcriber(
        model_dir,
        compute_type="float16",
        cpu_threads=2,
        num_workers=3,
    )

    transcriber._load_model()

    assert captured == {
        "path": str(model_dir.resolve()),
        "device": "cpu",
        "compute_type": "float16",
        "cpu_threads": 2,
        "num_workers": 3,
    }


def test_vad_transcription_preserves_engine_edge_segments(monkeypatch):
    fake_segments = [
        SimpleNamespace(start=0.0, end=4.0, text="first words"),
        SimpleNamespace(start=25.0, end=30.0, text="last words"),
    ]
    model, result = _run(monkeypatch, fake_segments)

    assert model.calls[0]["vad_filter"] is True
    assert result.segments[0].start == 0.0
    assert result.segments[0].text == "first words"
    assert result.segments[-1].end == 30.0
    assert result.segments[-1].text == "last words"


def test_transcribe_keeps_text_when_segment_times_are_unusable(monkeypatch):
    fake_segment = SimpleNamespace(start=None, end=object(), text=" text survives ", words=[])

    _, result = _run(monkeypatch, [fake_segment])

    (segment,) = result.segments
    assert segment.text == "text survives"
    assert math.isnan(segment.start)
    assert math.isnan(segment.end)


def test_transcribe_treats_nonfinite_language_probability_as_not_reported(monkeypatch):
    model = _FakeModel([])

    def transcribe(path, **kwargs):
        return iter([]), SimpleNamespace(language="en", language_probability=float("nan"))

    model.transcribe = transcribe
    transcriber = object.__new__(Transcriber)
    transcriber._model = model
    transcriber._model_lock = threading.Lock()
    monkeypatch.setattr(transcriber_module, "probe_duration", lambda path: 30.0)

    result = transcriber.transcribe("unused.wav")

    assert result.language_probability == 0.0


def test_transcribe_duration_fallback_ignores_unusable_segment_times(monkeypatch):
    fake_segment = SimpleNamespace(start=None, end=float("nan"), text="text", words=[])
    model = _FakeModel([fake_segment])
    transcriber = object.__new__(Transcriber)
    transcriber._model = model
    transcriber._model_lock = threading.Lock()
    monkeypatch.setattr(transcriber_module, "probe_duration", lambda path: None)

    result = transcriber.transcribe("unused.wav")

    assert result.duration_seconds == 0.0
