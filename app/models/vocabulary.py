from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base, UTCDateTime
from .transcription import utcnow


class VocabularyTerm(Base):
    """A custom word or name used to bias speech recognition (never used for text replacement).

    language: None = hint for every language; otherwise only sent when that language is spoken/selected.
    """

    __tablename__ = "vocabulary_terms"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    term: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # added in v2.1 (nullable => auto-added to existing databases by app/migrate.py)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
