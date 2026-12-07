import moji.app as app_module
from moji.config import AppConfig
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
