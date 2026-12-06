"""One WebSocket transcription session.

Pipeline per connection
  PCM16 frames -> 32 ms Silero VAD frames -> speech segments (pre-roll + hysteresis end-pointing)
  -> bounded sliding-window decodes with LocalAgreement-2 (partial text)
  -> on end-of-utterance: one final decode of only the *remaining* window (final text)
  -> final text is translated asynchronously (never partials).

Cost control
  * a decode only ever sees the uncommitted window (committed audio is trimmed), capped at
    STREAM_MAX_WINDOW_SEC, never the whole recording;
  * at most one partial decode in flight per session; finals are queued ahead of later partials;
  * ASR and translation run in dedicated single-thread executors, so the event loop never blocks.
"""
import asyncio
import json
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, replace

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect

from ..config import Settings
from . import languages, transliteration
from .agreement import HypothesisBuffer, Word
from .audio_processing import SAMPLE_RATE, pcm16_to_float32
from .metrics import MetricsRegistry
from .recognition_guard import script_mismatch, repeated_loop
from .speech_recognition import ModelUnavailable, Recognition, WhisperEngine
from .translation import TranslationUnavailable, Translator
from .vad import FRAME, FRAME_MS
from .vocabulary import VocabularyService, build_context

log = logging.getLogger("session")


@dataclass
class StreamParams:
    source: str = "auto"  # "auto" or a language code
    target: str | None = None
    model: str = "base"
    translate: bool = True


class Segment:
    """One utterance between pauses."""

    def __init__(self, sid: str, preroll: np.ndarray) -> None:
        self.id = sid
        self._chunks: list[np.ndarray] = [preroll] if len(preroll) else []
        self._len = len(preroll)
        self.offset = 0  # samples trimmed from the front (window start on the segment timeline)
        self.hyp = HypothesisBuffer()
        self.language: str | None = None
        self.params: StreamParams | None = None
        self.candidate: str | None = None
        self.confirmations = 0
        self.started = time.perf_counter()
        self.new_samples = self._len
        self.ended = False
        self.partials_sent = 0
        self.last_partial_at = 0.0

    def append(self, frame: np.ndarray) -> None:
        self._chunks.append(frame)
        self._len += len(frame)
        self.new_samples += len(frame)

    def audio(self) -> np.ndarray:
        if len(self._chunks) > 1:
            self._chunks = [np.concatenate(self._chunks)]
        return self._chunks[0] if self._chunks else np.zeros(0, dtype=np.float32)

    def trim(self, samples: int) -> None:
        audio = self.audio()
        samples = max(0, min(samples, len(audio)))
        self._chunks = [audio[samples:]]
        self._len = len(audio) - samples
        self.offset += samples

    @property
    def window_seconds(self) -> float:
        return self._len / SAMPLE_RATE

    @property
    def offset_seconds(self) -> float:
        return self.offset / SAMPLE_RATE


class StreamSession:
    def __init__(
        self,
        ws: WebSocket,
        *,
        settings: Settings,
        engine: WhisperEngine,
        translator: Translator,
        vocab: VocabularyService,
        metrics: MetricsRegistry,
        vad,
        params: StreamParams,
    ) -> None:
        self.ws = ws
        self.s = settings
        self.engine = engine
        self.translator = translator
        self.vocab = vocab
        self.metrics = metrics
        self.vad = vad
        self.params = params
        self.cid = uuid.uuid4().hex[:8]
        self._seq = 0
        self._send_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()
        self._asr_gate = asyncio.Lock()  # FIFO: queued finals run before later partials
        self._partial_inflight = False
        self._carry = np.zeros(0, dtype=np.float32)
        frames_preroll = max(1, settings.vad_preroll_ms // FRAME_MS)
        self._preroll: deque[np.ndarray] = deque(maxlen=frames_preroll)
        self._min_speech_frames = max(1, settings.vad_min_speech_ms // FRAME_MS)
        self._speech_run = 0
        self._silence_ms = 0
        self._segment: Segment | None = None
        self._history_language: str | None = None
        self._history_tail = ""  # committed text of earlier utterances (decoder context)
        self._closed = False
        self._started = time.monotonic()
        self._warned_translation = False

    # ------------------------------------------------------------------ io
    async def _send(self, payload: dict) -> None:
        if self._closed:
            return
        try:
            async with self._send_lock:
                await self.ws.send_json(payload)
        except Exception:
            self._closed = True

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _fail(self, code: str, message: str, fatal: bool = False) -> None:
        await self._send({"type": "error", "code": code, "message": message, "fatal": fatal})

    # ------------------------------------------------------------ main loop
    async def run(self) -> None:
        self.metrics.session_started()
        await self._send(
            {
                "type": "ready",
                "connection": self.cid,
                "model": self.params.model,
                "vad": getattr(self.vad, "name", "unknown"),
                "engine_state": self.engine.state,
                "translation": self._translation_wanted(),
                "frame_bytes": FRAME * 2,
            }
        )
        graceful = False
        try:
            while True:
                msg = await self.ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    data = msg["bytes"]
                    if len(data) > self.s.ws_max_frame_bytes:
                        await self._fail("frame_too_large", "Audio frame too large.", fatal=True)
                        break
                    t = time.perf_counter()
                    self._on_audio(data)
                    self.metrics.record("frame_processing_ms", (time.perf_counter() - t) * 1000)
                elif msg.get("text") is not None:
                    if await self._on_control(msg["text"]):
                        graceful = True
                        break
                if time.monotonic() - self._started > self.s.ws_max_session_sec:
                    await self._fail("session_limit", "Maximum session length reached.", fatal=True)
                    graceful = True
                    break
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("session crashed", extra={"cid": self.cid})
            await self._fail("internal_error", "Something went wrong. Please try again.", fatal=True)
        finally:
            await self._shutdown(graceful)

    async def _shutdown(self, graceful: bool) -> None:
        if graceful:
            self._end_segment()
            while self._tasks:  # finals can spawn translations: loop until drained
                await asyncio.gather(*list(self._tasks), return_exceptions=True)
            await self._send({"type": "stopped"})
        else:
            for task in list(self._tasks):
                task.cancel()
        self._closed = True
        try:
            await self.ws.close()
        except Exception:
            pass

    # ------------------------------------------------------------- control
    def _translation_wanted(self) -> bool:
        return bool(self.params.translate and self.params.target and self.translator.ready)

    async def _on_control(self, raw: str) -> bool:
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return False
        kind = msg.get("type")
        if kind == "stop":
            return True
        if kind == "flush":
            self._end_segment()
        elif kind == "ping":  # client measures WebSocket round-trip time with this
            await self._send({"type": "pong", "t": msg.get("t")})
        elif kind == "rtt":  # client reports the round trip it measured
            try:
                value = float(msg.get("ms"))
            except (TypeError, ValueError):
                value = -1.0
            if 0 <= value < 30_000:
                self.metrics.record("network_rtt_ms", value)
        elif kind == "config":
            source = msg.get("source", self.params.source)
            # An utterance keeps the settings that were active at its start.
            if source != self.params.source or msg.get("target", self.params.target) != self.params.target or bool(msg.get("translate", self.params.translate)) != self.params.translate:
                self._end_segment()
            if source == "auto" or (languages.get(source) and languages.get(source).stt):
                self.params.source = source
            target = msg.get("target", self.params.target)
            self.params.target = target if languages.is_valid_code(target) else None
            if "translate" in msg:
                self.params.translate = bool(msg["translate"])
        return False

    # --------------------------------------------------------------- audio
    def _on_audio(self, data: bytes) -> None:
        audio = pcm16_to_float32(data)
        if audio.size == 0:
            return
        buf = np.concatenate([self._carry, audio]) if self._carry.size else audio
        usable = (len(buf) // FRAME) * FRAME
        self._carry = buf[usable:]
        for i in range(0, usable, FRAME):
            self._on_frame(buf[i : i + FRAME])
        self._maybe_schedule_partial()

    def _on_frame(self, frame: np.ndarray) -> None:
        prob = self.vad(frame)
        threshold = self.s.vad_threshold
        seg = self._segment
        if seg is None:
            self._preroll.append(frame)
            self._speech_run = self._speech_run + 1 if prob >= threshold else 0
            if self._speech_run >= self._min_speech_frames:
                self._seq += 1
                seg = Segment(f"{self.cid}-{self._seq}", np.concatenate(list(self._preroll)))
                seg.params = replace(self.params)
                self._segment = seg
                self._preroll.clear()
                self._silence_ms = 0
                self._spawn(self._send({"type": "vad", "state": "speech", "id": seg.id}))
            return
        seg.append(frame)
        if prob < max(0.15, threshold - 0.15):
            self._silence_ms += FRAME_MS
        else:
            self._silence_ms = 0
        if self._silence_ms >= self.s.vad_min_silence_ms or seg.window_seconds + seg.offset_seconds >= self.s.max_segment_sec or seg.window_seconds >= self.s.max_window_sec:
            self._end_segment()

    def _end_segment(self) -> None:
        seg = self._segment
        if seg is None:
            return
        self._segment = None
        self._speech_run = 0
        self._silence_ms = 0
        seg.ended = True
        ended_at = time.perf_counter()
        self._spawn(self._send({"type": "vad", "state": "silence", "id": seg.id}))
        self._spawn(self._finalize(seg, ended_at))

    def _maybe_schedule_partial(self) -> None:
        seg = self._segment
        if (
            seg is not None
            and not self._partial_inflight
            and seg.new_samples >= self.s.partial_interval_sec * SAMPLE_RATE
            and seg.window_seconds >= 0.5
        ):
            self._partial_inflight = True
            self._spawn(self._partial(seg))

    # ----------------------------------------------------------------- asr
    def _language_for(self, seg: Segment) -> str | None:
        params = seg.params or self.params
        return params.source if params.source != "auto" else seg.language

    def _observe_language(self, seg: Segment, rec: Recognition, seconds: float, final=False) -> bool:
        params = seg.params or self.params
        if params.source != "auto":
            seg.language = params.source
            return rec.language in (None, params.source)
        if seg.language:
            return rec.language in (None, seg.language)
        if not rec.language or rec.language_probability < 0.65 or seconds < (0.5 if final else 1.0):
            seg.candidate, seg.confirmations = None, 0
            return False
        if seg.candidate == rec.language:
            seg.confirmations += 1
        else:
            seg.candidate, seg.confirmations = rec.language, 1
            seg.hyp.tentative = []
        if seg.confirmations >= 2 or (final and rec.language_probability >= 0.80):
            seg.language = rec.language
        return True

    async def _recognise(self, seg: Segment, audio: np.ndarray) -> Recognition:
        params = seg.params or self.params
        lang = self._language_for(seg)
        history = self._history_tail if lang and lang == self._history_language else ""
        context = build_context(f"{history} {seg.hyp.committed_text}") if lang else None
        return await self.engine.transcribe_async(
            audio, model=params.model, language=lang, prompt=context,
            hotwords=self.vocab.hotwords(lang),
        )

    def _valid_recognition(self, seg: Segment, rec: Recognition, seconds: float, final=False) -> bool:
        lang = self._language_for(seg) or rec.language
        if script_mismatch(rec.text, lang) or repeated_loop(rec.text):
            return False
        return self._observe_language(seg, rec, seconds, final)

    def _shift(self, rec: Recognition, base_s: float) -> list[Word]:
        return [Word(w.start + base_s, w.end + base_s, w.text) for w in rec.words]

    async def _partial(self, seg: Segment) -> None:
        try:
            async with self._asr_gate:
                if seg.ended or self._closed:
                    return
                audio = seg.audio().copy()
                base_s = seg.offset_seconds
                seg.new_samples = 0
                try:
                    rec = await self._recognise(seg, audio)
                except ModelUnavailable:
                    await self._fail("model_unavailable", "The speech model is not ready yet. Please wait a moment.")
                    seg.new_samples = -10 * SAMPLE_RATE  # back off
                    return
                except Exception:
                    log.exception("partial decode failed", extra={"cid": self.cid})
                    await self._fail("transcription_failed", "A moment of speech could not be transcribed.")
                    return
                if seg.ended:  # superseded while decoding: the final decode will cover it
                    return
                self.metrics.record("partial_decode_ms", rec.decode_ms)
                if not self._valid_recognition(seg, rec, len(audio) / SAMPLE_RATE):
                    seg.hyp.tentative = []
                    await self._send({"type": "partial", "id": seg.id, "stable": seg.hyp.committed_text, "tentative": "", "language": seg.language, "rejected": True})
                    return
                seg.hyp.insert(self._shift(rec, base_s))
                newly = seg.hyp.flush() if seg.language else []
                if not seg.language:
                    seg.hyp.tentative = list(seg.hyp._incoming)
                    seg.hyp._incoming = []
                if newly:
                    seg.trim(int(newly[-1].end * SAMPLE_RATE) - seg.offset)
                stable, tentative = seg.hyp.committed_text, seg.hyp.tentative_text
                if stable or tentative:
                    now = time.perf_counter()
                    if seg.partials_sent == 0:
                        self.metrics.record("first_partial_ms", (now - seg.started) * 1000)
                    else:
                        self.metrics.record("partial_interval_ms", (now - seg.last_partial_at) * 1000)
                    seg.last_partial_at = now
                    seg.partials_sent += 1
                    await self._send(
                        {
                            "type": "partial",
                            "id": seg.id,
                            "stable": stable,
                            "tentative": tentative,
                            "language": seg.language or rec.language,
                            "decode_ms": round(rec.decode_ms),
                            "since_onset_ms": round((now - seg.started) * 1000),
                        }
                    )
        finally:
            self._partial_inflight = False

    async def _finalize(self, seg: Segment, ended_at: float) -> None:
        async with self._asr_gate:
            if self._closed:
                return
            audio = seg.audio().copy()
            base_s = seg.offset_seconds
            rec: Recognition | None = None
            decode_ok = True
            if len(audio) >= int(0.25 * SAMPLE_RATE):
                try:
                    rec = await self._recognise(seg, audio)
                    self.metrics.record("final_decode_ms", rec.decode_ms)
                    if self._valid_recognition(seg, rec, len(audio) / SAMPLE_RATE, final=True) and seg.language:
                        seg.hyp.insert(self._shift(rec, base_s))
                    else:
                        decode_ok = False
                        seg.hyp.tentative = []
                        await self._fail("recognition_mismatch", "Speech was unclear, repetitive, or inconsistent with the selected language. Select your spoken language and try again.")
                except ModelUnavailable:
                    decode_ok = False
                    await self._fail("model_unavailable", "The speech model is not ready yet. Please wait a moment.")
                except Exception:
                    decode_ok = False
                    log.exception("final decode failed", extra={"cid": self.cid})
                    await self._fail("transcription_failed", "A moment of speech could not be transcribed.")
            if not seg.language:
                seg.hyp.tentative = []
            seg.hyp.finalize(final_decode_ok=decode_ok and rec is not None)
            text = seg.hyp.committed_text
            if script_mismatch(text, seg.language) or repeated_loop(text):
                await self._fail("recognition_mismatch", "Suspicious transcription was not saved. Try a clearer recording.")
                text = ""
            if not any(ch.isalnum() for ch in text):
                await self._send({"type": "final", "id": seg.id, "text": "", "empty": True})
                return
            src = seg.language or self._language_for(seg)
            latency_ms = (time.perf_counter() - ended_at) * 1000
            total_ms = (time.perf_counter() - seg.started) * 1000
            self.metrics.record("final_latency_ms", latency_ms)
            self.metrics.record("segment_total_ms", total_ms)
            history = self._history_tail if src == self._history_language else ""
            self._history_tail = build_context(f"{history} {text}") or ""
            self._history_language = src
            await self._send(
                {
                    "type": "final",
                    "id": seg.id,
                    "text": text,
                    "language": src,
                    "romanized": _safe_romanize(text, src),
                    "translation_pending": bool((seg.params or self.params).translate and (seg.params or self.params).target),
                    "timings": {
                        "final_decode_ms": round(rec.decode_ms) if rec else None,
                        "final_latency_ms": round(latency_ms),
                        "segment_total_ms": round(total_ms),
                    },
                }
            )
        params = seg.params or self.params
        target = params.target
        if params.translate and target:
            if src:
                self._spawn(self._translate(seg.id, text, src, target))
            else:  # language unknown: tell the client so it does not wait for a translation
                await self._send({"type": "translation", "id": seg.id, "text": None, "skipped": True})

    # --------------------------------------------------------- translation
    async def _translate(self, sid: str, text: str, src: str, tgt: str) -> None:
        if src == tgt:  # nothing to translate; release the client's pending state
            await self._send({"type": "translation", "id": sid, "text": None, "skipped": True})
            return
        try:
            result = await self.translator.translate(text, src, tgt)
        except TranslationUnavailable as exc:
            log.info("translation skipped: %s", exc, extra={"cid": self.cid})
            if not self._warned_translation:
                self._warned_translation = True
                await self._fail(
                    "translation_unavailable",
                    "Translation is not available for this language pair right now.",
                )
            await self._send({"type": "translation", "id": sid, "text": None, "skipped": True})
            return
        except Exception:
            log.exception("translation failed", extra={"cid": self.cid})
            await self._fail("translation_failed", "That sentence could not be translated.")
            await self._send({"type": "translation", "id": sid, "text": None, "skipped": True})
            return
        if not result.cached:
            self.metrics.record("translation_ms", result.latency_ms)
        await self._send(
            {
                "type": "translation",
                "id": sid,
                "text": result.text,
                "romanized": _safe_romanize(result.text, tgt),
                "source": src,
                "target": tgt,
                "latency_ms": round(result.latency_ms),
                "cached": result.cached,
            }
        )


def _safe_romanize(text, lang):
    try:
        return transliteration.romanize(text, lang)
    except Exception:
        return None
