import tkinter as tk

import moji.app as app_module
from moji.config import AppConfig, ConfigLoadResult
from moji.i18n import Translator


class RecordingLabel:
    def __init__(self):
        self.configure_calls = []

    def configure(self, **kwargs):
        self.configure_calls.append(kwargs)


def make_bare_app():
    app = object.__new__(app_module.MojiApp)
    app.translator = Translator("en")
    app.config = AppConfig()
    app.language_codes = {"English": "en"}
    app.status_label = RecordingLabel()
    app._apply_language = lambda: None
    return app


def test_language_save_failure_is_shown_in_status(monkeypatch):
    app = make_bare_app()

    def fail_save(config):
        raise OSError("disk full")

    monkeypatch.setattr(app_module, "save_config", fail_save)
    app_module.MojiApp._on_language_change(app, "English")

    assert {"text": "Error: disk full"} in app.status_label.configure_calls


def test_startup_config_load_failure_is_shown_in_status(monkeypatch):
    status_label = RecordingLabel()
    noop = lambda *args, **kwargs: None

    monkeypatch.setattr(app_module.ctk.CTk, "__init__", noop)
    monkeypatch.setattr(tk.Wm, "title", noop)
    monkeypatch.setattr(app_module.ctk.CTk, "geometry", noop)
    monkeypatch.setattr(app_module.ctk.CTk, "minsize", noop)
    monkeypatch.setattr(app_module.ctk, "set_appearance_mode", noop)
    monkeypatch.setattr(app_module.ctk, "set_default_color_theme", noop)
    monkeypatch.setattr(app_module.MojiApp, "_build_ui", lambda self: setattr(self, "status_label", status_label))
    monkeypatch.setattr(app_module.MojiApp, "_apply_language", noop)
    monkeypatch.setattr(app_module.MojiApp, "_setup_dnd", noop)
    monkeypatch.setattr(
        app_module,
        "load_config_detailed",
        lambda: ConfigLoadResult(AppConfig(), "permission denied"),
    )

    app_module.MojiApp()

    assert {"text": "Error: permission denied"} in status_label.configure_calls
