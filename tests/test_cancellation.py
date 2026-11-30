import threading

import pytest

from moji.transcriber import Transcriber, TranscriptionCancelled


def test_transcriber_honours_precancelled_event_before_loading_model():
    transcriber = object.__new__(Transcriber)
    event = threading.Event()
    event.set()
    with pytest.raises(TranscriptionCancelled):
        transcriber.transcribe("unused.wav", cancel_event=event)
