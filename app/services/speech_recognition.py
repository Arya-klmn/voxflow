"""faster-whisper (CTranslate2) engine. One loaded copy per model name, one decode at a time."""
import asyncio
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from ..config import Settings
from .agreement import Word
from .audio_processing import SAMPLE_RATE

log = logging.getLogger("asr")


class ModelUnavailable(RuntimeError):
    """The speech model could not be loaded (details are logged, not shown to users)."""


@dataclass
class Recognition:
    words: list[Word] = field(default_factory=list)
    language: str | None = None
    language_probability: float = 0.0
    decode_ms: float = 0.0

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words).strip()


class WhisperEngine:
    def __init__(self, settings: Settings, model_factory=None) -> None:
        self.settings = settings
        self._factory = model_factory or self._default_factory
        self._models: dict[str, object] = {}
        self._load_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="asr")
        self.state = "idle"  # idle | loading | ready | error
        self.last_error: str | None = None
        self.device = self._resolve_device()
        self.compute_type = self._resolve_compute()

    # ---- configuration ------------------------------------------------
    def _resolve_device(self) -> str:
        want = self.settings.whisper_device
        if want in ("cpu", "cuda"):
            return want
        try:
            import ctranslate2

            return "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            return "cpu"

    def _resolve_compute(self) -> str:
        want = self.settings.whisper_compute
        if want != "auto":
            return want
        return "float16" if self.device == "cuda" else "int8"

    def _default_factory(self, name: str):
        from faster_whisper import WhisperModel

        local = self.settings.models_dir / f"whisper-{name}"
        source = str(local) if all((local / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")) else name
        return WhisperModel(
            source,
            device=self.device,
            compute_type=self.compute_type,
            cpu_threads=self.settings.whisper_cpu_threads,
            download_root=str(self.settings.models_dir),
        )

    # ---- loading ------------------------------------------------------
    def load(self, name: str):
        with self._load_lock:
            if name in self._models:
                return self._models[name]
            if name not in self.settings.whisper_models:
                raise ModelUnavailable(f"model {name!r} is not enabled")
            self.state = "loading"
            started = time.perf_counter()
            try:
                model = self._factory(name)
            except Exception as exc:
                self.state = "error"
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.error("failed to load speech model", extra={"model": name}, exc_info=True)
                raise ModelUnavailable(self.last_error) from exc
            self._models[name] = model
            self.state = "ready"
            self.last_error = None
            log.info(
                "speech model loaded",
                extra={"model": name, "device": self.device, "compute": self.compute_type,
                       "seconds": round(time.perf_counter() - started, 2)},
            )
            return model

    def preload(self) -> None:
        """Load the default model in the background so the first recording is not slowed down."""

        def _run():
            try:
                self.load(self.settings.whisper_model)
            except ModelUnavailable:
                pass

        threading.Thread(target=_run, name="asr-preload", daemon=True).start()

    def status(self) -> dict:
        return {
            "state": self.state,
            "device": self.device,
            "compute_type": self.compute_type,
            "default_model": self.settings.whisper_model,
            "models": list(self.settings.whisper_models),
            "loaded": sorted(self._models),
        }

    # ---- inference ----------------------------------------------------
    def transcribe(
        self,
        audio: np.ndarray,
        *,
        model: str,
        language: str | None,
        prompt: str | None = None,
        hotwords: str | None = None,
    ) -> Recognition:
        if len(audio) < int(0.1 * SAMPLE_RATE):
            return Recognition(language=language)
        whisper = self.load(model)
        started = time.perf_counter()
        segments, info = whisper.transcribe(
            audio,
            language=language,
            task="transcribe",
            beam_size=1,
            best_of=1,
            temperature=0.0,
            word_timestamps=True,
            condition_on_previous_text=False,
            vad_filter=False,  # we run our own streaming VAD
            initial_prompt=prompt or None,
            hotwords=hotwords or None,
        )
        words: list[Word] = []
        for seg in segments:  # generator: must be consumed here, inside the worker thread
            for w in seg.words or []:
                text = w.word.strip()
                if text:
                    words.append(Word(float(w.start), float(w.end), text))
        return Recognition(
            words=words,
            language=info.language,
            language_probability=float(info.language_probability or 0.0),
            decode_ms=(time.perf_counter() - started) * 1000,
        )

    async def transcribe_async(self, audio: np.ndarray, **kwargs) -> Recognition:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, lambda: self.transcribe(audio, **kwargs))

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
