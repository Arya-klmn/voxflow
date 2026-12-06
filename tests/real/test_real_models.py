"""REAL-MODEL tests. They use actual Whisper / NLLB weights and real audio, with NO fakes.

They are skipped unless RUN_REAL_MODEL_TESTS=1 and the models are present (see README "Model setup").
Everything else in tests/ uses fakes for the recogniser/translator and says so in its docstring.
"""
import json
import os
import time
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.real_models,
    pytest.mark.skipif(os.getenv("RUN_REAL_MODEL_TESTS") != "1", reason="set RUN_REAL_MODEL_TESTS=1 to run"),
]

AUDIO = Path(__file__).resolve().parents[1] / "audio"
SAMPLES = json.loads((AUDIO / "samples.json").read_text(encoding="utf-8"))
SAMPLES = [s for s in SAMPLES if (AUDIO / s["file"]).exists()]


@pytest.fixture(scope="module")
def settings():
    os.environ.pop("PRELOAD_MODELS", None)
    from app.config import Settings

    return Settings.from_env()


@pytest.fixture(scope="module")
def engine(settings):
    from app.services.speech_recognition import ModelUnavailable, WhisperEngine

    eng = WhisperEngine(settings)
    try:
        eng.load(settings.whisper_model)
    except ModelUnavailable as exc:
        pytest.skip(f"Whisper model not available: {exc}")
    return eng


@pytest.fixture(scope="module")
def translator(settings):
    from app.services.translation import Translator

    tr = Translator(settings)
    if tr.state in ("disabled", "missing"):
        pytest.skip(f"translation model not installed ({tr.state})")
    tr._load()
    if not tr.ready:
        pytest.skip("translation model failed to load")
    return tr


def _norm(s):
    return s.lower()


def cer(ref: str, hyp: str) -> float:
    """Character error rate (Levenshtein distance / reference length), ignoring case, punctuation and spaces."""
    import re
    import unicodedata

    def clean(t):
        t = unicodedata.normalize("NFC", t.lower())
        return re.sub(r"[\s.,!?;:'\"\u0964\u0965\-]", "", t)

    r, h = clean(ref), clean(hyp)
    if not r:
        return 0.0
    prev = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        cur = [i]
        for j, hc in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / len(r)


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["file"] for s in SAMPLES])
def test_transcribes_sample_audio(engine, settings, sample):
    from app.services.audio_processing import read_wav_16k_mono

    audio = read_wav_16k_mono(AUDIO / sample["file"])
    plain = engine.transcribe(audio, model=settings.whisper_model, language=sample["language"])
    line = f"\n[{sample['file']}] lang={sample['language'] or 'auto'} detected={plain.language} decode={plain.decode_ms:.0f} ms"
    line += f"\n  ref : {sample.get('reference', '')}\n  hyp : {plain.text}"
    if sample.get("reference"):
        line += f"\n  CER : {cer(sample['reference'], plain.text):.1%}"
    rec = plain
    if sample.get("vocabulary"):
        hinted = engine.transcribe(audio, model=settings.whisper_model, language=sample["language"], hotwords=", ".join(sample["vocabulary"]))
        line += f"\n  hyp+vocab : {hinted.text}"
        if sample.get("reference"):
            line += f"\n  CER+vocab : {cer(sample['reference'], hinted.text):.1%}"
        rec = hinted
    print(line)
    assert any(k.lower() in rec.text.lower() for k in sample["expect_any"]), rec.text


def test_cer_helper():
    assert cer("My name is Arya.", "my name is arya") == 0.0
    assert 0 < cer("My name is Arya.", "My name is Area.") < 0.2


def test_auto_language_detection_on_english(engine, settings):
    from app.services.audio_processing import read_wav_16k_mono

    rec = engine.transcribe(read_wav_16k_mono(AUDIO / "jfk.wav"), model=settings.whisper_model, language=None)
    assert rec.language == "en" and rec.language_probability > 0.5


def test_streaming_websocket_with_real_model(settings, engine):
    """Whole stack, real model: stream jfk.wav through the WebSocket and read the finals."""
    import numpy as np
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services.audio_processing import float32_to_pcm16, read_wav_16k_mono

    audio = np.concatenate([read_wav_16k_mono(AUDIO / "jfk.wav"), np.zeros(32000, dtype=np.float32)])
    app = create_app(whisper=engine)
    with TestClient(app) as client:
        assert client.post("/api/auth/register",json={"email":"real@example.com","password":"real-test-password-123"}).status_code == 201
        with client.websocket_connect("/ws/transcribe?source=en") as ws:
            assert ws.receive_json()["type"] == "ready"
            for i in range(0, len(audio), 1600):
                ws.send_bytes(float32_to_pcm16(audio[i : i + 1600]))
                time.sleep(0.1)  # real-time pacing
            ws.send_text('{"type":"stop"}')
            text = []
            while (m := ws.receive_json())["type"] != "stopped":
                if m["type"] == "final":
                    text.append(m["text"])
    joined = " ".join(text).lower()
    print("\nstreamed transcript:", joined)
    assert "country" in joined


@pytest.mark.parametrize(
    "text,src,tgt,script_check",
    [("My name is Arya.", "en", "te", lambda s: any("ఀ" <= c <= "౿" for c in s)),
     ("Where is the nearest hospital?", "en", "hi", lambda s: any("ऀ" <= c <= "ॿ" for c in s)),
     ("My name is Arya.", "en", "ta", lambda s: any("஀" <= c <= "௿" for c in s))],
)
def test_english_to_indic_translation_uses_target_script(translator, text, src, tgt, script_check):
    import asyncio

    r = asyncio.run(translator.translate(text, src, tgt))
    print(f"\n{src}->{tgt}: {text!r} -> {r.text!r} ({r.latency_ms:.0f} ms)")
    assert script_check(r.text)


def test_telugu_to_english_roundtrip_mentions_name(translator):
    import asyncio

    r = asyncio.run(translator.translate("నా పేరు ఆర్య.", "te", "en"))
    print("\nte->en:", r.text)
    assert "name" in r.text.lower()


def test_code_mixed_hindi_english_to_english(translator):
    import asyncio

    r = asyncio.run(translator.translate("Hello, मेरा नाम Arya है.", "hi", "en"))
    print("\nhi(mixed)->en:", r.text)
    assert "arya" in r.text.lower()
