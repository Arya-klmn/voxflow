import os
import sys
import tempfile
from pathlib import Path

# Environment must be set before the app package is imported.
_TMP = tempfile.mkdtemp(prefix="voxflow-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["MODELS_DIR"] = f"{_TMP}/models"
os.environ["PRELOAD_MODELS"] = "false"
os.environ["LOG_LEVEL"] = "WARNING"
sys.path.insert(0, str(Path(__file__).parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.migrate import ensure_schema  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Transcription, TranscriptionVersion, VocabularyTerm, Account, LoginSession, PrivateVocabularyTerm  # noqa: E402
from app.services.translation import Translator  # noqa: E402
from fakes import AlignedFakeEngine, FakeTranslationBackend  # noqa: E402

AUDIO_DIR = Path(__file__).parent / "audio"
ensure_schema(engine)


@pytest.fixture(autouse=True)
def _clean_db():
    yield
    with SessionLocal() as db:
        db.query(TranscriptionVersion).delete()
        db.query(Transcription).delete()
        db.query(VocabularyTerm).delete()
        db.query(PrivateVocabularyTerm).delete()
        db.query(LoginSession).delete()
        db.query(Account).delete()
        db.commit()


@pytest.fixture
def jfk():
    from app.services.audio_processing import read_wav_16k_mono

    return read_wav_16k_mono(AUDIO_DIR / "jfk.wav")


@pytest.fixture
def fake_engine(jfk):
    return AlignedFakeEngine(jfk)


@pytest.fixture
def fake_translator():
    return Translator(get_settings(), backend=FakeTranslationBackend())


@pytest.fixture
def client(fake_engine, fake_translator):
    app = create_app(whisper=fake_engine, translator=fake_translator)
    with TestClient(app) as c:
        assert c.post("/api/auth/register", json={"email":"test@example.com", "password":"testing-password-123"}).status_code == 201
        c.app_instance = app
        yield c
