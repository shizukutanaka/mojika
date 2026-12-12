"""Model lookup: bundled location, next-to-the-executable location, and
the guidance shown when the model is missing entirely.

The packaged app ships without the model (it is a separate download),
so these paths decide whether a user who placed the model package next
to the app gets a transcription or an error.
"""

from pathlib import Path

import pytest

from moji import transcriber
from moji.transcriber import ModelNotFoundError, default_model_path, model_candidates


def _make_model_dir(base: Path) -> Path:
    model_dir = base / "models" / "faster-whisper-small"
    model_dir.mkdir(parents=True)
    (model_dir / "model.bin").write_bytes(b"stub")
    return model_dir


def test_bundled_location_is_found(monkeypatch, tmp_path):
    expected = _make_model_dir(tmp_path)
    monkeypatch.setattr(transcriber, "runtime_root", lambda: tmp_path)
    monkeypatch.setattr(transcriber, "executable_dir", lambda: None)
    assert default_model_path() == expected


def test_model_next_to_executable_is_found(monkeypatch, tmp_path):
    app_root = tmp_path / "bundle"
    app_root.mkdir()
    expected = _make_model_dir(tmp_path / "installed")
    monkeypatch.setattr(transcriber, "runtime_root", lambda: app_root)
    monkeypatch.setattr(transcriber, "executable_dir", lambda: tmp_path / "installed")
    assert default_model_path() == expected


def test_candidates_are_deduplicated(monkeypatch, tmp_path):
    monkeypatch.setattr(transcriber, "runtime_root", lambda: tmp_path)
    monkeypatch.setattr(transcriber, "executable_dir", lambda: tmp_path)
    candidates = model_candidates()
    assert len(candidates) == len(set(candidates))


def test_missing_model_error_explains_where_to_put_it(monkeypatch, tmp_path):
    monkeypatch.setattr(transcriber, "runtime_root", lambda: tmp_path)
    monkeypatch.setattr(transcriber, "executable_dir", lambda: None)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ModelNotFoundError) as excinfo:
        default_model_path()
    message = str(excinfo.value)
    assert "models" in message
    assert str(tmp_path / "models" / "faster-whisper-small") in message
