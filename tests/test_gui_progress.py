"""Progress display stays visibly alive while the engine cannot report positions."""

import threading
from types import SimpleNamespace

import moji.app as app_module
from moji.i18n import Translator


class FakeWidget:
    def __init__(self):
        self.configure_calls = []
        self.values = []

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
        self.values.append(value)


class ManualClock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


def make_bare_app(monkeypatch):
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

    scheduled = []
    cancelled = []

    def after(delay, callback, *args):
        scheduled.append((delay, callback, args))
        return len(scheduled)

    def after_cancel(job):
        cancelled.append(job)

    app.after = after
    app.after_cancel = after_cancel
    return app, scheduled, cancelled


def install_fake_thread(monkeypatch):
    class FakeThread:
        def __init__(self, target=None, args=(), daemon=None):
            self.target = target
            self.args = args
            self.started = False

        def start(self):
            self.started = True

        def is_alive(self):
            return False

    monkeypatch.setattr(
        app_module, "threading", SimpleNamespace(Thread=FakeThread, Event=threading.Event)
    )


def latest_label(app):
    return app.progress_label.configure_calls[-1]["text"]


def test_progress_label_keeps_elapsed_time_moving_while_percent_is_coarse(monkeypatch, tmp_path):
    install_fake_thread(monkeypatch)
    clock = ManualClock()
    monkeypatch.setattr(app_module, "monotonic", clock)
    app, scheduled, _cancelled = make_bare_app(monkeypatch)
    source = tmp_path / "clip.wav"
    source.write_bytes(b"fake media bytes")

    app_module.MojiApp._begin_transcription(app, source)
    app_module.MojiApp._on_progress(app, 0.02, "transcribing")

    assert latest_label(app) == "Transcribing locally… 2% · 0:00"
    assert scheduled

    clock.now += 21.4
    _delay, tick, _args = scheduled[-1]
    tick()

    assert latest_label(app) == "Transcribing locally… 2% · 0:21"

    app_module.MojiApp._on_progress(app, 0.51, "transcribing")
    assert latest_label(app) == "Transcribing locally… 51% · 0:21"


def test_progress_clock_stops_on_success_and_final_label_is_exact(monkeypatch, tmp_path):
    install_fake_thread(monkeypatch)
    clock = ManualClock()
    monkeypatch.setattr(app_module, "monotonic", clock)
    app, _scheduled, cancelled = make_bare_app(monkeypatch)
    source = tmp_path / "clip.wav"
    source.write_bytes(b"fake media bytes")
    result = SimpleNamespace(
        transcript=SimpleNamespace(segments=[], duration_seconds=30.0)
    )

    app_module.MojiApp._begin_transcription(app, source)
    clock.now += 5.0
    app_module.MojiApp._on_success(app, result)

    assert app.progress.values[-1] == 1
    assert latest_label(app) == "100%"
    assert cancelled


def test_elapsed_format_includes_hours_only_when_needed():
    assert app_module._format_elapsed(0) == "0:00"
    assert app_module._format_elapsed(61.9) == "1:01"
    assert app_module._format_elapsed(3723) == "1:02:03"


def test_restarting_progress_clock_cancels_previous_tick(monkeypatch):
    clock = ManualClock()
    monkeypatch.setattr(app_module, "monotonic", clock)
    app, scheduled, cancelled = make_bare_app(monkeypatch)

    app_module.MojiApp._start_progress_clock(app)
    first_job = len(scheduled)
    app_module.MojiApp._start_progress_clock(app)

    assert cancelled == [first_job]
    assert len(scheduled) == 2


def test_progress_clock_stops_on_cancel_and_error(monkeypatch):
    clock = ManualClock()
    monkeypatch.setattr(app_module, "monotonic", clock)

    for completion in (
        lambda app: app_module.MojiApp._on_cancelled(app),
        lambda app: app_module.MojiApp._on_error(app, RuntimeError("boom")),
    ):
        app, scheduled, cancelled = make_bare_app(monkeypatch)
        app_module.MojiApp._start_progress_clock(app)
        completion(app)
        assert cancelled == [len(scheduled)]
