from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Transcription
from ..schemas import TranscriptionOut, TranslateRequest, TranslateResponse, TransliterateRequest
from ..services import languages, transliteration
from ..services.translation import TranslationUnavailable

router = APIRouter(tags=["system"])


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/api/capabilities")
def capabilities(request: Request):
    """Everything the UI needs to show only what actually works on this deployment."""
    app = request.app
    engine, translator, settings = app.state.whisper, app.state.translator, app.state.settings
    translatable = translator.supported_languages()
    return {
        "languages": [
            {
                "code": lang.code,
                "name": lang.name,
                "native": lang.native,
                "label": lang.label,
                "rtl": lang.rtl,
                "stt": lang.stt or bool(app.state.cloud_key),
                "translation": lang.code in translatable,
                "romanization": transliteration.supports(lang.code),
            }
            for lang in languages.LANGUAGES
        ],
        "speech": engine.status(),
        "translation": translator.status(),
        "vad": app.state.vad_name,
        "vocabulary_limit": settings.max_vocabulary_terms,
        "vad_min_silence_ms": settings.vad_min_silence_ms,
        "partial_interval_ms": round(settings.partial_interval_sec * 1000),
    }


@router.get("/api/metrics")
def metrics(request: Request):
    from ..services.metrics import account_metrics
    return account_metrics(request.app, request.state.account.id).summary()


@router.get("/api/stats")
def stats(request: Request, days: int = Query(14, ge=1, le=90), db: Session = Depends(get_db)):
    """Real usage figures computed from the database (nothing estimated)."""
    T = Transcription
    owned = T.account_id == request.state.account.id
    total = db.scalar(select(func.count()).select_from(T).where(owned)) or 0
    duration = float(db.scalar(select(func.coalesce(func.sum(T.duration_seconds), 0.0)).where(owned)) or 0.0)
    longest = float(db.scalar(select(func.coalesce(func.max(T.duration_seconds), 0.0)).where(owned)) or 0.0)
    translated = db.scalar(select(func.count()).select_from(T).where(owned, T.translated_text.is_not(None))) or 0
    words = sum(len(t.split()) for t in db.scalars(select(T.text).where(owned)).all())

    def by(column):
        rows = db.execute(
            select(column, func.count()).where(owned, column.is_not(None)).group_by(column).order_by(func.count().desc())
        ).all()
        return [
            {"code": code, "name": (languages.get(code).name if languages.get(code) else code), "count": n}
            for code, n in rows
        ]

    since = datetime.now(timezone.utc) - timedelta(days=days - 1)
    since = since.replace(hour=0, minute=0, second=0, microsecond=0)
    recent_rows = db.execute(select(T.created_at, T.duration_seconds).where(owned, T.created_at >= since)).all()
    per_day: dict[str, dict] = {}
    for i in range(days):
        key = (since + timedelta(days=i)).date().isoformat()
        per_day[key] = {"date": key, "count": 0, "seconds": 0.0}
    for created, secs in recent_rows:
        key = created.astimezone(timezone.utc).date().isoformat()
        if key in per_day:
            per_day[key]["count"] += 1
            per_day[key]["seconds"] += float(secs or 0)

    order = (T.created_at.desc(), T.id.desc())
    recent = db.scalars(select(T).where(owned).order_by(*order).limit(5)).all()
    recent_tr = db.scalars(select(T).where(owned, T.translated_text.is_not(None)).order_by(*order).limit(5)).all()
    dump = lambda rows: [TranscriptionOut.model_validate(r).model_dump(mode="json") for r in rows]  # noqa: E731
    return {
        "total": total,
        "total_duration_seconds": round(duration, 1),
        "average_duration_seconds": round(duration / total, 1) if total else 0.0,
        "longest_duration_seconds": round(longest, 1),
        "total_words": words,
        "translated": translated,
        "languages": by(T.language),
        "target_languages": by(T.target_language),
        "daily": [{**d, "seconds": round(d["seconds"], 1)} for d in per_day.values()],
        "daily_timezone": "UTC",
        "recent": dump(recent),
        "recent_translations": dump(recent_tr),
    }


@router.post("/api/transliterate")
def transliterate(body: TransliterateRequest):
    """Roman transliteration (spelling in Latin letters). Not translation."""
    return {"text": transliteration.romanize(body.text, body.language), "language": body.language}


@router.post("/api/translate", response_model=TranslateResponse)
async def translate(body: TranslateRequest, request: Request):
    translator = request.app.state.translator
    if not (languages.get(body.source) and languages.get(body.target)):
        raise HTTPException(400, "Unknown language code.")
    try:
        result = await translator.translate(body.text, body.source, body.target)
    except TranslationUnavailable:
        raise HTTPException(503, "Translation is not available for this language pair right now.")
    try:
        romanized = transliteration.romanize(result.text, body.target)
    except Exception:
        romanized = None  # Optional romanization must not discard a valid translation.
    return TranslateResponse(
        text=result.text,
        romanized=romanized,
        source=body.source,
        target=body.target,
        latency_ms=round(result.latency_ms, 1),
        cached=result.cached,
    )
