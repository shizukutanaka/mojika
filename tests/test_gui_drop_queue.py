"""Files arriving while a transcription is running must not vanish.

_start_file used to return silently whenever the worker thread was alive,
so a file dropped during model loading or transcription was discarded
with no feedback at all. Now the file is validated as usual (errors still
surface immediately) and queued; it starts when the current job ends.
"""

import threading
from pathlib import Path
from types import SimpleNamespace

import moji.app as app_module
from moji.config import AppConfig
from moji.formats import TranscriptSegment
from moji.i18n import Translator


class FakeWidget:
    def __init__(self):
        self.configure_calls = []

    def configure(self, **kwargs):
        self.configure_calls.append(kwargs)

    def delete(self, *args):
        pass

    def insert(self, *args):
        pass

    def grid(self):
        pass

    def grid_remove(self):
        pass

    def set(self, value):
        pass


class AliveWorker:
    def is_alive(self):
        return True


def make_bare_app():
    app = object.__new__(app_module.MojiApp)
    app.translator = Translator("en")
    app.cancel_event = threading.Event()
    app.worker = None
    app.pending_files = []
    app.output_text = ""
    app._progress_clock_running = False
    app._progress_clock_job = None
    app._progress_started_at = None
    app._progress_fraction = 0.0
    app._progress_stage = "converting"
    app.after = lambda delay, callback, *args: 1
    app.after_cancel = lambda job: None
    for name in (
        "textbox",
        "copy_button",
        "open_button",
        "cancel_button",
        "success_frame",
        "progress",
        "status_label",
        "progress_label",
        "cost_label",
    ):
        setattr(app, name, FakeWidget())
    return app


def install_fake_thread(monkeypatch):
    created = []

    class FakeThread:
        def __init__(self, target=None, args=(), daemon=None):
            self.target = target
            self.args = args
            self.started = False
            created.append(self)

        def start(self):
            self.started = True

        def is_alive(self):
            return False

    monkeypatch.setattr(
        app_module, "threading", SimpleNamespace(Thread=FakeThread, Event=threading.Event)
    )
    return created


def make_media_file(tmp_path, name="clip.mp3"):
    path = tmp_path / name
    path.write_bytes(b"fake media bytes")
    return path


def test_file_arriving_while_busy_is_queued_not_discarded(tmp_path, monkeypatch):
    created = install_fake_thread(monkeypatch)
    app = make_bare_app()
    app.worker = AliveWorker()
    media = make_media_file(tmp_path)

    app_module.MojiApp._start_file(app, str(media))

    assert app.pending_files == [media.resolve()]
    assert created == []


def test_invalid_file_while_busy_errors_immediately_and_is_not_queued(tmp_path, monkeypatch):
    install_fake_thread(monkeypatch)
    errors = []
    monkeypatch.setattr(
        app_module,
        "messagebox",
        SimpleNamespace(showerror=lambda title, message: errors.append((title, message))),
    )
    app = make_bare_app()
    app.worker = AliveWorker()
    bad = tmp_path / "notes.txt"
    bad.write_text("not media", encoding="utf-8")

    app_module.MojiApp._start_file(app, str(bad))

    assert errors == [(app_module.APP_NAME, "Choose a supported audio or video file.")]
    assert app.pending_files == []


def test_missing_file_while_busy_errors_immediately_and_is_not_queued(tmp_path, monkeypatch):
    install_fake_thread(monkeypatch)
    errors = []
    monkeypatch.setattr(
        app_module,
        "messagebox",
        SimpleNamespace(showerror=lambda title, message: errors.append((title, message))),
    )
    app = make_bare_app()
    app.worker = AliveWorker()

    app_module.MojiApp._start_file(app, str(tmp_path / "gone.mp3"))

    assert errors == [(app_module.APP_NAME, "The selected file does not exist.")]
    assert app.pending_files == []


def test_file_arriving_while_idle_starts_immediately(tmp_path, monkeypatch):
    created = install_fake_thread(monkeypatch)
    app = make_bare_app()
    media = make_media_file(tmp_path)

    app_module.MojiApp._start_file(app, str(media))

    assert app.pending_files == []
    assert len(created) == 1
    assert created[0].args == (media.resolve(),)
    assert created[0].started


def test_queued_file_starts_when_current_job_succeeds(tmp_path, monkeypatch):
    created = install_fake_thread(monkeypatch)
    app = make_bare_app()
    queued = make_media_file(tmp_path, "next.mp3")
    app.pending_files = [queued.resolve()]
    result = SimpleNamespace(
        transcript=SimpleNamespace(
            segments=[TranscriptSegment(0.0, 1.0, "hello")],
            duration_seconds=30.0,
        )
    )

    app_module.MojiApp._on_success(app, result)

    assert app.pending_files == []
    assert len(created) == 1
    assert created[0].args == (queued.resolve(),)
    assert created[0].started


def test_queued_file_starts_when_current_job_is_cancelled(tmp_path, monkeypatch):
    created = install_fake_thread(monkeypatch)
    app = make_bare_app()
    queued = make_media_file(tmp_path, "next.mp3")
    app.pending_files = [queued.resolve()]

    app_module.MojiApp._on_cancelled(app)

    assert app.pending_files == []
    assert len(created) == 1
    assert created[0].args == (queued.resolve(),)


def test_queued_file_starts_when_current_job_errors(tmp_path, monkeypatch):
    created = install_fake_thread(monkeypatch)
    app = make_bare_app()
    queued = make_media_file(tmp_path, "next.mp3")
    app.pending_files = [queued.resolve()]

    app_module.MojiApp._on_error(app, RuntimeError("boom"))

    assert app.pending_files == []
    assert len(created) == 1
    assert created[0].args == (queued.resolve(),)


def test_queue_is_fifo_across_completions(tmp_path, monkeypatch):
    created = install_fake_thread(monkeypatch)
    app = make_bare_app()
    app.worker = AliveWorker()
    first = make_media_file(tmp_path, "first.mp3")
    second = make_media_file(tmp_path, "second.mp3")

    app_module.MojiApp._start_file(app, str(first))
    app_module.MojiApp._start_file(app, str(second))
    assert app.pending_files == [first.resolve(), second.resolve()]

    app.worker = None
    app_module.MojiApp._on_cancelled(app)
    app_module.MojiApp._on_cancelled(app)

    assert [thread.args[0] for thread in created] == [first.resolve(), second.resolve()]
    assert app.pending_files == []
    assert Path(created[0].args[0]).name == "first.mp3"


def test_transcription_uses_vad_filter_from_loaded_config(tmp_path, monkeypatch):
    app = make_bare_app()
    app.config = AppConfig(vad_filter=False)
    app.after = lambda delay, callback, *args: callback(*args)
    calls = []

    def fake_transcribe(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError("stop after capture")

    monkeypatch.setattr(app_module, "transcribe_media_file", fake_transcribe)
    media = make_media_file(tmp_path)

    app_module.MojiApp._run_transcription(app, media)

    assert calls[0][1]["vad_filter"] is False
