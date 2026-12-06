"""Operator-only migration: explicitly assign an old single-user DB's unowned records.
Stop the server and back up the DB before running. Never run for an old shared database.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select, update
from app.database import SessionLocal, engine
from app.migrate import ensure_schema
from app.models import Account, Transcription, VocabularyTerm, PrivateVocabularyTerm
ensure_schema(engine)
email=input('Existing VoxFlow account email: ').strip().lower()
with SessionLocal() as db:
    account=db.scalar(select(Account).where(Account.email==email))
    if not account: sys.exit('Create your account first.')
    if input('Assign ALL old unowned recordings and copy old vocabulary to this account? Type CLAIM: ')!='CLAIM': sys.exit('Cancelled.')
    result=db.execute(update(Transcription).where(Transcription.account_id.is_(None)).values(account_id=account.id))
    existing=set(db.scalars(select(PrivateVocabularyTerm.normalized_term).where(PrivateVocabularyTerm.account_id==account.id)))
    for term in db.scalars(select(VocabularyTerm)):
        normalized=term.term.casefold()
        if normalized not in existing:
            db.add(PrivateVocabularyTerm(account_id=account.id,term=term.term,normalized_term=normalized,language=term.language)); existing.add(normalized)
    db.commit()
    print(f'Assigned {result.rowcount} recordings to {email}.')
