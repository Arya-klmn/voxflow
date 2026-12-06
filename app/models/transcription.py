from datetime import datetime, timezone

from sqlalchemy import Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base, UTCDateTime


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Transcription(Base):
    """One saved recording.

    Column meaning (unchanged names keep v1 databases and API clients working):
      text             original transcript
      language         source language code (detected or selected)
      translated_text  translation of the original (nullable)
      target_language  translation target code (nullable)
      romanized_text   Roman-script transliteration of the translation (nullable)
    """

    __tablename__ = "transcriptions"
    __table_args__ = (Index("ix_transcriptions_created_at", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200), default="Untitled")
    text: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    # added in v2 (see app/migrate.py)
    target_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    romanized_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    versions: Mapped[list["TranscriptionVersion"]] = relationship(
        back_populates="transcription",
        cascade="all, delete-orphan",  # ORM-level cascade: works on SQLite without PRAGMA foreign_keys
        passive_deletes=False,
        order_by="TranscriptionVersion.id.desc()",
    )


class TranscriptionVersion(Base):
    """Snapshot of a transcription *before* an edit, so edits can be undone (added in v2.1)."""

    __tablename__ = "transcription_versions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    transcription_id: Mapped[int] = mapped_column(
        ForeignKey("transcriptions.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    target_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    romanized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    transcription: Mapped[Transcription] = relationship(back_populates="versions")

    SNAPSHOT_FIELDS = ("title", "text", "language", "target_language", "translated_text", "romanized_text")

    @classmethod
    def snapshot(cls, row: Transcription) -> "TranscriptionVersion":
        return cls(**{f: getattr(row, f) for f in cls.SNAPSHOT_FIELDS})
