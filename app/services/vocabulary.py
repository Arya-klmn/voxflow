"""Custom vocabulary -> Whisper biasing (hotwords + prompt).

Terms are *hints to the decoder*. We deliberately never rewrite recognised text with
string replacement: that can corrupt sentences and translations.
"""
import threading

from sqlalchemy import select

from ..database import SessionLocal
from ..models import VocabularyTerm, PrivateVocabularyTerm

MAX_HOTWORD_CHARS = 400  # Whisper's prompt budget is ~224 tokens; stay well inside it
MAX_CONTEXT_CHARS = 200


class VocabularyService:
    def __init__(self, session_factory=SessionLocal, account_id=None) -> None:
        self._factory = session_factory
        self.account_id = account_id
        self._lock = threading.Lock()
        self._cache: list[tuple[str, str | None]] | None = None

    def invalidate(self) -> None:
        with self._lock:
            self._cache = None

    def entries(self) -> list[tuple[str, str | None]]:
        """(term, language) pairs, newest first. Cached until the vocabulary changes."""
        with self._lock:
            if self._cache is not None:
                return list(self._cache)
        with self._factory() as db:
            model = PrivateVocabularyTerm if self.account_id is not None else VocabularyTerm
            stmt = select(model.term, model.language).order_by(model.created_at.desc(), model.id.desc())
            if self.account_id is not None: stmt = stmt.where(model.account_id == self.account_id)
            rows = db.execute(stmt).all()
        with self._lock:
            self._cache = [(t, lang) for t, lang in rows]
            return list(self._cache)

    def terms(self, language: str | None = None) -> list[str]:
        """Terms for every language, plus the ones tied to `language` (when it is known)."""
        return [t for t, lang in self.entries() if lang is None or (language is not None and lang == language)]

    def hotwords(self, language: str | None = None) -> str | None:
        return build_hotwords(self.terms(language))


def build_hotwords(terms: list[str], max_chars: int = MAX_HOTWORD_CHARS) -> str | None:
    picked: list[str] = []
    used = 0
    for term in terms:  # newest first, so recently added names win when over budget
        cost = len(term) + 2
        if used + cost > max_chars:
            break
        picked.append(term)
        used += cost
    return ", ".join(picked) or None


def build_context(previous_text: str, max_chars: int = MAX_CONTEXT_CHARS) -> str | None:
    """Tail of already-committed text, cut at a word boundary, as decoder context."""
    previous_text = previous_text.strip()
    if not previous_text:
        return None
    if len(previous_text) <= max_chars:
        return previous_text
    tail = previous_text[-max_chars:]
    space = tail.find(" ")
    return tail[space + 1 :] if 0 <= space < len(tail) - 1 else tail
