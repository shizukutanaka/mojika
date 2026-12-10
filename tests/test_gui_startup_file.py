"""Startup with a media file argument (drop onto exe / "Open with" / CLI arg).

main() must hand the first argument to the same _start_file path used by
the file dialog and drag & drop, so the gesture starts transcription
instead of being silently ignored.
"""

import sys

import moji.app as app_module


class FakeApp:
    def __init__(self):
        self.started = []
        self.mainloop_ran = False

    def after(self, _delay, func, *args):
        func(*args)

    def _start_file(self, filename):
        self.started.append(filename)

    def mainloop(self):
        self.mainloop_ran = True


def _run_main(monkeypatch, argv):
    fake = FakeApp()
    monkeypatch.setattr(app_module, "MojiApp", lambda: fake)
    app_module.main(argv)
    return fake


def test_main_starts_file_passed_as_argument(monkeypatch):
    fake = _run_main(monkeypatch, ["movie.mp4"])
    assert fake.started == ["movie.mp4"]
    assert fake.mainloop_ran


def test_main_without_argument_starts_nothing(monkeypatch):
    fake = _run_main(monkeypatch, [])
    assert fake.started == []
    assert fake.mainloop_ran


def test_main_defaults_to_sys_argv(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["Mojika", "song.mp3"])
    fake = _run_main(monkeypatch, None)
    assert fake.started == ["song.mp3"]
