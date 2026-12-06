"""WhisperEngine wrapper logic against a FAKE faster-whisper model object (no weights needed)."""
import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from app.config import get_settings
from app.services.speech_recognition import ModelUnavailable, WhisperEngine


class FakeWhisperModel:
    def __init__(self):
        self.kwargs = None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        seg = SimpleNamespace(words=[SimpleNamespace(word=" Hello", start=0.1, end=0.4),
                                     SimpleNamespace(word=" ", start=0.4, end=0.4),
                                     SimpleNamespace(word=" world.", start=0.5, end=0.9)])
        return iter([seg]), SimpleNamespace(language="en", language_probability=0.97)


def test_engine_parses_words_and_forwards_vocabulary_and_prompt():
    model = FakeWhisperModel()
    engine = WhisperEngine(get_settings(), model_factory=lambda name: model)
    rec = engine.transcribe(np.zeros(16000, dtype=np.float32), model="base", language=None,
                            prompt="earlier text", hotwords="Arya, Peru")
    assert [w.text for w in rec.words] == ["Hello", "world."] and rec.language == "en"
    assert model.kwargs["hotwords"] == "Arya, Peru" and model.kwargs["initial_prompt"] == "earlier text"
    assert model.kwargs["word_timestamps"] is True and model.kwargs["vad_filter"] is False
    assert engine.state == "ready"


def test_model_is_loaded_once_and_unknown_models_refused():
    loads = []
    engine = WhisperEngine(get_settings(), model_factory=lambda n: loads.append(n) or FakeWhisperModel())
    for _ in range(3):
        engine.transcribe(np.zeros(16000, dtype=np.float32), model="base", language="en")
    assert loads == ["base"]
    with pytest.raises(ModelUnavailable):
        engine.load("large-v3")


def test_load_failure_becomes_model_unavailable_without_leaking_details_upward():
    def boom(name):
        raise OSError("network unreachable")

    engine = WhisperEngine(get_settings(), model_factory=boom)
    with pytest.raises(ModelUnavailable):
        engine.transcribe(np.zeros(16000, dtype=np.float32), model="base", language="en")
    assert engine.state == "error"


def test_very_short_audio_skips_inference():
    model = FakeWhisperModel()
    engine = WhisperEngine(get_settings(), model_factory=lambda n: model)
    assert engine.transcribe(np.zeros(100, dtype=np.float32), model="base", language="en").words == []
    assert model.kwargs is None


def test_async_wrapper_runs_off_the_event_loop():
    engine = WhisperEngine(get_settings(), model_factory=lambda n: FakeWhisperModel())
    rec = asyncio.run(engine.transcribe_async(np.zeros(16000, dtype=np.float32), model="base", language="en"))
    assert rec.text == "Hello world."
