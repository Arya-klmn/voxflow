import logging
import os
from dataclasses import replace
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api import system, transcriptions, vocabulary, ws
from .auth import auth_http, router as auth_router, Limiter
from .config import get_settings
from .database import engine as db_engine
from .logging_setup import configure_logging
from .migrate import ensure_schema
from .services.metrics import MetricsRegistry
from .services.speech_recognition import WhisperEngine
from .services.translation import Translator
from .services.vad import new_vad
from .services.vocabulary import VocabularyService

STATIC_DIR = Path(__file__).parent / "static"
log = logging.getLogger("app")


def create_app(*, whisper=None, translator=None, vad_factory=None) -> FastAPI:
    """Application factory. The keyword arguments let tests inject fakes; production passes none."""
    settings = get_settings()
    cloud_key = os.getenv("SARVAM_API_KEY", "").strip()
    cloud = bool(cloud_key and os.getenv("VOXFLOW_PROVIDER", "local") == "sarvam" and whisper is None)
    if os.getenv("VOXFLOW_PROVIDER") == "sarvam" and not cloud_key:
        raise RuntimeError("Online mode requires SARVAM_API_KEY")
    if cloud:
        # Do not retain private cloud translations in a shared long-lived cache.
        settings = replace(settings, translation_cache_size=0)
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if os.getenv("AUTO_MIGRATE", "true").lower() != "false":
            ensure_schema(db_engine)
        if whisper is None and settings.preload_models:
            app.state.whisper.preload()
        if translator is None and settings.preload_models:
            app.state.translator.preload()
        log.info("started", extra={"model": settings.whisper_model, "db": db_engine.dialect.name})
        yield
        app.state.whisper.shutdown()
        app.state.translator.shutdown()

    app = FastAPI(title="VoxFlow", version="3.1.1", lifespan=lifespan)
    app.state.settings = settings
    app.state.auth_limiter = Limiter()
    app.state.active_accounts = set()
    app.state.account_metrics = {}
    app.state.cloud_key = cloud_key if cloud else None
    if cloud:
        from .services.sarvam import SarvamSpeech, SarvamTranslation
        app.state.whisper = SarvamSpeech(cloud_key)
        app.state.translator = translator or Translator(settings, SarvamTranslation(cloud_key))
    else:
        app.state.whisper = whisper or WhisperEngine(settings)
        app.state.translator = translator or Translator(settings)
    app.state.vocab = VocabularyService()
    app.state.metrics = MetricsRegistry()
    app.state.vad_factory = vad_factory or new_vad
    app.state.vad_name = "provider" if cloud else getattr(app.state.vad_factory(), "name", "unknown")

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type"],
        )

    app.middleware("http")(auth_http)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "font-src 'self'; connect-src 'self' ws: wss:; script-src 'self'; frame-ancestors 'none'",
        )
        if request.url.scheme == "https" or os.getenv("VOXFLOW_PUBLIC", "").lower() in ("true", "1", "yes") or os.getenv("RENDER") or os.getenv("RAILWAY_ENVIRONMENT"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    app.include_router(auth_router)
    app.include_router(system.router)
    app.include_router(transcriptions.router)
    app.include_router(vocabulary.router)
    app.include_router(ws.router)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
