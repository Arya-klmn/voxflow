"""Environment-based configuration. Every variable is documented in README.md."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _str(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _csv(name: str, default: str = "") -> tuple[str, ...]:
    return tuple(p.strip() for p in os.getenv(name, default).split(",") if p.strip())


@dataclass(frozen=True)
class Settings:
    # general
    database_url: str
    cors_origins: tuple[str, ...]
    log_level: str
    log_format: str
    # speech recognition
    models_dir: Path
    whisper_model: str
    whisper_models: tuple[str, ...]
    whisper_device: str
    whisper_compute: str
    whisper_cpu_threads: int
    preload_models: bool
    # translation
    translation_enabled: bool
    translation_model_dir: Path
    translation_compute: str
    translation_beam: int
    translation_cpu_threads: int
    translation_cache_size: int
    # voice activity detection
    vad_threshold: float
    vad_min_silence_ms: int
    vad_min_speech_ms: int
    vad_preroll_ms: int
    # streaming
    partial_interval_sec: float
    max_window_sec: float
    max_segment_sec: float
    ws_max_session_sec: int
    ws_max_frame_bytes: int
    # vocabulary
    max_vocabulary_terms: int

    @classmethod
    def from_env(cls) -> "Settings":
        models_dir = Path(_str("MODELS_DIR", "models")).expanduser()
        whisper_model = _str("WHISPER_MODEL", "base")
        allowed = _csv("WHISPER_MODELS", whisper_model)
        if whisper_model not in allowed:
            allowed = (whisper_model, *allowed)
        return cls(
            database_url=_str("DATABASE_URL", "sqlite:///./transcriptions.db"),
            cors_origins=_csv("CORS_ORIGINS"),
            log_level=_str("LOG_LEVEL", "INFO").upper(),
            log_format=_str("LOG_FORMAT", "text").lower(),
            models_dir=models_dir,
            whisper_model=whisper_model,
            whisper_models=allowed,
            whisper_device=_str("WHISPER_DEVICE", "auto").lower(),
            whisper_compute=_str("WHISPER_COMPUTE", "auto").lower(),
            whisper_cpu_threads=_int("WHISPER_CPU_THREADS", 0),
            preload_models=_bool("PRELOAD_MODELS", True),
            translation_enabled=_bool("TRANSLATION_ENABLED", True),
            translation_model_dir=Path(
                _str("TRANSLATION_MODEL_DIR", str(models_dir / "nllb-200-distilled-600M-ct2"))
            ).expanduser(),
            translation_compute=_str("TRANSLATION_COMPUTE", "int8"),
            translation_beam=max(1, _int("TRANSLATION_BEAM", 2)),
            translation_cpu_threads=_int("TRANSLATION_CPU_THREADS", 0),
            translation_cache_size=max(0, _int("TRANSLATION_CACHE_SIZE", 512)),
            vad_threshold=_float("VAD_THRESHOLD", 0.5),
            vad_min_silence_ms=_int("VAD_MIN_SILENCE_MS", 600),
            vad_min_speech_ms=_int("VAD_MIN_SPEECH_MS", 96),
            vad_preroll_ms=_int("VAD_PREROLL_MS", 300),
            partial_interval_sec=_float("STREAM_PARTIAL_INTERVAL_SEC", 0.6),
            max_window_sec=_float("STREAM_MAX_WINDOW_SEC", 12.0),
            max_segment_sec=_float("STREAM_MAX_SEGMENT_SEC", 30.0),
            ws_max_session_sec=_int("WS_MAX_SESSION_SEC", 3600),
            ws_max_frame_bytes=_int("WS_MAX_FRAME_BYTES", 131072),
            max_vocabulary_terms=_int("MAX_VOCABULARY_TERMS", 200),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
