"""Test doubles. EVERYTHING in this file is fake and is only used by tests labelled as such.

AlignedFakeEngine is *not* a speech recogniser. It knows the transcript of tests/audio/jfk.wav and
returns the words whose (approximate) time span lies inside the audio window it is handed. That lets
us test the real VAD, windowing, LocalAgreement, trimming and WebSocket protocol deterministically.
"""
import asyncio

import numpy as np

from app.services.agreement import Word
from app.services.audio_processing import SAMPLE_RATE
from app.services.speech_recognition import Recognition

JFK_WORDS = (
    "And so, my fellow Americans, ask not what your country can do for you, "
    "ask what you can do for your country."
).split()


def speech_regions(audio: np.ndarray, min_gap=0.25, min_len=0.15):
    """Real Silero speech spans of `audio` (what an actual recogniser would put words in)."""
    from app.services.vad import FRAME, new_vad

    vad = new_vad()
    flags = [vad(audio[i : i + FRAME]) >= 0.5 for i in range(0, len(audio) - FRAME + 1, FRAME)]
    regions, start = [], None
    for i, on in enumerate(flags + [False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            regions.append([start * FRAME / SAMPLE_RATE, i * FRAME / SAMPLE_RATE])
            start = None
    merged = []
    for a, b in regions:
        if merged and a - merged[-1][1] < min_gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged if b - a >= min_len]


def place_words(words, regions):
    """Spread words over the speech regions in proportion to their length; never inside a pause."""
    total = sum(b - a for a, b in regions)
    counts = [max(1, round(len(words) * (b - a) / total)) for a, b in regions]
    while sum(counts) > len(words):
        counts[counts.index(max(counts))] -= 1
    while sum(counts) < len(words):
        counts[counts.index(max(counts))] += 1
    out, k = [], 0
    for (a, b), n in zip(regions, counts):
        step = (b - a) / n
        for j in range(n):
            out.append(Word(a + j * step, a + (j + 1) * step * 0.9, words[k]))
            k += 1
    return out


class AlignedFakeEngine:
    state = "ready"
    device = "cpu"

    def __init__(self, reference: np.ndarray, words=JFK_WORDS, delay=0.003):
        self.ref = reference
        self.delay = delay
        self.regions = speech_regions(reference)
        self.timeline = place_words(words, self.regions)
        self.calls: list[dict] = []

    def status(self):
        return {"state": "ready", "device": "cpu", "compute_type": "int8", "default_model": "base",
                "models": ["base"], "loaded": ["base"]}

    def preload(self):
        pass

    def shutdown(self):
        pass

    def _locate(self, audio: np.ndarray) -> int:
        nz = int(np.flatnonzero(audio)[0])
        probe = audio[nz : nz + 256]
        for cand in np.flatnonzero(self.ref == audio[nz]):
            start = int(cand) - nz
            if start >= 0 and np.array_equal(self.ref[start + nz : start + nz + len(probe)], probe):
                return start
        raise AssertionError("audio window does not come from the reference clip")

    async def transcribe_async(self, audio, *, model, language, prompt=None, hotwords=None):
        await asyncio.sleep(self.delay)
        start = self._locate(audio)
        a, b = start / SAMPLE_RATE, (start + len(audio)) / SAMPLE_RATE
        words = [Word(w.start - a, w.end - a, w.text) for w in self.timeline if w.start >= a and w.end <= b]
        self.calls.append({"seconds": len(audio) / SAMPLE_RATE, "language": language, "prompt": prompt,
                           "hotwords": hotwords, "start": start / SAMPLE_RATE})
        return Recognition(words=words, language=language or "en", language_probability=0.99, decode_ms=3.0)


class FakeTranslationBackend:
    """Prefixes the target code so tests can see what was requested. Not a translator."""

    def __init__(self):
        self.calls: list[tuple[list[str], str, str]] = []

    def supports(self, nllb_code: str) -> bool:
        return True

    def translate(self, sentences, src, tgt):
        self.calls.append((list(sentences), src, tgt))
        return [f"[{tgt}] {s}" for s in sentences]
