"""REAL Silero VAD on REAL speech (tests/audio/jfk.wav, public-domain JFK clip). No fakes."""
import numpy as np

from app.services.vad import EnergyVAD, FRAME, SileroVAD, new_vad


def _probs(vad, audio):
    return np.array([vad(audio[i : i + FRAME]) for i in range(0, len(audio) - FRAME + 1, FRAME)])


def test_silero_is_used_and_separates_speech_from_silence_and_noise(jfk):
    vad = new_vad()
    assert isinstance(vad, SileroVAD), "bundled Silero model should load (no PyTorch needed)"

    speech = _probs(vad, jfk)
    assert 0.45 < (speech > 0.5).mean() < 0.85  # clip is ~60% speech with pauses

    vad.reset()
    assert _probs(vad, np.zeros(FRAME * 60, dtype=np.float32)).max() < 0.1
    vad.reset()
    noise = (np.random.default_rng(0).standard_normal(FRAME * 60) * 0.01).astype(np.float32)
    assert _probs(vad, noise).max() < 0.5


def test_vad_streaming_cost_is_tiny(jfk):
    import time

    vad = new_vad()
    t = time.perf_counter()
    n = len(_probs(vad, jfk))
    per_frame_ms = (time.perf_counter() - t) / n * 1000
    assert per_frame_ms < 5  # a 32 ms frame must cost far less than 32 ms


def test_energy_fallback_gate():
    vad = EnergyVAD()
    assert vad(np.zeros(FRAME, dtype=np.float32)) == 0.0
    assert vad(np.full(FRAME, 0.1, dtype=np.float32)) == 1.0
