from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Transcription, TranscriptionVersion
from ..schemas import TranscriptionCreate, TranscriptionList, TranscriptionOut, TranscriptionUpdate, VersionOut

router = APIRouter(prefix="/api/transcriptions", tags=["transcriptions"])


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Database error. Please try again.")


@router.get("", response_model=TranscriptionList)
def list_transcriptions(
    request: Request,
    q: str | None = Query(None, max_length=200, description="search title, original and translated text"),
    language: str | None = Query(None, pattern=r"^[a-z]{2,3}$", description="source language code"),
    target_language: str | None = Query(None, pattern=r"^[a-z]{2,3}$"),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sort: str = Query("newest", pattern="^(newest|oldest)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Transcription).where(Transcription.account_id == request.state.account.id)
    if q:
        like = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(
                Transcription.title.ilike(like, escape="\\"),
                Transcription.text.ilike(like, escape="\\"),
                Transcription.translated_text.ilike(like, escape="\\"),
            )
        )
    if language:
        stmt = stmt.where(Transcription.language == language)
    if target_language:
        stmt = stmt.where(Transcription.target_language == target_language)
    if created_from:
        stmt = stmt.where(Transcription.created_at >= _utc(created_from))
    if created_to:
        stmt = stmt.where(Transcription.created_at < _utc(created_to))
    order = (
        (Transcription.created_at.asc(), Transcription.id.asc())
        if sort == "oldest"
        else (Transcription.created_at.desc(), Transcription.id.desc())
    )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all()
    return {"total": total, "items": items}


@router.post("", response_model=TranscriptionOut, status_code=201)
def create_transcription(body: TranscriptionCreate, request: Request, db: Session = Depends(get_db)):
    row = Transcription(account_id=request.state.account.id, **body.model_dump())
    db.add(row)
    _commit(db)
    return row


@router.get("/{tid}", response_model=TranscriptionOut)
def get_transcription(tid: int, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(Transcription).where(Transcription.id == tid, Transcription.account_id == request.state.account.id))
    if not row:
        raise HTTPException(404, "Transcription not found")
    return row


MAX_VERSIONS = 20


def _snapshot_before_change(row: Transcription) -> None:
    # Existing versions are loaded newest first; keep room for the incoming snapshot.
    for old in row.versions[MAX_VERSIONS - 1:]:
        row.versions.remove(old)
    row.versions.append(TranscriptionVersion.snapshot(row))


@router.put("/{tid}", response_model=TranscriptionOut)
def update_transcription(tid: int, body: TranscriptionUpdate, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(Transcription).where(Transcription.id == tid, Transcription.account_id == request.state.account.id))
    if not row:
        raise HTTPException(404, "Transcription not found")
    changes = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if not (k in ("title", "text") and v is None)  # required columns
    }
    if any(getattr(row, k) != v for k, v in changes.items()):
        _snapshot_before_change(row)
        for key, value in changes.items():
            setattr(row, key, value)
        _commit(db)
    return row


@router.get("/{tid}/versions", response_model=list[VersionOut])
def list_versions(tid: int, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(Transcription).where(Transcription.id == tid, Transcription.account_id == request.state.account.id))
    if not row:
        raise HTTPException(404, "Transcription not found")
    return row.versions


@router.post("/{tid}/versions/{vid}/restore", response_model=TranscriptionOut)
def restore_version(tid: int, vid: int, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(Transcription).where(Transcription.id == tid, Transcription.account_id == request.state.account.id))
    version = db.get(TranscriptionVersion, vid)
    if not row or not version or version.transcription_id != tid:
        raise HTTPException(404, "Version not found")
    restored = {field: getattr(version, field) for field in TranscriptionVersion.SNAPSHOT_FIELDS}
    _snapshot_before_change(row)  # restoring is itself undoable
    for field, value in restored.items():
        setattr(row, field, value)
    _commit(db)
    return row


@router.delete("/{tid}", status_code=204)
def delete_transcription(tid: int, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(Transcription).where(Transcription.id == tid, Transcription.account_id == request.state.account.id))
    if not row:
        raise HTTPException(404, "Transcription not found")
    db.delete(row)
    _commit(db)
