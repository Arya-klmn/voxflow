from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

_LANG = r"^[a-z]{2,3}$"


class TranscriptionCreate(BaseModel):
    title: str = Field(default="Untitled", max_length=200)
    text: str = Field(min_length=1, max_length=200_000)
    language: str | None = Field(default=None, pattern=_LANG)
    target_language: str | None = Field(default=None, pattern=_LANG)
    translated_text: str | None = Field(default=None, max_length=200_000)
    romanized_text: str | None = Field(default=None, max_length=200_000)
    duration_seconds: float = Field(default=0.0, ge=0, le=86_400)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return v.strip() or "Untitled"


class TranscriptionUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, min_length=1, max_length=200_000)
    language: str | None = Field(default=None, pattern=_LANG)
    target_language: str | None = Field(default=None, pattern=_LANG)
    translated_text: str | None = Field(default=None, max_length=200_000)
    romanized_text: str | None = Field(default=None, max_length=200_000)


class TranscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    text: str
    language: str | None
    target_language: str | None = None
    translated_text: str | None = None
    romanized_text: str | None = None
    duration_seconds: float
    created_at: datetime
    updated_at: datetime


class TranscriptionList(BaseModel):
    total: int
    items: list[TranscriptionOut]


class VocabularyCreate(BaseModel):
    term: str = Field(min_length=1, max_length=100)
    language: str | None = Field(default=None, pattern=_LANG)

    @field_validator("term")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("term must not be blank")
        return v


class VocabularyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term: str
    language: str | None = None
    created_at: datetime


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    text: str
    language: str | None
    target_language: str | None
    translated_text: str | None
    romanized_text: str | None
    created_at: datetime


class TransliterateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    language: str = Field(pattern=_LANG)


class TranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    source: str = Field(pattern=_LANG)
    target: str = Field(pattern=_LANG)


class TranslateResponse(BaseModel):
    text: str
    romanized: str | None
    source: str
    target: str
    latency_ms: float
    cached: bool
