"""v2.1 features: version history, language-scoped vocabulary, transliteration API, analytics, metrics.
Real SQLite database. The recogniser in the WebSocket tests is the FAKE from tests/fakes.py."""
import numpy as np
from sqlalchemy import create_engine, inspect, text

from app.database import SessionLocal
from app.migrate import ensure_schema
from app.models import Transcription, TranscriptionVersion
from app.services.audio_processing import float32_to_pcm16
from app.services.vocabulary import VocabularyService


def _mk(client, **kw):
    return client.post("/api/transcriptions", json={"title": "t", "text": "first draft", "language": "en", **kw}).json()


def test_edit_creates_version_and_restore_brings_it_back(client):
    row = _mk(client, title="Meeting")
    tid = row["id"]
    assert client.get(f"/api/transcriptions/{tid}/versions").json() == []

    client.put(f"/api/transcriptions/{tid}", json={"text": "second draft"})
    client.put(f"/api/transcriptions/{tid}", json={"text": "second draft"})  # no-op: no new version
    client.put(f"/api/transcriptions/{tid}", json={"title": "Renamed", "translated_text": "x"})
    versions = client.get(f"/api/transcriptions/{tid}/versions").json()
    assert [v["text"] for v in versions] == ["second draft", "first draft"]  # newest first
    assert versions[0]["title"] == "Meeting"

    restored = client.post(f"/api/transcriptions/{tid}/versions/{versions[1]['id']}/restore").json()
    assert restored["text"] == "first draft" and restored["title"] == "Meeting" and restored["translated_text"] is None
    assert len(client.get(f"/api/transcriptions/{tid}/versions").json()) == 3  # restore is undoable

    assert client.post(f"/api/transcriptions/{tid}/versions/999999/restore").status_code == 404


def test_versions_are_capped_and_deleted_with_their_transcription(client):
    tid = _mk(client)["id"]
    for i in range(25):
        client.put(f"/api/transcriptions/{tid}", json={"text": f"draft {i}"})
    assert len(client.get(f"/api/transcriptions/{tid}/versions").json()) == 20
    client.delete(f"/api/transcriptions/{tid}")
    with SessionLocal() as db:
        assert db.query(TranscriptionVersion).filter_by(transcription_id=tid).count() == 0
        assert db.get(Transcription, tid) is None


def test_vocabulary_language_scoping(client):
    client.post("/api/vocabulary", json={"term": "Procucev"})
    client.post("/api/vocabulary", json={"term": "ఆర్య", "language": "te"})
    client.post("/api/vocabulary", json={"term": "आर्य", "language": "hi"})
    assert client.post("/api/vocabulary", json={"term": "x", "language": "telugu"}).status_code == 422
    from app.auth import account_for_token, COOKIE
    vs = VocabularyService(account_id=account_for_token(client.cookies.get(COOKIE)).id)
    assert vs.terms(None) == ["Procucev"]
    assert vs.terms("te") == ["ఆర్య", "Procucev"]
    assert vs.hotwords("hi") == "आर्य, Procucev"


def test_transliterate_endpoint(client):
    r = client.post("/api/transliterate", json={"text": "నా పేరు ఆర్య.", "language": "te"}).json()
    assert r["text"] == "Na peru arya."
    assert client.post("/api/transliterate", json={"text": "اردو", "language": "ur"}).json()["text"] is None


def test_stats_analytics_fields(client):
    _mk(client, duration_seconds=10)
    _mk(client, duration_seconds=30, translated_text="hola", target_language="te")
    s = client.get("/api/stats", params={"days": 7}).json()
    assert s["average_duration_seconds"] == 20 and s["longest_duration_seconds"] == 30
    assert len(s["daily"]) == 7 and s["daily"][-1]["count"] == 2 and s["daily"][-1]["seconds"] == 40
    assert s["target_languages"] == [{"code": "te", "name": "Telugu", "count": 1}]
    assert len(s["recent_translations"]) == 1


def test_v20_database_gets_vocabulary_language_and_versions_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/v20.db")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE vocabulary_terms (id INTEGER PRIMARY KEY, term VARCHAR(100) UNIQUE, created_at DATETIME)"))
        conn.execute(text("INSERT INTO vocabulary_terms (term, created_at) VALUES ('Arya', '2026-01-01 00:00:00')"))
    ensure_schema(engine)
    insp = inspect(engine)
    assert "language" in {c["name"] for c in insp.get_columns("vocabulary_terms")}
    assert "transcription_versions" in insp.get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT term, language FROM vocabulary_terms")).one() == ("Arya", None)


def test_ping_pong_and_client_rtt_metric(client):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.receive_json()
        ws.send_text('{"type":"ping","t":123.5}')
        assert ws.receive_json() == {"type": "pong", "t": 123.5}
        ws.send_text('{"type":"rtt","ms":42}')
        ws.send_text('{"type":"rtt","ms":"bogus"}')
        ws.send_text('{"type":"rtt","ms":-5}')
        ws.send_bytes(float32_to_pcm16(np.zeros(1600, dtype=np.float32)))
        ws.send_text('{"type":"stop"}')
        while ws.receive_json()["type"] != "stopped":
            pass
    series = client.get("/api/metrics").json()["series"]
    assert series["network_rtt_ms"]["count"] == 1 and series["network_rtt_ms"]["last"] == 42
    assert series["frame_processing_ms"]["count"] >= 1
