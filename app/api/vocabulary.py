from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import PrivateVocabularyTerm as VocabularyTerm
from ..schemas import VocabularyCreate, VocabularyOut

router = APIRouter(prefix="/api/vocabulary", tags=["vocabulary"])


@router.get("", response_model=list[VocabularyOut])
def list_terms(request: Request, db: Session = Depends(get_db)):
    return db.scalars(select(VocabularyTerm).where(VocabularyTerm.account_id == request.state.account.id).order_by(VocabularyTerm.created_at.desc(), VocabularyTerm.id.desc())).all()


@router.post("", response_model=VocabularyOut, status_code=201)
def add_term(body: VocabularyCreate, request: Request, db: Session = Depends(get_db)):
    settings = request.app.state.settings
    if (db.scalar(select(func.count()).select_from(VocabularyTerm).where(VocabularyTerm.account_id == request.state.account.id)) or 0) >= settings.max_vocabulary_terms:
        raise HTTPException(400, f"Vocabulary is limited to {settings.max_vocabulary_terms} terms.")
    if db.scalar(select(VocabularyTerm.id).where(VocabularyTerm.account_id == request.state.account.id, VocabularyTerm.normalized_term == body.term.casefold())):
        raise HTTPException(409, "That term is already in your vocabulary.")
    row = VocabularyTerm(account_id=request.state.account.id, normalized_term=body.term.casefold(), term=body.term, language=body.language)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That term is already in your vocabulary.")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Database error. Please try again.")
    return row


@router.delete("/{term_id}", status_code=204)
def delete_term(term_id: int, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(VocabularyTerm).where(VocabularyTerm.id == term_id, VocabularyTerm.account_id == request.state.account.id))
    if not row:
        raise HTTPException(404, "Term not found")
    db.delete(row)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Database error. Please try again.")
