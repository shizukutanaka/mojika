"""Pipeline progress mapping keeps transcription positions truthful."""

from types import SimpleNamespace

import moji.pipeline as pipeline_module
from moji.pipeline import transcribe_media_file


class _Engine:
    def transcribe(self, path, cancel_event=None, progress_callback=None):
        assert progress_callback is not None
        progress_callback(0.0)
        progress_callback(0.5)
        progress_callback(1.0)
        return SimpleNamespace(segments=[], duration_seconds=30.0)


def test_pipeline_maps_transcription_fraction_into_remaining_progress_range(tmp_path, monkeypatch):
    source = tmp_path / "clip.wav"
    source.write_bytes(b"fake media bytes")
    monkeypatch.setattr(
        pipeline_module,
        "convert_to_wav16k",
        lambda path, cancel_event=None: (path, None),
    )
    monkeypatch.setattr(pipeline_module, "write_outputs", lambda result, source, output_dir=None: {})
    events = []

    transcribe_media_file(
        source,
        transcriber=_Engine(),
        progress_callback=lambda fraction, stage: events.append((fraction, stage)),
    )

    assert events == [
        (0.0, "converting"),
        (0.02, "transcribing"),
        (0.02, "transcribing"),
        (0.51, "transcribing"),
        (1.0, "transcribing"),
    ]


def test_pipeline_passes_vad_filter_to_constructed_transcriber(tmp_path, monkeypatch):
    source = tmp_path / "clip.wav"
    source.write_bytes(b"fake media bytes")
    monkeypatch.setattr(
        pipeline_module,
        "convert_to_wav16k",
        lambda path, cancel_event=None: (path, None),
    )
    monkeypatch.setattr(pipeline_module, "write_outputs", lambda result, source, output_dir=None: {})
    constructed = []

    def fake_transcriber(model_path=None, vad_filter=True, vad_threshold=None):
        constructed.append(
            {"model_path": model_path, "vad_filter": vad_filter, "vad_threshold": vad_threshold}
        )
        return _Engine()

    monkeypatch.setattr(pipeline_module, "Transcriber", fake_transcriber)

    transcribe_media_file(source, vad_filter=False)

    assert constructed == [{"model_path": None, "vad_filter": False, "vad_threshold": None}]


def test_pipeline_passes_vad_threshold_to_constructed_transcriber(tmp_path, monkeypatch):
    source = tmp_path / "clip.wav"
    source.write_bytes(b"fake media bytes")
    monkeypatch.setattr(
        pipeline_module,
        "convert_to_wav16k",
        lambda path, cancel_event=None: (path, None),
    )
    monkeypatch.setattr(pipeline_module, "write_outputs", lambda result, source, output_dir=None: {})
    constructed = []

    def fake_transcriber(model_path=None, vad_filter=True, vad_threshold=None):
        constructed.append(
            {"model_path": model_path, "vad_filter": vad_filter, "vad_threshold": vad_threshold}
        )
        return _Engine()

    monkeypatch.setattr(pipeline_module, "Transcriber", fake_transcriber)

    transcribe_media_file(source, vad_threshold=0.3)

    assert constructed == [{"model_path": None, "vad_filter": True, "vad_threshold": 0.3}]
