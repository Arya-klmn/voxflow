"""A database created by v1 of the app must upgrade in place without losing rows."""
from sqlalchemy import create_engine, inspect, text

from app.migrate import ensure_schema


def test_v1_database_upgrades_in_place(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/legacy.db")
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE transcriptions (id INTEGER PRIMARY KEY AUTOINCREMENT, title VARCHAR(200), "
            "text TEXT, language VARCHAR(16), duration_seconds FLOAT, created_at DATETIME, updated_at DATETIME)"
        ))
        conn.execute(text(
            "INSERT INTO transcriptions (title, text, language, duration_seconds, created_at, updated_at) "
            "VALUES ('old', 'namaste', 'hi', 4.5, '2026-01-02 03:04:05.000000', '2026-01-02 03:04:05.000000')"
        ))

    added = ensure_schema(engine)
    assert set(added) == {"transcriptions.target_language", "transcriptions.translated_text", "transcriptions.romanized_text", "transcriptions.account_id"}
    assert "vocabulary_terms" in inspect(engine).get_table_names()
    with engine.connect() as conn:
        row = conn.execute(text("SELECT title, text, language, translated_text FROM transcriptions")).one()
    assert tuple(row) == ("old", "namaste", "hi", None)

    assert ensure_schema(engine) == []  # idempotent
