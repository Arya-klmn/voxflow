"""Server for the browser E2E run. FAKE recogniser + FAKE translator: they exist only so the
browser pipeline (real microphone capture -> AudioWorklet -> WebSocket -> real Silero VAD -> session
-> UI) can be exercised on a machine without model weights. It is NOT speech recognition.

ScriptEngine continues a known script after whatever text the session already committed (it reads
that from the decoder prompt) and emits words in proportion to the voiced seconds in the window.
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="voxflow-e2e-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp}/e2e.db")
os.environ["PRELOAD_MODELS"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import uvicorn  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.agreement import Word  # noqa: E402
from app.services.speech_recognition import Recognition  # noqa: E402
from app.services.translation import Translator  # noqa: E402
from fakes import FakeTranslationBackend, JFK_WORDS  # noqa: E402

SCRIPT = [w for w in JFK_WORDS]


class ScriptEngine:
    state = "ready"
    device = "cpu"

    def status(self):
        return {"state": "ready", "device": "cpu", "compute_type": "int8", "default_model": "base", "models": ["base"], "loaded": ["base"]}

    def preload(self): pass
    def shutdown(self): pass

    async def transcribe_async(self, audio, *, model, language, prompt=None, hotwords=None):
        await asyncio.sleep(0.12)  # pretend inference costs something
        voiced = float((np.abs(audio) > 0.01).sum()) / 16000
        n = int(voiced * 2.6)
        done = len((prompt or "").split())
        start = done % len(SCRIPT)
        words = [SCRIPT[(start + i) % len(SCRIPT)] for i in range(n)]
        dur = len(audio) / 16000
        step = dur / max(1, n + 1)
        return Recognition([Word(i * step, i * step + step * 0.8, w) for i, w in enumerate(words)],
                           language=language or "en", language_probability=0.9, decode_ms=120.0)


class NamedBackend(FakeTranslationBackend):
    def translate(self, sentences, src, tgt):
        return [f"({tgt}) {s}" for s in sentences]


app = create_app(whisper=ScriptEngine(), translator=Translator(get_settings(), backend=NamedBackend()))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8765")), log_level="warning")
