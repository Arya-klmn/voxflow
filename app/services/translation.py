"""Translation pipeline: NLLB-200 (distilled 600M) on CTranslate2.

Why NLLB-200 and not IndicTrans2 here: both cover the required Indian languages. IndicTrans2 gives
better quality for English<->Indic but needs PyTorch + IndicTransToolkit (multi-GB install, awkward
on Windows and free hosting) and its checkpoints are gated. NLLB converts to CTranslate2 (already a
dependency of faster-whisper), runs int8 on CPU in roughly 0.6-1 GB RAM, and translates directly
between any pair of the 13 languages. See README "Model choices".

The tokenizer is the plain `tokenizers` library (tokenizer.json), so no transformers/torch at runtime.
"""
import asyncio
import logging
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

from ..config import Settings
from . import languages

log = logging.getLogger("translation")

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।॥۔؟])\s+")
MAX_SENTENCE_CHARS = 600


class TranslationUnavailable(RuntimeError):
    pass


class Backend(Protocol):
    def supports(self, nllb_code: str) -> bool: ...
    def translate(self, sentences: list[str], src_nllb: str, tgt_nllb: str) -> list[str]: ...


@dataclass
class TranslationResult:
    text: str
    source: str
    target: str
    latency_ms: float
    cached: bool = False


def split_sentences(text: str) -> list[str]:
    """Sentence-level units: NLLB is trained on sentences and degrades on long run-ons."""
    out: list[str] = []
    for part in _SENTENCE_SPLIT.split(text.strip()):
        part = part.strip()
        while len(part) > MAX_SENTENCE_CHARS:
            cut = part.rfind(" ", 0, MAX_SENTENCE_CHARS)
            cut = cut if cut > 0 else MAX_SENTENCE_CHARS
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out


class NLLBBackend:
    def __init__(self, settings: Settings) -> None:
        import ctranslate2
        from tokenizers import Tokenizer

        model_dir = settings.translation_model_dir
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        use_cuda = settings.whisper_device != "cpu" and ctranslate2.get_cuda_device_count() > 0
        self.translator = ctranslate2.Translator(
            str(model_dir),
            device="cuda" if use_cuda else "cpu",
            compute_type=settings.translation_compute,
            inter_threads=1,
            intra_threads=settings.translation_cpu_threads,
        )
        self.beam = settings.translation_beam
        self._known = {
            lang.nllb for lang in languages.LANGUAGES if self.tokenizer.token_to_id(lang.nllb) is not None
        }

    def supports(self, nllb_code: str) -> bool:
        return nllb_code in self._known

    def translate(self, sentences: list[str], src_nllb: str, tgt_nllb: str) -> list[str]:
        batch = []
        for sentence in sentences:
            tokens = self.tokenizer.encode(sentence, add_special_tokens=False).tokens
            batch.append([src_nllb, *tokens, "</s>"])
        results = self.translator.translate_batch(
            batch,
            target_prefix=[[tgt_nllb]] * len(batch),
            beam_size=self.beam,
            max_decoding_length=256,
            repetition_penalty=1.1,
        )
        out = []
        for result in results:
            tokens = result.hypotheses[0]
            if tokens and tokens[0] == tgt_nllb:
                tokens = tokens[1:]
            ids = [i for i in (self.tokenizer.token_to_id(t) for t in tokens) if i is not None]
            out.append(self.tokenizer.decode(ids, skip_special_tokens=True).strip())
        return out


class Translator:
    def __init__(self, settings: Settings, backend: Backend | None = None) -> None:
        self.settings = settings
        self._backend = backend
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="translate")
        self._cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._inflight: dict[tuple[str, str, str], asyncio.Future] = {}
        self._load_lock = threading.Lock()
        self.last_error: str | None = None
        if backend is not None:
            self.state = "ready"
        elif not settings.translation_enabled:
            self.state = "disabled"
        elif not all((settings.translation_model_dir / f).is_file() for f in ("tokenizer.json", "model.bin", "config.json")):
            self.state = "missing"
        else:
            self.state = "idle"

    # ---- lifecycle ----------------------------------------------------
    def _load(self) -> None:
        with self._load_lock:
            if self._backend is not None or self.state in ("disabled", "missing"):
                return
            self.state = "loading"
            started = time.perf_counter()
            try:
                self._backend = NLLBBackend(self.settings)
                self.state = "ready"
                log.info("translation model loaded", extra={"seconds": round(time.perf_counter() - started, 2)})
            except Exception as exc:
                self.state = "error"
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.error("failed to load translation model", exc_info=True)

    def preload(self) -> None:
        if self.state == "idle":
            threading.Thread(target=self._load, name="translation-preload", daemon=True).start()

    @property
    def ready(self) -> bool:
        return self.state == "ready" and self._backend is not None

    def status(self) -> dict:
        return {"state": self.state, "model": "Sarvam Translate (cloud; credentials checked on request)" if type(self._backend).__name__ == "SarvamTranslation" else "nllb-200-distilled-600M (CTranslate2)"}

    def supports(self, src: str, tgt: str) -> bool:
        a, b = languages.get(src), languages.get(tgt)
        if not (self.ready and a and b) or a.code == b.code:
            return False
        return self._backend.supports(a.nllb) and self._backend.supports(b.nllb)

    def supported_languages(self) -> set[str]:
        if not self.ready:
            return set()
        return {lang.code for lang in languages.LANGUAGES if self._backend.supports(lang.nllb)}

    # ---- translation --------------------------------------------------
    def _cache_get(self, key):
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        return None

    def _cache_put(self, key, value: str) -> None:
        size = self.settings.translation_cache_size
        if size <= 0:
            return
        self._cache[key] = value
        self._cache.move_to_end(key)
        while len(self._cache) > size:
            self._cache.popitem(last=False)

    async def translate(self, text: str, src: str, tgt: str) -> TranslationResult:
        text = text.strip()
        if not self.ready:
            raise TranslationUnavailable(self.state)
        if not self.supports(src, tgt):
            raise TranslationUnavailable(f"unsupported pair {src}->{tgt}")
        key = (text, src, tgt)
        started = time.perf_counter()
        hit = self._cache_get(key)
        if hit is not None:
            return TranslationResult(hit, src, tgt, (time.perf_counter() - started) * 1000, cached=True)

        loop = asyncio.get_running_loop()
        pending = self._inflight.get(key)
        if pending is not None:  # identical request already running: share its result
            result = await asyncio.shield(pending)
            return TranslationResult(result, src, tgt, (time.perf_counter() - started) * 1000, cached=True)

        future: asyncio.Future = loop.create_future()
        self._inflight[key] = future
        try:
            a, b = languages.get(src), languages.get(tgt)
            sentences = split_sentences(text)
            translated = await loop.run_in_executor(
                self._executor, lambda: self._backend.translate(sentences, a.nllb, b.nllb)
            )
            result = " ".join(t for t in translated if t).strip()
            self._cache_put(key, result)
            future.set_result(result)
        except asyncio.CancelledError:
            future.cancel()
            raise
        except Exception as exc:
            future.set_exception(exc)
            future.exception()  # mark retrieved so asyncio doesn't warn when nobody else awaits
            raise
        finally:
            self._inflight.pop(key, None)
        return TranslationResult(result, src, tgt, (time.perf_counter() - started) * 1000)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
